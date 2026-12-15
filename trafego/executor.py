"""Pista do dinheiro: proposta -> validada -> aprovada -> reservada -> enviada -> confirmada | falhou | incerta.

Sem LLM. Toda escrita passa por: trava (kill switch), modo, limites aprovados por hash, dado fresco, limites
(validar_operacao, dentro de BEGIN IMMEDIATE), leitura antes (deriva), escrita com chave de idempotência, leitura
de volta. Operação incerta nunca é reenviada sem ler a plataforma.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import secrets
import sqlite3

from . import controle, limites
from .adaptadores.base import Adaptador, ErroIncerto, ErroPlataforma, ErroPermissao, ErroToken
from .base import Bloqueado, alertar, auditar
from .relogio import Relogio, iso, ler_iso

VERBOS = ("pausar", "ativar", "reduzir", "aumentar")
SEMPRE_HUMANO = ("aumentar", "ativar")  # pode aumentar gasto: nunca automático, diga o limites.json o que disser


@contextlib.contextmanager
def um_executor(cliente_id: str):
    """Um executor por cliente de cada vez (entre processos): evita que a varredura de um roube a reserva de outro."""
    from .base import caminho_db
    p = caminho_db(cliente_id).parent / "executor.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
FINAIS = ("confirmada", "falhou", "rejeitada", "expirada")


def chave_idem(cliente_id, plataforma, entidade_id, verbo, alvo, snapshot_id) -> str:
    base = f"{cliente_id}|{plataforma}|{entidade_id}|{verbo}|{alvo}|{snapshot_id}"
    return hashlib.sha256(base.encode()).hexdigest()[:32]


def hash_op(op) -> str:
    campos = {k: op[k] for k in ("id", "chave", "cliente_id", "plataforma", "entidade_id", "verbo", "alvo_status",
                                 "alvo_centavos", "antes_status", "antes_centavos")}
    return hashlib.sha256(json.dumps(campos, sort_keys=True).encode()).hexdigest()[:16]


def _tx(con):
    con.execute("BEGIN IMMEDIATE")


def _mudar(con, relogio, op_id, estado, motivo=None, **extra):
    sets = ["estado=?", "atualizada_em=?", "motivo=COALESCE(?, motivo)"]
    vals = [estado, iso(relogio.agora()), motivo]
    for k, v in extra.items():
        sets.append(f"{k}=?")
        vals.append(v)
    con.execute(f"UPDATE operacoes SET {', '.join(sets)} WHERE id=?", (*vals, op_id))
    auditar(con, relogio, "operacao", {"op": op_id, "estado": estado, "motivo": motivo, **extra})


# ------------------------------------------------------------------ propor

def propor(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, plataforma: str, entidade_id: str, verbo: str,
           alvo_centavos: int | None, origem: str, justificativa: str, lim: dict | None = None) -> dict:
    """Registra a proposta e a encaminha conforme o modo. Devolve {'op', 'estado', 'motivo'}."""
    if verbo not in VERBOS:
        raise Bloqueado("REJEITADA esquema", 3)
    ent = con.execute("SELECT * FROM entidades WHERE plataforma=? AND entidade_id=?", (plataforma, entidade_id)).fetchone()
    if not ent:
        raise Bloqueado("REJEITADA entidade_desconhecida", 3)
    alvo_status = {"pausar": "PAUSADO", "ativar": "ATIVO"}.get(verbo)
    if verbo in ("pausar", "ativar"):
        alvo_centavos = None
        if ent["status"] == alvo_status:
            raise Bloqueado("REJEITADA ja_esta_assim", 3)
    elif not isinstance(alvo_centavos, int) or isinstance(alvo_centavos, bool):
        raise Bloqueado("REJEITADA alvo_nao_inteiro", 3)
    if origem in ("juiz", "ia"):
        aberta = con.execute("SELECT id, estado FROM operacoes WHERE plataforma=? AND entidade_id=? AND verbo=? AND estado IN "
                             "('proposta','validada','aprovada','reservada','enviada','incerta') ORDER BY id DESC LIMIT 1",
                             (plataforma, entidade_id, verbo)).fetchone()
        if aberta:
            return {"op": aberta["id"], "estado": aberta["estado"], "motivo": "ja_existe_aberta"}
        desde = iso(relogio.agora() - dt.timedelta(hours=24))
        recente = con.execute("SELECT id, motivo FROM operacoes WHERE plataforma=? AND entidade_id=? AND verbo=? AND "
                              "estado IN ('rejeitada','expirada') AND atualizada_em >= ? ORDER BY id DESC LIMIT 1",
                              (plataforma, entidade_id, verbo, desde)).fetchone()
        if recente:
            return {"op": recente["id"], "estado": "rejeitada", "motivo": f"repetida_24h:{recente['motivo']}"}
    chave = chave_idem(cliente_id, plataforma, entidade_id, verbo, alvo_status or alvo_centavos, ent["snapshot_id"])
    agora = iso(relogio.agora())
    _tx(con)
    try:
        existente = con.execute("SELECT * FROM operacoes WHERE chave=?", (chave,)).fetchone()
        if existente:
            con.execute("COMMIT")
            return {"op": existente["id"], "estado": existente["estado"], "motivo": "duplicada"}
        cur = con.execute(
            "INSERT INTO operacoes(chave, cliente_id, plataforma, entidade_id, verbo, alvo_status, alvo_centavos, "
            "antes_status, antes_centavos, estado, origem, justificativa, snapshot_id, criada_em, atualizada_em, modo_dados) "
            "VALUES (?,?,?,?,?,?,?,?,?,'proposta',?,?,?,?,?,?)",
            (chave, cliente_id, plataforma, entidade_id, verbo, alvo_status, alvo_centavos, ent["status"],
             ent["orcamento_centavos"], origem, justificativa[:2000], ent["snapshot_id"], agora, agora, ent["origem"]))
        op_id = cur.lastrowid
        auditar(con, relogio, "proposta", {"op": op_id, "verbo": verbo, "entidade": entidade_id, "plataforma": plataforma,
                                           "alvo": alvo_status or alvo_centavos, "origem": origem})
        op = con.execute("SELECT * FROM operacoes WHERE id=?", (op_id,)).fetchone()
        try:
            lim = lim or limites.exigir_aprovados(con, cliente_id)
            limites.validar_operacao(con, relogio, lim, dict(op), ignorar_op=op_id)
        except Bloqueado as b:
            _mudar(con, relogio, op_id, "rejeitada", b.motivo)
            con.execute("COMMIT")
            return {"op": op_id, "estado": "rejeitada", "motivo": b.motivo}
        _mudar(con, relogio, op_id, "validada")
        m = controle.modo(con)
        if m == "shadow":
            metricas = _metricas_recentes(con, plataforma, entidade_id, relogio)
            con.execute("INSERT INTO shadow(op_id, registrada_em, metricas_antes) VALUES (?,?,?)",
                        (op_id, agora, json.dumps(metricas)))
            estado, motivo = "validada", "shadow"
        elif m == "al5" and lim["autonomia"].get(verbo) == "al5" and verbo not in SEMPRE_HUMANO:
            _mudar(con, relogio, op_id, "aprovada", "regra_al5")
            estado, motivo = "aprovada", "regra_al5"
        elif m in ("al4", "al5"):
            valida = relogio.agora() + dt.timedelta(minutes=lim.get("validade_aprovacao_min", 30))
            op = con.execute("SELECT * FROM operacoes WHERE id=?", (op_id,)).fetchone()
            cur = con.execute("INSERT INTO aprovacoes(op_id, hash_op, criada_em, valida_ate) VALUES (?,?,?,?)",
                              (op_id, hash_op(op), agora, iso(valida)))
            con.execute("UPDATE operacoes SET aprovacao_id=? WHERE id=?", (cur.lastrowid, op_id))
            alertar(con, relogio, "info", f"Aprovação pendente: {verbo} {plataforma} {entidade_id}")
            estado, motivo = "validada", "aguardando_aprovacao"
        else:  # al3
            estado, motivo = "validada", "al3_sem_execucao"
        con.execute("COMMIT")
        return {"op": op_id, "estado": estado, "motivo": motivo}
    except Exception:
        con.execute("ROLLBACK")
        raise


def _metricas_recentes(con, plataforma, entidade_id, relogio, dias=7) -> dict:
    desde = (relogio.hoje() - dt.timedelta(days=dias)).isoformat()
    r = con.execute("SELECT COALESCE(SUM(gasto_centavos),0) g, COALESCE(SUM(conversoes),0) c, COUNT(*) n FROM metricas_dia "
                    "WHERE plataforma=? AND entidade_id=? AND dia>=?", (plataforma, entidade_id, desde)).fetchone()
    return {"gasto": r["g"], "conversoes": r["c"], "dias": r["n"], "desde": desde}


# ------------------------------------------------------------------ aprovar

def decidir(con: sqlite3.Connection, relogio: Relogio, aprovacao_id: int, hash_informado: str, usuario: str,
            canal: str, decisao: str, permitidos: list[str]) -> str:
    """Aprovação tipada: hash da operação, validade, uso único, remetente. Devolve o estado final."""
    if decisao not in ("aprovada", "rejeitada"):
        raise Bloqueado("RECUSADO decisao", 6)
    _tx(con)
    try:
        a = con.execute("SELECT * FROM aprovacoes WHERE id=?", (aprovacao_id,)).fetchone()
        if not a:
            raise Bloqueado("RECUSADO inexistente", 6)
        if usuario not in permitidos:
            raise Bloqueado("RECUSADO remetente", 6)
        if a["decidida_em"]:
            raise Bloqueado("RECUSADO ja_consumida", 6)
        op = con.execute("SELECT * FROM operacoes WHERE id=?", (a["op_id"],)).fetchone()
        if hash_informado != a["hash_op"] or hash_op(op) != a["hash_op"]:
            raise Bloqueado("RECUSADO hash", 6)
        if relogio.agora() > ler_iso(a["valida_ate"]):
            con.execute("UPDATE aprovacoes SET decidida_em=?, decisao='expirada' WHERE id=?",
                        (iso(relogio.agora()), aprovacao_id))
            _mudar(con, relogio, op["id"], "expirada", "aprovacao_vencida")
            con.execute("COMMIT")
            raise Bloqueado("RECUSADO validade", 6)
        if op["estado"] != "validada":
            raise Bloqueado(f"RECUSADO estado_{op['estado']}", 6)
        con.execute("UPDATE aprovacoes SET decidida_em=?, decisao=?, usuario=?, canal=? WHERE id=?",
                    (iso(relogio.agora()), decisao, usuario, canal, aprovacao_id))
        _mudar(con, relogio, op["id"], decisao, f"{decisao} por {usuario} via {canal}")
        con.execute("COMMIT")
        return decisao
    except Bloqueado as b:
        if b.motivo != "RECUSADO validade":
            con.execute("ROLLBACK")
        raise
    except Exception:
        con.execute("ROLLBACK")
        raise


def expirar_aprovacoes(con, relogio) -> int:
    n = 0
    for a in con.execute("SELECT a.id, a.op_id, a.valida_ate FROM aprovacoes a JOIN operacoes o ON o.id=a.op_id "
                         "WHERE a.decidida_em IS NULL AND o.estado='validada'").fetchall():
        if relogio.agora() > ler_iso(a["valida_ate"]):
            _tx(con)
            con.execute("UPDATE aprovacoes SET decidida_em=?, decisao='expirada' WHERE id=?", (iso(relogio.agora()), a["id"]))
            _mudar(con, relogio, a["op_id"], "expirada", "aprovacao_vencida")
            con.execute("COMMIT")
            n += 1
    return n


# ------------------------------------------------------------------ executar

def _dado_fresco(con, relogio, plataforma, lim) -> None:
    s = con.execute("SELECT * FROM snapshots WHERE plataforma=? ORDER BY id DESC LIMIT 1", (plataforma,)).fetchone()
    if not s:
        raise Bloqueado("BLOQUEADO sem_dados")
    if not s["valido"]:
        motivo = (s["motivo"] or "").split(":")[0]
        raise Bloqueado(f"BLOQUEADO {motivo or 'snapshot_invalido'}")
    idade = (relogio.agora() - ler_iso(s["coletado_em"])).total_seconds() / 3600
    if idade > lim["dado_max_idade_horas"]:
        raise Bloqueado("BLOQUEADO dados_velhos")


def _bate(op, lido) -> bool:
    if op["verbo"] in ("pausar", "ativar"):
        return lido["status"] == op["alvo_status"]
    return lido["orcamento_centavos"] == op["alvo_centavos"]


def executar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, op_id: int, ad: Adaptador, conta: str) -> str:
    with um_executor(cliente_id):
        return _executar(con, relogio, cliente_id, op_id, ad, conta)


def _executar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, op_id: int, ad: Adaptador, conta: str) -> str:
    op = con.execute("SELECT * FROM operacoes WHERE id=?", (op_id,)).fetchone()
    if not op or op["cliente_id"] != cliente_id:
        raise Bloqueado("BLOQUEADO op_inexistente", 2)
    if op["estado"] in FINAIS:
        return op["estado"]  # idempotente: nada a fazer
    if op["estado"] == "incerta":
        return _reconciliar(con, relogio, cliente_id, op_id, ad, conta)
    t = controle.travado(con)
    if t:
        raise Bloqueado("BLOQUEADO kill_switch", 4)
    m = controle.modo(con)
    if m == "shadow":
        raise Bloqueado("BLOQUEADO modo_shadow", 5)
    if m == "al3":
        raise Bloqueado("BLOQUEADO modo_al3", 5)
    if op["estado"] != "aprovada":
        raise Bloqueado(f"BLOQUEADO nao_aprovada:{op['estado']}", 3)
    lim = limites.exigir_aprovados(con, cliente_id)
    _dado_fresco(con, relogio, op["plataforma"], lim)
    # reserva atômica: revalida com as pendentes de todo mundo
    _tx(con)
    try:
        op = con.execute("SELECT * FROM operacoes WHERE id=?", (op_id,)).fetchone()
        if op["estado"] != "aprovada":
            con.execute("COMMIT")
            return op["estado"]  # outra mão pegou
        if controle.travado(con):
            con.execute("COMMIT")
            raise Bloqueado("BLOQUEADO kill_switch", 4)
        try:
            limites.validar_operacao(con, relogio, lim, dict(op), ignorar_op=op_id)
        except Bloqueado as b:
            _mudar(con, relogio, op_id, "falhou", b.motivo)
            con.execute("COMMIT")
            raise Bloqueado(f"BLOQUEADO {b.motivo}", 3)
        _mudar(con, relogio, op_id, "reservada", tentativas=op["tentativas"] + 1)
        con.execute("COMMIT")
    except Bloqueado:
        raise
    except Exception:
        con.execute("ROLLBACK")
        raise
    ent = dict(con.execute("SELECT * FROM entidades WHERE plataforma=? AND entidade_id=?",
                           (op["plataforma"], op["entidade_id"])).fetchone())
    # leitura antes: alguém mexeu por fora desde o snapshot?
    try:
        lido = ad.ler(conta, ent)
    except ErroPlataforma as e:
        return _falha_plataforma(con, relogio, op_id, e, enviada=False)
    if lido["status"] != ent["status"] or (ent["tipo"] == "campanha" and lido["orcamento_centavos"] != ent["orcamento_centavos"]):
        _tx(con)
        con.execute("UPDATE entidades SET congelada=1 WHERE plataforma=? AND entidade_id=?", (op["plataforma"], op["entidade_id"]))
        alertar(con, relogio, "aviso", f"Deriva em {op['plataforma']} {op['entidade_id']}: operação {op_id} não enviada")
        _mudar(con, relogio, op_id, "falhou", "deriva")
        con.execute("COMMIT")
        return "falhou"
    _tx(con)
    if controle.travado(con):  # parada acionada durante a leitura: não envia
        _mudar(con, relogio, op_id, "falhou", "kill_switch antes do envio")
        con.execute("COMMIT")
        raise Bloqueado("BLOQUEADO kill_switch", 4)
    _mudar(con, relogio, op_id, "enviada")
    con.execute("COMMIT")
    try:
        if op["verbo"] in ("pausar", "ativar"):
            ad.escrever(conta, ent, status=op["alvo_status"], chave=op["chave"])
        else:
            ad.escrever(conta, ent, orcamento_centavos=op["alvo_centavos"], chave=op["chave"])
    except ErroIncerto as e:
        _tx(con)
        _mudar(con, relogio, op_id, "incerta", str(e)[:200])
        alertar(con, relogio, "aviso", f"Operação {op_id} sem resposta da plataforma: será reconciliada antes de qualquer reenvio")
        con.execute("COMMIT")
        return _reconciliar(con, relogio, cliente_id, op_id, ad, conta)
    except ErroPlataforma as e:
        return _falha_plataforma(con, relogio, op_id, e, enviada=True)
    return _confirmar(con, relogio, op_id, ad, conta, ent)


def _confirmar(con, relogio, op_id, ad, conta, ent) -> str:
    op = con.execute("SELECT * FROM operacoes WHERE id=?", (op_id,)).fetchone()
    try:
        lido = ad.ler(conta, ent)
    except ErroPlataforma as e:
        _tx(con)
        _mudar(con, relogio, op_id, "incerta", f"leitura de volta falhou: {type(e).__name__}")
        con.execute("COMMIT")
        return "incerta"
    _tx(con)
    if _bate(op, lido):
        _mudar(con, relogio, op_id, "confirmada")
        con.execute("UPDATE entidades SET status=?, orcamento_centavos=? WHERE plataforma=? AND entidade_id=?",
                    (lido["status"], lido["orcamento_centavos"], op["plataforma"], op["entidade_id"]))
        con.execute("COMMIT")
        return "confirmada"
    _mudar(con, relogio, op_id, "incerta", "leitura de volta não bate")
    con.execute("COMMIT")
    return "incerta"


def _falha_plataforma(con, relogio, op_id, e, enviada: bool) -> str:
    _tx(con)
    _mudar(con, relogio, op_id, "falhou", f"{type(e).__name__}: {str(e)[:150]}")
    if isinstance(e, (ErroToken, ErroPermissao)):
        controle.rebaixar(con, relogio, "al3", f"credencial/permissão falhou na escrita ({type(e).__name__})",
                          em_transacao=True)
    con.execute("COMMIT")
    return "falhou"


def reconciliar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, op_id: int, ad: Adaptador, conta: str) -> str:
    with um_executor(cliente_id):
        return _reconciliar(con, relogio, cliente_id, op_id, ad, conta)


def _reconciliar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, op_id: int, ad: Adaptador, conta: str) -> str:
    """Lê a plataforma. Se o alvo está lá: confirmada. Se não: falhou (nunca reenvia por conta própria)."""
    op = con.execute("SELECT * FROM operacoes WHERE id=?", (op_id,)).fetchone()
    if op["estado"] != "incerta":
        return op["estado"]
    ent = dict(con.execute("SELECT * FROM entidades WHERE plataforma=? AND entidade_id=?",
                           (op["plataforma"], op["entidade_id"])).fetchone())
    try:
        lido = ad.ler(conta, ent)
    except ErroPlataforma:
        return "incerta"  # tenta de novo no próximo ciclo; continua bloqueando o envelope
    _tx(con)
    if _bate(op, lido):
        _mudar(con, relogio, op_id, "confirmada", "reconciliada")
        con.execute("UPDATE entidades SET status=?, orcamento_centavos=? WHERE plataforma=? AND entidade_id=?",
                    (lido["status"], lido["orcamento_centavos"], op["plataforma"], op["entidade_id"]))
        con.execute("COMMIT")
        return "confirmada"
    _mudar(con, relogio, op_id, "falhou", "reconciliada: não aplicada")
    con.execute("COMMIT")
    return "falhou"


def varrer_em_voo(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, adaptadores: dict) -> dict:
    with um_executor(cliente_id):
        return _varrer(con, relogio, cliente_id, adaptadores)


def _varrer(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, adaptadores: dict) -> dict:
    """Depois de uma queda: 'enviada' sem desfecho -> lê a plataforma (confirmada/falhou); 'reservada' (nunca saiu)
    -> volta para 'aprovada'. Roda no início de cada ciclo, com um único executor por cliente."""
    r = {"enviadas": 0, "reservadas": 0}
    for op in con.execute("SELECT * FROM operacoes WHERE estado IN ('enviada','reservada') ORDER BY id").fetchall():
        if op["estado"] == "reservada":
            _tx(con)
            _mudar(con, relogio, op["id"], "aprovada", "recuperada: reservada sem envio")
            con.execute("COMMIT")
            r["reservadas"] += 1
            continue
        if op["plataforma"] not in adaptadores:
            continue
        _tx(con)
        _mudar(con, relogio, op["id"], "incerta", "recuperada: enviada sem desfecho")
        con.execute("COMMIT")
        ad, conta = adaptadores[op["plataforma"]]
        _reconciliar(con, relogio, cliente_id, op["id"], ad, conta)
        r["enviadas"] += 1
    return r


# ------------------------------------------------------------------ kill switch: pausa imediata

def pausar_tudo(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, adaptadores: dict, por: str) -> dict:
    """Pausa toda campanha ATIVA do cliente em todas as plataformas. Sem limites/aprovação: é proteção."""
    with um_executor(cliente_id):
        return _pausar_tudo(con, relogio, cliente_id, adaptadores, por)


def _pausar_tudo(con, relogio, cliente_id, adaptadores, por) -> dict:
    feitas, falhas = 0, []
    for plat, (ad, conta) in adaptadores.items():
        ativas = {r["entidade_id"]: dict(r) for r in con.execute(
            "SELECT * FROM entidades WHERE plataforma=? AND tipo='campanha' AND status='ATIVO'", (plat,))}
        try:  # a verdade é a plataforma: pega também o que um 'ativar' em voo ligou depois da última coleta
            for e in (ad.listar(conta) or []):
                if e["tipo"] == "campanha" and e["status"] == "ATIVO" and e["entidade_id"] not in ativas:
                    r = con.execute("SELECT * FROM entidades WHERE plataforma=? AND entidade_id=?",
                                    (plat, e["entidade_id"])).fetchone()
                    # campanha ativa que o banco não conhece (criada por fora ou entre coletas): pausa também
                    ativas[e["entidade_id"]] = dict(r) if r else {
                        "entidade_id": e["entidade_id"], "tipo": "campanha", "status": e["status"],
                        "orcamento_centavos": e.get("orcamento_centavos"), "orcamento_ref": e.get("orcamento_ref"),
                        "snapshot_id": 0, "origem": "real" if getattr(ad, "modo", "simulado") == "real" else "simulado"}
        except ErroPlataforma as e:
            falhas.append((plat, "listar", type(e).__name__))  # sem leitura: pausa pelo que o banco sabe e tenta de novo
        for ent in ativas.values():
            agora = iso(relogio.agora())
            chave = chave_idem(cliente_id, plat, ent["entidade_id"], "pausar", f"KILL-{agora}-{secrets.token_hex(4)}",
                               ent["snapshot_id"])
            _tx(con)
            cur = con.execute(
                "INSERT INTO operacoes(chave, cliente_id, plataforma, entidade_id, verbo, alvo_status, antes_status, "
                "antes_centavos, estado, origem, justificativa, snapshot_id, criada_em, atualizada_em, modo_dados) "
                "VALUES (?,?,?,?, 'pausar','PAUSADO',?,?, 'enviada','kill_switch',?,?,?,?,?)",
                (chave, cliente_id, plat, ent["entidade_id"], ent["status"], ent["orcamento_centavos"],
                 f"parada acionada por {por}", ent["snapshot_id"], agora, agora, ent["origem"]))
            op_id = cur.lastrowid
            auditar(con, relogio, "kill_switch_pausa", {"op": op_id, "plataforma": plat, "entidade": ent["entidade_id"]})
            con.execute("COMMIT")
            try:
                ad.escrever(conta, ent, status="PAUSADO", chave=chave)
                st = _confirmar(con, relogio, op_id, ad, conta, ent)
            except ErroIncerto:
                _tx(con)
                _mudar(con, relogio, op_id, "incerta", "kill switch sem resposta")
                con.execute("COMMIT")
                st = _reconciliar(con, relogio, cliente_id, op_id, ad, conta)
            except ErroPlataforma as e:
                st = _falha_plataforma(con, relogio, op_id, e, enviada=True)
            if st == "confirmada":
                feitas += 1
            else:
                falhas.append((plat, ent["entidade_id"], st))
    if falhas:
        _tx(con)
        alertar(con, relogio, "critico", f"Parada: {len(falhas)} campanha(s) NÃO confirmadas como pausadas: {falhas}")
        con.execute("COMMIT")
    return {"pausadas": feitas, "falhas": falhas}
