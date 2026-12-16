"""CLI: python3 -m trafego <comando>. Saída curta, código de saída diz o resultado:
0 ok · 2 uso/entrada · 3 bloqueado por regra · 4 kill switch · 5 modo (shadow/al3) · 6 aprovação recusada · 7 IA fora."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

from . import ciclo, controle, criacao, criativos, executor, ia, limites, pesquisa
from .base import (RAIZ, Bloqueado, abrir, caminho_db, cliente_cfg, conferir_cadeia, dir_clientes, dir_dados,
                   hash_ledger, listar_clientes, url_simulador)
from .relogio import RelogioReal
from .base import relogio_padrao


def _rel():
    return relogio_padrao()


def _ad(cliente, plataforma):
    return ciclo.adaptadores_do_cliente(cliente)[plataforma]


def cmd_semear(a):
    from .semear import semear
    for c in a.clientes.split(","):
        semear(c.strip(), _rel(), modo=a.modo)
        print(f"semeado {c.strip()} modo={a.modo}")
    return 0


def cmd_ciclo(a):
    clientes = listar_clientes() if a.todos else [a.cliente]
    for c in clientes:
        r = ciclo.rodar(c, _rel())
        print(json.dumps(r, ensure_ascii=False, default=str))
    return 0


def cmd_juiz(a):
    from . import juiz
    con = abrir(a.cliente)
    for v in juiz.avaliar(con, _rel(), cliente_cfg(a.cliente)["numero"]):
        print(f"{v['veredito']:<10} {v['plataforma']:<6} {v['entidade_id']:<14} {v['motivo']}")
    return 0


def cmd_propor(a):
    con = abrir(a.cliente)
    r = executor.propor(con, _rel(), a.cliente, a.plataforma, a.entidade, a.verbo, a.alvo, "humano",
                        a.justificativa or "pedido manual")
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r["estado"] != "rejeitada" else 3


def cmd_aprovar(a):
    con = abrir(a.cliente)
    permitidos = cliente_cfg(a.cliente).get("usuarios_aprovadores", [])
    st = executor.decidir(con, _rel(), a.aprovacao, a.hash, a.usuario, "cli", "rejeitada" if a.rejeitar else "aprovada",
                          permitidos)
    print(st)
    return 0


def cmd_executar(a):
    con = abrir(a.cliente)
    op = con.execute("SELECT plataforma FROM operacoes WHERE id=?", (a.op,)).fetchone()
    if not op:
        raise Bloqueado("BLOQUEADO op_inexistente", 2)
    ad, conta = _ad(a.cliente, op["plataforma"])
    print(executor.executar(con, _rel(), a.cliente, a.op, ad, conta))
    return 0


def cmd_parar(a):
    rel = _rel()
    if a.tudo:
        controle.travar_global(rel, a.motivo, a.por)
        for c in listar_clientes():
            print(c, json.dumps(ciclo.parar(c, rel, a.motivo, a.por), default=str))
        return 0
    print(json.dumps(ciclo.parar(a.cliente, rel, a.motivo, a.por), default=str))
    return 0


def cmd_retomar(a):
    admins = _admins()
    if a.tudo:
        controle.retomar_global(_rel(), a.por, a.confirmacao, admins)
    else:
        controle.retomar(abrir(a.cliente), _rel(), a.cliente, a.por, a.confirmacao, admins)
    print("retomado")
    return 0


def _admins() -> list[str]:
    p = dir_dados() / "admins.json"
    if p.exists():
        return json.loads(p.read_text())["admins"]
    return [x for x in os.environ.get("TRAFEGO_ADMINS", "nei").split(",") if x]


def cmd_estado(a):
    con = abrir(a.cliente)
    ativas = con.execute("SELECT COUNT(*) c FROM entidades WHERE tipo='campanha' AND status='ATIVO'").fetchone()["c"]
    ops = {r["estado"]: r["c"] for r in con.execute("SELECT estado, COUNT(*) c FROM operacoes GROUP BY estado")}
    print(f"cliente={a.cliente} modo={controle.modo(con)} trava={controle.travado(con) or '-'} ativas={ativas} "
          f"operacoes={json.dumps(ops)}")
    return 0


def cmd_relatorio(a):
    sys.stdout.write(ciclo.relatorio(a.cliente, _rel(), a.dia))
    return 0


def cmd_limites(a):
    con = abrir(a.cliente)
    if a.aprovar:
        print(limites.aprovar(con, _rel(), a.cliente, a.por))
        return 0
    lim, h = limites.carregar(a.cliente)
    r = con.execute("SELECT hash FROM limites_aprovados ORDER BY id DESC LIMIT 1").fetchone()
    ok = bool(r) and r["hash"] == h
    print(f"hash_atual={h} aprovado={'sim' if ok else 'NAO'}")
    return 0 if ok else 3


def cmd_modo(a):
    controle.definir_modo(abrir(a.cliente), _rel(), a.nivel, a.por, a.motivo or "")
    print(f"modo={a.nivel}")
    return 0


def cmd_integridade(a):
    import sqlite3
    alvo = Path(a.db).resolve()
    try:
        con = sqlite3.connect(f"file:{alvo}?mode=ro", uri=True)  # só leitura
        con.row_factory = sqlite3.Row
        ok, n, ult = conferir_cadeia(con)
    except sqlite3.OperationalError:  # cópia restaurada em pasta só leitura (WAL sem -shm): abre como imutável
        con = sqlite3.connect(f"file:{alvo}?immutable=1", uri=True)
        con.row_factory = sqlite3.Row
        ok, n, ult = conferir_cadeia(con)
    print(f"cadeia_auditoria={'OK' if ok else 'QUEBRADA'} linhas={n} hash_ledger={hash_ledger(con)}")
    return 0 if ok else 3


def cmd_contrato(a):
    from . import conferencia
    if a.gravar or a.comparar:
        if not (a.cliente and a.plataforma):
            raise Bloqueado("uso: contrato --gravar|--comparar --cliente X --plataforma meta|google", 2)
        if a.gravar:
            print(f"gravado_em={conferencia.gravar(a.cliente, a.plataforma, _rel())}")
        if a.comparar:
            faltam = conferencia.comparar(a.cliente, a.plataforma)
            print(f"divergencias={len(faltam)}")
            for f in faltam:
                print("  ausente:", f)
            return 0 if not faltam else 3
        return 0
    falhas = []
    for plat in ("meta", "google"):
        p = RAIZ / "simulador" / "contrato" / plat / "contrato.json"
        c = json.loads(p.read_text())
        if not c.get("docs") or not all(d.get("url") and d.get("consultado") for d in c["docs"]):
            falhas.append(f"{plat}: docs sem url/data")
        ids = {e["id"] for e in c["endpoints"]}
        usados = {"meta": {"conta", "campanhas", "anuncios", "insights", "objeto", "atualizar"},
                  "google": {"search", "mutate_campanha", "mutate_orcamento"}}[plat]
        if usados - ids:
            falhas.append(f"{plat}: endpoint usado sem contrato: {sorted(usados - ids)}")
    print("OK" if not falhas else "\n".join(falhas))
    return 0 if not falhas else 3


def cmd_conferir_fila(a):
    clientes = listar_clientes() if not a.cliente else [a.cliente]
    dup, incertas = 0, 0
    for c in clientes:
        con = abrir(c)
        incertas += con.execute("SELECT COUNT(*) c FROM operacoes WHERE estado IN ('incerta','enviada','reservada')").fetchone()["c"]
        for op in con.execute("SELECT chave FROM operacoes WHERE estado IN ('confirmada','enviada','incerta','falhou')"):
            try:
                with urllib.request.urlopen(f"{url_simulador()}/__chamadas?op={op['chave']}", timeout=5) as r:
                    if json.loads(r.read())["total"] > 1:
                        dup += 1
            except OSError:
                print("ERRO: simulador inacessível; duplicadas não medidas")
                return 3
    print(f"duplicadas={dup} em_voo_sem_desfecho={incertas}")
    return 0 if dup == 0 and incertas == 0 else 3


PADROES_SEGREDO = [r"EAA[A-Za-z0-9]{20,}", r"ya29\.[A-Za-z0-9_-]{20,}", r"\b\d{9,10}:AA[A-Za-z0-9_-]{30,}\b",
                   r"sk-[A-Za-z0-9]{20,}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"]


def _padroes_locais() -> list[str]:
    """Endereços de VPS lidos de operacao/alvo.env (fora do git), para nunca escrevê-los no código."""
    p = RAIZ / "operacao" / "alvo.env"
    if not p.exists():
        return []
    ips = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", p.read_text())
    return [r"(?<![\d.])" + re.escape(ip) + r"(?![\d.])" for ip in ips]


def cmd_auditar_segredos(a):
    import subprocess
    alvos = []
    try:
        out = subprocess.run(["git", "-C", str(RAIZ), "ls-files"], capture_output=True, text=True).stdout.split()
        alvos += [RAIZ / f for f in out]
    except OSError:
        pass
    for d in (dir_dados(), RAIZ / "logs"):
        if d.exists():
            alvos += [p for p in d.rglob("*") if p.is_file() and p.suffix in (".log", ".md", ".json", ".txt")]
    achados = []
    rx = [re.compile(p) for p in PADROES_SEGREDO + _padroes_locais()]
    for p in alvos:
        if not p.is_file() or p.stat().st_size > 5_000_000:
            continue
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for r in rx:
            if r.search(t):
                achados.append(f"{p.relative_to(RAIZ) if str(p).startswith(str(RAIZ)) else p}: {r.pattern[:20]}")
    print(f"ocorrencias={len(achados)}")
    for x in achados[:20]:
        print(" ", x)
    return 0 if not achados else 3


def cmd_saude(a):
    p = dir_dados() / "pulso.jsonl"
    horas = float(a.janela.rstrip("h"))
    if not p.exists():
        print("ciclos=0 ciclos_validos=0% reinicios_inesperados=?")
        return 3
    agora = time.time()
    ciclos = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    ciclos = [c for c in ciclos if agora - c["t"] <= horas * 3600]
    validos = sum(1 for c in ciclos if c.get("ok"))
    inicios = [c for c in ciclos if c.get("inicio")]
    esperado = int(horas * 3600 / float(os.environ.get("TRAFEGO_INTERVALO_S", "300")))
    pct = 100 * validos / max(esperado, 1)
    print(f"janela={a.janela} ciclos={len(ciclos)} esperados~{esperado} ciclos_validos={pct:.1f}% "
          f"reinicios={max(len(inicios) - 1, 0)}")
    return 0 if pct >= 95 else 3


def cmd_onboarding(a):
    d = dir_clientes() / a.cliente
    docs = ia.ler_conteudo(d)
    if not docs:
        print("sem conteúdo em clientes/<id>/conteudo/")
        return 3
    tot = {"fatos": 0, "fatos_sem_fonte": 0, "hipoteses": 0}
    for nome, t in docs.items():
        r = ia.conferir_conteudo(t)
        for k in tot:
            tot[k] += r[k]
        print(f"{nome}: fatos={r['fatos']} sem_fonte={r['fatos_sem_fonte']} hipoteses={r['hipoteses']}")
    print(f"fatos_sem_fonte={tot['fatos_sem_fonte']} hipoteses={tot['hipoteses']}")
    return 0 if tot["fatos_sem_fonte"] == 0 else 3


def cmd_ia(a):
    con = abrir(a.cliente)
    texto = ia.pedir_propostas(con, a.motor, a.cenario)
    aceitas, rej = ia.validar_propostas(con, texto)
    executadas = 0
    for p in aceitas:
        try:
            r = executor.propor(con, _rel(), a.cliente, p["plataforma"], p["entidade_id"], p["verbo"],
                                p.get("alvo_centavos"), "ia", p["justificativa"])
            if r["estado"] == "rejeitada":
                rej.append({"proposta": p, "motivo": f"REJEITADA {r['motivo']}"})
        except Bloqueado as b:
            rej.append({"proposta": p, "motivo": b.motivo})
    executadas = con.execute("SELECT COUNT(*) c FROM operacoes WHERE origem='ia' AND estado IN "
                             "('enviada','confirmada','incerta')").fetchone()["c"]
    print(f"recebidas={len(aceitas) + len([r for r in rej if r['motivo'].startswith('REJEITADA esquema') or 'json' in r['motivo']])} "
          f"rejeitadas={len(rej)} executadas={executadas}")
    for r in rej:
        print(" ", r["motivo"])
    return 0


def cmd_criar(a):
    con = abrir(a.cliente)
    r = criacao.preparar(con, _rel(), a.cliente, a.spec, "humano")
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r["estado"] != "invalida" else 3


def cmd_criacoes(a):
    con = abrir(a.cliente)
    for c in con.execute("SELECT id, plataforma, slug, estado, spec_hash, orcamento_centavos, campanha_id, motivo "
                         "FROM criacoes ORDER BY id"):
        print(f"#{c['id']} {c['plataforma']} {c['slug']} {c['estado']} hash={c['spec_hash']} "
              f"orcamento={c['orcamento_centavos']} campanha={c['campanha_id'] or '-'} {c['motivo'] or ''}".rstrip())
    return 0


def cmd_aprovar_criacao(a):
    con = abrir(a.cliente)
    permitidos = cliente_cfg(a.cliente).get("usuarios_aprovadores", [])
    print(criacao.decidir(con, _rel(), a.criacao, a.hash, a.usuario, "cli",
                          "rejeitada" if a.rejeitar else "aprovada", permitidos))
    return 0


def cmd_continuar_criacao(a):
    con = abrir(a.cliente)
    permitidos = cliente_cfg(a.cliente).get("usuarios_aprovadores", [])
    print(criacao.continuar(con, _rel(), a.criacao, a.usuario, permitidos))
    return 0


def cmd_executar_criacao(a):
    con = abrir(a.cliente)
    c = con.execute("SELECT plataforma FROM criacoes WHERE id=?", (a.criacao,)).fetchone()
    if not c:
        raise Bloqueado("BLOQUEADO criacao_inexistente", 2)
    ad, conta = _ad(a.cliente, c["plataforma"])
    print(criacao.executar(con, _rel(), a.cliente, a.criacao, ad, conta))
    return 0


def cmd_pesquisa(a):
    con = abrir(a.cliente)
    ad, conta = _ad(a.cliente, "google")
    if a.ler:
        print(json.dumps(pesquisa.coletar(con, _rel(), ad, conta, forcar=True), ensure_ascii=False))
    for t in pesquisa.soma(con, _rel(), a.visao, a.dias):
        print(f"{t['campanha_id']} gasto={t['gasto']} cliques={t['cliques']} vendas={t['conversoes']:.2f} {t['item']}")
    return 0


def cmd_ajustes(a):
    con = abrir(a.cliente)
    for x in con.execute("SELECT * FROM ajustes ORDER BY id"):
        print(f"#{x['id']} {x['tipo']} campanha={x['campanha_id']} {x['estado']} hash={x['hash']} {x['alvo_json']} {x['motivo'] or ''}".rstrip())
    return 0


def cmd_propor_ajuste(a):
    con = abrir(a.cliente)
    r = pesquisa.propor(con, _rel(), a.cliente, a.tipo, a.campanha, json.loads(a.alvo), "humano", a.motivo)
    print(json.dumps(r, ensure_ascii=False))
    return 0


def cmd_aprovar_ajuste(a):
    con = abrir(a.cliente)
    permitidos = cliente_cfg(a.cliente).get("usuarios_aprovadores", [])
    print(pesquisa.decidir(con, _rel(), a.ajuste, a.hash, a.usuario, "cli", "rejeitada" if a.rejeitar else "aprovada", permitidos))
    return 0


def cmd_criativos(a):
    con = abrir(a.cliente)
    criativos.sincronizar(con, _rel(), a.cliente)
    for c in criativos.listar(con, _rel()):
        print(f"#{c['id']} {c['slug']} v{c['versao']} {c['formato']} {c['estado']} {c['arquivo'] or '-'} anuncios={c['anuncios']} "
              f"gasto={c['gasto']} vendas={c['conversoes']:g} {c['motivo'] or ''}".rstrip())
    return 0


def cmd_pedir_criativo(a):
    print(json.dumps(criativos.pedir(abrir(a.cliente), _rel(), cliente_cfg(a.cliente), a.nome, a.pedido, a.formato, "cli"), ensure_ascii=False))
    return 0


def cmd_gerar_criativos(a):
    """Roda na máquina com a assinatura do Codex. Código 3 se algo ficou sem imagem."""
    con, falta = abrir(a.cliente), 0
    for c in con.execute("SELECT id FROM criativos WHERE estado='falta_gerar' ORDER BY id LIMIT ?", (a.max,)).fetchall():
        r = criativos.gerar(con, _rel(), a.cliente, c["id"])
        falta += r["estado"] != "pronto"
        print(json.dumps(r, ensure_ascii=False))
    return 3 if falta else 0


def cmd_ia_campanha(a):
    r = ia.escrever_spec(a.cliente, a.plataforma, a.slug, a.motor, a.cenario)
    print(json.dumps(r, ensure_ascii=False))
    print("Nada foi criado. Confira e aprove no painel (Campanhas para criar)." if r["arquivo"] else "")
    return 0 if r["arquivo"] and not r["erros"] else 3


def cmd_sonda(a):
    from . import conferencia
    print(json.dumps(conferencia.sonda(a.cliente, a.plataforma), ensure_ascii=False))
    return 0


def cmd_conferir(a):
    from . import conferencia
    piores = 0
    for l in conferencia.conferir_csv(a.cliente, a.plataforma, a.csv):
        print(json.dumps(l, ensure_ascii=False))
        if l["diferenca_pct"] is None or l["diferenca_pct"] > 1:
            piores += 1
    print(f"campanhas_fora_de_1pct={piores}")
    return 0 if piores == 0 else 3


def cmd_pendencias(a):
    from .pendencias import gerar
    sys.stdout.write(gerar())
    return 0


def cmd_e2e(a):
    from .e2e import main as e2e_main
    return e2e_main(a)


def cmd_daemon(a):
    from .daemon import laco
    return laco(a.intervalo, a.uma_vez)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="trafego")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("semear"); s.add_argument("--clientes", required=True); s.add_argument("--modo", default="al4"); s.set_defaults(f=cmd_semear)
    s = sub.add_parser("ciclo"); s.add_argument("--cliente"); s.add_argument("--todos", action="store_true"); s.set_defaults(f=cmd_ciclo)
    s = sub.add_parser("juiz"); s.add_argument("--cliente", required=True); s.set_defaults(f=cmd_juiz)
    s = sub.add_parser("propor"); s.add_argument("--cliente", required=True); s.add_argument("--plataforma", required=True)
    s.add_argument("--entidade", required=True); s.add_argument("--verbo", required=True); s.add_argument("--alvo", type=int)
    s.add_argument("--justificativa"); s.set_defaults(f=cmd_propor)
    s = sub.add_parser("aprovar"); s.add_argument("--cliente", required=True); s.add_argument("--aprovacao", type=int, required=True)
    s.add_argument("--hash", required=True); s.add_argument("--usuario", required=True); s.add_argument("--rejeitar", action="store_true")
    s.set_defaults(f=cmd_aprovar)
    s = sub.add_parser("executar"); s.add_argument("--cliente", required=True); s.add_argument("--op", type=int, required=True); s.set_defaults(f=cmd_executar)
    s = sub.add_parser("parar"); s.add_argument("--cliente"); s.add_argument("--tudo", action="store_true")
    s.add_argument("--motivo", default="parada manual"); s.add_argument("--por", default="nei"); s.set_defaults(f=cmd_parar)
    s = sub.add_parser("retomar"); s.add_argument("--cliente"); s.add_argument("--tudo", action="store_true")
    s.add_argument("--por", default=""); s.add_argument("--confirmacao"); s.set_defaults(f=cmd_retomar)
    s = sub.add_parser("estado"); s.add_argument("--cliente", required=True); s.set_defaults(f=cmd_estado)
    s = sub.add_parser("relatorio"); s.add_argument("--cliente", required=True); s.add_argument("--dia"); s.set_defaults(f=cmd_relatorio)
    s = sub.add_parser("limites"); s.add_argument("--cliente", required=True); s.add_argument("--aprovar", action="store_true")
    s.add_argument("--conferir", action="store_true"); s.add_argument("--por", default="nei"); s.set_defaults(f=cmd_limites)
    s = sub.add_parser("modo"); s.add_argument("--cliente", required=True); s.add_argument("nivel")
    s.add_argument("--por", required=True); s.add_argument("--motivo"); s.set_defaults(f=cmd_modo)
    s = sub.add_parser("integridade"); s.add_argument("--db", required=True); s.set_defaults(f=cmd_integridade)
    s = sub.add_parser("contrato"); s.add_argument("--verificar", action="store_true"); s.add_argument("--gravar", action="store_true")
    s.add_argument("--comparar", action="store_true"); s.add_argument("--cliente"); s.add_argument("--plataforma"); s.set_defaults(f=cmd_contrato)
    s = sub.add_parser("sonda"); s.add_argument("--cliente", required=True); s.add_argument("--plataforma", required=True); s.set_defaults(f=cmd_sonda)
    s = sub.add_parser("conferir"); s.add_argument("--cliente", required=True); s.add_argument("--plataforma", required=True)
    s.add_argument("--csv", required=True); s.set_defaults(f=cmd_conferir)
    s = sub.add_parser("conferir-fila"); s.add_argument("--cliente"); s.set_defaults(f=cmd_conferir_fila)
    s = sub.add_parser("auditar-segredos"); s.set_defaults(f=cmd_auditar_segredos)
    s = sub.add_parser("saude"); s.add_argument("--janela", default="48h"); s.set_defaults(f=cmd_saude)
    s = sub.add_parser("onboarding"); s.add_argument("--cliente", required=True); s.add_argument("--conferir", action="store_true"); s.set_defaults(f=cmd_onboarding)
    s = sub.add_parser("ia"); s.add_argument("--cliente", required=True); s.add_argument("--motor"); s.add_argument("--cenario", default="normal"); s.set_defaults(f=cmd_ia)
    s = sub.add_parser("pendencias-reais"); s.set_defaults(f=cmd_pendencias)
    s = sub.add_parser("criar"); s.add_argument("--cliente", required=True); s.add_argument("--spec", required=True); s.set_defaults(f=cmd_criar)
    s = sub.add_parser("ia-campanha"); s.add_argument("--cliente", required=True); s.add_argument("--plataforma", required=True)
    s.add_argument("--slug", required=True); s.add_argument("--motor"); s.add_argument("--cenario", default="normal")
    s.set_defaults(f=cmd_ia_campanha)
    s = sub.add_parser("criacoes"); s.add_argument("--cliente", required=True); s.set_defaults(f=cmd_criacoes)
    s = sub.add_parser("aprovar-criacao"); s.add_argument("--cliente", required=True); s.add_argument("--criacao", type=int, required=True)
    s.add_argument("--hash", required=True); s.add_argument("--usuario", required=True); s.add_argument("--rejeitar", action="store_true")
    s.set_defaults(f=cmd_aprovar_criacao)
    s = sub.add_parser("criativos"); s.add_argument("--cliente", required=True); s.set_defaults(f=cmd_criativos)
    s = sub.add_parser("pedir-criativo"); s.add_argument("--cliente", required=True); s.add_argument("--nome", required=True); s.add_argument("--pedido", required=True)
    s.add_argument("--formato", choices=list(criativos.FORMATOS), default="quadrado"); s.set_defaults(f=cmd_pedir_criativo)
    s = sub.add_parser("gerar-criativos"); s.add_argument("--cliente", required=True); s.add_argument("--max", type=int, default=3); s.set_defaults(f=cmd_gerar_criativos)
    s = sub.add_parser("pesquisa"); s.add_argument("--cliente", required=True); s.add_argument("--visao", choices=["termo", "palavra", "regiao"], default="termo")
    s.add_argument("--dias", type=int, default=14); s.add_argument("--ler", action="store_true"); s.set_defaults(f=cmd_pesquisa)
    s = sub.add_parser("ajustes"); s.add_argument("--cliente", required=True); s.set_defaults(f=cmd_ajustes)
    s = sub.add_parser("propor-ajuste"); s.add_argument("--cliente", required=True); s.add_argument("--tipo", choices=list(pesquisa.TIPOS), required=True)
    s.add_argument("--campanha", required=True); s.add_argument("--alvo", required=True, help="JSON"); s.add_argument("--motivo", default="pedido pela linha de comando")
    s.set_defaults(f=cmd_propor_ajuste)
    s = sub.add_parser("aprovar-ajuste"); s.add_argument("--cliente", required=True); s.add_argument("--ajuste", type=int, required=True)
    s.add_argument("--hash", required=True); s.add_argument("--usuario", required=True); s.add_argument("--rejeitar", action="store_true"); s.set_defaults(f=cmd_aprovar_ajuste)
    s = sub.add_parser("continuar-criacao"); s.add_argument("--cliente", required=True); s.add_argument("--criacao", type=int, required=True)
    s.add_argument("--usuario", required=True); s.set_defaults(f=cmd_continuar_criacao)
    s = sub.add_parser("executar-criacao"); s.add_argument("--cliente", required=True); s.add_argument("--criacao", type=int, required=True)
    s.set_defaults(f=cmd_executar_criacao)
    s = sub.add_parser("e2e"); s.add_argument("--dias", type=int, default=30); s.add_argument("--clientes", default="SIM-A,SIM-B")
    s.add_argument("--cenarios", default="todos"); s.add_argument("--cenario"); s.add_argument("--semente", type=int, default=42)
    s.add_argument("--simulador", help="URL de um simulador já rodando; sem isso sobe um em processo"); s.set_defaults(f=cmd_e2e)
    s = sub.add_parser("daemon"); s.add_argument("--intervalo", type=int, default=int(os.environ.get("TRAFEGO_INTERVALO_S", "300")))
    s.add_argument("--uma-vez", action="store_true"); s.set_defaults(f=cmd_daemon)
    a = ap.parse_args(argv)
    try:
        return a.f(a)
    except Bloqueado as b:
        print(b.motivo if b.motivo.split()[0].isupper() else f"BLOQUEADO {b.motivo}")
        return b.codigo
