"""Coleta: fotografia das entidades + métricas dos últimos dias, com portões de qualidade.

Nenhuma decisão financeira usa um snapshot inválido. Portões:
- coleta incompleta (erro no meio, paginação quebrada) -> inválido
- credencial vencida -> inválido + rebaixa para AL3
- gasto de dia passado DIMINUIU -> inválido (inconsistente); métricas antigas ficam
- dados velhos (sem o dia de hoje depois das 04:00, ou sem ontem) -> inválido
- deriva (alguém mexeu por fora) -> entidade congelada + alerta
- estouro (gasto de hoje > orçamento × fator, ou total > teto diário) -> kill switch do cliente
"""
from __future__ import annotations

import datetime as dt
import math
import sqlite3

from . import controle
from .adaptadores.base import Adaptador, ErroPlataforma, ErroToken, ErroPermissao
from .base import alertar, auditar
from .relogio import FUSO_PADRAO, Relogio, iso

JANELA_DIAS = 7  # cobre atraso de atribuição


def _ultimo_snapshot_valido(con, plataforma):
    return con.execute("SELECT * FROM snapshots WHERE plataforma=? ORDER BY id DESC LIMIT 1", (plataforma,)).fetchone()


def coletar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, plataforma: str, ad: Adaptador, conta: str,
            limites: dict | None = None) -> dict:
    agora = relogio.agora()
    hoje = agora.astimezone(FUSO_PADRAO).date()
    desde = (hoje - dt.timedelta(days=JANELA_DIAS - 1)).isoformat()
    origem = ad.modo
    try:
        ents = ad.listar(conta)
        mets = ad.metricas(conta, desde, hoje.isoformat())
    except ErroToken as e:
        _snapshot(con, relogio, plataforma, False, f"credencial_expirada: {e}", None, origem)
        controle.rebaixar(con, relogio, "al3", f"credencial {plataforma} vencida ou inválida")
        return {"valido": False, "motivo": "credencial_expirada"}
    except ErroPermissao as e:
        _snapshot(con, relogio, plataforma, False, f"sem_permissao: {e}", None, origem)
        controle.rebaixar(con, relogio, "al3", f"sem permissão na conta {plataforma}")
        return {"valido": False, "motivo": "sem_permissao"}
    except ErroPlataforma as e:
        _snapshot(con, relogio, plataforma, False, f"coleta_incompleta: {type(e).__name__}", None, origem)
        return {"valido": False, "motivo": "coleta_incompleta"}

    ultimo_dia = max((m["dia"] for m in mets), default=None)
    con.execute("BEGIN IMMEDIATE")
    try:
        # portão: gasto que diminui
        for m in mets:
            r = con.execute("SELECT gasto_centavos FROM metricas_dia WHERE plataforma=? AND entidade_id=? AND dia=?",
                            (plataforma, m["entidade_id"], m["dia"])).fetchone()
            if r and m["gasto_centavos"] < r["gasto_centavos"] - 1 and m["dia"] < hoje.isoformat():
                con.execute("ROLLBACK")
                sid = _snapshot(con, relogio, plataforma, False, "inconsistente: gasto de dia passado diminuiu",
                                ultimo_dia, origem)
                _alerta_tx(con, relogio, "aviso", f"{plataforma}: gasto de {m['dia']} diminuiu; coleta descartada")
                return {"valido": False, "motivo": "inconsistente", "snapshot": sid}
        # portão: dados velhos
        # só campanha ativa gasta (anúncio "ativo" dentro de campanha pausada não gera linha do dia)
        ativos = [e for e in ents if e["status"] == "ATIVO" and e["tipo"] == "campanha"]
        motivo_velho = None
        if ativos:
            precisa = hoje if agora.astimezone(FUSO_PADRAO).hour >= 4 else hoje - dt.timedelta(days=1)
            if ultimo_dia is None or ultimo_dia < precisa.isoformat():
                motivo_velho = f"dados_velhos: último dia {ultimo_dia}, esperado {precisa.isoformat()}"
        cur = con.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, motivo, ultimo_dia_dados, origem) "
                          "VALUES (?,?,?,?,?,?)", (plataforma, iso(agora), 0 if motivo_velho else 1, motivo_velho,
                                                   ultimo_dia, origem))
        sid = cur.lastrowid
        derivas = _gravar_entidades(con, relogio, plataforma, conta, ents, sid, origem)
        for m in mets:
            con.execute("INSERT INTO metricas_dia(plataforma, entidade_id, dia, gasto_centavos, impressoes, cliques, "
                        "conversoes, frequencia, snapshot_id, lido_em, origem) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(plataforma, entidade_id, dia) DO UPDATE SET gasto_centavos=excluded.gasto_centavos, "
                        "impressoes=excluded.impressoes, cliques=excluded.cliques, conversoes=excluded.conversoes, "
                        "frequencia=excluded.frequencia, snapshot_id=excluded.snapshot_id, lido_em=excluded.lido_em",
                        (plataforma, m["entidade_id"], m["dia"], m["gasto_centavos"], m["impressoes"], m["cliques"],
                         m["conversoes"], m["frequencia"], sid, iso(agora), origem))
            if plataforma == "meta" and m.get("pai_id"):
                pass  # gasto da campanha Meta = soma dos anúncios; calculado abaixo
        if plataforma == "meta":
            _somar_campanhas_meta(con, sid, agora, origem, desde)
        auditar(con, relogio, "coleta", {"plataforma": plataforma, "snapshot": sid, "entidades": len(ents),
                                         "linhas": len(mets), "valido": not motivo_velho, "derivas": derivas})
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    if motivo_velho:
        return {"valido": False, "motivo": "dados_velhos", "snapshot": sid}
    est = conferir_estouro(con, relogio, plataforma, hoje.isoformat(), limites) if limites else None
    return {"valido": True, "snapshot": sid, "entidades": len(ents), "linhas": len(mets), "derivas": derivas,
            "estouro": est}


def _alerta_tx(con, relogio, nivel, texto):
    con.execute("BEGIN IMMEDIATE")
    alertar(con, relogio, nivel, texto)
    con.execute("COMMIT")


def _snapshot(con, relogio, plataforma, valido, motivo, ultimo_dia, origem) -> int:
    con.execute("BEGIN IMMEDIATE")
    try:
        cur = con.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, motivo, ultimo_dia_dados, origem) "
                          "VALUES (?,?,?,?,?,?)", (plataforma, iso(relogio.agora()), 1 if valido else 0, motivo,
                                                   ultimo_dia, origem))
        auditar(con, relogio, "coleta", {"plataforma": plataforma, "snapshot": cur.lastrowid, "valido": valido,
                                         "motivo": motivo})
        con.execute("COMMIT")
        return cur.lastrowid
    except Exception:
        con.execute("ROLLBACK")
        raise


def _somar_campanhas_meta(con, sid, agora, origem, desde):
    con.execute("""
        INSERT INTO metricas_dia(plataforma, entidade_id, dia, gasto_centavos, impressoes, cliques, conversoes,
                                 frequencia, snapshot_id, lido_em, origem)
        SELECT 'meta', e.pai_id, m.dia, SUM(m.gasto_centavos), SUM(m.impressoes), SUM(m.cliques), SUM(m.conversoes),
               NULL, ?, ?, ?
          FROM metricas_dia m JOIN entidades e ON e.plataforma='meta' AND e.entidade_id=m.entidade_id
         WHERE m.plataforma='meta' AND e.tipo='anuncio' AND m.dia >= ? AND e.pai_id IS NOT NULL
         GROUP BY e.pai_id, m.dia
        ON CONFLICT(plataforma, entidade_id, dia) DO UPDATE SET gasto_centavos=excluded.gasto_centavos,
          impressoes=excluded.impressoes, cliques=excluded.cliques, conversoes=excluded.conversoes,
          snapshot_id=excluded.snapshot_id, lido_em=excluded.lido_em""", (sid, iso(agora), origem, desde))


def _gravar_entidades(con, relogio, plataforma, conta, ents, sid, origem) -> int:
    derivas = 0
    for e in ents:
        ant = con.execute("SELECT * FROM entidades WHERE plataforma=? AND entidade_id=?",
                          (plataforma, e["entidade_id"])).fetchone()
        congelada = ant["congelada"] if ant else 0
        if ant and not congelada and _mudou_por_fora(con, plataforma, ant, e):
            congelada = 1
            derivas += 1
            alertar(con, relogio, "aviso", f"{plataforma} {e['entidade_id']}: mudou por fora "
                    f"({ant['status']}/{ant['orcamento_centavos']} -> {e['status']}/{e['orcamento_centavos']}); "
                    "congelada até um humano liberar")
            auditar(con, relogio, "deriva", {"plataforma": plataforma, "entidade": e["entidade_id"],
                                             "antes": [ant["status"], ant["orcamento_centavos"]],
                                             "agora": [e["status"], e["orcamento_centavos"]]})
        con.execute("INSERT INTO entidades(plataforma, entidade_id, tipo, conta_id, nome, pai_id, status, "
                    "status_plataforma, orcamento_centavos, orcamento_ref, criado_em, snapshot_id, congelada, origem) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(plataforma, entidade_id) DO UPDATE SET "
                    "nome=excluded.nome, pai_id=excluded.pai_id, status=excluded.status, "
                    "status_plataforma=excluded.status_plataforma, orcamento_centavos=excluded.orcamento_centavos, "
                    "orcamento_ref=excluded.orcamento_ref, criado_em=COALESCE(excluded.criado_em, entidades.criado_em), "
                    "snapshot_id=excluded.snapshot_id, congelada=excluded.congelada",
                    (plataforma, e["entidade_id"], e["tipo"], conta, e["nome"], e["pai_id"], e["status"],
                     e["status_plataforma"], e["orcamento_centavos"], e["orcamento_ref"], e["criado_em"], sid,
                     congelada, origem))
    return derivas


def _mudou_por_fora(con, plataforma, ant, novo) -> bool:
    """Mudança de status/orçamento que nenhuma operação nossa explica. REJEITADO vem da plataforma: não é deriva."""
    if novo["status"] == "REJEITADO" or ant["status"] == "REJEITADO":
        return False
    mudou_status = ant["status"] != novo["status"]
    mudou_orc = ant["orcamento_centavos"] != novo["orcamento_centavos"]
    if not (mudou_status or mudou_orc):
        return False
    # operação nossa em voo ou confirmada que leva a esse valor explica a mudança
    ops = con.execute("SELECT * FROM operacoes WHERE plataforma=? AND entidade_id=? AND estado IN "
                      "('enviada','incerta','confirmada','reservada') ORDER BY id DESC LIMIT 3",
                      (plataforma, novo["entidade_id"])).fetchall()
    for op in ops:
        if mudou_status and op["alvo_status"] == novo["status"]:
            return False
        if mudou_orc and op["alvo_centavos"] == novo["orcamento_centavos"]:
            return False
    # pausa de campanha pelo kill switch também é nossa (operação kill_switch)
    return True


def conferir_estouro(con, relogio, plataforma, dia, limites) -> dict | None:
    """Gasto de hoje acima do envelope: aciona o kill switch do cliente. Devolve o que achou."""
    fator = limites["fator_estouro"].get(plataforma, 2.0)
    achados = []
    for r in con.execute("SELECT e.entidade_id, e.orcamento_centavos, m.gasto_centavos FROM entidades e JOIN metricas_dia m "
                         "ON m.plataforma=e.plataforma AND m.entidade_id=e.entidade_id WHERE e.plataforma=? AND "
                         "e.tipo='campanha' AND m.dia=?", (plataforma, dia)):
        orc = r["orcamento_centavos"] or 0
        if orc and r["gasto_centavos"] > math.ceil(orc * fator):
            achados.append({"campanha": r["entidade_id"], "gasto": r["gasto_centavos"], "orcamento": orc,
                            "fator_medido": round(r["gasto_centavos"] / orc, 3)})
    total = con.execute("SELECT COALESCE(SUM(m.gasto_centavos),0) s FROM metricas_dia m JOIN entidades e ON "
                        "e.plataforma=m.plataforma AND e.entidade_id=m.entidade_id WHERE e.tipo='campanha' AND m.dia=?",
                        (dia,)).fetchone()["s"]
    if total > limites["teto_diario_centavos"]:
        achados.append({"total_dia": total, "teto": limites["teto_diario_centavos"]})
    teto_p = limites.get("por_plataforma", {}).get(plataforma, {}).get("teto_diario_centavos")
    if teto_p is not None:
        tp = con.execute("SELECT COALESCE(SUM(m.gasto_centavos),0) s FROM metricas_dia m JOIN entidades e ON "
                         "e.plataforma=m.plataforma AND e.entidade_id=m.entidade_id WHERE e.tipo='campanha' AND "
                         "m.plataforma=? AND m.dia=?", (plataforma, dia)).fetchone()["s"]
        if tp > teto_p:
            achados.append({"plataforma_dia": tp, "teto_plataforma": teto_p})
    mes = con.execute("SELECT COALESCE(SUM(m.gasto_centavos),0) s FROM metricas_dia m JOIN entidades e ON "
                      "e.plataforma=m.plataforma AND e.entidade_id=m.entidade_id WHERE e.tipo='campanha' AND "
                      "m.dia >= ?", (dia[:8] + "01",)).fetchone()["s"]
    if mes > limites["teto_mensal_centavos"]:
        achados.append({"total_mes": mes, "teto_mensal": limites["teto_mensal_centavos"]})
    if not achados:
        return None
    if not controle.travado(con):
        controle.travar(con, relogio, f"estouro de gasto em {plataforma}: {achados}", "sistema:estouro")
    return {"achados": achados, "acao": "kill_switch"}
