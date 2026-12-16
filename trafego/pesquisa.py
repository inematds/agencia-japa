"""Google Pesquisa (contrato v1.4): para onde foi o dinheiro (termo, palavra, região) e os ajustes que cortam desperdício.

Pista do dinheiro, sem LLM. Nada aqui aumenta orçamento: o teto da campanha continua sendo o único controle de gasto.
- coletar: guarda a repartição por dia e o retrato das palavras (no máximo a cada 6 h);
- sugerir: regra fixa — termo que gastou e não vendeu vira negativa; palavra que gastou o dobro e não vendeu vira pausa;
  termo que vendeu 2 vezes vira palavra exata;
- todo ajuste espera uma pessoa (hash, validade, uso único), em qualquer nível de autonomia;
- executar: trava, modo, limites aprovados, dado fresco, escritas do dia, leitura antes, escrita, leitura de volta.
  Sem resposta da plataforma -> lê; se não está lá, o ajuste falha (nunca é reenviado às cegas).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import unicodedata

from . import controle, limites
from .adaptadores.base import ErroIncerto, ErroPermissao, ErroPlataforma, ErroToken
from .base import Bloqueado, alertar, auditar, meta_get, meta_set
from .relogio import Relogio, iso, ler_iso

TIPOS = ("negativar", "pausar_palavra", "adicionar_palavra", "mudar_lance")
CORRESPONDENCIA = {"EXACT": "exata", "PHRASE": "frase", "BROAD": "ampla"}
REGIOES = {"geoTargetConstants/2076": "Brasil (outras regiões)", "geoTargetConstants/1001773": "São Paulo",
           "geoTargetConstants/1001566": "Rio de Janeiro"}
# limites.json pode trocar em "pesquisa": {...}
PADRAO = {"janela_dias": 14, "termo_gasto_min_centavos": 3000, "termo_cliques_min": 5, "conversoes_para_adicionar": 2,
          "lance_max_centavos": 500, "max_sugestoes": 10, "validade_horas": 72}
COLETA_H = 6
ESPERA_RECUSADA_DIAS = 14  # recusou: não pergunta de novo antes disso (vencida sem resposta volta na próxima leitura)


def regras(lim: dict | None) -> dict:
    return {**PADRAO, **((lim or {}).get("pesquisa") or {})}


def _norm(t: str) -> list[str]:
    s = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").split()


def bloqueia(negativa: str, tipo: str, termo: str) -> bool:
    n, t = _norm(negativa), _norm(termo)
    if not n:
        return False
    if tipo == "EXACT":
        return n == t
    if tipo == "PHRASE":
        return any(t[i:i + len(n)] == n for i in range(len(t) - len(n) + 1))
    return all(w in t for w in n)


# ------------------------------------------------------------------ coleta

def coletar(con: sqlite3.Connection, relogio: Relogio, ad, conta: str, forcar: bool = False) -> dict:
    """Uma leitura de cada visão. Só grava se TODAS responderam (senão a tela misturaria dados de horas diferentes)."""
    ult = meta_get(con, "pesquisa_lida_em")
    if not forcar and ult and (relogio.agora() - ler_iso(ult)).total_seconds() < COLETA_H * 3600:
        return {"lido": False, "motivo": "recente"}
    hoje = relogio.hoje()
    desde, ate = (hoje - dt.timedelta(days=PADRAO["janela_dias"])).isoformat(), hoje.isoformat()
    pal = ad.palavras(conta)
    vis = {v: ad.reparticao(conta, v, desde, ate) for v in ("termo", "palavra", "regiao")} if pal else {}
    agora = iso(relogio.agora())
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("DELETE FROM palavras")
        con.executemany("INSERT INTO palavras(ref, campanha_id, grupo, texto, tipo, negativa, status, lance_centavos, lida_em) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        [(p["ref"], p["campanha_id"], p["grupo"], p["texto"], p["tipo"], int(p["negativa"]), p["status"],
                          p["lance_centavos"], agora) for p in pal])
        for v, linhas in vis.items():
            con.execute("DELETE FROM pesquisa_dia WHERE visao=? AND dia BETWEEN ? AND ?", (v, desde, ate))
            con.executemany("INSERT INTO pesquisa_dia VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET "
                            "gasto_centavos=gasto_centavos+excluded.gasto_centavos, impressoes=impressoes+excluded.impressoes, "
                            "cliques=cliques+excluded.cliques, conversoes=conversoes+excluded.conversoes",
                            [(v, l["campanha_id"], l["item"], l["dia"], l["gasto_centavos"], l["impressoes"], l["cliques"],
                              l["conversoes"]) for l in linhas])
        meta_set(con, "pesquisa_lida_em", agora)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"lido": True, "palavras": len(pal), **{v: len(x) for v, x in vis.items()}}


def soma(con: sqlite3.Connection, relogio: Relogio, visao: str, dias: int, campanha_id: str | None = None) -> list[dict]:
    """Totais por item nos últimos `dias` dias fechados, do mais caro para o mais barato."""
    hoje = relogio.hoje()
    q = ("SELECT campanha_id, item, SUM(gasto_centavos) gasto, SUM(impressoes) impressoes, SUM(cliques) cliques, "
         "SUM(conversoes) conversoes FROM pesquisa_dia WHERE visao=? AND dia BETWEEN ? AND ?")
    v = [visao, (hoje - dt.timedelta(days=dias)).isoformat(), (hoje - dt.timedelta(days=1)).isoformat()]
    if campanha_id:
        q, v = q + " AND campanha_id=?", v + [campanha_id]
    return [dict(r) for r in con.execute(q + " GROUP BY campanha_id, item ORDER BY gasto DESC, item", v)]


# ------------------------------------------------------------------ sugestões (regra fixa)

def sugerir(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, lim: dict) -> list[dict]:
    r = regras(lim)
    pal = [dict(x) for x in con.execute("SELECT * FROM palavras")]
    saida = []
    reais = lambda c: f"R$ {c / 100:.2f}".replace(".", ",")
    for t in soma(con, relogio, "termo", r["janela_dias"]):
        if t["item"].startswith("("):  # "(outros)": não é um termo
            continue
        da_camp = [p for p in pal if p["campanha_id"] == t["campanha_id"]]
        positivas = [p for p in da_camp if not p["negativa"]]
        igual = any(_norm(p["texto"]) == _norm(t["item"]) for p in positivas)
        if any(p["negativa"] and bloqueia(p["texto"], p["tipo"], t["item"]) for p in da_camp):
            continue
        if not igual and t["conversoes"] < 0.01 and t["gasto"] >= r["termo_gasto_min_centavos"] and t["cliques"] >= r["termo_cliques_min"]:
            saida.append(("negativar", t["campanha_id"], {"texto": t["item"], "tipo": "EXACT"},
                          f"\"{t['item']}\" gastou {reais(t['gasto'])} em {r['janela_dias']} dias, {t['cliques']} cliques e nenhuma venda"))
        elif not igual and t["conversoes"] >= r["conversoes_para_adicionar"] and positivas:
            saida.append(("adicionar_palavra", t["campanha_id"], {"texto": t["item"], "tipo": "EXACT", "grupo": positivas[0]["grupo"]},
                          f"\"{t['item']}\" vendeu {t['conversoes']:.1f} vezes em {r['janela_dias']} dias: vira palavra própria"))
    gastos = {(x["campanha_id"], x["item"]): x for x in soma(con, relogio, "palavra", r["janela_dias"])}
    for p in pal:
        g = gastos.get((p["campanha_id"], p["ref"]))
        if p["negativa"] or p["status"] != "ATIVO" or not g:
            continue
        outras = [x for x in pal if x["campanha_id"] == p["campanha_id"] and not x["negativa"] and x["status"] == "ATIVO" and x["ref"] != p["ref"]]
        if outras and g["conversoes"] < 0.01 and g["gasto"] >= 2 * r["termo_gasto_min_centavos"] and g["cliques"] >= r["termo_cliques_min"]:
            saida.append(("pausar_palavra", p["campanha_id"], {"ref": p["ref"], "texto": p["texto"]},
                          f"a palavra \"{p['texto']}\" gastou {reais(g['gasto'])} em {r['janela_dias']} dias e nenhuma venda"))
    feitas = []
    for tipo, camp, alvo, just in saida:
        if len(feitas) >= r["max_sugestoes"]:
            break
        x = propor(con, relogio, cliente_id, tipo, camp, alvo, "regra", just, lim)
        if x["motivo"] == "novo":
            feitas.append(x)
    return feitas


# ------------------------------------------------------------------ pedido e aprovação

def hash_ajuste(cliente_id: str, tipo: str, campanha_id: str, alvo: dict) -> str:
    return hashlib.sha256(json.dumps([cliente_id, tipo, campanha_id, alvo], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def _validar(con, tipo: str, campanha_id: str, alvo: dict, lim: dict) -> None:
    if tipo not in TIPOS:
        raise Bloqueado("REJEITADA tipo", 3)
    e = con.execute("SELECT congelada FROM entidades WHERE plataforma='google' AND tipo='campanha' AND entidade_id=?",
                    (campanha_id,)).fetchone()
    if not e:
        raise Bloqueado("REJEITADA campanha_desconhecida", 3)
    if e["congelada"]:
        raise Bloqueado("REJEITADA entidade_congelada", 3)
    if tipo in ("negativar", "adicionar_palavra"):
        if not isinstance(alvo.get("texto"), str) or not 0 < len(alvo["texto"].strip()) <= 80 or alvo.get("tipo") not in CORRESPONDENCIA:
            raise Bloqueado("REJEITADA texto_ou_tipo", 3)
    if tipo == "adicionar_palavra" and not con.execute("SELECT 1 FROM palavras WHERE campanha_id=? AND grupo=?",
                                                       (campanha_id, alvo.get("grupo"))).fetchone():
        raise Bloqueado("REJEITADA grupo_desconhecido", 3)
    if tipo in ("pausar_palavra", "mudar_lance"):
        p = con.execute("SELECT * FROM palavras WHERE ref=? AND campanha_id=? AND negativa=0", (alvo.get("ref"), campanha_id)).fetchone()
        if not p:
            raise Bloqueado("REJEITADA palavra_desconhecida", 3)
        if tipo == "mudar_lance":
            novo, atual = alvo.get("lance_centavos"), p["lance_centavos"]
            if not isinstance(novo, int) or isinstance(novo, bool) or novo < 1:
                raise Bloqueado("REJEITADA lance_invalido", 3)
            if novo > regras(lim)["lance_max_centavos"]:
                raise Bloqueado("REJEITADA lance_max", 3)
            if atual and abs(novo - atual) * 100 > lim["variacao_max_pct"] * atual:
                raise Bloqueado("REJEITADA variacao_max", 3)


def propor(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, tipo: str, campanha_id: str, alvo: dict, origem: str,
           justificativa: str, lim: dict | None = None) -> dict:
    lim = lim or limites.exigir_aprovados(con, cliente_id)
    _validar(con, tipo, campanha_id, alvo, lim)
    h = hash_ajuste(cliente_id, tipo, campanha_id, alvo)
    agora = relogio.agora()
    con.execute("BEGIN IMMEDIATE")
    try:
        ab = con.execute("SELECT id, estado FROM ajustes WHERE hash=? AND estado IN ('aguardando','aprovada','enviada','incerta')", (h,)).fetchone()
        if not ab and origem == "regra":
            ab = con.execute("SELECT id, estado FROM ajustes WHERE hash=? AND estado!='expirada' AND atualizada_em >= ? ORDER BY id DESC LIMIT 1",
                             (h, iso(agora - dt.timedelta(days=ESPERA_RECUSADA_DIAS)))).fetchone()
        if ab:
            con.execute("COMMIT")
            return {"ajuste": ab["id"], "estado": ab["estado"], "hash": h, "motivo": "ja_existe"}
        valida = agora + dt.timedelta(hours=regras(lim)["validade_horas"])
        aid = con.execute("INSERT INTO ajustes(cliente_id, tipo, campanha_id, alvo_json, hash, estado, origem, justificativa, "
                          "criada_em, atualizada_em, valida_ate) VALUES (?,?,?,?,?,'aguardando',?,?,?,?,?)",
                          (cliente_id, tipo, campanha_id, json.dumps(alvo, ensure_ascii=False, sort_keys=True), h, origem,
                           justificativa[:500], iso(agora), iso(agora), iso(valida))).lastrowid
        auditar(con, relogio, "ajuste_pedido", {"ajuste": aid, "tipo": tipo, "campanha": campanha_id, "alvo": alvo, "origem": origem})
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"ajuste": aid, "estado": "aguardando", "hash": h, "motivo": "novo"}


def _mudar(con, relogio, aid, estado, motivo=None, **extra):
    sets, vals = ["estado=?", "atualizada_em=?", "motivo=COALESCE(?, motivo)"], [estado, iso(relogio.agora()), motivo]
    for k, v in extra.items():
        sets.append(f"{k}=?")
        vals.append(v)
    con.execute(f"UPDATE ajustes SET {', '.join(sets)} WHERE id=?", (*vals, aid))
    auditar(con, relogio, "ajuste", {"ajuste": aid, "estado": estado, "motivo": motivo, **extra})


def _gravar(con, relogio, aid, estado, motivo=None, alerta=None, **extra) -> str:
    con.execute("BEGIN IMMEDIATE")
    _mudar(con, relogio, aid, estado, motivo, **extra)
    if alerta:
        alertar(con, relogio, "aviso", alerta)
    con.execute("COMMIT")
    return estado


def _hash_bate(a) -> bool:
    return hash_ajuste(a["cliente_id"], a["tipo"], a["campanha_id"], json.loads(a["alvo_json"])) == a["hash"]


def decidir(con: sqlite3.Connection, relogio: Relogio, ajuste_id: int, hash_informado: str, usuario: str, canal: str,
            decisao: str, permitidos: list[str]) -> str:
    if decisao not in ("aprovada", "rejeitada"):
        raise Bloqueado("RECUSADO decisao", 6)
    if usuario not in permitidos:
        raise Bloqueado("RECUSADO remetente", 6)
    con.execute("BEGIN IMMEDIATE")
    try:
        a = con.execute("SELECT * FROM ajustes WHERE id=?", (ajuste_id,)).fetchone()
        motivo = None
        if not a:
            motivo = "inexistente"
        elif a["estado"] != "aguardando":
            motivo = f"estado_{a['estado']}"
        elif hash_informado != a["hash"] or not _hash_bate(a):
            motivo = "hash"
        elif relogio.agora() > ler_iso(a["valida_ate"]):
            _mudar(con, relogio, ajuste_id, "expirada", "aprovacao_vencida")
            motivo = "validade"
        else:
            _mudar(con, relogio, ajuste_id, decisao, f"{decisao} por {usuario} via {canal}", decidida_por=usuario, canal=canal)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    if motivo:
        raise Bloqueado(f"RECUSADO {motivo}", 6)
    return decisao


def expirar(con: sqlite3.Connection, relogio: Relogio) -> int:
    venc = [a["id"] for a in con.execute("SELECT id, valida_ate FROM ajustes WHERE estado='aguardando'").fetchall()
            if relogio.agora() > ler_iso(a["valida_ate"])]
    for i in venc:
        _gravar(con, relogio, i, "expirada", "aprovacao_vencida")
    return len(venc)


# ------------------------------------------------------------------ execução

def _feito(tipo: str, campanha_id: str, alvo: dict, palavras: list[dict]) -> str | None:
    """O ajuste já está na plataforma? Devolve o id da peça."""
    for p in palavras:
        if tipo in ("negativar", "adicionar_palavra"):
            if (p["campanha_id"] == campanha_id and p["negativa"] == (tipo == "negativar") and p["tipo"] == alvo["tipo"]
                    and _norm(p["texto"]) == _norm(alvo["texto"])
                    and (p["grupo"] is None if tipo == "negativar" else p["grupo"] == alvo["grupo"])):
                return p["ref"]
        elif p["ref"] == alvo["ref"]:
            if tipo == "pausar_palavra" and p["status"] == "PAUSADO":
                return p["ref"]
            if tipo == "mudar_lance" and p["lance_centavos"] == alvo["lance_centavos"]:
                return p["ref"]
    return None


def executar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, ajuste_id: int, ad, conta: str) -> str:
    from .executor import um_executor
    with um_executor(cliente_id):
        return _executar(con, relogio, cliente_id, ajuste_id, ad, conta)


def _executar(con, relogio, cliente_id, aid, ad, conta) -> str:
    from .executor import _dado_fresco
    a = con.execute("SELECT * FROM ajustes WHERE id=?", (aid,)).fetchone()
    if not a or a["cliente_id"] != cliente_id:
        raise Bloqueado("BLOQUEADO ajuste_inexistente", 2)
    tipo, camp, alvo = a["tipo"], a["campanha_id"], json.loads(a["alvo_json"])
    if a["estado"] in ("enviada", "incerta"):  # queda ou timeout: só lê, nunca reenvia
        return _reconciliar(con, relogio, aid, tipo, camp, alvo, ad, conta)
    if a["estado"] != "aprovada":
        return a["estado"]
    if controle.travado(con):
        raise Bloqueado("BLOQUEADO kill_switch", 4)
    if controle.modo(con) in ("shadow", "al3"):
        raise Bloqueado(f"BLOQUEADO modo_{controle.modo(con)}", 5)
    if not _hash_bate(a):
        raise Bloqueado("BLOQUEADO hash", 3)
    lim = limites.exigir_aprovados(con, cliente_id)
    _dado_fresco(con, relogio, "google", lim)
    if limites.escritas_hoje(con, relogio) >= lim["escritas_por_dia"]:
        raise Bloqueado("BLOQUEADO escritas_por_dia", 3)
    try:
        _validar(con, tipo, camp, alvo, lim)  # limite ou palavra podem ter mudado depois da aprovação
    except Bloqueado as b:
        return _gravar(con, relogio, aid, "falhou", b.motivo)
    try:
        antes = ad.palavras(conta)
    except ErroPlataforma as e:
        return _falha(con, relogio, aid, e)
    ref = _feito(tipo, camp, alvo, antes)
    if ref:
        return _gravar(con, relogio, aid, "confirmada", "já estava assim na plataforma", plataforma_id=ref)
    if tipo == "mudar_lance":  # alguém mexeu no lance por fora desde a aprovação?
        atual = next((p["lance_centavos"] for p in antes if p["ref"] == alvo["ref"]), None)
        banco = con.execute("SELECT lance_centavos l FROM palavras WHERE ref=?", (alvo["ref"],)).fetchone()["l"]
        if atual != banco:
            return _gravar(con, relogio, aid, "falhou", "deriva", alerta=f"Ajuste {aid} não enviado: o lance mudou por fora")
    if tipo == "pausar_palavra" and not any(p["campanha_id"] == camp and not p["negativa"] and p["status"] == "ATIVO"
                                            and p["ref"] != alvo["ref"] for p in antes):
        return _gravar(con, relogio, aid, "falhou", "ultima_palavra_ativa")
    con.execute("BEGIN IMMEDIATE")
    if controle.travado(con):  # Parar durante a leitura
        con.execute("COMMIT")
        raise Bloqueado("BLOQUEADO kill_switch", 4)
    _mudar(con, relogio, aid, "enviada", None, enviada_em=iso(relogio.agora()))
    con.execute("COMMIT")
    chave = hashlib.sha256(f"ajuste|{cliente_id}|{aid}|{a['hash']}".encode()).hexdigest()[:32]
    cid = conta.replace("-", "") if not conta.startswith("SIM-") else conta
    try:
        if tipo == "negativar":
            ad.criar(conta, "campaignCriteria", {"campaign": f"customers/{cid}/campaigns/{camp}", "negative": True,
                                                 "keyword": {"text": alvo["texto"], "matchType": alvo["tipo"]}}, chave)
        elif tipo == "adicionar_palavra":
            ad.criar(conta, "adGroupCriteria", {"adGroup": alvo["grupo"], "status": "ENABLED", "negative": False,
                                                "keyword": {"text": alvo["texto"], "matchType": alvo["tipo"]}}, chave)
        elif tipo == "pausar_palavra":
            ad.mudar_palavra(conta, alvo["ref"], status="PAUSADO", chave=chave)
        else:
            ad.mudar_palavra(conta, alvo["ref"], lance_centavos=alvo["lance_centavos"], chave=chave)
    except ErroIncerto:
        _gravar(con, relogio, aid, "incerta", "sem resposta da plataforma")
    except ErroPlataforma as e:
        return _falha(con, relogio, aid, e)
    return _reconciliar(con, relogio, aid, tipo, camp, alvo, ad, conta)


def _reconciliar(con, relogio, aid, tipo, camp, alvo, ad, conta) -> str:
    try:
        lidas = ad.palavras(conta)
    except ErroPlataforma as e:
        return _gravar(con, relogio, aid, "incerta", f"leitura de volta falhou: {type(e).__name__}")
    ref = _feito(tipo, camp, alvo, lidas)
    if ref:
        meta_set(con, "pesquisa_lida_em", iso(relogio.agora() - dt.timedelta(hours=COLETA_H + 1)))  # reler já no próximo ciclo
        return _gravar(con, relogio, aid, "confirmada", "conferido na plataforma", plataforma_id=ref)
    return _gravar(con, relogio, aid, "falhou", "não está na plataforma",
                   alerta=f"Ajuste {aid} ({tipo}) não entrou na plataforma; peça de novo se ainda quiser")


def _falha(con, relogio, aid, e: ErroPlataforma) -> str:
    con.execute("BEGIN IMMEDIATE")
    _mudar(con, relogio, aid, "falhou", f"{type(e).__name__}: {str(e)[:150]}")
    alertar(con, relogio, "aviso", f"Ajuste {aid} falhou: {type(e).__name__}")
    if isinstance(e, (ErroToken, ErroPermissao)):
        controle.rebaixar(con, relogio, "al3", f"credencial/permissão falhou no ajuste ({type(e).__name__})", em_transacao=True)
    con.execute("COMMIT")
    return "falhou"


# ------------------------------------------------------------------ no ciclo e na tela

def rodar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, ad, conta: str, lim: dict | None, executar_aprovados: bool = True) -> dict:
    """Último passo do ciclo. Falha aqui vira aviso e nunca derruba a pista do dinheiro."""
    r = {"expirados": expirar(con, relogio), "execucoes": []}
    if executar_aprovados:
        for a in con.execute("SELECT id FROM ajustes WHERE estado IN ('aprovada','enviada','incerta') ORDER BY id").fetchall():
            try:
                st = executar(con, relogio, cliente_id, a["id"], ad, conta)
            except Bloqueado as b:
                st = b.motivo
            r["execucoes"].append({"ajuste": a["id"], "resultado": st})
    try:
        r["coleta"] = coletar(con, relogio, ad, conta)
    except ErroPlataforma as e:
        r["coleta"] = {"lido": False, "motivo": type(e).__name__}
        texto = "Não foi possível ler os termos de pesquisa do Google; a tela mostra a última leitura"
        if not con.execute("SELECT 1 FROM alertas WHERE texto=? AND em >= ?",
                           (texto, iso(relogio.agora() - dt.timedelta(hours=6)))).fetchone():
            con.execute("BEGIN IMMEDIATE")
            alertar(con, relogio, "aviso", texto)
            con.execute("COMMIT")
    if r["coleta"].get("lido") and lim and not controle.travado(con) and controle.modo(con) != "al3":
        r["sugestoes"] = len(sugerir(con, relogio, cliente_id, lim))
    return r


def painel(con: sqlite3.Connection, relogio: Relogio, lim: dict | None) -> dict:
    d = regras(lim)["janela_dias"]
    nomes = {x["entidade_id"]: x["nome"].split(" [ij:")[0] for x in con.execute("SELECT entidade_id, nome FROM entidades WHERE plataforma='google' AND tipo='campanha'")}
    pal = {x["ref"]: dict(x) for x in con.execute("SELECT * FROM palavras ORDER BY negativa, texto")}
    neg = [p for p in pal.values() if p["negativa"]]
    termos = soma(con, relogio, "termo", d)
    for t in termos:
        t["bloqueado"] = any(n["campanha_id"] == t["campanha_id"] and bloqueia(n["texto"], n["tipo"], t["item"]) for n in neg)
    por_pal = {(x["campanha_id"], x["item"]): x for x in soma(con, relogio, "palavra", d)}
    for p in pal.values():
        p.update({k: por_pal.get((p["campanha_id"], p["ref"]), {}).get(k, 0) for k in ("gasto", "cliques", "conversoes")})
        p["corresp"] = CORRESPONDENCIA.get(p["tipo"], p["tipo"])
    regs = soma(con, relogio, "regiao", d)
    for x in regs:
        x["nome"] = REGIOES.get(x["item"], x["item"])
    aj = []
    for a in con.execute("SELECT * FROM ajustes ORDER BY id DESC LIMIT 30"):
        a = dict(a)
        a["alvo"] = json.loads(a["alvo_json"])
        a["campanha"] = nomes.get(a["campanha_id"], a["campanha_id"])
        a["texto"] = a["alvo"].get("texto") or pal.get(a["alvo"].get("ref"), {}).get("texto", "?")
        aj.append(a)
    return {"dias": d, "lida_em": meta_get(con, "pesquisa_lida_em"), "nomes": nomes, "termos": termos[:25], "palavras": list(pal.values()),
            "regioes": regs, "ajustes": aj, "aguardando": [a for a in aj if a["estado"] == "aguardando"],
            "sem_venda": sum(t["gasto"] for t in termos if t["conversoes"] < 0.01), "gasto": sum(t["gasto"] for t in termos)}
