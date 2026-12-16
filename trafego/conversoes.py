"""Conversões e receita (contrato v1.3, fase F4). Sem LLM.

Três números que nunca se misturam (PROMPT §19):
- receita ATRIBUÍDA: o que a plataforma diz que o anúncio gerou (inclui a atribuição dela, ex.: visualização);
- receita CONFIRMADA: pedidos PAGOS da loja do cliente com a etiqueta (UTM) da campanha — a verdade;
- LUCRO ESTIMADO: confirmada × margem do cliente − gasto. Estimativa: a margem é a que o cliente informou.

Também: envia as vendas confirmadas para a plataforma (Conversions API / conversões offline), uma vez por pedido,
só com e-mail (embaralhado) quando há consentimento; confere a página de destino; avisa quando a atribuição da
plataforma descola da loja (inflada ou Pixel parado).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import sqlite3

from .adaptadores.base import ErroPlataforma
from .base import alertar, auditar, iso
from .relogio import Relogio, ler_iso

LIMIAR_INFLADA = 1.5          # atribuída > 1,5 × confirmada em 7 dias -> aviso
MINIMO_AVISO_CENTAVOS = 30_000  # abaixo de R$ 300 em 7 dias, não avisa (amostra pequena)
LOJA_VELHA_H = 24  # sem ler a loja há mais que isso, a tela avisa que a receita confirmada está desatualizada
PAGINA_LENTA_MS = 3000


# ------------------------------------------------------------------ loja: a verdade

def importar_pedidos(con: sqlite3.Connection, relogio: Relogio, loja, desde: str, ate: str, origem: str = "simulado") -> dict:
    """Traz os pedidos da loja e grava/atualiza (status muda: pago -> devolvido)."""
    novos = mudaram = 0
    pedidos = loja.pedidos(desde, ate)
    agora = iso(relogio.agora())
    con.execute("BEGIN IMMEDIATE")
    try:
        for p in pedidos:
            ant = con.execute("SELECT status FROM pedidos WHERE id=?", (p["id"],)).fetchone()
            if ant is None:
                novos += 1
            elif ant["status"] != p["status"]:
                mudaram += 1
            con.execute(
                "INSERT INTO pedidos(id, criado_em, dia, valor_centavos, status, utm_source, utm_campaign, clique_id, "
                "consentimento, email_sha256, atualizado_em, origem) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET status=excluded.status, consentimento=excluded.consentimento, "
                "email_sha256=excluded.email_sha256, atualizado_em=excluded.atualizado_em",
                (p["id"], p["criado_em"], p["criado_em"][:10], int(p["valor_centavos"]), p["status"],
                 p.get("utm_source"), p.get("utm_campaign"), p.get("clique_id"), 1 if p.get("consentimento") else 0,
                 # sem consentimento o hash do e-mail nem é guardado; consentimento retirado apaga o que havia
                 p.get("email_sha256") if p.get("consentimento") else None, agora, origem))
        if novos or mudaram:
            auditar(con, relogio, "pedidos", {"novos": novos, "mudaram": mudaram, "desde": desde, "ate": ate})
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"lidos": len(pedidos), "novos": novos, "mudaram": mudaram}


# ------------------------------------------------------------------ plataforma: o que ela atribui

def coletar_valores(con: sqlite3.Connection, relogio: Relogio, plataforma: str, ad, conta: str, desde: str, ate: str) -> int:
    linhas = ad.valores(conta, desde, ate)
    agora = iso(relogio.agora())
    con.execute("BEGIN IMMEDIATE")
    for l in linhas:
        con.execute("INSERT INTO receita_dia(plataforma, campanha_id, dia, conversoes, valor_centavos, lido_em) "
                    "VALUES (?,?,?,?,?,?) ON CONFLICT(plataforma, campanha_id, dia) DO UPDATE SET "
                    "conversoes=excluded.conversoes, valor_centavos=excluded.valor_centavos, lido_em=excluded.lido_em",
                    (plataforma, str(l["campanha_id"]), l["dia"], float(l["conversoes"]), int(l["valor_centavos"]), agora))
    con.execute("COMMIT")
    return len(linhas)


# ------------------------------------------------------------------ envio das vendas confirmadas

def _epoch(criado_em: str) -> int:
    return int(ler_iso(criado_em).timestamp())


def enviar(con: sqlite3.Connection, relogio: Relogio, cfg: dict, ads: dict) -> dict:
    """Envia cada pedido PAGO uma vez para a plataforma de origem. Idempotente dos dois lados: marcamos o envio e a
    plataforma deduplica pelo id do pedido. E-mail embaralhado só com consentimento (LGPD)."""
    r = {"meta": 0, "google": 0, "duplicadas_google": 0}
    limite = iso(relogio.agora() - dt.timedelta(days=7))  # a Meta recusa evento com mais de 7 dias
    if "meta" in ads and cfg.get("plataformas", {}).get("meta", {}).get("pixel"):
        ad, _ = ads["meta"]
        pend = con.execute("SELECT * FROM pedidos WHERE status='pago' AND utm_source='meta' AND enviado_meta_em IS NULL "
                           "AND criado_em >= ? ORDER BY criado_em LIMIT 500", (limite,)).fetchall()
        if pend:
            eventos = []
            for p in pend:
                ev = {"event_name": "Purchase", "event_time": _epoch(p["criado_em"]), "event_id": p["id"],
                      "action_source": "website",
                      "custom_data": {"value": round(p["valor_centavos"] / 100, 2), "currency": "BRL", "order_id": p["id"]}}
                if p["consentimento"] and p["email_sha256"]:
                    ev["user_data"] = {"em": [p["email_sha256"]]}
                eventos.append(ev)
            chave = hashlib.sha256(("capi|" + "|".join(p["id"] for p in pend)).encode()).hexdigest()[:32]
            try:
                ad.enviar_conversoes(cfg["plataformas"]["meta"]["pixel"], eventos, chave)
                _marcar(con, relogio, "enviado_meta_em", [p["id"] for p in pend])
                r["meta"] = len(pend)
            except ErroPlataforma as e:
                _aviso(con, relogio, f"Envio de vendas para a Meta falhou ({type(e).__name__}); tenta no próximo ciclo")
    if "google" in ads:
        ad, conta = ads["google"]
        acao = cfg.get("plataformas", {}).get("google", {}).get("acao_conversao")
        pend = con.execute("SELECT * FROM pedidos WHERE status='pago' AND utm_source='google' AND clique_id LIKE 'gclid-%' "
                           "AND enviado_google_em IS NULL ORDER BY criado_em LIMIT 500").fetchall()
        if pend and acao:
            convs = [{"gclid": p["clique_id"], "conversionAction": acao,
                      "conversionDateTime": ler_iso(p["criado_em"]).isoformat().replace("T", " "),
                      "conversionValue": round(p["valor_centavos"] / 100, 2), "currencyCode": "BRL", "orderId": p["id"]}
                     for p in pend]
            chave = hashlib.sha256(("offline|" + "|".join(p["id"] for p in pend)).encode()).hexdigest()[:32]
            try:
                resp = ad.enviar_conversoes(conta, convs, chave)
                # com partialFailure, cada pedido recusado (ex.: DUPLICATE_ORDER_ID) volta como resultado vazio
                r["duplicadas_google"] = sum(1 for x in resp.get("results", []) if not x)
                _marcar(con, relogio, "enviado_google_em", [p["id"] for p in pend])
                r["google"] = len(pend)
            except ErroPlataforma as e:
                _aviso(con, relogio, f"Envio de vendas para o Google falhou ({type(e).__name__}); tenta no próximo ciclo")
    return r


def _marcar(con, relogio, coluna, ids):
    con.execute("BEGIN IMMEDIATE")
    con.executemany(f"UPDATE pedidos SET {coluna}=? WHERE id=?", [(iso(relogio.agora()), i) for i in ids])
    auditar(con, relogio, "conversoes_enviadas", {"coluna": coluna, "n": len(ids)})
    con.execute("COMMIT")


def _aviso(con, relogio, texto, nivel="aviso"):
    con.execute("BEGIN IMMEDIATE")
    alertar(con, relogio, nivel, texto)
    con.execute("COMMIT")


# ------------------------------------------------------------------ página de destino

def conferir_pagina(con: sqlite3.Connection, relogio: Relogio, loja) -> dict:
    r = loja.pagina()
    lenta = r["ok"] and (r.get("tempo_ms") or 0) > PAGINA_LENTA_MS
    con.execute("BEGIN IMMEDIATE")
    con.execute("INSERT INTO paginas(conferida_em, ok, status, tempo_ms, motivo) VALUES (?,?,?,?,?)",
                (iso(relogio.agora()), 1 if r["ok"] else 0, r.get("status"), r.get("tempo_ms"),
                 r.get("motivo") or ("lenta" if lenta else None)))
    ant = con.execute("SELECT ok FROM paginas ORDER BY id DESC LIMIT 1 OFFSET 1").fetchone()
    caiu = not r["ok"] and (ant is None or bool(ant["ok"]))
    if caiu:
        alertar(con, relogio, "critico", f"Página de destino fora do ar ({r.get('motivo')}): os anúncios estão pagando "
                                         "clique para uma página que não abre. Pausar as campanhas ativas foi proposto")
    elif lenta:
        alertar(con, relogio, "aviso", f"Página de destino lenta: {r['tempo_ms']} ms (acima de {PAGINA_LENTA_MS} ms)")
    con.execute("COMMIT")
    return {**r, "lenta": lenta, "caiu": caiu}


# ------------------------------------------------------------------ os três números

def resumo(con: sqlite3.Connection, desde: str, ate: str, margem_pct: float | None) -> dict:
    """Por campanha e no total: gasto, receita atribuída, receita confirmada, ROAS de cada uma e lucro estimado."""
    camp, desconhecida = {}, 0
    for r in con.execute("SELECT e.plataforma, e.entidade_id, e.nome, COALESCE(SUM(m.gasto_centavos),0) g FROM entidades e "
                         "LEFT JOIN metricas_dia m ON m.plataforma=e.plataforma AND m.entidade_id=e.entidade_id "
                         "AND m.dia BETWEEN ? AND ? WHERE e.tipo='campanha' GROUP BY e.plataforma, e.entidade_id",
                         (desde, ate)):
        camp[(r["plataforma"], r["entidade_id"])] = {"plataforma": r["plataforma"], "campanha": r["entidade_id"],
                                                     "nome": r["nome"], "gasto": int(r["g"]), "atribuida": 0, "confirmada": 0}
    for r in con.execute("SELECT plataforma, campanha_id, SUM(valor_centavos) v FROM receita_dia WHERE dia BETWEEN ? AND ? "
                         "GROUP BY plataforma, campanha_id", (desde, ate)):
        k = (r["plataforma"], r["campanha_id"])
        if k in camp:
            camp[k]["atribuida"] = int(r["v"])
    for r in con.execute("SELECT utm_source, utm_campaign, SUM(valor_centavos) v FROM pedidos WHERE status='pago' AND "
                         "dia BETWEEN ? AND ? AND utm_campaign IS NOT NULL GROUP BY utm_source, utm_campaign", (desde, ate)):
        k = (r["utm_source"], r["utm_campaign"])
        if k in camp:
            camp[k]["confirmada"] = int(r["v"])
        else:
            desconhecida += int(r["v"])
    org = con.execute("SELECT COALESCE(SUM(valor_centavos),0) v FROM pedidos WHERE status='pago' AND dia BETWEEN ? AND ? "
                      "AND utm_campaign IS NULL", (desde, ate)).fetchone()["v"]
    for c in camp.values():
        c["roas_atribuido"] = round(c["atribuida"] / c["gasto"], 2) if c["gasto"] else None
        c["roas_confirmado"] = round(c["confirmada"] / c["gasto"], 2) if c["gasto"] else None
        c["lucro_estimado"] = (int(c["confirmada"] * margem_pct / 100) - c["gasto"]) if margem_pct is not None else None
    tot = {k: sum(c[k] for c in camp.values()) for k in ("gasto", "atribuida", "confirmada")}
    tot["roas_atribuido"] = round(tot["atribuida"] / tot["gasto"], 2) if tot["gasto"] else None
    tot["roas_confirmado"] = round(tot["confirmada"] / tot["gasto"], 2) if tot["gasto"] else None
    tot["lucro_estimado"] = (int(tot["confirmada"] * margem_pct / 100) - tot["gasto"]) if margem_pct is not None else None
    tot["organica"] = int(org)
    tot["campanha_desconhecida"] = desconhecida  # venda com etiqueta de campanha que não está na conta
    return {"desde": desde, "ate": ate, "margem_pct": margem_pct, "campanhas": sorted(camp.values(), key=lambda c: (c["plataforma"], c["campanha"])),
            "total": tot}


def ultimos_dias(con: sqlite3.Connection, relogio: Relogio, margem_pct: float | None, dias: int = 7) -> dict:
    """Os três números dos últimos `dias` dias FECHADOS (sem hoje), prontos para mostrar. O que não foi medido vira
    None (aparece como "—"), nunca zero: sem loja lida não há receita confirmada nem lucro a afirmar."""
    hoje = relogio.hoje()
    desde, ate = (hoje - dt.timedelta(days=dias)).isoformat(), (hoje - dt.timedelta(days=1)).isoformat()
    r = resumo(con, desde, ate, margem_pct)
    lida = con.execute("SELECT MAX(atualizado_em) m FROM pedidos").fetchone()["m"]
    tem_atrib = con.execute("SELECT 1 FROM receita_dia WHERE dia BETWEEN ? AND ? LIMIT 1", (desde, ate)).fetchone()
    for c in [*r["campanhas"], r["total"]]:
        if lida is None:
            c.update(confirmada=None, roas_confirmado=None, lucro_estimado=None)
        if not tem_atrib:
            c.update(atribuida=None, roas_atribuido=None)
    velha = lida is not None and (relogio.agora() - ler_iso(lida)).total_seconds() > LOJA_VELHA_H * 3600
    return {**r, "dias": dias, "loja_lida_em": lida, "loja_velha": velha}


def conferir_atribuicao(con: sqlite3.Connection, relogio: Relogio) -> list[str]:
    """Avisa quando a plataforma descola da loja nos últimos 7 dias (sem decidir nada com isso)."""
    hoje = relogio.hoje()
    desde, ate = (hoje - dt.timedelta(days=7)).isoformat(), (hoje - dt.timedelta(days=1)).isoformat()
    avisos = []
    for plat in ("meta", "google"):
        a = con.execute("SELECT COALESCE(SUM(valor_centavos),0) v FROM receita_dia WHERE plataforma=? AND dia BETWEEN ? AND ?",
                        (plat, desde, ate)).fetchone()["v"]
        c = con.execute("SELECT COALESCE(SUM(valor_centavos),0) v FROM pedidos WHERE status='pago' AND utm_source=? AND "
                        "dia BETWEEN ? AND ?", (plat, desde, ate)).fetchone()["v"]
        if max(a, c) < MINIMO_AVISO_CENTAVOS:
            continue
        if a > LIMIAR_INFLADA * c:
            avisos.append(f"{plat}: a plataforma atribui R$ {a / 100:.2f} em 7 dias, a loja confirma R$ {c / 100:.2f}. "
                          "Decisões de verba olham a receita confirmada")
        elif a == 0 and c > 0:
            avisos.append(f"{plat}: a loja vendeu R$ {c / 100:.2f} por anúncios em 7 dias e a plataforma não atribuiu nada. "
                          "O Pixel (ou a etiqueta de conversão) pode ter parado")
    if avisos:
        ja = {r["texto"] for r in con.execute("SELECT texto FROM alertas WHERE em >= ?", (iso(relogio.agora() - dt.timedelta(hours=24)),))}
        novos = [x for x in avisos if x not in ja]
        if novos:
            con.execute("BEGIN IMMEDIATE")
            for x in novos:
                alertar(con, relogio, "aviso", x)
            con.execute("COMMIT")
    return avisos


# ------------------------------------------------------------------ no ciclo

def rodar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, cfg: dict, ads: dict, loja) -> dict:
    """Uma passada por ciclo. Cada parte falha sozinha (vira aviso) e nunca derruba a pista do dinheiro."""
    hoje = relogio.hoje()
    r = {}
    if loja is not None:
        try:
            r["pedidos"] = importar_pedidos(con, relogio, loja, (hoje - dt.timedelta(days=10)).isoformat(), hoje.isoformat(),
                                            "simulado" if loja.modo == "simulado" else "real")
        except ErroPlataforma as e:
            r["pedidos"] = f"falhou:{type(e).__name__}"
            _aviso_unico(con, relogio, "Não foi possível ler os pedidos da loja; a receita confirmada fica desatualizada")
        try:
            r["pagina"] = conferir_pagina(con, relogio, loja)
        except ErroPlataforma as e:
            r["pagina"] = {"ok": None, "caiu": False, "motivo": type(e).__name__}
    for plat, (ad, conta) in ads.items():
        if not hasattr(ad, "valores"):
            continue
        try:
            r[f"valores_{plat}"] = coletar_valores(con, relogio, plat, ad, conta,
                                                   (hoje - dt.timedelta(days=3)).isoformat(), hoje.isoformat())
        except ErroPlataforma as e:
            r[f"valores_{plat}"] = f"falhou:{type(e).__name__}"
    if loja is not None:
        r["envio"] = enviar(con, relogio, cfg, ads)
        r["avisos"] = conferir_atribuicao(con, relogio)
    return r


def _aviso_unico(con, relogio, texto):
    ja = con.execute("SELECT 1 FROM alertas WHERE texto=? AND em >= ?",
                     (texto, iso(relogio.agora() - dt.timedelta(hours=6)))).fetchone()
    if not ja:
        _aviso(con, relogio, texto)
