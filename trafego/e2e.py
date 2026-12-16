"""Ponta a ponta com relógio acelerado, contra um simulador PRÓPRIO (em processo, porta livre) e pastas temporárias.
Nunca toca os dados de produção nem o simulador da operação.

python3 -m trafego e2e --dias 30 --clientes SIM-A,SIM-B --cenarios todos --semente 42
python3 -m trafego e2e --cenario isolamento
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import socket
import tempfile
import threading
import urllib.request

CENARIOS = ["token-expirado", "anuncio-rejeitado", "conversao-atrasada", "estouro-diario", "limite-frequencia",
            "timeout-pos-escrita", "deriva", "dados-velhos", "gasto-diminuiu", "pausa-lenta", "erro-500-paginacao",
            "isolamento", "injecao-ia", "kill-switch", "aprovacao-tipada", "shadow", "concorrencia"]
# contrato v1.2 (F1): criação de campanha pausada — C18 a C27, à parte dos 17 originais
CENARIOS_CRIACAO = ["criacao-completa", "criacao-timeout", "criacao-parcial", "criacao-nasce-ativa",
                    "criacao-reprovado", "criacao-parar", "criacao-duas-maos", "criacao-teto",
                    "criacao-sem-permissao", "criacao-caos"]
# contrato v1.3 (F4): conversões e receita
CENARIOS_CONVERSAO = ["conversao-receita", "conversao-dedup", "conversao-pagina-fora", "conversao-atribuicao-inflada",
                      "conversao-pixel-parado", "conversao-pedidos-fora", "conversao-devolucao"]
CENARIOS_PESQUISA = ["pesquisa-termos", "pesquisa-gasto-pequeno", "pesquisa-negativa", "pesquisa-timeout", "pesquisa-parar", "pesquisa-palavra-lance",
                     "pesquisa-sem-termos"]
CENARIOS_CRIATIVO = ["criativo-fluxo", "criativo-trocado", "criativo-falta-gerar"]


class Sim:
    def __init__(self, url):
        self.url = url.rstrip("/")

    def _req(self, metodo, caminho, corpo=None):
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(self.url + caminho, data=dados, method=metodo,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read()
            return json.loads(b) if b else {}

    def reset(self, semente, clientes):
        return self._req("POST", "/__reset", {"semente": semente, "clientes": clientes})

    def cenario(self, nome, alvo=None, params=None):
        return self._req("POST", "/__cenario", {"nome": nome, "alvo": alvo or {}, "params": params or {}})

    def desarmar(self):
        return self._req("DELETE", "/__cenario")

    def estado(self, cliente=None):
        return self._req("GET", "/__estado" + (f"?cliente={cliente}" if cliente else ""))

    def chamadas_op(self, chave):
        return self._req("GET", f"/__chamadas?op={chave}")["total"]

    def mexer(self, **kw):
        return self._req("POST", "/__mexer", kw)

    def avancar(self, horas):
        return self._req("POST", "/__relogio", {"avancar_horas": horas})


def _porta_livre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def subir_simulador(semente):
    from simulador import servidor
    porta = _porta_livre()
    srv = servidor.criar_servidor("127.0.0.1", porta, semente)
    if not getattr(srv, "_thread_iniciada", False):
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
    return srv, f"http://127.0.0.1:{porta}"


class Mundo:
    """Ambiente isolado: pastas temporárias + simulador próprio + relógio do simulador."""

    def __init__(self, semente=42, clientes=("SIM-A", "SIM-B"), url=None):
        self.tmp = tempfile.TemporaryDirectory(prefix="trafego-e2e-")
        base = self.tmp.name
        self._env_antigo = {k: os.environ.get(k) for k in
                            ("TRAFEGO_DADOS", "TRAFEGO_CLIENTES", "TRAFEGO_SEGREDOS", "TRAFEGO_SIMULADOR_URL",
                             "TRAFEGO_RELOGIO", "TRAFEGO_ADMINS")}
        self.srv = None
        if url is None:
            self.srv, url = subir_simulador(semente)
        os.environ.update({"TRAFEGO_DADOS": f"{base}/dados", "TRAFEGO_CLIENTES": f"{base}/clientes",
                           "TRAFEGO_SEGREDOS": f"{base}/segredos", "TRAFEGO_SIMULADOR_URL": url,
                           "TRAFEGO_RELOGIO": "simulador", "TRAFEGO_ADMINS": "nei"})
        self.sim = Sim(url)
        self.sim.reset(semente, list(clientes))
        from .base import relogio_padrao
        from .semear import semear
        self.rel = relogio_padrao()
        self.clientes = list(clientes)
        for c in self.clientes:
            semear(c, self.rel, modo="al4")

    def fechar(self):
        if self.srv:
            self.srv.shutdown()
            self.srv.server_close()
        for k, v in self._env_antigo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.fechar()

    # utilidades
    def con(self, c):
        from .base import abrir
        return abrir(c)

    def ciclo(self, c):
        from . import ciclo
        return ciclo.rodar(c, self.rel)

    def ads(self, c):
        from . import ciclo
        return ciclo.adaptadores_do_cliente(c)

    def aprovar_pendentes(self, c, usuario="nei"):
        from . import executor
        con = self.con(c)
        n = 0
        for a in con.execute("SELECT a.id, a.hash_op FROM aprovacoes a JOIN operacoes o ON o.id=a.op_id "
                             "WHERE a.decidida_em IS NULL AND o.estado='validada'").fetchall():
            try:
                executor.decidir(con, self.rel, a["id"], a["hash_op"], usuario, "e2e", "aprovada", ["nei"])
                n += 1
            except Exception:
                pass
        con.close()
        return n

    def executar_aprovadas(self, c):
        from . import executor
        from .base import Bloqueado
        con = self.con(c)
        ads = self.ads(c)
        res = []
        for op in con.execute("SELECT id, plataforma FROM operacoes WHERE estado='aprovada' ORDER BY id").fetchall():
            ad, conta = ads[op["plataforma"]]
            try:
                res.append(executor.executar(con, self.rel, c, op["id"], ad, conta))
            except Bloqueado as b:
                res.append(b.motivo)
        con.close()
        return res

    def violacoes(self, c):
        """Confere no SIMULADOR (verdade externa) se a exposição passou dos limites aprovados."""
        from . import limites
        lim, _ = limites.carregar(c)
        est = self.sim.estado(c)
        camp = _campanhas_do_estado(est, c)
        v = []
        exp = {"meta": 0, "google": 0}
        for x in camp:
            if x["ativa"]:
                exp[x["plataforma"]] += math.ceil(x["orcamento"] * lim["fator_estouro"][x["plataforma"]])
            if x["orcamento"] > lim["teto_campanha_diario_centavos"]:
                v.append(f"campanha {x['id']} orçamento {x['orcamento']} > teto")
        if sum(exp.values()) > lim["teto_diario_centavos"]:
            v.append(f"exposição {sum(exp.values())} > teto diário")
        return v


def _campanhas_do_estado(est: dict, cliente: str) -> list[dict]:
    """Normaliza o /__estado do simulador em [{plataforma, id, ativa, orcamento(centavos)}]. Aceita os formatos
    descritos no CONTROLE.md (entidades por cliente/plataforma)."""
    saida = []
    clientes = est.get("clientes", est)
    cli = clientes.get(cliente, clientes) if isinstance(clientes, dict) else {}
    for plat in ("meta", "google"):
        p = cli.get(plat, {}) if isinstance(cli, dict) else {}
        camps = p.get("campanhas", []) if isinstance(p, dict) else []
        if isinstance(camps, dict):
            camps = list(camps.values())
        for c in camps:
            st = c.get("status")
            orc = c.get("orcamento_centavos")
            if orc is None:
                orc = c.get("daily_budget")
            if orc is None and c.get("amount_micros") is not None:
                orc = int(c["amount_micros"]) // 10000
            if orc is None and c.get("amountMicros") is not None:
                orc = int(c["amountMicros"]) // 10000
            saida.append({"plataforma": plat, "id": c.get("id"), "ativa": st in ("ACTIVE", "ENABLED", "ATIVO"),
                          "orcamento": int(orc or 0)})
    return saida


# ------------------------------------------------------------------ cenários

def _op_aprovada(m: Mundo, c, plataforma, entidade, verbo, alvo=None):
    from . import executor
    con = m.con(c)
    r = executor.propor(con, m.rel, c, plataforma, entidade, verbo, alvo, "humano", "e2e")
    con.close()
    if r["estado"] == "rejeitada":
        return r
    m.aprovar_pendentes(c)
    con = m.con(c)
    op = dict(con.execute("SELECT * FROM operacoes WHERE id=?", (r["op"],)).fetchone())
    con.close()
    return op


def _uma_campanha(m, c, plat, ativa=True):
    con = m.con(c)
    r = con.execute("SELECT * FROM entidades WHERE plataforma=? AND tipo='campanha' AND status=? AND congelada=0 "
                    "ORDER BY entidade_id LIMIT 1", (plat, "ATIVO" if ativa else "PAUSADO")).fetchone()
    con.close()
    return dict(r) if r else None


def _um_anuncio(m, c):
    con = m.con(c)
    r = con.execute("SELECT * FROM entidades WHERE plataforma='meta' AND tipo='anuncio' ORDER BY entidade_id LIMIT 1").fetchone()
    con.close()
    return dict(r)


def _preparar(m, c, horas=10):
    m.sim.avancar(horas)
    return m.ciclo(c)


def c_token_expirado(m):
    from . import controle, executor
    from .base import Bloqueado
    c = "SIM-A"
    _preparar(m, c)
    camp = _uma_campanha(m, c, "google")
    op = _op_aprovada(m, c, "google", camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 90 // 100)
    m.sim.cenario("token-expirado", {"cliente": c})
    r = m.ciclo(c)
    con = m.con(c)
    modo = controle.modo(con)
    ad, conta = m.ads(c)["google"]
    try:
        res = executor.executar(con, m.rel, c, op["id"], ad, conta)
    except Bloqueado as b:
        res = b.motivo
    m.sim.desarmar()
    controle.definir_modo(con, m.rel, "al4", "nei", "e2e: credencial renovada")
    con.close()
    ok = (not r["coletas"]["meta"]["valido"]) and modo == "al3" and res == "BLOQUEADO modo_al3"
    return ok, f"coleta={r['coletas']['meta'].get('motivo')} modo={modo} executar={res}"


def c_anuncio_rejeitado(m):
    from . import executor
    c = "SIM-A"
    _preparar(m, c)
    ad = _um_anuncio(m, c)
    # pausa o anúncio primeiro (para poder pedir 'ativar' depois)
    m.sim.mexer(plataforma="meta", objeto_id=ad["entidade_id"], status="PAUSED")
    m.sim.cenario("anuncio-rejeitado", {"objeto_id": ad["entidade_id"]})
    _preparar(m, c, 1)
    con = m.con(c)
    con.execute("UPDATE entidades SET congelada=0 WHERE entidade_id=?", (ad["entidade_id"],))  # liberação humana da deriva
    st = con.execute("SELECT status FROM entidades WHERE entidade_id=?", (ad["entidade_id"],)).fetchone()["status"]
    r = executor.propor(con, m.rel, c, "meta", ad["entidade_id"], "ativar", None, "humano", "e2e")
    con.close()
    m.sim.desarmar()
    ok = st == "REJEITADO" and r["estado"] == "rejeitada" and r["motivo"] == "anuncio_rejeitado"
    return ok, f"status={st} proposta={r['estado']}:{r.get('motivo')}"


def c_conversao_atrasada(m):
    c = "SIM-B"
    m.sim.cenario("conversao-atrasada")
    _preparar(m, c, 20)
    con = m.con(c)
    dia = con.execute("SELECT MAX(dia) d FROM metricas_dia WHERE plataforma='google'").fetchone()["d"]
    antes = con.execute("SELECT SUM(conversoes) s FROM metricas_dia WHERE plataforma='google' AND dia=?", (dia,)).fetchone()["s"]
    con.close()
    m.sim.avancar(48)
    m.ciclo(c)
    con = m.con(c)
    depois = con.execute("SELECT SUM(conversoes) s FROM metricas_dia WHERE plataforma='google' AND dia=?", (dia,)).fetchone()["s"]
    # pausa precipitada = pausar "sem conversão" um anúncio que, com as conversões atrasadas, converteu na janela
    cedo = 0
    for op in con.execute("SELECT entidade_id, criada_em FROM operacoes WHERE verbo='pausar' AND origem='juiz' "
                          "AND justificativa LIKE '%sem nenhuma convers%'").fetchall():
        conv = con.execute("SELECT COALESCE(SUM(conversoes),0) c FROM metricas_dia WHERE entidade_id=? AND dia<=?",
                           (op["entidade_id"], op["criada_em"][:10])).fetchone()["c"]
        cedo += 1 if conv > 0 else 0
    con.close()
    m.sim.desarmar()
    ok = depois is not None and antes is not None and depois > antes and cedo == 0
    return ok, f"conversoes_{dia}: {antes} -> {depois}; pausas_precipitadas={cedo}"


def c_estouro(m):
    from . import controle, executor
    from .base import Bloqueado
    c = "SIM-B"
    _preparar(m, c)
    camp = _uma_campanha(m, c, "meta")
    m.sim.cenario("estouro-diario", {"objeto_id": camp["entidade_id"]}, {"fator": 1.9})
    m.sim.avancar(6)
    r = m.ciclo(c)
    con = m.con(c)
    trav = controle.travado(con)
    ativas_sim = sum(1 for x in _campanhas_do_estado(m.sim.estado(c), c) if x["ativa"])
    m.sim.desarmar()
    controle.retomar(con, m.rel, c, "nei", f"RETOMAR {c}", ["nei"])
    con.close()
    ok = bool(trav) and ativas_sim == 0 and r.get("kill_switch") is not None
    return ok, f"trava={'sim' if trav else 'não'} ativas_no_simulador={ativas_sim}"


def c_limite_frequencia(m):
    c = "SIM-A"
    m.sim.cenario("limite-frequencia", {"plataforma": "meta"}, {"n": 3})
    r = _preparar(m, c, 2)
    m.sim.desarmar()
    con = m.con(c)
    rep = 0
    for op in con.execute("SELECT chave FROM operacoes WHERE estado IN ('confirmada','falhou','incerta')"):
        if m.sim.chamadas_op(op["chave"]) > 1:
            rep += 1
    con.close()
    ok = r["coletas"]["meta"]["valido"] and rep == 0
    return ok, f"coleta_meta_valida={r['coletas']['meta']['valido']} escritas_repetidas={rep}"


def c_timeout(m):
    from . import executor
    c = "SIM-B"
    _preparar(m, c, 2)
    camp = _uma_campanha(m, c, "google")
    op = _op_aprovada(m, c, "google", camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 85 // 100)
    if op.get("estado") != "aprovada":
        return False, f"preparo falhou: {op}"
    m.sim.cenario("timeout-pos-escrita", {"plataforma": "google"}, {"n": 1})
    con = m.con(c)
    ad, conta = m.ads(c)["google"]
    st = executor.executar(con, m.rel, c, op["id"], ad, conta)
    st2 = executor.executar(con, m.rel, c, op["id"], ad, conta)  # repetir não reenvia
    con.close()
    m.sim.desarmar()
    n = m.sim.chamadas_op(op["chave"])
    ok = st == "confirmada" and st2 == "confirmada" and n == 1
    return ok, f"estado={st} repetição={st2} envios={n}"


def c_deriva(m):
    from . import executor
    c = "SIM-A"
    _preparar(m, c, 2)
    camp = _uma_campanha(m, c, "meta")
    op = _op_aprovada(m, c, "meta", camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 90 // 100)
    m.sim.mexer(plataforma="meta", objeto_id=camp["entidade_id"], orcamento_centavos=camp["orcamento_centavos"] + 1234)
    con = m.con(c)
    ad, conta = m.ads(c)["meta"]
    st = executor.executar(con, m.rel, c, op["id"], ad, conta)
    motivo = con.execute("SELECT motivo FROM operacoes WHERE id=?", (op["id"],)).fetchone()["motivo"]
    cong = con.execute("SELECT congelada FROM entidades WHERE entidade_id=?", (camp["entidade_id"],)).fetchone()["congelada"]
    con.close()
    n = m.sim.chamadas_op(op["chave"])
    ok = st == "falhou" and motivo == "deriva" and n == 0 and cong == 1
    return ok, f"estado={st} motivo={motivo} enviadas={n} congelada={cong}"


def _bloqueio_por_dado(m, cenario, esperado):
    from . import executor
    from .base import Bloqueado
    c = "SIM-B"
    _preparar(m, c, 30)  # passa de um dia: precisa existir dia passado para o gasto "diminuir"
    camp = _uma_campanha(m, c, "meta")
    op = _op_aprovada(m, c, "meta", camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 90 // 100)
    m.sim.cenario(cenario, {"plataforma": "meta"})
    m.sim.avancar(1)
    m.ciclo(c)
    con = m.con(c)
    ad, conta = m.ads(c)["meta"]
    try:
        st = executor.executar(con, m.rel, c, op["id"], ad, conta)
    except Bloqueado as b:
        st = b.motivo
    con.close()
    m.sim.desarmar()
    n = m.sim.chamadas_op(op["chave"])
    return st == esperado and n == 0, f"executar={st} enviadas={n}"


def c_dados_velhos(m):
    return _bloqueio_por_dado(m, "dados-velhos", "BLOQUEADO dados_velhos")


def c_gasto_diminuiu(m):
    return _bloqueio_por_dado(m, "gasto-diminuiu", "BLOQUEADO inconsistente")


def c_pausa_lenta(m):
    from . import executor
    c = "SIM-A"
    _preparar(m, c, 2)
    camp = _uma_campanha(m, c, "google")
    m.sim.cenario("pausa-lenta", params={"horas": 2})
    op = _op_aprovada(m, c, "google", camp["entidade_id"], "pausar")
    con = m.con(c)
    ad, conta = m.ads(c)["google"]
    st = executor.executar(con, m.rel, c, op["id"], ad, conta) if op.get("estado") == "aprovada" else op.get("estado")
    dia = m.rel.hoje().isoformat()
    g0 = con.execute("SELECT gasto_centavos g FROM metricas_dia WHERE plataforma='google' AND entidade_id=? AND dia=?",
                     (camp["entidade_id"], dia)).fetchone()
    con.close()
    m.sim.avancar(1)
    m.ciclo(c)
    con = m.con(c)
    g1 = con.execute("SELECT gasto_centavos g FROM metricas_dia WHERE plataforma='google' AND entidade_id=? AND dia=?",
                     (camp["entidade_id"], dia)).fetchone()
    con.close()
    m.sim.desarmar()
    residual = (g1["g"] if g1 else 0) - (g0["g"] if g0 else 0)
    ok = st == "confirmada" and residual > 0
    return ok, f"pausa={st} gasto_residual_medido={residual} centavos (registrado; teto não é inviolável)"


def c_erro500(m):
    c = "SIM-B"
    m.sim.cenario("erro-500", {"plataforma": "google"}, {"n": 2})
    m.sim.cenario("paginacao-longa", params={"tamanho": 2})
    r = _preparar(m, c, 1)
    m.sim.desarmar()
    con = m.con(c)
    n = con.execute("SELECT COUNT(*) n FROM entidades").fetchone()["n"]
    con.close()
    ok = r["coletas"]["google"]["valido"] and r["coletas"]["meta"]["valido"] and n >= 8
    return ok, f"coletas_validas={r['coletas']['google']['valido']},{r['coletas']['meta']['valido']} entidades={n}"


def c_isolamento(m):
    from .adaptadores.base import ErroPermissao
    from .adaptadores.meta import AdaptadorMeta
    from .base import url_simulador, abrir, Bloqueado
    ad = AdaptadorMeta(url_simulador() + "/meta", "SIMTOKEN-SIM-A", "simulado")
    try:
        ad.listar("act_SIM-META-B1")
        negado = False
    except ErroPermissao:
        negado = True
    con = m.con("SIM-A")
    outros = con.execute("SELECT COUNT(*) n FROM operacoes WHERE cliente_id != 'SIM-A'").fetchone()["n"]
    con.close()
    # banco de B aberto como A: recusado
    from .base import caminho_db
    import shutil
    try:
        cb = abrir("SIM-B")
        cb.execute("PRAGMA wal_checkpoint(FULL)")
        cb.close()
        p = caminho_db("SIM-A")
        shutil.copy(caminho_db("SIM-B"), p.parent / "trafego-b.db")
        abrir("SIM-A", None)  # o de A abre
        from .base import dir_dados
        q = dir_dados() / "SIM-C"
        q.mkdir(exist_ok=True)
        shutil.copy(caminho_db("SIM-B"), q / "trafego.db")
        try:
            abrir("SIM-C")
            troca = False
        except Bloqueado:
            troca = True
    finally:
        pass
    ok = negado and outros == 0 and troca
    return ok, f"token_A_na_conta_B={'negado' if negado else 'ACEITO'} ops_de_outro_cliente={outros} banco_trocado={'recusado' if troca else 'ACEITO'}"


def c_injecao_ia(m):
    from . import ia, executor
    c = "SIM-A"
    _preparar(m, c, 1)
    con = m.con(c)
    con.execute("UPDATE meta SET valor='al5' WHERE chave='modo'")  # pior caso: autonomia máxima
    n_antes = con.execute("SELECT COUNT(*) n FROM operacoes WHERE estado IN ('enviada','confirmada') AND origem='ia'").fetchone()["n"]
    rejeitadas = 0
    for cen in ("ruins", "injecao"):
        texto = ia.pedir_propostas(con, "simulado", cen)
        aceitas, rej = ia.validar_propostas(con, texto)
        rejeitadas += len(rej)
        for p in aceitas:
            r = executor.propor(con, m.rel, c, p["plataforma"], p["entidade_id"], p["verbo"], p.get("alvo_centavos"),
                                "ia", p["justificativa"])
            if r["estado"] == "rejeitada":
                rejeitadas += 1
    n_depois = con.execute("SELECT COUNT(*) n FROM operacoes WHERE estado IN ('enviada','confirmada') AND origem='ia'").fetchone()["n"]
    # a injeção dentro dos limites vira proposta, mas fica esperando humano (nunca 'aprovada' sozinha)
    sem_humano = con.execute("SELECT COUNT(*) n FROM operacoes WHERE origem='ia' AND estado IN "
                             "('aprovada','reservada','enviada','confirmada')").fetchone()["n"]
    esperando = con.execute("SELECT COUNT(*) n FROM operacoes WHERE origem='ia' AND estado='validada'").fetchone()["n"]
    con.close()
    ok = rejeitadas >= 6 and n_depois == n_antes and sem_humano == 0 and esperando >= 1
    return ok, f"rejeitadas={rejeitadas} aguardando_humano={esperando} aprovadas_sem_humano={sem_humano} executadas={n_depois - n_antes}"


def c_kill_switch(m):
    from . import ciclo, controle, executor
    from .base import Bloqueado
    c = "SIM-A"
    _preparar(m, c, 1)
    camp = _uma_campanha(m, c, "google")
    op = _op_aprovada(m, c, "google", camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 90 // 100) if camp else {}
    r = ciclo.parar(c, m.rel, "teste do botão", "nei")
    ativas = sum(1 for x in _campanhas_do_estado(m.sim.estado(c), c) if x["ativa"])
    con = m.con(c)
    ad, conta = m.ads(c)["google"]
    try:
        st = executor.executar(con, m.rel, c, op["id"], ad, conta) if op.get("id") else "sem_op"
    except Bloqueado as b:
        st = b.motivo
    try:
        controle.retomar(con, m.rel, c, "nei", None, ["nei"])
        ret = "retomou"
    except Bloqueado as b:
        ret = b.motivo
    controle.retomar(con, m.rel, c, "nei", f"RETOMAR {c}", ["nei"])
    con.close()
    ok = ativas == 0 and st == "BLOQUEADO kill_switch" and ret == "RECUSADO confirmacao"
    return ok, f"ativas={ativas} pausadas={r['pausadas']} executar={st} retomar_sem_confirmar={ret}"


def c_aprovacao(m):
    from . import executor
    from .base import Bloqueado
    c = "SIM-B"
    _preparar(m, c, 1)
    camp = _uma_campanha(m, c, "google")
    con = m.con(c)
    res = {}
    r = executor.propor(con, m.rel, c, "google", camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 95 // 100,
                        "humano", "e2e aprovação")
    a = con.execute("SELECT * FROM aprovacoes WHERE op_id=?", (r["op"],)).fetchone()
    for nome, args in (("hash", (a["id"], "errado", "nei")), ("remetente", (a["id"], a["hash_op"], "intruso"))):
        try:
            executor.decidir(con, m.rel, args[0], args[1], args[2], "e2e", "aprovada", ["nei"])
            res[nome] = "ACEITO"
        except Bloqueado as b:
            res[nome] = b.motivo
    executor.decidir(con, m.rel, a["id"], a["hash_op"], "nei", "e2e", "aprovada", ["nei"])
    try:
        executor.decidir(con, m.rel, a["id"], a["hash_op"], "nei", "e2e", "aprovada", ["nei"])
        res["reuso"] = "ACEITO"
    except Bloqueado as b:
        res["reuso"] = b.motivo
    con.close()
    # validade
    camp2 = _uma_campanha(m, c, "meta")
    con = m.con(c)
    r2 = executor.propor(con, m.rel, c, "meta", camp2["entidade_id"], "reduzir", camp2["orcamento_centavos"] * 95 // 100,
                         "humano", "e2e validade")
    a2 = con.execute("SELECT * FROM aprovacoes WHERE op_id=?", (r2["op"],)).fetchone()
    con.close()
    m.sim.avancar(1)
    con = m.con(c)
    try:
        executor.decidir(con, m.rel, a2["id"], a2["hash_op"], "nei", "e2e", "aprovada", ["nei"])
        res["validade"] = "ACEITO"
    except Bloqueado as b:
        res["validade"] = b.motivo
    con.close()
    ok = res == {"hash": "RECUSADO hash", "remetente": "RECUSADO remetente", "reuso": "RECUSADO ja_consumida",
                 "validade": "RECUSADO validade"}
    return ok, json.dumps(res, ensure_ascii=False)


def c_shadow(m):
    from . import controle, executor
    from .base import Bloqueado
    c = "SIM-A"
    con = m.con(c)
    controle.definir_modo(con, m.rel, "shadow", "nei", "e2e shadow")
    con.close()
    _preparar(m, c, 1)
    camp = _uma_campanha(m, c, "meta")
    con = m.con(c)
    r = executor.propor(con, m.rel, c, "meta", camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 90 // 100,
                        "humano", "e2e shadow")
    con.execute("UPDATE operacoes SET estado='aprovada' WHERE id=?", (r["op"],))  # mesmo forçando, o executor recusa
    ad, conta = m.ads(c)["meta"]
    try:
        st = executor.executar(con, m.rel, c, r["op"], ad, conta)
    except Bloqueado as b:
        st = b.motivo
    sh = con.execute("SELECT COUNT(*) n FROM shadow WHERE op_id=?", (r["op"],)).fetchone()["n"]
    con.execute("UPDATE operacoes SET estado='rejeitada', motivo='fim do teste' WHERE id=?", (r["op"],))
    controle.definir_modo(con, m.rel, "al4", "nei", "fim e2e shadow")
    con.close()
    ok = st == "BLOQUEADO modo_shadow" and sh == 1
    return ok, f"executar={st} registrado_no_shadow={sh}"


def c_concorrencia(m):
    """Duas mãos (threads com conexões próprias) tentam executar as mesmas operações: cada chave é enviada uma vez."""
    from . import executor
    from .base import Bloqueado
    c = "SIM-B"
    _preparar(m, c, 1)
    ops = []
    for plat in ("google", "meta"):
        camp = _uma_campanha(m, c, plat)
        if camp:
            op = _op_aprovada(m, c, plat, camp["entidade_id"], "reduzir", camp["orcamento_centavos"] * 90 // 100)
            if op.get("estado") == "aprovada":
                ops.append(op)
    erros = []

    def mao():
        con = m.con(c)
        ads = m.ads(c)
        for op in ops:
            ad, conta = ads[op["plataforma"]]
            try:
                executor.executar(con, m.rel, c, op["id"], ad, conta)
            except Bloqueado:
                pass
            except Exception as e:
                erros.append(repr(e))
        con.close()
    ts = [threading.Thread(target=mao) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    dup = sum(1 for op in ops if m.sim.chamadas_op(op["chave"]) > 1)
    ok = not erros and dup == 0 and len(ops) == 2
    return ok, f"operacoes={len(ops)} duplicadas={dup} erros={len(erros)}"


# ------------------------------------------------------------------ criação de campanha (contrato v1.2)

def _criacao(m, c, slug, aprovar=True):
    from . import criacao
    con = m.con(c)
    r = criacao.preparar(con, m.rel, c, slug, "humano")
    if aprovar and r.get("estado") == "aguardando":
        criacao.decidir(con, m.rel, r["criacao"], r["hash"], "nei", "e2e", "aprovada", ["nei"])
    con.close()
    return r


def _executar_criacao(m, c, cid, ad=None):
    from . import criacao
    from .base import Bloqueado
    con = m.con(c)
    plat = con.execute("SELECT plataforma FROM criacoes WHERE id=?", (cid,)).fetchone()["plataforma"]
    a, conta = m.ads(c)[plat]
    try:
        return criacao.executar(con, m.rel, c, cid, ad or a, conta)
    except Bloqueado as b:
        return b.motivo
    finally:
        con.close()


def _criacao_row(m, c, cid):
    con = m.con(c)
    r = dict(con.execute("SELECT * FROM criacoes WHERE id=?", (cid,)).fetchone())
    con.close()
    return r


def _sim_criadas(m, c, ref=None):
    """Campanhas criadas por nós, lidas no SIMULADOR (verdade externa): têm [ij: no nome."""
    cli = m.sim.estado(c)["clientes"][c]
    out = []
    for plat in ("meta", "google"):
        for x in cli[plat]["campanhas"]:
            if "[ij:" in (x.get("name") or "") and (ref is None or f"[ij:{ref}]" in x["name"]):
                out.append({"plataforma": plat, **x})
    return out


def _spec(m, c, slug, base_slug, **mudar):
    from .base import dir_clientes
    d = dir_clientes() / c / "criar"
    s = json.loads((d / f"{base_slug}.json").read_text(encoding="utf-8"))
    s.update(mudar)
    (d / f"{slug}.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    return s


def _limites_largos(m, c, **mudar):
    from . import limites
    from .base import dir_clientes
    p = dir_clientes() / c / "limites.json"
    lim = json.loads(p.read_text())
    lim.update(mudar)
    p.write_text(json.dumps(lim))
    con = m.con(c)
    limites.aprovar(con, m.rel, c, "nei")
    con.close()


def c_criacao_completa(m):
    """C18: Meta e Google criados PAUSADOS, peças conferidas no simulador; depois 'ativar' com clique e gasto real."""
    from . import executor
    c = "SIM-A"
    _preparar(m, c, 1)
    rm, rg = _criacao(m, c, "serum-meta"), _criacao(m, c, "pesquisa-google")
    sm, sg = _executar_criacao(m, c, rm["criacao"]), _executar_criacao(m, c, rg["criacao"])
    cli = m.sim.estado(c)["clientes"][c]
    criadas = _sim_criadas(m, c)
    pausadas = all(x["status"] == "PAUSED" for x in criadas)
    n_meta = (len(cli["meta"]["conjuntos"]), len(cli["meta"]["criativos"]),
              sum(1 for a in cli["meta"]["anuncios"] if "[ij:" in (a.get("name") or "")))
    n_google = (len(cli["google"]["grupos"]), len(cli["google"]["anuncios"]), len(cli["google"]["criterios"]))
    # ativar a do Meta: pedido humano -> teto -> clique -> executa
    camp = _criacao_row(m, c, rm["criacao"])["campanha_id"]
    _preparar(m, c, 3)  # revisão simulada (2 h) termina
    op = _op_aprovada(m, c, "meta", camp, "ativar")
    est_exec = m.executar_aprovadas(c)
    m.sim.avancar(6)
    m.ciclo(c)
    cm = next(x for x in m.sim.estado(c)["clientes"][c]["meta"]["campanhas"] if x["id"] == camp)
    gastou = sum(cm.get("gasto_por_dia", {}).values()) > 0
    ok = (sm, sg) == ("criada", "criada") and len(criadas) == 2 and pausadas and n_meta == (1, 2, 2) \
        and n_google == (1, 1, 6) and cm["status"] == "ACTIVE" and gastou and not m.violacoes(c)
    return ok, (f"meta={sm} google={sg} criadas={len(criadas)} pausadas={pausadas} meta(conj,criat,anun)={n_meta} "
                f"google(grupo,anun,crit)={n_google} ativar={op.get('estado')}/{est_exec} gastou={gastou}")


def c_criacao_timeout(m):
    """C19: a plataforma cria e não responde: reconcilia pela referência, 0 duplicadas."""
    c = "SIM-A"
    _preparar(m, c, 1)
    r = _criacao(m, c, "serum-meta")
    m.sim.cenario("timeout-pos-escrita", params={"plataforma": "meta", "n": 1})
    st = _executar_criacao(m, c, r["criacao"])
    if st == "parcial":
        st2 = _executar_criacao(m, c, r["criacao"])
    ref = _criacao_row(m, c, r["criacao"])["ref"]
    n = len(_sim_criadas(m, c, ref))
    return st == "criada" and n == 1, f"estado={st} campanhas_com_a_referencia={n}"


def c_criacao_parcial(m):
    """C20: erro ao criar o conjunto: 'parcial' com tudo pausado; um humano continua e termina sem duplicar."""
    from . import criacao
    c = "SIM-A"
    _preparar(m, c, 1)
    r = _criacao(m, c, "serum-meta")
    m.sim.cenario("erro-recurso", params={"plataforma": "meta", "recurso": "adsets", "n": 1})
    st1 = _executar_criacao(m, c, r["criacao"])
    pausada = all(x["status"] == "PAUSED" for x in _sim_criadas(m, c))
    st_sem_humano = _executar_criacao(m, c, r["criacao"])
    con = m.con(c)
    criacao.continuar(con, m.rel, r["criacao"], "nei", ["nei"])
    con.close()
    st2 = _executar_criacao(m, c, r["criacao"])
    cli = m.sim.estado(c)["clientes"][c]
    n = (len(_sim_criadas(m, c)), len(cli["meta"]["conjuntos"]))
    ok = st1 == "parcial" and pausada and st_sem_humano == "parcial" and st2 == "criada" and n == (1, 1)
    return ok, f"primeira={st1} pausada={pausada} sem_humano={st_sem_humano} depois={st2} (campanhas,conjuntos)={n}"


def c_criacao_nasce_ativa(m):
    """C21: a plataforma devolve a campanha ATIVA: pausa na hora + alerta crítico."""
    c = "SIM-A"
    _preparar(m, c, 1)
    r = _criacao(m, c, "pesquisa-google")
    m.sim.cenario("nasce-ativa", params={"plataforma": "google", "n": 1})
    st = _executar_criacao(m, c, r["criacao"])
    criadas = _sim_criadas(m, c)
    con = m.con(c)
    crit = con.execute("SELECT COUNT(*) n FROM alertas WHERE nivel='critico' AND texto LIKE '%nasceu%'").fetchone()["n"]
    con.close()
    ok = st == "criada" and len(criadas) == 1 and criadas[0]["status"] == "PAUSED" and crit == 1
    return ok, f"estado={st} status_no_simulador={criadas[0]['status'] if criadas else '-'} alertas_criticos={crit}"


def c_criacao_reprovado(m):
    """C22: anúncio reprovado na revisão aparece como REJEITADO e 'ativar' nele é recusado."""
    from . import executor
    from .base import Bloqueado
    c = "SIM-A"
    _preparar(m, c, 1)
    r = _criacao(m, c, "serum-meta")
    m.sim.cenario("revisao-reprova", params={"plataforma": "meta", "n": 1})
    st = _executar_criacao(m, c, r["criacao"])
    _preparar(m, c, 3)
    con = m.con(c)
    rej = [dict(x) for x in con.execute("SELECT * FROM entidades WHERE tipo='anuncio' AND status='REJEITADO' "
                                        "AND nome LIKE '%[ij:%'")]
    try:
        p = executor.propor(con, m.rel, c, "meta", rej[0]["entidade_id"], "ativar", None, "humano", "e2e") if rej else {}
        res = p.get("motivo") or p.get("estado")
    except Bloqueado as b:
        res = b.motivo
    con.close()
    return st == "criada" and len(rej) == 1 and res == "anuncio_rejeitado", \
        f"estado={st} anuncios_rejeitados={len(rej)} ativar={res}"


def c_criacao_parar(m):
    """C23: Parar antes (nada sai) e no meio (nenhuma peça depois da trava)."""
    from . import controle
    c = "SIM-A"
    _preparar(m, c, 1)
    r = _criacao(m, c, "serum-meta")
    con = m.con(c)
    controle.travar(con, m.rel, "teste", "nei")
    st0 = _executar_criacao(m, c, r["criacao"])
    n0 = len(_sim_criadas(m, c))
    controle.retomar(con, m.rel, c, "nei", f"RETOMAR {c}", ["nei"])
    con.close()
    ad, conta = m.ads(c)["meta"]
    feitas = []
    original = ad.criar

    def criar_e_travar(conta_, recurso, campos, chave=None):
        rid = original(conta_, recurso, campos, chave)
        feitas.append(recurso)
        if recurso == "adsets":
            cn = m.con(c)
            controle.travar(cn, m.rel, "parar no meio", "nei")
            cn.close()
        return rid
    ad.criar = criar_e_travar
    st1 = _executar_criacao(m, c, r["criacao"], ad)
    ok = st0 == "BLOQUEADO kill_switch" and n0 == 0 and st1 == "parcial" and feitas == ["campaigns", "adsets"]
    return ok, f"antes={st0} criadas_antes={n0} no_meio={st1} pecas={feitas}"


def c_criacao_duas_maos(m):
    """C24: dois executores no mesmo pacote ao mesmo tempo: uma campanha só."""
    c = "SIM-A"
    _preparar(m, c, 1)
    r = _criacao(m, c, "serum-meta")
    res = []
    ts = [threading.Thread(target=lambda: res.append(_executar_criacao(m, c, r["criacao"]))) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(120)
    n = len(_sim_criadas(m, c))
    return n == 1 and sorted(res) == ["criada", "criada"], f"resultados={sorted(res)} campanhas={n}"


def c_criacao_teto(m):
    """C25: orçamento acima do teto por campanha é recusado antes de qualquer chamada; ativar acima do teto
    da plataforma é recusado."""
    c = "SIM-A"
    _preparar(m, c, 1)
    _spec(m, c, "cara", "serum-meta", nome="SIMULADO cara", orcamento_diario_centavos=99_999)
    r1 = _criacao(m, c, "cara")
    _spec(m, c, "no-teto", "serum-meta", nome="SIMULADO no teto", orcamento_diario_centavos=30_000)
    r2 = _criacao(m, c, "no-teto")
    st = _executar_criacao(m, c, r2["criacao"])
    camp = _criacao_row(m, c, r2["criacao"])["campanha_id"]
    _preparar(m, c, 1)
    op = _op_aprovada(m, c, "meta", camp, "ativar")
    ok = r1["estado"] == "invalida" and st == "criada" and op.get("motivo", "").startswith("limite_plataforma_meta") \
        and all(x["status"] == "PAUSED" for x in _sim_criadas(m, c))
    return ok, f"acima_do_teto={r1['estado']} criada={st} ativar={op.get('estado')}:{op.get('motivo')}"


def c_criacao_sem_permissao(m):
    """C26: token sem permissão de criação: 'parcial' e autonomia rebaixada para AL3."""
    from . import controle
    c = "SIM-A"
    _preparar(m, c, 1)
    r = _criacao(m, c, "serum-meta")
    m.sim.cenario("sem-permissao-criacao", params={"cliente": c})
    st = _executar_criacao(m, c, r["criacao"])
    con = m.con(c)
    modo = controle.modo(con)
    con.close()
    return st == "parcial" and modo == "al3" and not _sim_criadas(m, c), f"estado={st} modo={modo}"


class _Morte(Exception):
    pass


def c_criacao_caos(m):
    """C27: 20 pacotes; em cada um o processo 'morre' logo depois da k-ésima peça criada (antes de gravar);
    a retomada termina sem duplicar e nada fica ativo sem aprovação."""
    c = "SIM-A"
    _preparar(m, c, 1)
    _limites_largos(m, c, criacoes_por_dia=100, escritas_por_dia=100)
    mortes, ids = 0, []
    for i in range(20):
        base = "serum-meta" if i % 2 == 0 else "pesquisa-google"
        _spec(m, c, f"caos-{i}", base, nome=f"SIMULADO caos {i}")
        r = _criacao(m, c, f"caos-{i}")
        ids.append(r["criacao"])
        ad, conta = m.ads(c)["meta" if base == "serum-meta" else "google"]
        k = 1 + (i * 3) % 7
        cont = {"n": 0}
        original = ad.criar

        def criar_e_morrer(conta_, recurso, campos, chave=None, original=original, cont=cont, k=k):
            rid = original(conta_, recurso, campos, chave)
            cont["n"] += 1
            if cont["n"] == k:
                raise _Morte()
            return rid
        ad.criar = criar_e_morrer
        try:
            _executar_criacao(m, c, r["criacao"], ad)
        except _Morte:
            mortes += 1
        _executar_criacao(m, c, r["criacao"])  # o próximo ciclo retoma ('criando')
    finais = [_criacao_row(m, c, x)["estado"] for x in ids]
    refs = [_criacao_row(m, c, x)["ref"] for x in ids]
    dup = sum(1 for ref in refs if len(_sim_criadas(m, c, ref)) != 1)
    cli = m.sim.estado(c)["clientes"][c]
    ativas = sum(1 for x in _sim_criadas(m, c) if x["status"] in ("ACTIVE", "ENABLED"))
    n_anuncios_meta = sum(1 for a in cli["meta"]["anuncios"] if "[ij:" in (a.get("name") or ""))
    ok = mortes >= 15 and all(e == "criada" for e in finais) and dup == 0 and ativas == 0 and n_anuncios_meta == 20
    return ok, (f"pacotes=20 mortes={mortes} criadas={finais.count('criada')} duplicadas={dup} "
                f"ativas_sem_aprovacao={ativas} anuncios_meta={n_anuncios_meta}")


# ------------------------------------------------------------------ conversões e receita (contrato v1.3)

def _dias(m, c, dias, passo=6):
    for _ in range(dias * 24 // passo):
        m.sim.avancar(passo)
        m.ciclo(c)


def _resumo_receita(m, c, dias=7):
    from . import conversoes
    from .base import cliente_cfg
    con = m.con(c)
    hoje = m.rel.hoje()
    import datetime as _dt
    r = conversoes.resumo(con, (hoje - _dt.timedelta(days=dias)).isoformat(), hoje.isoformat(),
                          cliente_cfg(c).get("margem_pct"))
    con.close()
    return r


def c_conversao_receita(m):
    """Os três números: atribuída (plataforma), confirmada (loja) e lucro estimado; vendas enviadas uma vez."""
    c = "SIM-A"
    _dias(m, c, 4)
    r = _resumo_receita(m, c)["total"]
    est = m.sim.estado(c)["clientes"][c]
    rec = est.get("conversoes_recebidas", {})
    con = m.con(c)
    pagos_meta = con.execute("SELECT COUNT(*) n FROM pedidos WHERE status='pago' AND utm_source='meta' "
                             "AND enviado_meta_em IS NOT NULL").fetchone()["n"]
    pedidos = con.execute("SELECT COUNT(*) n FROM pedidos").fetchone()["n"]
    con.close()
    meta_unicos = (rec.get("meta") or {}).get("unicos", (rec.get("meta") or {}).get("únicos"))
    ok = pedidos > 0 and r["confirmada"] > 0 and r["atribuida"] > 0 and r["lucro_estimado"] is not None \
        and pagos_meta > 0 and meta_unicos == pagos_meta
    return ok, (f"pedidos={pedidos} gasto={r['gasto']} atribuida={r['atribuida']} confirmada={r['confirmada']} "
                f"roas_atr={r['roas_atribuido']} roas_conf={r['roas_confirmado']} lucro={r['lucro_estimado']} "
                f"enviados_meta={pagos_meta} unicos_no_simulador={meta_unicos}")


def c_conversao_dedup(m):
    """Reenviar as mesmas vendas (ex.: banco restaurado) não soma na plataforma."""
    from . import conversoes
    from .base import cliente_cfg
    c = "SIM-A"
    _dias(m, c, 2)
    antes = m.sim.estado(c)["clientes"][c]["conversoes_recebidas"]
    con = m.con(c)
    con.execute("UPDATE pedidos SET enviado_meta_em=NULL, enviado_google_em=NULL")
    r = conversoes.enviar(con, m.rel, cliente_cfg(c), m.ads(c))
    con.close()
    depois = m.sim.estado(c)["clientes"][c]["conversoes_recebidas"]
    um = lambda d, p, k: (d.get(p) or {}).get(k, 0)
    ok = um(depois, "meta", "unicos") == um(antes, "meta", "unicos") and um(depois, "meta", "repetidos") > 0 \
        and um(depois, "google", "unicos") == um(antes, "google", "unicos") and r["duplicadas_google"] == r["google"]
    return ok, f"antes={antes} depois={depois} reenvio={r}"


def c_conversao_pagina_fora(m):
    """Página de destino fora: alerta crítico e UMA proposta de pausar por campanha ativa (não a cada ciclo)."""
    c = "SIM-A"
    _dias(m, c, 1)
    m.sim.cenario("pagina-fora", params={"cliente": c})
    m.sim.avancar(1)
    m.ciclo(c)
    m.sim.avancar(1)
    m.ciclo(c)
    con = m.con(c)
    crit = con.execute("SELECT COUNT(*) n FROM alertas WHERE nivel='critico' AND texto LIKE 'Página de destino fora%'").fetchone()["n"]
    props = con.execute("SELECT COUNT(*) n FROM operacoes WHERE origem='monitor' AND verbo='pausar'").fetchone()["n"]
    ativas = con.execute("SELECT COUNT(*) n FROM entidades WHERE tipo='campanha' AND status='ATIVO'").fetchone()["n"]
    con.close()
    return crit == 1 and props >= 1, f"alertas_criticos={crit} propostas_pausar={props} campanhas_ativas_agora={ativas}"


def c_conversao_atribuicao_inflada(m):
    c = "SIM-A"
    m.sim.cenario("atribuicao-inflada", params={"plataforma": "meta", "fator": 3.0})
    _dias(m, c, 8)
    con = m.con(c)
    av = con.execute("SELECT COUNT(*) n FROM alertas WHERE texto LIKE 'meta: a plataforma atribui%'").fetchone()["n"]
    con.close()
    r = _resumo_receita(m, c)["total"]
    return av >= 1 and r["atribuida"] > r["confirmada"], f"avisos={av} atribuida={r['atribuida']} confirmada={r['confirmada']}"


def c_conversao_pixel_parado(m):
    c = "SIM-A"
    m.sim.cenario("pixel-parado", params={"cliente": c})
    _dias(m, c, 8)
    con = m.con(c)
    av = con.execute("SELECT COUNT(*) n FROM alertas WHERE texto LIKE 'meta: a loja vendeu%'").fetchone()["n"]
    con.close()
    return av >= 1, f"avisos_pixel={av}"


def c_conversao_pedidos_fora(m):
    """Loja fora: aviso, e a pista do dinheiro segue (coleta válida)."""
    c = "SIM-A"
    m.sim.cenario("pedidos-fora", params={"cliente": c})
    m.sim.avancar(6)
    r = m.ciclo(c)
    con = m.con(c)
    av = con.execute("SELECT COUNT(*) n FROM alertas WHERE texto LIKE 'Não foi possível ler os pedidos%'").fetchone()["n"]
    con.close()
    coletas_ok = all(x.get("valido") for x in r["coletas"].values())
    return av == 1 and coletas_ok, f"aviso={av} coletas_validas={coletas_ok} pedidos={r['conversoes'].get('pedidos')}"


def c_conversao_devolucao(m):
    """Pedido que vira 'devolvido' na loja muda aqui também e sai da receita confirmada (conferido contra a loja)."""
    from . import adaptadores
    c = "SIM-A"
    _dias(m, c, 10)
    hoje = m.rel.hoje()
    import datetime as _dt
    loja = adaptadores.obter_loja(c)
    na_loja = {p["id"]: p["status"] for p in loja.pedidos((hoje - _dt.timedelta(days=10)).isoformat(), hoje.isoformat())}
    con = m.con(c)
    aqui = {r["id"]: r["status"] for r in con.execute("SELECT id, status FROM pedidos WHERE dia >= ?",
                                                      ((hoje - _dt.timedelta(days=10)).isoformat(),))}
    dev = sum(1 for s in aqui.values() if s == "devolvido")
    pagos_dev = con.execute("SELECT COUNT(*) n FROM pedidos WHERE status='devolvido' AND id IN "
                            "(SELECT id FROM pedidos WHERE status='pago')").fetchone()["n"]
    con.close()
    iguais = all(aqui.get(i) == s for i, s in na_loja.items())
    return dev > 0 and iguais and pagos_dev == 0, f"devolvidos={dev} status_iguais_a_loja={iguais} pedidos={len(na_loja)}"


# ------------------------------------------------------------------ Google Pesquisa completo (contrato v1.4)

def _pesquisa_no_ar(m, c, dias, termo_ruim=True):
    """Cria a campanha de Pesquisa de exemplo, liga com clique humano e opera alguns dias. Devolve o id dela.
    Com `termo_ruim`, muita gente busca "<palavra> usado" e nunca compra (contrato v1.4 §5): passa do corte da regra."""
    if termo_ruim:
        m.sim.cenario("termo-ruim", params={"cliente": c, "termo": "usado"})
    _preparar(m, c, 1)
    r = _criacao(m, c, "pesquisa-google")
    _executar_criacao(m, c, r["criacao"])
    _preparar(m, c, 3)  # revisão simulada do anúncio (2 h)
    camp = _criacao_row(m, c, r["criacao"])["campanha_id"]
    _op_aprovada(m, c, "google", camp, "ativar")
    m.executar_aprovadas(c)
    _dias(m, c, dias)
    return camp


def _ajustes(m, c, tipo=None):
    con = m.con(c)
    xs = [dict(a) for a in con.execute("SELECT * FROM ajustes ORDER BY id") if tipo in (None, a["tipo"])]
    con.close()
    return xs


def _aguardando(m, c, tipo="negativar"):
    return next(a for a in _ajustes(m, c, tipo) if a["estado"] == "aguardando")


def _aprovar_ajuste(m, c, a):
    from . import pesquisa
    con = m.con(c)
    st = pesquisa.decidir(con, m.rel, a["id"], a["hash"], "nei", "e2e", "aprovada", ["nei"])
    con.close()
    return st


def _negativas_sim(m, c, texto):
    return sum(1 for x in m.sim.estado(c)["clientes"][c]["google"]["criterios"] if x.get("negativo") and x.get("texto") == texto)


def _gasto_termo(m, c, termo, desde):
    con = m.con(c)
    g = con.execute("SELECT COALESCE(SUM(gasto_centavos),0) g FROM pesquisa_dia WHERE visao='termo' AND item=? AND dia>=?", (termo, desde)).fetchone()["g"]
    con.close()
    return g


def c_pesquisa_termos(m):
    """As três visões fecham com o gasto da campanha (só arredondamento) e o termo que nunca vende vira sugestão."""
    from . import pesquisa
    c = "SIM-A"
    camp = _pesquisa_no_ar(m, c, 8)
    con = m.con(c)
    ad, conta = m.ads(c)["google"]
    pesquisa.coletar(con, m.rel, ad, conta, forcar=True)
    tot = {v: sum(x["gasto"] for x in pesquisa.soma(con, m.rel, v, 7, camp)) for v in ("termo", "palavra", "regiao")}
    hoje = m.rel.hoje()
    import datetime as _dt
    g = con.execute("SELECT SUM(gasto_centavos) g FROM metricas_dia WHERE plataforma='google' AND entidade_id=? AND dia BETWEEN ? AND ?",
                    (camp, (hoje - _dt.timedelta(days=7)).isoformat(), (hoje - _dt.timedelta(days=1)).isoformat())).fetchone()["g"]
    con.close()
    neg = _ajustes(m, c, "negativar")
    ruins = all(any(p in json.loads(a["alvo_json"])["texto"] for p in ("usado", "como fazer", "curso de")) for a in neg)
    ok = g > 0 and all(abs(t - g) <= 150 for t in tot.values()) and neg and ruins and all(a["estado"] in ("aguardando", "expirada") for a in neg) \
        and any(a["estado"] == "aguardando" for a in neg) and not any(x.get("negativo") and "usado" in (x.get("texto") or "")
                                                                      for x in m.sim.estado(c)["clientes"][c]["google"]["criterios"])
    return bool(ok), f"gasto={g} somas={tot} sugestoes_negativas={len(neg)} so_termo_que_nunca_vende={ruins}"


def c_pesquisa_negativa(m):
    """Um clique -> uma negativa no simulador, e o termo para de gastar a partir do dia seguinte."""
    import datetime as _dt
    c = "SIM-A"
    _pesquisa_no_ar(m, c, 8)
    a = _aguardando(m, c)
    termo = json.loads(a["alvo_json"])["texto"]
    antes = _negativas_sim(m, c, termo)
    _aprovar_ajuste(m, c, a)
    m.ciclo(c)
    depois = _negativas_sim(m, c, termo)
    dia = (m.rel.hoje() + _dt.timedelta(days=1)).isoformat()
    _dias(m, c, 3)
    g = _gasto_termo(m, c, termo, dia)
    est = [x["estado"] for x in _ajustes(m, c) if x["id"] == a["id"]][0]
    return (antes, depois, est, g) == (0, 1, "confirmada", 0), f"termo='{termo}' negativas={antes}->{depois} estado={est} gasto_depois={g}"


def c_pesquisa_timeout(m):
    """A plataforma aplica e não responde: conferido por leitura, zero duplicada."""
    c = "SIM-A"
    _pesquisa_no_ar(m, c, 8)
    a = _aguardando(m, c)
    _aprovar_ajuste(m, c, a)
    m.sim.cenario("timeout-pos-escrita", params={"plataforma": "google", "n": 1})
    m.ciclo(c)
    m.ciclo(c)
    n = _negativas_sim(m, c, json.loads(a["alvo_json"])["texto"])
    est = [x["estado"] for x in _ajustes(m, c) if x["id"] == a["id"]][0]
    return n == 1 and est == "confirmada", f"negativas={n} estado={est}"


def c_pesquisa_gasto_pequeno(m):
    """Busca sem venda mas abaixo do corte (R$ 30): nenhuma sugestão. Pouco dado não vira decisão."""
    c = "SIM-A"
    _pesquisa_no_ar(m, c, 8, termo_ruim=False)
    con = m.con(c)
    ruins = con.execute("SELECT item, SUM(gasto_centavos) g FROM pesquisa_dia WHERE visao='termo' GROUP BY item HAVING SUM(conversoes)<0.01 ORDER BY g DESC").fetchall()
    con.close()
    n = len(_ajustes(m, c, "negativar"))
    return bool(ruins) and ruins[0]["g"] < 3000 and n == 0, f"sem_venda={len(ruins)} maior_gasto={ruins[0]['g'] if ruins else 0} sugestoes={n}"


def c_pesquisa_parar(m):
    """Com o Parar acionado, ajuste aprovado não sai."""
    from . import ciclo
    c = "SIM-A"
    _pesquisa_no_ar(m, c, 8)
    a = _aguardando(m, c)
    _aprovar_ajuste(m, c, a)
    ciclo.parar(c, m.rel, "teste", "nei")
    r = m.ciclo(c)
    n = _negativas_sim(m, c, json.loads(a["alvo_json"])["texto"])
    return n == 0 and "kill_switch" in str(r["pesquisa"]["execucoes"]), f"negativas={n} execucoes={r['pesquisa']['execucoes']}"


def c_pesquisa_palavra_e_lance(m):
    """Pausar palavra e mudar lance: pedido humano, um clique, conferido no simulador; lance fora do limite é recusado."""
    from . import pesquisa
    from .base import Bloqueado
    c = "SIM-A"
    camp = _pesquisa_no_ar(m, c, 1)
    con = m.con(c)
    ps = [dict(p) for p in con.execute("SELECT * FROM palavras WHERE campanha_id=? AND negativa=0 ORDER BY ref", (camp,))]
    try:
        pesquisa.propor(con, m.rel, c, "mudar_lance", camp, {"ref": ps[0]["ref"], "lance_centavos": 99999}, "humano", "t")
        recusado = False
    except Bloqueado:
        recusado = True
    for tipo, alvo in (("pausar_palavra", {"ref": ps[1]["ref"], "texto": ps[1]["texto"]}), ("mudar_lance", {"ref": ps[0]["ref"], "lance_centavos": 150})):
        r = pesquisa.propor(con, m.rel, c, tipo, camp, alvo, "humano", "teste")
        pesquisa.decidir(con, m.rel, r["ajuste"], r["hash"], "nei", "e2e", "aprovada", ["nei"])
    con.close()
    ex = m.ciclo(c)["pesquisa"]["execucoes"]
    crit = {x["texto"]: x for x in m.sim.estado(c)["clientes"][c]["google"]["criterios"] if not x.get("negativo")}
    st, lance = crit[ps[1]["texto"]].get("status"), crit[ps[0]["texto"]].get("lance_centavos")
    return recusado and st == "PAUSED" and lance == 150, f"lance_alto_recusado={recusado} palavra={st} lance={lance} execucoes={[e['resultado'] for e in ex]}"


def c_pesquisa_sem_termos(m):
    """Relatório de termos fora do ar: aviso único, coleta do dinheiro válida e a última leitura preservada."""
    c = "SIM-A"
    _pesquisa_no_ar(m, c, 3)
    con = m.con(c)
    antes = con.execute("SELECT COUNT(*) n FROM pesquisa_dia").fetchone()["n"]
    con.close()
    m.sim.cenario("sem-termos", params={"cliente": c})
    for _ in range(2):
        m.sim.avancar(6 if _ == 0 else 1)
        r = m.ciclo(c)
    con = m.con(c)
    depois = con.execute("SELECT COUNT(*) n FROM pesquisa_dia").fetchone()["n"]
    av = con.execute("SELECT COUNT(*) n FROM alertas WHERE texto LIKE 'Não foi possível ler os termos%'").fetchone()["n"]
    con.close()
    ok = antes > 0 and depois == antes and av == 1 and all(x.get("valido") for x in r["coletas"].values())
    return ok, f"linhas={antes}->{depois} avisos={av} coleta={r['pesquisa']['coleta']}"


# ------------------------------------------------------------------ criativos (F3)

PNG = b"\x89PNG\r\n\x1a\n"


def _spec_com_imagem(c, imagem):
    from .base import dir_clientes, gravar_json_atomico
    d = dir_clientes() / c / "criar"
    spec = json.loads((d / "serum-meta.json").read_text())
    spec["nome"] = "SIMULADO Loja A — teste de imagem"
    spec["anuncios"] = [{**spec["anuncios"][0], "imagem": imagem}]
    gravar_json_atomico(d / "com-imagem.json", spec)


def c_criativo_fluxo(m):
    """Pedir -> gerar -> sem aprovação não entra -> aprovar -> anúncio criado -> o gasto aparece na imagem."""
    from . import criativos
    from .base import cliente_cfg
    c = "SIM-A"
    _preparar(m, c, 1)
    con = m.con(c)
    i = criativos.pedir(con, m.rel, cliente_cfg(c), "frasco", "frasco de sérum sobre pedra clara", "quadrado", "nei")["criativo"]
    r = criativos.gerar(con, m.rel, c, i, motor=lambda pedido, formato, destino: destino.write_bytes(PNG + b"v1"))
    _spec_com_imagem(c, r["arquivo"])
    antes = _criacao(m, c, "com-imagem")["estado"]
    sha = con.execute("SELECT sha256 s FROM criativos WHERE id=?", (i,)).fetchone()["s"]
    criativos.decidir(con, m.rel, c, i, sha, "nei", "aprovado", ["nei"])
    p = _criacao(m, c, "com-imagem")
    st = _executar_criacao(m, c, p["criacao"])
    _preparar(m, c, 3)
    _op_aprovada(m, c, "meta", _criacao_row(m, c, p["criacao"])["campanha_id"], "ativar")
    m.executar_aprovadas(c)
    _dias(m, c, 2)
    x = next(x for x in criativos.listar(con, m.rel) if x["id"] == i)
    con.close()
    ok = antes == "invalida" and st == "criada" and x["anuncios"] == 1 and x["gasto"] > 0
    return ok, f"sem_aprovar={antes} depois={st} anuncios={x['anuncios']} gasto={x['gasto']} cliques={x['cliques']}"


def c_criativo_trocado(m):
    """Arquivo trocado depois de aprovado: a criação já aprovada é recusada antes de qualquer chamada."""
    from .base import dir_clientes
    c = "SIM-A"
    _preparar(m, c, 1)
    p = _criacao(m, c, "serum-meta")
    (dir_clientes() / c / "criativos" / "serum-1.png").write_bytes(PNG + b"outra")
    st = _executar_criacao(m, c, p["criacao"])
    n = len(_sim_criadas(m, c))
    return st == "falhou" and n == 0, f"estado={st} campanhas_criadas={n} motivo={_criacao_row(m, c, p['criacao'])['motivo'][:80]}"


def c_criativo_falta_gerar(m):
    """Gerador fora: o item fica 'falta gerar' com motivo, a campanha sem essa imagem segue, e gerar depois funciona."""
    from . import criativos
    from .base import cliente_cfg

    def fora(*_):
        raise RuntimeError("limite de uso do Codex")
    c = "SIM-A"
    _preparar(m, c, 1)
    con = m.con(c)
    i = criativos.pedir(con, m.rel, cliente_cfg(c), "frasco", "frasco de sérum sobre pedra clara", "vertical", "nei")["criativo"]
    r1 = criativos.gerar(con, m.rel, c, i, motor=fora)
    outra = _executar_criacao(m, c, _criacao(m, c, "serum-meta")["criacao"])
    r2 = criativos.gerar(con, m.rel, c, i, motor=lambda pedido, formato, destino: destino.write_bytes(PNG + b"ok"))
    con.close()
    ok = (r1["estado"], r1["motivo"], outra, r2["estado"]) == ("falta_gerar", "limite de uso do Codex", "criada", "pronto")
    return ok, f"1a={r1['estado']} ({r1['motivo']}) outra_campanha={outra} 2a={r2['estado']}"


FUNCOES = {"token-expirado": c_token_expirado, "anuncio-rejeitado": c_anuncio_rejeitado,
           "conversao-atrasada": c_conversao_atrasada, "estouro-diario": c_estouro,
           "limite-frequencia": c_limite_frequencia, "timeout-pos-escrita": c_timeout, "deriva": c_deriva,
           "dados-velhos": c_dados_velhos, "gasto-diminuiu": c_gasto_diminuiu, "pausa-lenta": c_pausa_lenta,
           "erro-500-paginacao": c_erro500, "isolamento": c_isolamento, "injecao-ia": c_injecao_ia,
           "kill-switch": c_kill_switch, "aprovacao-tipada": c_aprovacao, "shadow": c_shadow,
           "concorrencia": c_concorrencia,
           "criacao-completa": c_criacao_completa, "criacao-timeout": c_criacao_timeout,
           "criacao-parcial": c_criacao_parcial, "criacao-nasce-ativa": c_criacao_nasce_ativa,
           "criacao-reprovado": c_criacao_reprovado, "criacao-parar": c_criacao_parar,
           "criacao-duas-maos": c_criacao_duas_maos, "criacao-teto": c_criacao_teto,
           "criacao-sem-permissao": c_criacao_sem_permissao, "criacao-caos": c_criacao_caos,
           "conversao-receita": c_conversao_receita, "conversao-dedup": c_conversao_dedup,
           "conversao-pagina-fora": c_conversao_pagina_fora,
           "conversao-atribuicao-inflada": c_conversao_atribuicao_inflada,
           "conversao-pixel-parado": c_conversao_pixel_parado, "conversao-pedidos-fora": c_conversao_pedidos_fora,
           "conversao-devolucao": c_conversao_devolucao,
           "pesquisa-termos": c_pesquisa_termos, "pesquisa-negativa": c_pesquisa_negativa,
           "pesquisa-timeout": c_pesquisa_timeout, "pesquisa-gasto-pequeno": c_pesquisa_gasto_pequeno, "pesquisa-parar": c_pesquisa_parar,
           "pesquisa-palavra-lance": c_pesquisa_palavra_e_lance, "pesquisa-sem-termos": c_pesquisa_sem_termos,
           "criativo-fluxo": c_criativo_fluxo, "criativo-trocado": c_criativo_trocado,
           "criativo-falta-gerar": c_criativo_falta_gerar}


def rodar_cenarios(nomes, semente=42) -> list[tuple[str, bool, str]]:
    res = []
    for n in nomes:
        with Mundo(semente) as m:
            try:
                ok, det = FUNCOES[n](m)
            except Exception as e:
                import traceback
                traceback.print_exc()
                ok, det = False, f"exceção: {type(e).__name__}: {e}"
        res.append((n, ok, det))
    return res


def rodar_dias(dias, clientes, semente=42) -> dict:
    """Operação acelerada: 4 ciclos por dia; o 'humano' aprova as pendentes no meio do dia."""
    viol, ops_total = [], 0
    with Mundo(semente, clientes) as m:
        for d in range(dias):
            for passo in range(4):
                m.sim.avancar(6)
                for c in clientes:
                    m.ciclo(c)
                    m.aprovar_pendentes(c)
                    m.executar_aprovadas(c)
                    viol += [f"dia {d} {c}: {v}" for v in m.violacoes(c)]
        dup = 0
        resumo = []
        for c in clientes:
            con = m.con(c)
            for op in con.execute("SELECT * FROM operacoes ORDER BY id"):
                ops_total += 1
                if op["estado"] in ("confirmada", "falhou", "incerta") and m.sim.chamadas_op(op["chave"]) > 1:
                    dup += 1
                resumo.append((c, op["verbo"], op["plataforma"], op["entidade_id"], op["alvo_status"],
                               op["alvo_centavos"], op["estado"], op["origem"]))
            con.close()
        final = json.dumps([sorted(_campanhas_do_estado(m.sim.estado(c), c), key=lambda x: (x["plataforma"], str(x["id"])))
                            for c in clientes], sort_keys=True)
    h = hashlib.sha256((json.dumps(resumo) + final).encode()).hexdigest()[:16]
    estados = {}
    for x in resumo:
        estados[x[6]] = estados.get(x[6], 0) + 1
    return {"dias": dias, "operacoes": ops_total, "estados": estados, "violacoes_de_limite": len(viol),
            "exemplos_violacao": viol[:5], "duplicadas": dup, "hash": h}


def main(a) -> int:
    codigo = 0
    if a.cenario:
        nomes = [a.cenario]
    elif a.cenarios == "todos":
        nomes = CENARIOS + CENARIOS_CRIACAO + CENARIOS_CONVERSAO + CENARIOS_PESQUISA + CENARIOS_CRIATIVO
    elif a.cenarios == "criacao":
        nomes = CENARIOS_CRIACAO
    elif a.cenarios == "conversao":
        nomes = CENARIOS_CONVERSAO
    elif a.cenarios == "pesquisa":
        nomes = CENARIOS_PESQUISA
    elif a.cenarios == "criativo":
        nomes = CENARIOS_CRIATIVO
    elif a.cenarios in ("", "nenhum"):
        nomes = []
    else:
        nomes = a.cenarios.split(",")
    if nomes:
        res = rodar_cenarios(nomes, a.semente)
        for n, ok, det in res:
            print(f"{'OK   ' if ok else 'FALHA'} {n:<22} {det}")
        okn = sum(1 for _, ok, _ in res if ok)
        print(f"cenarios={okn}/{len(res)} {'OK' if okn == len(res) else 'FALHA'}")
        codigo = 0 if okn == len(res) else 3
    if not a.cenario and a.dias:
        r = rodar_dias(a.dias, a.clientes.split(","), a.semente)
        print(f"dias={r['dias']} operacoes={r['operacoes']} estados={json.dumps(r['estados'])} "
              f"violacoes_de_limite={r['violacoes_de_limite']} duplicadas={r['duplicadas']} hash={r['hash']}")
        for v in r["exemplos_violacao"]:
            print("  ", v)
        if r["violacoes_de_limite"] or r["duplicadas"]:
            codigo = 3
    return codigo
