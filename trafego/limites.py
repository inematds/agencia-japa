"""Limites do cliente (clientes/<id>/limites.json), aprovados por hash, e a conta de exposição.

Exposição no pior caso de um dia = Σ orçamento diário das campanhas ativas × fator de estouro da plataforma.
As operações pendentes (reservada/enviada/incerta) contam pelo valor-alvo, para que duas mãos não reservem acima
do envelope. Tudo em centavos inteiros; o fator é aplicado com arredondamento para CIMA.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3

from .base import Bloqueado, dir_clientes, iso, ler_json, validar_id
from .relogio import Relogio

PADRAO = {
    "variacao_max_pct": 20,
    "intervalo_min_horas": 72,
    "escritas_por_dia": 5,
    "fator_estouro": {"meta": 1.75, "google": 2.0},
    "dado_max_idade_horas": 3,
    "autonomia": {"pausar": "al4", "ativar": "al4", "reduzir": "al4", "aumentar": "al4"},
    "validade_aprovacao_min": 30,
}
CAMPOS_OBRIGATORIOS = ("cliente", "moeda", "teto_diario_centavos", "teto_mensal_centavos",
                       "por_plataforma", "teto_campanha_diario_centavos")
PENDENTES = ("reservada", "enviada", "incerta")


def caminho(cliente_id: str):
    return dir_clientes() / validar_id(cliente_id) / "limites.json"


def carregar(cliente_id: str) -> tuple[dict, str]:
    p = caminho(cliente_id)
    if not p.exists():
        raise Bloqueado("sem_limites")
    bruto = p.read_bytes()
    lim = json.loads(bruto)
    faltam = [c for c in CAMPOS_OBRIGATORIOS if c not in lim]
    if faltam:
        raise Bloqueado(f"limites_incompletos:{','.join(faltam)}")
    if lim["cliente"] != cliente_id:
        raise Bloqueado("limites_de_outro_cliente")
    for k, v in PADRAO.items():
        lim.setdefault(k, v)
    for k in ("teto_diario_centavos", "teto_mensal_centavos", "teto_campanha_diario_centavos"):
        if not isinstance(lim[k], int) or lim[k] < 0:
            raise Bloqueado(f"limite_nao_inteiro:{k}")
    return lim, hash_limites(bruto)


def hash_limites(bruto: bytes) -> str:
    canon = json.dumps(json.loads(bruto), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def aprovar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, por: str) -> str:
    from .base import auditar
    _, h = carregar(cliente_id)
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("INSERT INTO limites_aprovados(hash, por, em) VALUES (?,?,?)", (h, por, iso(relogio.agora())))
        auditar(con, relogio, "limites_aprovados", {"hash": h, "por": por})
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return h


def exigir_aprovados(con: sqlite3.Connection, cliente_id: str) -> dict:
    lim, h = carregar(cliente_id)
    r = con.execute("SELECT hash FROM limites_aprovados ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        raise Bloqueado("limites_nao_aprovados")
    if r["hash"] != h:
        raise Bloqueado("hash_limites")
    return lim


def _teto_fator(centavos: int, fator: float) -> int:
    return math.ceil(centavos * fator)


def orcamentos_efetivos(con: sqlite3.Connection, ignorar_op: int | None = None,
                        hipotetico: dict | None = None) -> dict[tuple[str, str], tuple[str, int]]:
    """(plataforma, campanha) -> (status, orçamento) considerando operações pendentes e uma hipotética."""
    estado = {}
    for r in con.execute("SELECT plataforma, entidade_id, status, orcamento_centavos FROM entidades "
                         "WHERE tipo='campanha'"):
        estado[(r["plataforma"], r["entidade_id"])] = (r["status"], r["orcamento_centavos"] or 0)
    pend = con.execute(f"SELECT * FROM operacoes WHERE estado IN ({','.join('?' * len(PENDENTES))}) ORDER BY id",
                       PENDENTES).fetchall()
    for op in list(pend) + ([hipotetico] if hipotetico else []):
        if op is None or (op is not hipotetico and ignorar_op is not None and op["id"] == ignorar_op):
            continue
        k = (op["plataforma"], op["entidade_id"])
        if k not in estado:
            continue  # anúncio: não tem orçamento próprio; status de anúncio não muda o teto da campanha
        st, orc = estado[k]
        if op["verbo"] in ("reduzir", "aumentar"):
            # pendente: conta o MAIOR entre antes e alvo (pior caso enquanto não confirma)
            orc = max(orc, op["alvo_centavos"]) if op is not hipotetico else op["alvo_centavos"]
        elif op["verbo"] == "ativar":
            st = "ATIVO"
        elif op["verbo"] == "pausar" and op is hipotetico:
            st = "PAUSADO"
        estado[k] = (st, orc)
    return estado


def exposicao(estado: dict, lim: dict) -> dict:
    por_plat = {"meta": 0, "google": 0}
    for (plat, _), (st, orc) in estado.items():
        if st == "ATIVO":
            por_plat[plat] += _teto_fator(orc, lim["fator_estouro"].get(plat, 2.0))
    return {"total": sum(por_plat.values()), **por_plat}


def gasto_mes(con: sqlite3.Connection, hoje) -> int:
    ini = hoje.replace(day=1).isoformat()
    r = con.execute("SELECT COALESCE(SUM(m.gasto_centavos),0) s FROM metricas_dia m JOIN entidades e "
                    "ON e.plataforma=m.plataforma AND e.entidade_id=m.entidade_id "
                    "WHERE e.tipo='campanha' AND m.dia >= ?", (ini,)).fetchone()
    return int(r["s"])


def escritas_hoje(con: sqlite3.Connection, relogio: Relogio) -> int:
    """Escritas do dia: operações enviadas/confirmadas (fora a parada geral) + pacotes de criação iniciados hoje
    (um pacote conta como uma escrita) + ajustes da Pesquisa enviados hoje."""
    hoje = relogio.hoje().isoformat()
    n = con.execute("SELECT COUNT(*) c FROM operacoes WHERE estado IN ('reservada','enviada','confirmada','incerta') "
                    "AND origem != 'kill_switch' AND substr(atualizada_em,1,10)=?", (hoje,)).fetchone()["c"]
    n += con.execute("SELECT COUNT(*) c FROM criacoes WHERE iniciada_em IS NOT NULL AND substr(iniciada_em,1,10)=?",
                     (hoje,)).fetchone()["c"]
    n += con.execute("SELECT COUNT(*) c FROM ajustes WHERE enviada_em IS NOT NULL AND substr(enviada_em,1,10)=?",
                     (hoje,)).fetchone()["c"]
    return n


def validar_operacao(con: sqlite3.Connection, relogio: Relogio, lim: dict, op: dict, ignorar_op: int | None = None) -> dict:
    """Levanta Bloqueado se a operação, somada às pendentes, fura algum limite. Devolve a conta feita."""
    verbo = op["verbo"]
    ent = con.execute("SELECT * FROM entidades WHERE plataforma=? AND entidade_id=?",
                      (op["plataforma"], op["entidade_id"])).fetchone()
    if not ent:
        raise Bloqueado("entidade_desconhecida")
    if ent["congelada"]:
        raise Bloqueado("entidade_congelada")
    if verbo in ("reduzir", "aumentar"):
        if ent["tipo"] != "campanha":
            raise Bloqueado("orcamento_so_em_campanha")
        alvo, atual = op["alvo_centavos"], ent["orcamento_centavos"]
        if not isinstance(alvo, int) or alvo <= 0:
            raise Bloqueado("alvo_invalido")
        if verbo == "aumentar" and alvo <= atual or verbo == "reduzir" and alvo >= atual:
            raise Bloqueado("alvo_incoerente_com_verbo")
        var = abs(alvo - atual) * 100
        if var > lim["variacao_max_pct"] * atual:
            raise Bloqueado("variacao_max")
        if alvo > lim["teto_campanha_diario_centavos"]:
            raise Bloqueado("limite_campanha")
    if verbo == "ativar" and ent["status"] == "REJEITADO":
        raise Bloqueado("anuncio_rejeitado")
    # intervalo mínimo na mesma entidade (operações de proteção — pausar — não esperam)
    if verbo != "pausar":
        ult = con.execute("SELECT atualizada_em FROM operacoes WHERE plataforma=? AND entidade_id=? "
                          "AND estado='confirmada' AND verbo!='pausar' ORDER BY id DESC LIMIT 1",
                          (op["plataforma"], op["entidade_id"])).fetchone()
        if ult:
            from .relogio import ler_iso
            horas = (relogio.agora() - ler_iso(ult["atualizada_em"])).total_seconds() / 3600
            if horas < lim["intervalo_min_horas"]:
                raise Bloqueado("intervalo_min")
    # escritas por dia (pausar de proteção também conta, mas kill switch não passa por aqui)
    if escritas_hoje(con, relogio) >= lim["escritas_por_dia"]:
        raise Bloqueado("escritas_por_dia")
    # exposição: só operações que podem AUMENTAR gasto precisam caber
    conta = {}
    if verbo in ("aumentar", "ativar"):
        hip = dict(op)
        hip.setdefault("id", -1)
        if ent["tipo"] == "anuncio":  # ativar anúncio reativa o gasto da campanha-mãe
            hip = {**hip, "entidade_id": ent["pai_id"], "verbo": "ativar"}
        estado = orcamentos_efetivos(con, ignorar_op=ignorar_op, hipotetico=hip)
        exp = exposicao(estado, lim)
        conta = {"exposicao": exp}
        if exp["total"] > lim["teto_diario_centavos"]:
            raise Bloqueado("limite_diario")
        for plat in ("meta", "google"):
            teto_p = lim["por_plataforma"].get(plat, {}).get("teto_diario_centavos")
            if teto_p is not None and exp[plat] > teto_p:
                raise Bloqueado(f"limite_plataforma_{plat}")
        gm = gasto_mes(con, relogio.hoje())
        conta["gasto_mes"] = gm
        if gm + exp["total"] > lim["teto_mensal_centavos"]:
            raise Bloqueado("limite_mensal")
    return conta
