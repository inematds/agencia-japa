"""Criação de campanha (contrato v1.2): especificação aprovada -> pacote de peças criado com a campanha PAUSADA.

Pista do dinheiro, sem LLM. A IA (ou uma pessoa) só escreve clientes/<id>/criar/<slug>.json. Este módulo:
- valida a especificação por código (esquema, limites, domínio, frases proibidas);
- registra o pedido e espera a aprovação humana tipada (hash da especificação, validade, uso único) — SEMPRE humano;
- executa peça por peça com uma referência curta no nome ([ij:<ref>]) para nunca duplicar: antes de cada peça lê a
  plataforma; se a peça já existe, reaproveita; timeout -> lê de novo antes de qualquer reenvio;
- confere a trava (Parar) antes de cada peça; falha no meio -> estado 'parcial' (nada ativo), um humano manda continuar;
- a campanha nasce PAUSADA (é o interruptor geral: as peças de dentro nascem prontas e não gastam com ela desligada);
  na leitura de volta, se a plataforma devolver a campanha ativa, pausa na hora e alerta crítico.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from . import controle, criativos, limites
from .adaptadores.base import ErroIncerto, ErroPermissao, ErroPlataforma, ErroToken
from .base import Bloqueado, alertar, auditar, dir_clientes, validar_id
from .relogio import Relogio, iso, ler_iso

FINAIS = ("criada", "falhou", "rejeitada", "expirada")
OBJETIVOS = {"vendas": ("OUTCOME_SALES", "OFFSITE_CONVERSIONS"), "leads": ("OUTCOME_LEADS", "LEAD_GENERATION"),
             "trafego": ("OUTCOME_TRAFFIC", "LINK_CLICKS")}
CHAMADAS = {"comprar": "SHOP_NOW", "saiba_mais": "LEARN_MORE", "cadastrar": "SIGN_UP", "fale_conosco": "CONTACT_US"}
GENEROS = {"todos": None, "homens": [1], "mulheres": [2]}
TIPOS_PALAVRA = {"exata": "EXACT", "frase": "PHRASE", "ampla": "BROAD"}
REGIOES = {"brasil": "geoTargetConstants/2076", "sao-paulo": "geoTargetConstants/1001773",
           "rio-de-janeiro": "geoTargetConstants/1001566"}
FRASES_PROIBIDAS = ("cura", "garantido", "garantia de resultado", "100%", "elimina", "acaba com", "antes e depois",
                    "rejuvenesce", "milagre", "sem esforço", "você tem ", "sua pele está")
MAX_ANUNCIOS = {"meta": 6, "google": 3}
MIN_ORCAMENTO = {"meta": 500, "google": 100}
MICROS_POR_CENTAVO = 10_000


# ------------------------------------------------------------------ especificação

def caminho_spec(cliente_id: str, slug: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", slug or ""):
        raise Bloqueado("slug_invalido", 2)
    return dir_clientes() / validar_id(cliente_id) / "criar" / f"{slug}.json"


def hash_spec(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def _txt(x, maximo: int) -> bool:
    return isinstance(x, str) and 0 < len(x.strip()) <= maximo


def _dominio(url: str) -> str | None:
    m = re.fullmatch(r"https://([a-z0-9.-]+)(/[^\s]*)?", url or "", re.I)
    return m.group(1).lower() if m else None


def frases_proibidas(textos: list, cfg: dict) -> list[str]:
    e = []
    for t in textos:
        tl = str(t).lower()
        for p in (x.lower().strip() for x in (*FRASES_PROIBIDAS, *cfg.get("frases_proibidas", []))):
            if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", tl):  # palavra inteira: "cura" não bate em "procura"
                e.append(f"frase proibida pela política de anúncios: '{p}' em \"{str(t)[:60]}\"")
    return e


def validar_spec(spec: dict, cfg: dict, lim: dict) -> list[str]:
    """Devolve a lista de erros (vazia = válida). Só código: nenhuma IA decide aqui."""
    e = []
    if not isinstance(spec, dict):
        return ["especificação não é um objeto JSON"]
    plat = spec.get("plataforma")
    if plat not in ("meta", "google"):
        return ["plataforma deve ser meta ou google"]
    if plat not in cfg.get("plataformas", {}):
        e.append(f"cliente sem conta {plat} vinculada")
    if not _txt(spec.get("nome"), 150) or "[ij:" in str(spec.get("nome")):
        e.append("nome obrigatório, até 150 caracteres, sem '[ij:'")
    if spec.get("objetivo") not in OBJETIVOS:
        e.append(f"objetivo deve ser um de {sorted(OBJETIVOS)}")
    orc = spec.get("orcamento_diario_centavos")
    if not isinstance(orc, int) or isinstance(orc, bool):
        e.append("orcamento_diario_centavos deve ser inteiro (centavos)")
    else:
        if orc < MIN_ORCAMENTO[plat]:
            e.append(f"orçamento abaixo do mínimo ({MIN_ORCAMENTO[plat]} centavos)")
        if orc > lim["teto_campanha_diario_centavos"]:
            e.append(f"orçamento acima do teto por campanha ({lim['teto_campanha_diario_centavos']} centavos)")
    dom = _dominio(spec.get("link", ""))
    autorizados = [d.lower() for d in cfg.get("dominios_autorizados", [])]
    if not dom:
        e.append("link deve começar com https://")
    elif not autorizados:
        e.append("cliente sem dominios_autorizados no cliente.json")
    elif not any(dom == d or dom.endswith("." + d) for d in autorizados):
        e.append(f"link fora dos domínios autorizados: {dom}")
    anuncios = spec.get("anuncios")
    if not isinstance(anuncios, list) or not 1 <= len(anuncios) <= MAX_ANUNCIOS[plat]:
        e.append(f"anuncios: de 1 a {MAX_ANUNCIOS[plat]}")
        anuncios = []
    textos = [spec.get("nome", "")]
    if plat == "meta":
        pub = spec.get("publico") or {}
        if not isinstance(pub.get("paises", ["BR"]), list) or not pub.get("paises", ["BR"]):
            e.append("publico.paises: lista não vazia")
        imin, imax = pub.get("idade_min", 18), pub.get("idade_max", 65)
        if not (isinstance(imin, int) and isinstance(imax, int) and 18 <= imin <= imax <= 65):
            e.append("publico: 18 <= idade_min <= idade_max <= 65")
        if pub.get("generos", "todos") not in GENEROS:
            e.append(f"publico.generos deve ser um de {sorted(GENEROS)}")
        for i, a in enumerate(anuncios, 1):
            if not isinstance(a, dict):
                e.append(f"anúncio {i}: objeto")
                continue
            if not _txt(a.get("titulo"), 40):
                e.append(f"anúncio {i}: titulo até 40 caracteres")
            if not _txt(a.get("texto"), 500):
                e.append(f"anúncio {i}: texto até 500 caracteres")
            if a.get("chamada", "saiba_mais") not in CHAMADAS:
                e.append(f"anúncio {i}: chamada deve ser uma de {sorted(CHAMADAS)}")
            img = a.get("imagem")
            if img is not None and (not isinstance(img, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}\.(png|jpg|jpeg)", img)):
                e.append(f"anúncio {i}: imagem deve ser um nome de arquivo .png/.jpg em criativos/")
            textos += [a.get("titulo", ""), a.get("texto", "")]
    else:
        regs = spec.get("regioes", ["brasil"])
        if not isinstance(regs, list) or not regs or any(r not in REGIOES for r in regs):
            e.append(f"regioes: lista com itens de {sorted(REGIOES)}")
        if spec.get("lance", "manual") not in ("manual", "conversoes"):
            e.append("lance deve ser manual ou conversoes")
        pal = spec.get("palavras")
        if not isinstance(pal, list) or not 1 <= len(pal) <= 50:
            e.append("palavras: de 1 a 50")
            pal = []
        neg = spec.get("negativas", [])
        if not isinstance(neg, list) or len(neg) > 50:
            e.append("negativas: até 50")
            neg = []
        for nome, lista in (("palavra", pal), ("negativa", neg)):
            for i, p in enumerate(lista, 1):
                if not isinstance(p, dict) or not _txt(p.get("texto"), 80) or p.get("tipo", "frase") not in TIPOS_PALAVRA:
                    e.append(f"{nome} {i}: texto até 80 caracteres e tipo exata|frase|ampla")
        for i, a in enumerate(anuncios, 1):
            tit, desc = (a or {}).get("titulos"), (a or {}).get("descricoes")
            if not isinstance(tit, list) or not 3 <= len(tit) <= 15 or not all(_txt(t, 30) for t in tit):
                e.append(f"anúncio {i}: de 3 a 15 títulos, cada um até 30 caracteres")
            else:
                textos += tit
            if not isinstance(desc, list) or not 2 <= len(desc) <= 4 or not all(_txt(d, 90) for d in desc):
                e.append(f"anúncio {i}: de 2 a 4 descrições, cada uma até 90 caracteres")
            else:
                textos += desc
    return e + frases_proibidas(textos, cfg)


# ------------------------------------------------------------------ plano de peças

def _tag(ref: str, sufixo: str = "") -> str:
    return f"[ij:{ref}{':' + sufixo if sufixo else ''}]"


def plano(spec: dict, ref: str, cfg: dict, cliente_dir: Path | None = None) -> list[dict]:
    """Lista ordenada de peças. Cada peça: passo (id estável), recurso, marca (como achar se já existe), campos
    (função dos ids já criados), e o tipo para o banco ('campanha'|'anuncio'|None)."""
    nome, link = spec["nome"], spec["link"]
    p = []
    if spec["plataforma"] == "meta":
        obj, otim = OBJETIVOS[spec["objetivo"]]
        pub = spec.get("publico") or {}
        targ = {"geo_locations": {"countries": pub.get("paises", ["BR"])},
                "age_min": pub.get("idade_min", 18), "age_max": pub.get("idade_max", 65)}
        if GENEROS[pub.get("generos", "todos")]:
            targ["genders"] = GENEROS[pub.get("generos", "todos")]
        pagina = cfg["plataformas"]["meta"].get("pagina")
        p.append({"passo": "campanha", "recurso": "campaigns", "nome": f"{nome} {_tag(ref)}", "tipo": "campanha",
                  "campos": lambda ids: {"name": f"{nome} {_tag(ref)}", "objective": obj, "status": "PAUSED",
                                         "special_ad_categories": [], "daily_budget": spec["orcamento_diario_centavos"]}})
        p.append({"passo": "conjunto", "recurso": "adsets", "nome": f"{nome} — conjunto {_tag(ref, 'c')}", "tipo": None,
                  "campos": lambda ids: {"name": f"{nome} — conjunto {_tag(ref, 'c')}", "campaign_id": ids["campanha"],
                                         "status": "ACTIVE", "optimization_goal": otim, "billing_event": "IMPRESSIONS",
                                         "targeting": targ}})
        for i, a in enumerate(spec["anuncios"], 1):
            if a.get("imagem"):
                arq = (cliente_dir or Path(".")) / "criativos" / a["imagem"]
                p.append({"passo": f"imagem{i}", "recurso": "adimages", "nome": None, "tipo": None, "arquivo": arq,
                          "campos": (lambda ids, arq=arq, i=i: {
                              "name": f"{ref}-{i}-{arq.name}", "bytes": base64.b64encode(arq.read_bytes()).decode()})})
            p.append({"passo": f"criativo{i}", "recurso": "adcreatives", "nome": f"{nome} — criativo {i} {_tag(ref, f'k{i}')}",
                      "tipo": None,
                      "campos": (lambda ids, a=a, i=i: {
                          "name": f"{nome} — criativo {i} {_tag(ref, f'k{i}')}",
                          "object_story_spec": {"page_id": pagina, "link_data": {
                              "link": link, "message": a["texto"], "name": a["titulo"],
                              **({"image_hash": ids[f"imagem{i}"]} if a.get("imagem") else {}),
                              "call_to_action": {"type": CHAMADAS[a.get("chamada", "saiba_mais")]}}}})})
            p.append({"passo": f"anuncio{i}", "recurso": "ads", "nome": f"{nome} — anúncio {i} {_tag(ref, f'a{i}')}",
                      "tipo": "anuncio",
                      "campos": (lambda ids, i=i: {"name": f"{nome} — anúncio {i} {_tag(ref, f'a{i}')}",
                                                   "adset_id": ids["conjunto"],
                                                   "creative": {"creative_id": ids[f"criativo{i}"]}, "status": "ACTIVE"})})
        return p
    # google (Pesquisa)
    lance = {"maximizeConversions": {}} if spec.get("lance") == "conversoes" else {"manualCpc": {}}
    p.append({"passo": "orcamento", "recurso": "campaignBudgets", "nome": f"{nome} — orçamento {_tag(ref, 'o')}", "tipo": None,
              "campos": lambda ids: {"name": f"{nome} — orçamento {_tag(ref, 'o')}",
                                     "amountMicros": str(spec["orcamento_diario_centavos"] * MICROS_POR_CENTAVO),
                                     "deliveryMethod": "STANDARD", "explicitlyShared": False}})
    p.append({"passo": "campanha", "recurso": "campaigns", "nome": f"{nome} {_tag(ref)}", "tipo": "campanha",
              "campos": lambda ids: {"name": f"{nome} {_tag(ref)}", "status": "PAUSED", "advertisingChannelType": "SEARCH",
                                     "campaignBudget": ids["orcamento"], **lance,
                                     "networkSettings": {"targetGoogleSearch": True, "targetSearchNetwork": False,
                                                         "targetContentNetwork": False}}})
    for r in spec.get("regioes", ["brasil"]):
        p.append({"passo": f"regiao-{r}", "recurso": "campaignCriteria", "pai": "campanha", "nome": f"geo|{REGIOES[r]}",
                  "tipo": None, "campos": (lambda ids, r=r: {"campaign": ids["campanha"],
                                                             "location": {"geoTargetConstant": REGIOES[r]}})})
    for j, n in enumerate(spec.get("negativas", []), 1):
        mt = TIPOS_PALAVRA[n.get("tipo", "frase")]
        p.append({"passo": f"negativa{j}", "recurso": "campaignCriteria", "pai": "campanha",
                  "nome": f"{n['texto']}|{mt}|True", "tipo": None,
                  "campos": (lambda ids, n=n, mt=mt: {"campaign": ids["campanha"], "negative": True,
                                                       "keyword": {"text": n["texto"], "matchType": mt}})})
    p.append({"passo": "grupo", "recurso": "adGroups", "nome": f"{nome} — grupo {_tag(ref, 'g')}", "tipo": None,
              "campos": lambda ids: {"name": f"{nome} — grupo {_tag(ref, 'g')}", "campaign": ids["campanha"],
                                     "status": "ENABLED", "type": "SEARCH_STANDARD"}})
    for j, k in enumerate(spec["palavras"], 1):
        mt = TIPOS_PALAVRA[k.get("tipo", "frase")]
        p.append({"passo": f"palavra{j}", "recurso": "adGroupCriteria", "pai": "grupo", "nome": f"{k['texto']}|{mt}|False",
                  "tipo": None,
                  "campos": (lambda ids, k=k, mt=mt: {"adGroup": ids["grupo"], "status": "ENABLED", "negative": False,
                                                       "keyword": {"text": k["texto"], "matchType": mt}})})
    for i, a in enumerate(spec["anuncios"], 1):
        p.append({"passo": f"anuncio{i}", "recurso": "adGroupAds", "pai": "grupo", "nome": None, "ordem": i, "tipo": None,
                  "campos": (lambda ids, a=a: {"adGroup": ids["grupo"], "status": "ENABLED", "ad": {
                      "finalUrls": [link], "responsiveSearchAd": {
                          "headlines": [{"text": t} for t in a["titulos"]],
                          "descriptions": [{"text": d} for d in a["descricoes"]]}}})})
    return p


def _achar(peca: dict, pecas: dict, ids: dict) -> str | None:
    """Procura na leitura da plataforma a peça já criada (nome com a referência; critério pelo pai + conteúdo;
    anúncio do Google pela ordem dentro do grupo). Imagem não se procura: o hash depende só dos bytes."""
    lista = pecas.get(peca["recurso"], [])
    if peca["recurso"] == "adimages":
        return None
    if peca.get("pai"):
        pai = ids.get(peca["pai"])
        if not pai:
            return None
        doPai = [x for x in lista if x.get("pai") == pai]
        if peca.get("ordem"):
            doPai.sort(key=lambda x: str(x["id"]))
            return doPai[peca["ordem"] - 1]["id"] if len(doPai) >= peca["ordem"] else None
        for x in doPai:
            if x.get("nome") == peca["nome"]:
                return x["id"]
        return None
    for x in lista:
        if x.get("nome") == peca["nome"]:
            return x["id"]
    return None


# ------------------------------------------------------------------ pedido e aprovação

def _cfg_lim(con, cliente_id):
    from .base import cliente_cfg
    return cliente_cfg(cliente_id), limites.exigir_aprovados(con, cliente_id)


def preparar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, slug: str, origem: str = "humano") -> dict:
    """Lê criar/<slug>.json, valida e registra o pedido 'aguardando' (sempre espera um humano)."""
    p = caminho_spec(cliente_id, slug)
    if not p.exists():
        raise Bloqueado("especificacao_inexistente", 2)
    spec = json.loads(p.read_text(encoding="utf-8"))
    cfg, lim = _cfg_lim(con, cliente_id)
    erros = validar_spec(spec, cfg, lim) or criativos.conferir_uso(con, cliente_id, spec)
    if erros:
        return {"estado": "invalida", "erros": erros}
    h = hash_spec(spec)
    chave = hashlib.sha256(f"{cliente_id}|{slug}|{h}".encode()).hexdigest()[:32]
    agora = relogio.agora()
    valida = agora + dt.timedelta(hours=lim.get("validade_criacao_horas", 24))
    con.execute("BEGIN IMMEDIATE")
    try:
        ex = con.execute("SELECT id, estado FROM criacoes WHERE chave=?", (chave,)).fetchone()
        if ex:
            con.execute("COMMIT")
            return {"criacao": ex["id"], "estado": ex["estado"], "motivo": "ja_existe"}
        ref = chave[:8]
        modo_dados = cfg["plataformas"][spec["plataforma"]].get("modo", "simulado")
        modo_dados = "real" if modo_dados == "real" else "simulado"
        cur = con.execute(
            "INSERT INTO criacoes(chave, cliente_id, plataforma, slug, ref, spec_hash, spec_json, orcamento_centavos, "
            "estado, origem, criada_em, atualizada_em, valida_ate, modo_dados) VALUES (?,?,?,?,?,?,?,?, 'aguardando',?,?,?,?,?)",
            (chave, cliente_id, spec["plataforma"], slug, ref, h, json.dumps(spec, ensure_ascii=False),
             spec["orcamento_diario_centavos"], origem, iso(agora), iso(agora), iso(valida), modo_dados))
        cid = cur.lastrowid
        auditar(con, relogio, "criacao_pedido", {"criacao": cid, "slug": slug, "hash": h, "plataforma": spec["plataforma"],
                                                 "orcamento": spec["orcamento_diario_centavos"], "origem": origem})
        alertar(con, relogio, "info", f"Campanha para criar esperando aprovação: {spec['nome']} ({spec['plataforma']})")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"criacao": cid, "estado": "aguardando", "hash": h}


def decidir(con: sqlite3.Connection, relogio: Relogio, criacao_id: int, hash_informado: str, usuario: str, canal: str,
            decisao: str, permitidos: list[str]) -> str:
    if decisao not in ("aprovada", "rejeitada"):
        raise Bloqueado("RECUSADO decisao", 6)
    con.execute("BEGIN IMMEDIATE")
    try:
        c = con.execute("SELECT * FROM criacoes WHERE id=?", (criacao_id,)).fetchone()
        if not c:
            raise Bloqueado("RECUSADO inexistente", 6)
        if usuario not in permitidos:
            raise Bloqueado("RECUSADO remetente", 6)
        if c["estado"] != "aguardando":
            raise Bloqueado(f"RECUSADO estado_{c['estado']}", 6)
        if hash_informado != c["spec_hash"] or hash_spec(json.loads(c["spec_json"])) != c["spec_hash"]:
            raise Bloqueado("RECUSADO hash", 6)
        if relogio.agora() > ler_iso(c["valida_ate"]):
            _mudar(con, relogio, criacao_id, "expirada", "aprovacao_vencida")
            con.execute("COMMIT")
            raise Bloqueado("RECUSADO validade", 6)
        con.execute("UPDATE criacoes SET decidida_em=?, decidida_por=?, canal=? WHERE id=?",
                    (iso(relogio.agora()), usuario, canal, criacao_id))
        _mudar(con, relogio, criacao_id, decisao, f"{decisao} por {usuario} via {canal}")
        con.execute("COMMIT")
        return decisao
    except Bloqueado as b:
        if b.motivo != "RECUSADO validade":
            con.execute("ROLLBACK")
        raise
    except Exception:
        con.execute("ROLLBACK")
        raise


def continuar(con: sqlite3.Connection, relogio: Relogio, criacao_id: int, usuario: str, permitidos: list[str]) -> str:
    """Pacote 'parcial' -> 'aprovada' de novo (as peças já criadas são reaproveitadas pela referência)."""
    if usuario not in permitidos:
        raise Bloqueado("RECUSADO remetente", 6)
    con.execute("BEGIN IMMEDIATE")
    c = con.execute("SELECT estado FROM criacoes WHERE id=?", (criacao_id,)).fetchone()
    if not c or c["estado"] != "parcial":
        con.execute("ROLLBACK")
        raise Bloqueado("RECUSADO nao_parcial", 6)
    _mudar(con, relogio, criacao_id, "aprovada", f"continuar por {usuario}")
    con.execute("COMMIT")
    return "aprovada"


def expirar(con: sqlite3.Connection, relogio: Relogio) -> int:
    n = 0
    for c in con.execute("SELECT id, valida_ate FROM criacoes WHERE estado='aguardando'").fetchall():
        if relogio.agora() > ler_iso(c["valida_ate"]):
            con.execute("BEGIN IMMEDIATE")
            _mudar(con, relogio, c["id"], "expirada", "aprovacao_vencida")
            con.execute("COMMIT")
            n += 1
    return n


def _mudar(con, relogio, criacao_id, estado, motivo=None, **extra):
    sets = ["estado=?", "atualizada_em=?", "motivo=COALESCE(?, motivo)"]
    vals = [estado, iso(relogio.agora()), motivo]
    for k, v in extra.items():
        sets.append(f"{k}=?")
        vals.append(v)
    con.execute(f"UPDATE criacoes SET {', '.join(sets)} WHERE id=?", (*vals, criacao_id))
    auditar(con, relogio, "criacao", {"criacao": criacao_id, "estado": estado, "motivo": motivo, **extra})


def criacoes_hoje(con: sqlite3.Connection, relogio: Relogio) -> int:
    hoje = relogio.hoje().isoformat()
    return con.execute("SELECT COUNT(*) c FROM criacoes WHERE iniciada_em IS NOT NULL AND substr(iniciada_em,1,10)=?",
                       (hoje,)).fetchone()["c"]


# ------------------------------------------------------------------ execução

def executar(con: sqlite3.Connection, relogio: Relogio, cliente_id: str, criacao_id: int, ad, conta: str) -> str:
    from .executor import um_executor
    with um_executor(cliente_id):
        return _executar(con, relogio, cliente_id, criacao_id, ad, conta)


def _parcial(con, relogio, criacao_id, motivo, nivel="aviso"):
    con.execute("BEGIN IMMEDIATE")
    _mudar(con, relogio, criacao_id, "parcial", motivo)
    alertar(con, relogio, nivel, f"Criação {criacao_id} parou no meio ({motivo}): tudo pausado; continue pelo painel")
    con.execute("COMMIT")
    return "parcial"


def _gravar_entidade(con, relogio, plataforma, conta, ent_id, tipo, nome, pai, status, orc, orc_ref, modo_dados):
    sid = con.execute("SELECT COALESCE(MAX(id),0) s FROM snapshots WHERE plataforma=?", (plataforma,)).fetchone()["s"]
    con.execute("INSERT INTO entidades(plataforma, entidade_id, tipo, conta_id, nome, pai_id, status, status_plataforma, "
                "orcamento_centavos, orcamento_ref, criado_em, snapshot_id, congelada, origem) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,?) ON CONFLICT(plataforma, entidade_id) DO UPDATE SET "
                "status=excluded.status, status_plataforma=excluded.status_plataforma, "
                "orcamento_centavos=excluded.orcamento_centavos, orcamento_ref=excluded.orcamento_ref",
                (plataforma, ent_id, tipo, conta, nome, pai, status, status, orc, orc_ref,
                 relogio.hoje().isoformat(), sid, modo_dados))


def _executar(con, relogio, cliente_id, criacao_id, ad, conta) -> str:
    c = con.execute("SELECT * FROM criacoes WHERE id=?", (criacao_id,)).fetchone()
    if not c or c["cliente_id"] != cliente_id:
        raise Bloqueado("BLOQUEADO criacao_inexistente", 2)
    if c["estado"] in FINAIS or c["estado"] in ("aguardando", "parcial"):
        return c["estado"]
    if controle.travado(con):
        raise Bloqueado("BLOQUEADO kill_switch", 4)
    m = controle.modo(con)
    if m in ("shadow", "al3"):
        raise Bloqueado(f"BLOQUEADO modo_{m}", 5)
    if c["estado"] not in ("aprovada", "criando"):
        raise Bloqueado(f"BLOQUEADO nao_aprovada:{c['estado']}", 3)
    cfg, lim = _cfg_lim(con, cliente_id)
    spec = json.loads(c["spec_json"])
    if hash_spec(spec) != c["spec_hash"]:
        raise Bloqueado("BLOQUEADO hash", 3)
    # limites ou imagem podem ter mudado depois da aprovação
    erros = validar_spec(spec, cfg, lim) or criativos.conferir_uso(con, cliente_id, spec)
    if erros:
        con.execute("BEGIN IMMEDIATE")
        _mudar(con, relogio, criacao_id, "falhou", "invalida_agora: " + "; ".join(erros)[:300])
        con.execute("COMMIT")
        return "falhou"
    if not c["iniciada_em"]:
        if criacoes_hoje(con, relogio) >= lim.get("criacoes_por_dia", 2):
            raise Bloqueado("BLOQUEADO criacoes_por_dia", 3)
        if limites.escritas_hoje(con, relogio) >= lim["escritas_por_dia"]:
            raise Bloqueado("BLOQUEADO escritas_por_dia", 3)
    con.execute("BEGIN IMMEDIATE")
    _mudar(con, relogio, criacao_id, "criando", None,
           **({"iniciada_em": iso(relogio.agora())} if not c["iniciada_em"] else {}))
    con.execute("COMMIT")
    plat, ref = c["plataforma"], c["ref"]
    pecas_plano = plano(spec, ref, cfg, dir_clientes() / cliente_id)
    ids = {r["passo"]: r["plataforma_id"] for r in
           con.execute("SELECT passo, plataforma_id FROM criacao_passos WHERE criacao_id=?", (criacao_id,))}
    try:
        lidas = ad.pecas(conta)
    except ErroPlataforma as e:
        return _falha(con, relogio, criacao_id, e)
    camp_ent = None
    for peca in pecas_plano:
        if peca["passo"] in ids:
            continue
        if controle.travado(con):  # Parar no meio: nenhuma peça nova
            return _parcial(con, relogio, criacao_id, "kill_switch")
        achada = _achar(peca, lidas, ids)
        if achada is None:
            chave = hashlib.sha256(f"{ref}|{peca['passo']}".encode()).hexdigest()[:32]
            try:
                achada = ad.criar(conta, peca["recurso"], peca["campos"](ids), chave)
            except ErroIncerto:
                try:  # não sabemos se foi criada: lê antes de qualquer reenvio
                    lidas = ad.pecas(conta)
                except ErroPlataforma:
                    return _parcial(con, relogio, criacao_id, "incerta_sem_leitura")
                achada = _achar(peca, lidas, ids)
                if achada is None and peca["recurso"] != "adimages":
                    return _parcial(con, relogio, criacao_id, f"incerta:{peca['passo']}")
                if achada is None:  # imagem: reenviar é seguro (mesmos bytes, mesmo hash)
                    try:
                        achada = ad.criar(conta, peca["recurso"], peca["campos"](ids), chave)
                    except ErroPlataforma as e:
                        return _falha(con, relogio, criacao_id, e)
            except ErroPlataforma as e:
                return _falha(con, relogio, criacao_id, e)
        ids[peca["passo"]] = achada
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT OR IGNORE INTO criacao_passos(criacao_id, passo, recurso, plataforma_id, feito_em) "
                    "VALUES (?,?,?,?,?)", (criacao_id, peca["passo"], peca["recurso"], achada, iso(relogio.agora())))
        if peca["tipo"] == "campanha":
            ent_id = achada if plat == "meta" else achada.rsplit("/", 1)[-1]
            camp_ent = ent_id
            _gravar_entidade(con, relogio, plat, conta, ent_id, "campanha", peca["nome"], None, "PAUSADO",
                             spec["orcamento_diario_centavos"], ids.get("orcamento"), c["modo_dados"])
            con.execute("UPDATE criacoes SET campanha_id=? WHERE id=?", (ent_id, criacao_id))
        elif peca["tipo"] == "anuncio":
            _gravar_entidade(con, relogio, plat, conta, achada, "anuncio", peca["nome"], ids["campanha"], "ATIVO",
                             None, None, c["modo_dados"])
            img = spec["anuncios"][int(peca["passo"].removeprefix("anuncio")) - 1].get("imagem")
            if img:
                criativos.registrar_uso(con, plat, achada, img, criacao_id)
        auditar(con, relogio, "criacao_peca", {"criacao": criacao_id, "passo": peca["passo"], "id": achada})
        con.execute("COMMIT")
    # leitura de volta: a campanha tem de estar PAUSADA
    camp_ent = camp_ent or (ids["campanha"] if plat == "meta" else ids["campanha"].rsplit("/", 1)[-1])
    ent = dict(con.execute("SELECT * FROM entidades WHERE plataforma=? AND entidade_id=?", (plat, camp_ent)).fetchone())
    try:
        lido = ad.ler(conta, ent)
        if lido["status"] != "PAUSADO":
            con.execute("BEGIN IMMEDIATE")
            alertar(con, relogio, "critico", f"Campanha {camp_ent} nasceu {lido['status']} em vez de pausada: pausando agora")
            auditar(con, relogio, "criacao_nasceu_ativa", {"criacao": criacao_id, "campanha": camp_ent})
            con.execute("COMMIT")
            ad.escrever(conta, ent, status="PAUSADO",
                        chave=hashlib.sha256(f"{ref}|pausa-nasceu-ativa".encode()).hexdigest()[:32])
            lido = ad.ler(conta, ent)
            if lido["status"] != "PAUSADO":
                return _parcial(con, relogio, criacao_id, "nasceu_ativa_e_nao_pausou", nivel="critico")
    except ErroPlataforma as e:
        return _parcial(con, relogio, criacao_id, f"leitura_de_volta:{type(e).__name__}")
    con.execute("BEGIN IMMEDIATE")
    con.execute("UPDATE entidades SET status='PAUSADO', status_plataforma='PAUSADO' WHERE plataforma=? AND entidade_id=?",
                (plat, camp_ent))
    _mudar(con, relogio, criacao_id, "criada", "campanha criada pausada")
    alertar(con, relogio, "info", f"Campanha criada PAUSADA: {spec['nome']} ({plat} {camp_ent}). Para ligar, peça 'ativar' no painel")
    con.execute("COMMIT")
    return "criada"


def _falha(con, relogio, criacao_id, e: ErroPlataforma) -> str:
    """Erro da plataforma numa peça: pacote fica 'parcial' (o que foi criado está pausado). Credencial/permissão
    rebaixa a autonomia, como nas outras escritas."""
    con.execute("BEGIN IMMEDIATE")
    _mudar(con, relogio, criacao_id, "parcial", f"{type(e).__name__}: {str(e)[:150]}")
    alertar(con, relogio, "aviso", f"Criação {criacao_id} parou: {type(e).__name__}. Nada foi ligado")
    if isinstance(e, (ErroToken, ErroPermissao)):
        controle.rebaixar(con, relogio, "al3", f"credencial/permissão falhou na criação ({type(e).__name__})",
                          em_transacao=True)
    con.execute("COMMIT")
    return "parcial"
