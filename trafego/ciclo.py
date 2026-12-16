"""Um ciclo de operação por cliente: coletar -> conferir estouro -> juiz -> propostas -> executar aprovadas ->
reconciliar incertas -> avaliar shadow. Também o relatório determinístico."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

from . import adaptadores, coletor, controle, conversoes, criacao, executor, juiz, limites, pesquisa
from .base import Bloqueado, abrir, auditar, cliente_cfg, dir_clientes, iso
from .relogio import Relogio, ler_iso


def adaptadores_do_cliente(cliente_id: str, http=None) -> dict:
    cfg = cliente_cfg(cliente_id)
    saida = {}
    for plat in cfg.get("plataformas", {}):
        saida[plat] = adaptadores.obter(cliente_id, plat, http=http)
    return saida


def parar(cliente_id: str, relogio: Relogio, motivo: str, por: str, con=None) -> dict:
    con = con or abrir(cliente_id)
    if not controle.travado(con):
        controle.travar(con, relogio, motivo, por)
    return executor.pausar_tudo(con, relogio, cliente_id, adaptadores_do_cliente(cliente_id), por)


def rodar(cliente_id: str, relogio: Relogio, executar_aprovadas: bool = True, http=None) -> dict:
    con = abrir(cliente_id)
    cfg = cliente_cfg(cliente_id)
    resumo = {"cliente": cliente_id, "coletas": {}, "propostas": [], "execucoes": [], "reconciliadas": 0}
    ads = adaptadores_do_cliente(cliente_id, http=http)
    try:
        lim = limites.exigir_aprovados(con, cliente_id)
    except Bloqueado as b:
        lim = None
        resumo["limites"] = b.motivo
    # 0. recuperar operações que ficaram no meio por queda
    resumo["recuperadas"] = executor.varrer_em_voo(con, relogio, cliente_id, ads)
    # 1. reconciliar incertas antes de tudo
    for op in con.execute("SELECT id, plataforma FROM operacoes WHERE estado='incerta'").fetchall():
        ad, conta = ads[op["plataforma"]]
        if executor.reconciliar(con, relogio, cliente_id, op["id"], ad, conta) != "incerta":
            resumo["reconciliadas"] += 1
    # 2. coletar
    estouro = False
    for plat, (ad, conta) in ads.items():
        r = coletor.coletar(con, relogio, cliente_id, plat, ad, conta, lim)
        resumo["coletas"][plat] = {k: v for k, v in r.items() if k in ("valido", "motivo", "derivas", "estouro")}
        estouro = estouro or bool(r.get("estouro"))
    if estouro:
        resumo["kill_switch"] = executor.pausar_tudo(con, relogio, cliente_id, ads, "sistema:estouro")
    elif controle.travado(con) and con.execute("SELECT 1 FROM entidades WHERE tipo='campanha' AND status='ATIVO' "
                                              "LIMIT 1").fetchone():
        # parada ativa e ainda há campanha ligada (pausa anterior falhou ou algo ligou depois): pausa de novo
        resumo["kill_switch"] = executor.pausar_tudo(con, relogio, cliente_id, ads, "sistema:reaplica_parada")
    executor.expirar_aprovacoes(con, relogio)
    # 2b. conversões e receita (contrato v1.3): loja, valor atribuído, envio das vendas, página de destino
    try:
        loja = adaptadores.obter_loja(cliente_id)
    except Bloqueado as b:
        loja, resumo["loja"] = None, b.motivo
    resumo["conversoes"] = conversoes.rodar(con, relogio, cliente_id, cfg, ads, loja)
    if (resumo["conversoes"].get("pagina") or {}).get("caiu") and lim and not controle.travado(con):
        # página fora: propor pausar as campanhas ativas (pausar é proteção; o limites.json diz se é automático)
        for e in con.execute("SELECT plataforma, entidade_id FROM entidades WHERE tipo='campanha' AND status='ATIVO' "
                             "AND congelada=0").fetchall():
            try:
                r = executor.propor(con, relogio, cliente_id, e["plataforma"], e["entidade_id"], "pausar", None,
                                    "monitor", "página de destino fora do ar", lim)
            except Bloqueado as b:
                r = {"estado": "rejeitada", "motivo": b.motivo}
            resumo["propostas"].append({"plataforma": e["plataforma"], "entidade_id": e["entidade_id"],
                                        "verbo": "pausar", **r})
    # 3. juiz -> propostas (só com limites aprovados, sem trava e com coleta válida)
    validas = {p for p, c in resumo["coletas"].items() if c.get("valido")}
    if lim and not controle.travado(con) and controle.modo(con) != "al3":
        for p in juiz.propostas(con, relogio, cfg["numero"]):
            if p["plataforma"] not in validas:
                continue
            try:
                r = executor.propor(con, relogio, cliente_id, p["plataforma"], p["entidade_id"], p["verbo"],
                                    p["alvo_centavos"], "juiz", p["justificativa"], lim)
            except Bloqueado as b:
                r = {"estado": "rejeitada", "motivo": b.motivo}
            resumo["propostas"].append({**p, **r})
    # 4. executar aprovadas
    if executar_aprovadas:
        for op in con.execute("SELECT id, plataforma FROM operacoes WHERE estado='aprovada' ORDER BY id").fetchall():
            ad, conta = ads[op["plataforma"]]
            try:
                st = executor.executar(con, relogio, cliente_id, op["id"], ad, conta)
            except Bloqueado as b:
                st = b.motivo
            resumo["execucoes"].append({"op": op["id"], "resultado": st})
    # 4b. criações de campanha aprovadas (ou que ficaram no meio por queda: 'criando' retoma pela referência)
    criacao.expirar(con, relogio)
    resumo["criacoes"] = []
    if executar_aprovadas:
        for c in con.execute("SELECT id, plataforma FROM criacoes WHERE estado IN ('aprovada','criando') ORDER BY id").fetchall():
            if c["plataforma"] not in ads:
                continue
            ad, conta = ads[c["plataforma"]]
            try:
                st = criacao.executar(con, relogio, cliente_id, c["id"], ad, conta)
            except Bloqueado as b:
                st = b.motivo
            resumo["criacoes"].append({"criacao": c["id"], "resultado": st})
    # 4c. Google Pesquisa (contrato v1.4): ajustes aprovados, termos, palavras e regiões
    if "google" in ads:
        ad, conta = ads["google"]
        resumo["pesquisa"] = pesquisa.rodar(con, relogio, cliente_id, ad, conta, lim, executar_aprovadas)
    # 5. shadow: avaliar propostas com 3+ dias
    resumo["shadow_avaliadas"] = avaliar_shadow(con, relogio)
    con.close()
    return resumo


def avaliar_shadow(con: sqlite3.Connection, relogio: Relogio, dias: int = 3) -> int:
    """Compara a proposta não executada com o que aconteceu depois. 'prejudicial' = pausar algo que depois converteu
    dentro do alvo, ou aumentar algo que depois piorou."""
    n = 0
    for s in con.execute("SELECT s.*, o.plataforma, o.entidade_id, o.verbo FROM shadow s JOIN operacoes o ON o.id=s.op_id "
                         "WHERE s.avaliada_em IS NULL").fetchall():
        reg = ler_iso(s["registrada_em"])
        if (relogio.agora() - reg).days < dias:
            continue
        desde = reg.date().isoformat()
        r = con.execute("SELECT COALESCE(SUM(gasto_centavos),0) g, COALESCE(SUM(conversoes),0) c FROM metricas_dia "
                        "WHERE plataforma=? AND entidade_id=? AND dia>?", (s["plataforma"], s["entidade_id"], desde)).fetchone()
        antes = json.loads(s["metricas_antes"])
        cpa_antes = antes["gasto"] / antes["conversoes"] if antes["conversoes"] else None
        cpa_depois = r["g"] / r["c"] if r["c"] else None
        if s["verbo"] == "pausar":
            veredito = "acertou" if (r["c"] == 0 or (cpa_antes and cpa_depois and cpa_depois >= cpa_antes)) else "prejudicial?"
        elif s["verbo"] == "aumentar":
            veredito = "acertou" if (cpa_depois and cpa_antes and cpa_depois <= cpa_antes * 1.2) else "prejudicial?"
        else:
            veredito = "sem_criterio"
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE shadow SET avaliada_em=?, desfecho=? WHERE id=?",
                    (iso(relogio.agora()), json.dumps({"gasto_depois": r["g"], "conversoes_depois": r["c"],
                                                       "cpa_antes": cpa_antes, "cpa_depois": cpa_depois,
                                                       "veredito": veredito}), s["id"]))
        auditar(con, relogio, "shadow_avaliada", {"shadow": s["id"], "veredito": veredito})
        con.execute("COMMIT")
        n += 1
    return n


# ------------------------------------------------------------------ relatório

def _r(c: int | None) -> str:
    if c is None:
        return "—"
    sinal, c = ("-" if c < 0 else ""), abs(c)
    return f"{sinal}R$ {c // 100:,}".replace(",", ".") + f",{c % 100:02d}"


def _n(v: float | None) -> str:
    """Conversões com até 2 casas e vírgula (o Google devolve fração: 1,34)."""
    return "—" if v is None else f"{round(v, 2):g}".replace(".", ",")


def _x(v: float | None) -> str:
    """ROAS: quantos reais voltaram por real gasto (2,00x)."""
    return "—" if v is None else f"{v:.2f}x".replace(".", ",")


def _receita(con, relogio: Relogio, margem: float | None) -> list[str]:
    r = conversoes.ultimos_dias(con, relogio, margem)
    t = r["total"]
    ls = [f"## Receita dos últimos {r['dias']} dias fechados ({r['desde']} a {r['ate']})", ""]
    if r["loja_lida_em"] is None:
        ls += ["Receita: **atribuída** (o que a plataforma diz) ≠ **confirmada** (o caixa) ≠ **lucro estimado**. "
               "Sem os pedidos da loja importados, receita confirmada e lucro não são afirmados aqui.", ""]
    if r["loja_velha"]:
        ls += [f"> ⚠️ A loja foi lida pela última vez em {r['loja_lida_em'][:16].replace('T', ' ')}: "
               "a receita confirmada está desatualizada.", ""]
    ls += ["| Plataforma | Campanha | Gasto | Receita atribuída | Receita confirmada | ROAS atribuído | ROAS confirmado | Lucro estimado |",
           "|---|---|---|---|---|---|---|---|"]
    for c in r["campanhas"]:
        ls.append(f"| {c['plataforma']} | {c['nome']} | {_r(c['gasto'])} | {_r(c['atribuida'])} | {_r(c['confirmada'])} | "
                  f"{_x(c['roas_atribuido'])} | {_x(c['roas_confirmado'])} | {_r(c['lucro_estimado'])} |")
    ls += [f"| **Total** | | **{_r(t['gasto'])}** | **{_r(t['atribuida'])}** | **{_r(t['confirmada'])}** | "
           f"{_x(t['roas_atribuido'])} | {_x(t['roas_confirmado'])} | **{_r(t['lucro_estimado'])}** |", "",
           "- **Atribuída:** o que a plataforma diz que vendeu. **Confirmada:** pedidos pagos na loja, sem devolvidos "
           "nem cancelados. **ROAS:** receita dividida pelo gasto."]
    if margem is None:
        ls.append("- **Lucro estimado:** não calculado; falta a margem (`margem_pct`) no `cliente.json`.")
    else:
        ls.append(f"- **Lucro estimado:** confirmada × margem de {margem:g}% − gasto com anúncio. "
                  "A margem é a informada pelo cliente; não é contabilidade.")
    if r["loja_lida_em"] is not None:
        ls.append(f"- Vendas sem anúncio no período, fora da tabela: {_r(t['organica'])}.")
        if t["campanha_desconhecida"]:
            ls.append(f"- Vendas com etiqueta de campanha que não está na conta, fora da tabela: {_r(t['campanha_desconhecida'])}.")
        ls.append("- Os últimos dias ainda podem mudar: venda atrasada entra depois e devolução sai depois.")
    return ls + [""]


def relatorio(cliente_id: str, relogio: Relogio, dia: str | None = None, con=None) -> str:
    con = con or abrir(cliente_id)
    cfg = cliente_cfg(cliente_id)
    hoje = dt.date.fromisoformat(dia) if dia else relogio.hoje()
    ontem = hoje - dt.timedelta(days=1)
    simulado = any(p.get("modo") == "simulado" for p in cfg.get("plataformas", {}).values())
    linhas = []
    ult = con.execute("SELECT * FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    if not ult or not ult["valido"]:
        linhas.append(f"> ⚠️ DADOS NÃO CONFIÁVEIS: última coleta {'inexistente' if not ult else 'inválida (' + (ult['motivo'] or '') + ')'}. "
                      "Nenhuma decisão financeira foi tomada com eles.")
        linhas.append("")
    linhas.append(f"# Relatório diário — {cfg.get('nome', cliente_id)} — {ontem.isoformat()}")
    if simulado:
        linhas.append("")
        linhas.append("**SIMULADO** — dados sintéticos do simulador; nada aqui é resultado real de anúncio.")
    linhas.append("")
    linhas.append(f"Modo de autonomia: **{controle.modo(con).upper()}**" +
                  (f" · **PARADO**: {controle.travado(con)}" if controle.travado(con) else ""))
    linhas.append("")
    linhas.append("| Plataforma | Campanha | Status | Orçamento/dia | Gasto ontem | Conversões ontem | Custo/conv. |")
    linhas.append("|---|---|---|---|---|---|---|")
    tot_g, tot_c = 0, 0.0
    for e in con.execute("SELECT * FROM entidades WHERE tipo='campanha' ORDER BY plataforma, entidade_id"):
        m = con.execute("SELECT gasto_centavos g, conversoes c FROM metricas_dia WHERE plataforma=? AND entidade_id=? AND dia=?",
                        (e["plataforma"], e["entidade_id"], ontem.isoformat())).fetchone()
        g, c = (m["g"], m["c"]) if m else (0, 0)
        tot_g += g
        tot_c += c
        cpa = _r(round(g / c)) if c else "—"
        linhas.append(f"| {e['plataforma']} | {e['nome']} | {e['status']} | {_r(e['orcamento_centavos'])} | {_r(g)} | {_n(c)} | {cpa} |")
    linhas.append(f"| **Total** | | | | **{_r(tot_g)}** | **{_n(tot_c)}** | {(_r(round(tot_g / tot_c)) if tot_c else '—')} |")
    linhas.append("")
    linhas.extend(_receita(con, relogio, cfg.get("margem_pct")))
    linhas.append("## Operações do dia")
    ops = con.execute("SELECT * FROM operacoes WHERE substr(atualizada_em,1,10)=? ORDER BY id", (ontem.isoformat(),)).fetchall()
    if not ops:
        linhas.append("- nenhuma")
    for o in ops:
        alvo = o["alvo_status"] or _r(o["alvo_centavos"])
        linhas.append(f"- #{o['id']} {o['verbo']} {o['plataforma']} {o['entidade_id']} → {alvo}: **{o['estado']}**"
                      f" ({o['origem']}) — {o['justificativa'][:140]}")
    pend = con.execute("SELECT COUNT(*) c FROM operacoes o JOIN aprovacoes a ON a.op_id=o.id WHERE o.estado='validada' "
                       "AND a.decidida_em IS NULL").fetchone()["c"]
    linhas.append("")
    linhas.append(f"Aprovações pendentes: **{pend}**")
    al = con.execute("SELECT * FROM alertas WHERE substr(em,1,10)=? ORDER BY id", (ontem.isoformat(),)).fetchall()
    linhas.append("")
    linhas.append("## Alertas")
    linhas.extend([f"- [{a['nivel']}] {a['texto'][:200]}" for a in al] or ["- nenhum"])
    linhas.append("")
    linhas.append("Nenhum número aqui é promessa de resultado.")
    return "\n".join(linhas) + "\n"
