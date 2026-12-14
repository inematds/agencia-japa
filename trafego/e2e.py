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


FUNCOES = {"token-expirado": c_token_expirado, "anuncio-rejeitado": c_anuncio_rejeitado,
           "conversao-atrasada": c_conversao_atrasada, "estouro-diario": c_estouro,
           "limite-frequencia": c_limite_frequencia, "timeout-pos-escrita": c_timeout, "deriva": c_deriva,
           "dados-velhos": c_dados_velhos, "gasto-diminuiu": c_gasto_diminuiu, "pausa-lenta": c_pausa_lenta,
           "erro-500-paginacao": c_erro500, "isolamento": c_isolamento, "injecao-ia": c_injecao_ia,
           "kill-switch": c_kill_switch, "aprovacao-tipada": c_aprovacao, "shadow": c_shadow,
           "concorrencia": c_concorrencia}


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
        nomes = CENARIOS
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
