"""Autonomia (AL3 / shadow / AL4 / AL5) e kill switch em camadas.

Autonomia: subir de nível só por humano; descer pode ser automático (rebaixamento).
Kill switch: (1) arquivo global dados/PARAR_TUDO; (2) trava por cliente no banco; (3) pausa imediata de toda
campanha ativa pela plataforma. Pausar não garante gasto zero instantâneo: o gasto residual é medido depois.
"""
from __future__ import annotations

import json
import sqlite3

from .base import Bloqueado, alertar, auditar, dir_dados, gravar_json_atomico, meta_get, meta_set
from .relogio import Relogio, iso

NIVEIS = ["al3", "shadow", "al4", "al5"]


def modo(con: sqlite3.Connection) -> str:
    return meta_get(con, "modo", "shadow")


def definir_modo(con: sqlite3.Connection, relogio: Relogio, novo: str, por: str, motivo: str = "") -> None:
    """Mudança humana (painel/CLI). Qualquer direção, sempre auditada."""
    if novo not in NIVEIS:
        raise Bloqueado("modo_invalido", 2)
    if not por or por.startswith("sistema"):
        raise Bloqueado("promocao_so_por_humano", 2)
    con.execute("BEGIN IMMEDIATE")
    try:
        ant = modo(con)
        meta_set(con, "modo", novo)
        auditar(con, relogio, "modo", {"de": ant, "para": novo, "por": por, "motivo": motivo})
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def rebaixar(con: sqlite3.Connection, relogio: Relogio, para: str, motivo: str, em_transacao: bool = False) -> bool:
    """Automático. Só desce. Devolve True se mudou."""
    ant = modo(con)
    if NIVEIS.index(para) >= NIVEIS.index(ant):
        return False
    if not em_transacao:
        con.execute("BEGIN IMMEDIATE")
    try:
        meta_set(con, "modo", para)
        auditar(con, relogio, "rebaixamento", {"de": ant, "para": para, "motivo": motivo})
        alertar(con, relogio, "critico", f"Autonomia rebaixada de {ant.upper()} para {para.upper()}: {motivo}")
        if not em_transacao:
            con.execute("COMMIT")
    except Exception:
        if not em_transacao:
            con.execute("ROLLBACK")
        raise
    return True


# ------------------------------------------------------------------ kill switch

def _arq_global():
    return dir_dados() / "PARAR_TUDO"


def trava_global() -> dict | None:
    p = _arq_global()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            return {"motivo": "arquivo de trava ilegível (vale como trava)"}
    return None


def travado(con: sqlite3.Connection) -> str | None:
    g = trava_global()
    if g:
        return f"global: {g.get('motivo', '')}"
    r = con.execute("SELECT ativa, motivo FROM travas ORDER BY id DESC LIMIT 1").fetchone()
    if r and r["ativa"]:
        return r["motivo"]
    return None


def travar(con: sqlite3.Connection, relogio: Relogio, motivo: str, por: str) -> None:
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("INSERT INTO travas(ativa, motivo, por, em) VALUES (1,?,?,?)", (motivo, por, iso(relogio.agora())))
        auditar(con, relogio, "trava", {"motivo": motivo, "por": por})
        alertar(con, relogio, "critico", f"PARADA acionada por {por}: {motivo}")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def travar_global(relogio: Relogio, motivo: str, por: str) -> None:
    gravar_json_atomico(_arq_global(), {"motivo": motivo, "por": por, "em": iso(relogio.agora())})


def retomar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, por: str, confirmacao: str | None,
            admins: list[str]) -> None:
    """Exige humano da lista de admins e a frase digitada 'RETOMAR <cliente>'."""
    if por not in admins:
        raise Bloqueado("RECUSADO remetente", 6)
    if confirmacao != f"RETOMAR {cliente_id}":
        raise Bloqueado("RECUSADO confirmacao", 6)
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("INSERT INTO travas(ativa, motivo, por, em) VALUES (0,?,?,?)",
                    ("retomada", por, iso(relogio.agora())))
        auditar(con, relogio, "retomada", {"por": por})
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def retomar_global(relogio: Relogio, por: str, confirmacao: str | None, admins: list[str]) -> None:
    if por not in admins:
        raise Bloqueado("RECUSADO remetente", 6)
    if confirmacao != "RETOMAR TUDO":
        raise Bloqueado("RECUSADO confirmacao", 6)
    p = _arq_global()
    if p.exists():
        p.unlink()
