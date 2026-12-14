"""Juiz determinístico: as regras do kit meta-ads-com-freio (trafego/freio.py, sem alteração) aplicadas às métricas
coletadas. Gera propostas; quem decide se executa é o executor (limites + modo + aprovação)."""
from __future__ import annotations

import datetime as dt
import sqlite3

from . import freio
from .relogio import Relogio

JANELA = 7


def _agregado(con, plataforma, entidade_id, desde):
    r = con.execute("SELECT COALESCE(SUM(gasto_centavos),0) g, COALESCE(SUM(conversoes),0) c, COALESCE(SUM(impressoes),0) i, "
                    "COALESCE(SUM(cliques),0) k, MAX(frequencia) f FROM metricas_dia WHERE plataforma=? AND entidade_id=? "
                    "AND dia>=?", (plataforma, entidade_id, desde)).fetchone()
    return r


def avaliar(con: sqlite3.Connection, relogio: Relogio, numero: dict) -> list[dict]:
    """Devolve vereditos por entidade julgável (anúncio Meta, campanha Google)."""
    hoje = relogio.hoje()
    desde = (hoje - dt.timedelta(days=JANELA - 1)).isoformat()
    saida = []
    for e in con.execute("SELECT * FROM entidades WHERE status='ATIVO' AND congelada=0 AND "
                         "((plataforma='meta' AND tipo='anuncio') OR (plataforma='google' AND tipo='campanha')) "
                         "ORDER BY plataforma, entidade_id").fetchall():
        a = _agregado(con, e["plataforma"], e["entidade_id"], desde)
        ini = dt.date.fromisoformat(e["criado_em"]) if e["criado_em"] else None
        if ini is None:
            primeiro = con.execute("SELECT MIN(dia) d FROM metricas_dia WHERE plataforma=? AND entidade_id=?",
                                   (e["plataforma"], e["entidade_id"])).fetchone()["d"]
            ini = dt.date.fromisoformat(primeiro) if primeiro else hoje
        anuncio = {"gasto": a["g"] / 100, "resultados": a["c"], "frequencia": a["f"],
                   "ctr": (a["k"] * 100 / a["i"]) if a["i"] else None, "inicio": ini}
        v, motivo = freio.julgar(anuncio, numero, hoje)
        saida.append({"plataforma": e["plataforma"], "entidade_id": e["entidade_id"], "nome": e["nome"],
                      "pai_id": e["pai_id"], "veredito": v, "motivo": motivo, "gasto_centavos": a["g"],
                      "conversoes": a["c"]})
    saida.sort(key=lambda x: (freio.ORDEM[x["veredito"]], -x["gasto_centavos"], x["entidade_id"]))
    return saida


def propostas(con: sqlite3.Connection, relogio: Relogio, numero: dict) -> list[dict]:
    """PAUSAR -> pausar; VENCEDOR -> aumentar o orçamento da campanha em subida_max_orcamento_pct (arredonda p/ baixo)."""
    pct = numero["regras"]["subida_max_orcamento_pct"]
    props, campanhas_vistas = [], set()
    for v in avaliar(con, relogio, numero):
        if v["veredito"] == "PAUSAR":
            props.append({"plataforma": v["plataforma"], "entidade_id": v["entidade_id"], "verbo": "pausar",
                          "alvo_centavos": None, "justificativa": f"juiz: {v['motivo']}"})
        elif v["veredito"] == "VENCEDOR":
            camp = v["entidade_id"] if v["plataforma"] == "google" else v["pai_id"]
            if not camp or (v["plataforma"], camp) in campanhas_vistas:
                continue
            c = con.execute("SELECT orcamento_centavos FROM entidades WHERE plataforma=? AND entidade_id=?",
                            (v["plataforma"], camp)).fetchone()
            if not c or not c["orcamento_centavos"]:
                continue
            campanhas_vistas.add((v["plataforma"], camp))
            alvo = c["orcamento_centavos"] * (100 + pct) // 100
            props.append({"plataforma": v["plataforma"], "entidade_id": camp, "verbo": "aumentar",
                          "alvo_centavos": alvo, "justificativa": f"juiz: vencedor {v['entidade_id']}: {v['motivo']}"})
    return props
