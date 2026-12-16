"""Painel: ver, aprovar e parar. Não guarda token de plataforma: a parada grava a trava na hora (bloqueia toda
escrita) e deixa um pedido que o núcleo executa em segundos (pausa as campanhas).

Papéis: admin (tudo) · cliente:<id> (só o próprio cliente; aprova se estiver em usuarios_aprovadores; pode parar).
Sessão em cookie assinado (HMAC), CSRF por sessão, senha PBKDF2. Sem dependência além de FastAPI/Jinja2.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from jinja2 import Environment, FileSystemLoader, select_autoescape

from trafego import ciclo, controle, conversoes, criacao, criativos, executor, ia, limites, pesquisa
from trafego.base import (Bloqueado, abrir, cliente_cfg, conferir_cadeia, dir_clientes, dir_dados, gravar_json_atomico,
                          listar_clientes, relogio_padrao)

AQUI = Path(__file__).parent
env = Environment(loader=FileSystemLoader(AQUI / "templates"), autoescape=select_autoescape(["html"]))
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
COOKIE = "japa_sessao"
DURACAO = 12 * 3600
_tentativas: dict[str, list[float]] = {}
# Senha padrão da SIMULAÇÃO (usuários admin e cliente). Pública no README: no modo real ela é recusada no login.
SENHA_DEMO = "simulacao123"


# ------------------------------------------------------------------ segredos e usuários

def _segredo() -> bytes:
    s = os.environ.get("TRAFEGO_SEGREDO_PAINEL")
    if s:
        return s.encode()
    p = dir_dados() / ".segredo_painel"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_hex(32))
        os.chmod(p, 0o600)
    return p.read_text().strip().encode()


def _usuarios() -> dict:
    p = dir_dados() / "usuarios.json"
    return json.loads(p.read_text()) if p.exists() else {}


def hash_senha(senha: str, sal: str | None = None) -> str:
    sal = sal or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal.encode(), 240_000).hex()
    return f"pbkdf2${sal}${h}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, sal, h = guardado.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_senha(senha, sal), guardado)


def _assinar(dados: dict) -> str:
    corpo = base64.urlsafe_b64encode(json.dumps(dados, separators=(",", ":")).encode()).decode()
    mac = hmac.new(_segredo(), corpo.encode(), hashlib.sha256).hexdigest()
    return f"{corpo}.{mac}"


def _ler_sessao(req: Request) -> dict | None:
    v = req.cookies.get(COOKIE)
    if not v or "." not in v:
        return None
    corpo, mac = v.rsplit(".", 1)
    if not hmac.compare_digest(hmac.new(_segredo(), corpo.encode(), hashlib.sha256).hexdigest(), mac):
        return None
    try:
        d = json.loads(base64.urlsafe_b64decode(corpo))
    except ValueError:
        return None
    if d.get("exp", 0) < time.time():
        return None
    u = _usuarios().get(d.get("u"))
    if not u or u.get("papel") != d.get("p"):
        return None
    return d


def _exigir(req: Request) -> dict:
    s = _ler_sessao(req)
    if not s:
        raise HTTPException(401)
    return s


def _pode_ver(s: dict, cliente_id: str) -> bool:
    return s["p"] == "admin" or s["p"] == f"cliente:{cliente_id}"


def _csrf_ok(s: dict, token: str) -> bool:
    return bool(token) and hmac.compare_digest(s.get("csrf", ""), token)


@app.exception_handler(HTTPException)
async def _erro(req: Request, exc: HTTPException):
    if exc.status_code == 401:
        if req.url.path.startswith("/api/"):
            return JSONResponse({"erro": "nao_autenticado"}, 401)
        return RedirectResponse("/login", 303)
    return HTMLResponse(_pagina("erro.html", None, codigo=exc.status_code, detalhe=exc.detail or ""), exc.status_code)


def _pagina(nome: str, s: dict | None, **ctx) -> str:
    simulado = os.environ.get("TRAFEGO_PERMITE_REAL") != "1"
    return env.get_template(nome).render(s=s, simulado=simulado, versao=_versao(), **ctx)


def _versao() -> str:
    p = AQUI.parent / "VERSION"
    return p.read_text().strip() if p.exists() else "?"


def _seg_headers(resp):
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                               "font-src https://fonts.gstatic.com; img-src 'self' data:; form-action 'self'; "
                                               "frame-ancestors 'none'")
    return resp


@app.middleware("http")
async def _cabecalhos(req: Request, call_next):
    return _seg_headers(await call_next(req))


# ------------------------------------------------------------------ login

@app.get("/login", response_class=HTMLResponse)
def login_form(req: Request):
    return _pagina("login.html", None, erro=None)


@app.post("/login")
def login(req: Request, usuario: str = Form(...), senha: str = Form(...)):
    ip = req.headers.get("x-real-ip") or (req.client.host if req.client else "?")
    agora = time.time()
    t = [x for x in _tentativas.get(ip, []) if agora - x < 900]
    if len(t) >= 10:
        return HTMLResponse(_pagina("login.html", None, erro="Muitas tentativas. Espere 15 minutos."), 429)
    u = _usuarios().get(usuario)
    if not u or not conferir_senha(senha, u["hash"]):
        t.append(agora)
        _tentativas[ip] = t
        return HTMLResponse(_pagina("login.html", None, erro="Usuário ou senha não conferem."), 401)
    _tentativas.pop(ip, None)
    if os.environ.get("TRAFEGO_PERMITE_REAL") == "1" and hmac.compare_digest(senha, SENHA_DEMO):
        return HTMLResponse(_pagina("login.html", None, erro="Senha padrão da simulação não vale no modo real. "
                                    "Troque a senha (python3 -m painel.usuarios add <nome>)."), 403)
    sess = {"u": usuario, "p": u["papel"], "csrf": secrets.token_urlsafe(24), "exp": int(agora + DURACAO)}
    r = RedirectResponse("/", 303)
    r.set_cookie(COOKIE, _assinar(sess), max_age=DURACAO, httponly=True, samesite="strict",
                 secure=os.environ.get("TRAFEGO_COOKIE_SEGURO", "1") == "1")
    return r


@app.post("/sair")
def sair(req: Request, csrf: str = Form("")):
    s = _ler_sessao(req)
    if s and not _csrf_ok(s, csrf):
        raise HTTPException(403, "Formulário vencido (CSRF).")
    r = RedirectResponse("/login", 303)
    r.delete_cookie(COOKIE)
    return r


# ------------------------------------------------------------------ leitura

def _resumo_cliente(cid: str, rel) -> dict:
    con = abrir(cid)
    criativos.sincronizar(con, rel, cid)
    cfg = cliente_cfg(cid)
    hoje = rel.hoje().isoformat()
    ontem = (rel.hoje() - dt.timedelta(days=1)).isoformat()
    camps = [dict(r) for r in con.execute("SELECT * FROM entidades WHERE tipo='campanha' ORDER BY plataforma, entidade_id")]
    for c in camps:
        for k, d in (("gasto_hoje", hoje), ("gasto_ontem", ontem)):
            m = con.execute("SELECT gasto_centavos g, conversoes c FROM metricas_dia WHERE plataforma=? AND entidade_id=? AND dia=?",
                            (c["plataforma"], c["entidade_id"], d)).fetchone()
            c[k] = m["g"] if m else 0
            c[k.replace("gasto", "conv")] = m["c"] if m else 0
    try:
        lim, h = limites.carregar(cid)
        exp = limites.exposicao(limites.orcamentos_efetivos(con), lim)
        aprovado = con.execute("SELECT hash FROM limites_aprovados ORDER BY id DESC LIMIT 1").fetchone()
        lim_ok = bool(aprovado) and aprovado["hash"] == h
    except Bloqueado:
        lim, exp, lim_ok = None, None, False
    pend = [dict(r) for r in con.execute(
        "SELECT a.id aid, a.hash_op, a.valida_ate, o.* FROM aprovacoes a JOIN operacoes o ON o.id=a.op_id "
        "WHERE a.decidida_em IS NULL AND o.estado='validada' ORDER BY a.id")]
    ops = [dict(r) for r in con.execute("SELECT * FROM operacoes ORDER BY id DESC LIMIT 40")]
    alertas = [dict(r) for r in con.execute("SELECT * FROM alertas ORDER BY id DESC LIMIT 15")]
    snaps = {r["plataforma"]: dict(r) for r in con.execute(
        "SELECT * FROM snapshots WHERE id IN (SELECT MAX(id) FROM snapshots GROUP BY plataforma)")}
    shadow = [dict(r) for r in con.execute("SELECT s.*, o.verbo, o.entidade_id, o.plataforma, o.justificativa FROM shadow s "
                                           "JOIN operacoes o ON o.id=s.op_id ORDER BY s.id DESC LIMIT 20")]
    r = {"id": cid, "cfg": cfg, "modo": controle.modo(con), "trava": controle.travado(con), "camps": camps,
         "ativas": sum(1 for c in camps if c["status"] == "ATIVO"), "lim": lim, "lim_ok": lim_ok, "exp": exp,
         "pend": pend, "ops": ops, "alertas": alertas, "snaps": snaps, "shadow": shadow,
         "gasto_hoje": sum(c["gasto_hoje"] for c in camps), "gasto_ontem": sum(c["gasto_ontem"] for c in camps),
         "conv_ontem": sum(c["conv_ontem"] for c in camps),
         "rec": conversoes.ultimos_dias(con, rel, cfg.get("margem_pct")),
         "pagina": con.execute("SELECT * FROM paginas ORDER BY id DESC LIMIT 1").fetchone(),
         "criat": criativos.listar(con, rel),
         "pesq": pesquisa.painel(con, rel, lim) if "google" in cfg.get("plataformas", {}) else None,
         "conteudo": ia.ler_conteudo(dir_clientes() / cid)}
    r.update(_criacoes(con, cid, cfg, lim, exp))
    abertas = {(o["plataforma"], o["entidade_id"]) for o in con.execute(
        "SELECT plataforma, entidade_id FROM operacoes WHERE verbo='ativar' AND estado IN "
        "('proposta','validada','aprovada','reservada','enviada','incerta')")}
    for c in camps:
        c["ativar_pendente"] = (c["plataforma"], c["entidade_id"]) in abertas
    con.close()
    return r


def _criacoes(con, cid: str, cfg: dict, lim, exp) -> dict:
    """Pacotes de criação (contrato v1.2) e especificações em criar/ ainda sem pedido."""
    lista = []
    for row in con.execute("SELECT * FROM criacoes ORDER BY id DESC LIMIT 20"):
        c = dict(row)
        c["spec"] = json.loads(c["spec_json"])
        c["passos"] = con.execute("SELECT COUNT(*) n FROM criacao_passos WHERE criacao_id=?", (c["id"],)).fetchone()["n"]
        if lim and exp is not None:  # quanto o pior caso do dia ficaria se esta campanha fosse ativada
            fator = lim["fator_estouro"].get(c["plataforma"], 2.0)
            c["se_ativar"] = exp["total"] + -(-c["orcamento_centavos"] * int(fator * 100) // 100)
            c["teto"] = lim["teto_diario_centavos"]
        lista.append(c)
    pedidas = {c["slug"] + ":" + c["spec_hash"] for c in lista}
    soltas = []
    d = dir_clientes() / cid / "criar"
    if d.exists():
        for f in sorted(d.glob("*.json")):
            try:
                spec = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                soltas.append({"slug": f.stem, "erros": ["JSON inválido"], "spec": {}})
                continue
            if f"{f.stem}:{criacao.hash_spec(spec)}" in pedidas:
                continue
            erros = (criacao.validar_spec(spec, cfg, lim) or criativos.conferir_uso(con, cid, spec)) if lim else ["limites não aprovados"]
            soltas.append({"slug": f.stem, "erros": erros, "spec": spec})
    return {"criacoes": lista, "specs_soltas": soltas}


@app.get("/", response_class=HTMLResponse)
def inicio(req: Request):
    s = _exigir(req)
    if s["p"].startswith("cliente:"):
        return RedirectResponse(f"/clientes/{s['p'].split(':', 1)[1]}", 303)
    rel = relogio_padrao()
    clientes = [_resumo_cliente(c, rel) for c in listar_clientes()]
    return _pagina("inicio.html", s, clientes=clientes, agora=rel.agora(), global_=controle.trava_global(),
                   pulso=_ultimo_pulso())


@app.get("/clientes/{cid}", response_class=HTMLResponse)
def cliente(req: Request, cid: str, msg: str = ""):
    s = _exigir(req)
    if cid not in listar_clientes() or not _pode_ver(s, cid):
        raise HTTPException(403, "Sem acesso a este cliente.")
    rel = relogio_padrao()
    return _pagina("cliente.html", s, c=_resumo_cliente(cid, rel), agora=rel.agora(), msg=msg,
                   pode_aprovar=s["u"] in cliente_cfg(cid).get("usuarios_aprovadores", []) or s["p"] == "admin")


@app.get("/clientes/{cid}/relatorio", response_class=HTMLResponse)
def relatorio(req: Request, cid: str):
    s = _exigir(req)
    if cid not in listar_clientes() or not _pode_ver(s, cid):
        raise HTTPException(403, "Sem acesso a este cliente.")
    md = ciclo.relatorio(cid, relogio_padrao())
    return _pagina("relatorio.html", s, cid=cid, md=md)


@app.get("/clientes/{cid}/criativos/{crid}")
def ver_criativo(req: Request, cid: str, crid: int):
    s = _exigir(req)
    if cid not in listar_clientes() or not _pode_ver(s, cid):
        raise HTTPException(403, "Sem acesso a este cliente.")
    con = abrir(cid)
    c = con.execute("SELECT arquivo FROM criativos WHERE id=?", (crid,)).fetchone()
    con.close()
    if not c or not c["arquivo"]:
        raise HTTPException(404, "Imagem não encontrada.")
    try:
        p = criativos.caminho(cid, c["arquivo"])
    except Bloqueado:
        raise HTTPException(404, "Imagem não encontrada.") from None
    if not p.is_file():
        raise HTTPException(404, "Imagem não encontrada.")
    return Response(p.read_bytes(), media_type="image/png" if p.suffix == ".png" else "image/jpeg", headers={"Cache-Control": "private, no-cache"})


@app.get("/operacao", response_class=HTMLResponse)
def operacao(req: Request):
    s = _exigir(req)
    if s["p"] != "admin":
        raise HTTPException(403, "Só administrador.")
    linhas = []
    for c in listar_clientes():
        con = abrir(c)
        ok, n, _ = conferir_cadeia(con)
        est = dict(con.execute("SELECT estado, COUNT(*) FROM operacoes GROUP BY estado").fetchall())
        linhas.append({"id": c, "cadeia": ok, "aud": n, "estados": est,
                       "snaps": [dict(r) for r in con.execute(
                           "SELECT * FROM snapshots WHERE id IN (SELECT MAX(id) FROM snapshots GROUP BY plataforma)")]})
        con.close()
    pulsos = _pulsos(48)
    return _pagina("operacao.html", s, linhas=linhas, pulso=_ultimo_pulso(), pulsos=pulsos,
                   ia_motor=os.environ.get("TRAFEGO_IA_MOTOR", "simulado"))


def _pulsos(horas: int) -> dict:
    p = dir_dados() / "pulso.jsonl"
    if not p.exists():
        return {"total": 0, "ok": 0}
    agora = time.time()
    xs = [json.loads(l) for l in p.read_text().splitlines()[-3000:] if l.strip()]
    xs = [x for x in xs if agora - x["t"] < horas * 3600 and not x.get("inicio")]
    return {"total": len(xs), "ok": sum(1 for x in xs if x.get("ok"))}


def _ultimo_pulso() -> dict | None:
    p = dir_dados() / "pulso.jsonl"
    if not p.exists():
        return None
    try:
        ult = json.loads(p.read_text().splitlines()[-1])
        ult["ha_s"] = int(time.time() - ult["t"])
        return ult
    except (IndexError, ValueError):
        return None


@app.get("/saude")
def saude():
    p = _ultimo_pulso()
    return {"ok": True, "pulso_ha_s": p["ha_s"] if p else None, "clientes": len(listar_clientes())}


# ------------------------------------------------------------------ ações

def _acao(req: Request, cid: str, csrf: str) -> dict:
    s = _exigir(req)
    if cid not in listar_clientes() or not _pode_ver(s, cid):
        raise HTTPException(403, "Sem acesso a este cliente.")
    if not _csrf_ok(s, csrf):
        raise HTTPException(403, "Formulário vencido (CSRF). Recarregue a página.")
    return s


def _volta(cid, msg):
    from urllib.parse import quote
    return RedirectResponse(f"/clientes/{cid}?msg={quote(msg)}", 303)


@app.post("/clientes/{cid}/aprovacoes/{aid}")
def decidir(req: Request, cid: str, aid: int, csrf: str = Form(""), hash_op: str = Form(""), decisao: str = Form("")):
    s = _acao(req, cid, csrf)
    permitidos = cliente_cfg(cid).get("usuarios_aprovadores", [])
    if s["p"] == "admin" and s["u"] not in permitidos:
        permitidos = permitidos + [s["u"]]
    con = abrir(cid)
    try:
        st = executor.decidir(con, relogio_padrao(), aid, hash_op, s["u"], "painel", decisao, permitidos)
        msg = f"Operação {st}." + (" O núcleo executa no próximo ciclo." if st == "aprovada" else "")
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    _pedido("executar", cid, s["u"])
    return _volta(cid, msg)


def _permitidos(s: dict, cid: str) -> list[str]:
    permitidos = cliente_cfg(cid).get("usuarios_aprovadores", [])
    if s["p"] == "admin" and s["u"] not in permitidos:
        permitidos = permitidos + [s["u"]]
    return permitidos


@app.post("/clientes/{cid}/criar/{slug}")
def pedir_criacao(req: Request, cid: str, slug: str, csrf: str = Form("")):
    s = _acao(req, cid, csrf)
    if s["u"] not in _permitidos(s, cid):
        raise HTTPException(403, "Só quem aprova pode pedir a criação.")
    con = abrir(cid)
    try:
        r = criacao.preparar(con, relogio_padrao(), cid, slug, "humano")
        msg = ("Especificação com problemas: " + "; ".join(r["erros"])[:300]) if r["estado"] == "invalida" else \
            f"Campanha pronta para aprovar (pedido {r['criacao']})."
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    return _volta(cid, msg)


@app.post("/clientes/{cid}/criacoes/{crid}")
def decidir_criacao(req: Request, cid: str, crid: int, csrf: str = Form(""), hash_spec: str = Form(""),
                    decisao: str = Form("")):
    s = _acao(req, cid, csrf)
    con = abrir(cid)
    try:
        st = criacao.decidir(con, relogio_padrao(), crid, hash_spec, s["u"], "painel", decisao, _permitidos(s, cid))
        msg = f"Criação {st}." + (" O núcleo cria a campanha PAUSADA no próximo ciclo." if st == "aprovada" else "")
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    _pedido("executar", cid, s["u"])
    return _volta(cid, msg)


@app.post("/clientes/{cid}/criativos")
def pedir_criativo(req: Request, cid: str, csrf: str = Form(""), nome: str = Form(""), pedido: str = Form(""), formato: str = Form("quadrado")):
    s = _acao(req, cid, csrf)
    con = abrir(cid)
    try:
        r = criativos.pedir(con, relogio_padrao(), cliente_cfg(cid), nome.strip().lower().replace(" ", "-"), pedido, formato, s["u"])
        msg = f"Pedido anotado: {r['slug']} versão {r['versao']}. A imagem aparece aqui quando for gerada."
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    return _volta(cid, msg)


@app.post("/clientes/{cid}/criativos/{crid}")
def decidir_criativo(req: Request, cid: str, crid: int, csrf: str = Form(""), sha: str = Form(""), decisao: str = Form("")):
    s = _acao(req, cid, csrf)
    con = abrir(cid)
    try:
        msg = f"Imagem {criativos.decidir(con, relogio_padrao(), cid, crid, sha, s['u'], decisao, _permitidos(s, cid))}."
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    return _volta(cid, msg)


@app.post("/clientes/{cid}/ajustes/{aid}")
def decidir_ajuste(req: Request, cid: str, aid: int, csrf: str = Form(""), hash_ajuste: str = Form(""), decisao: str = Form("")):
    s = _acao(req, cid, csrf)
    con = abrir(cid)
    try:
        st = pesquisa.decidir(con, relogio_padrao(), aid, hash_ajuste, s["u"], "painel", decisao, _permitidos(s, cid))
        msg = f"Ajuste {st}." + (" O núcleo aplica no próximo ciclo e confere na plataforma." if st == "aprovada" else "")
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    _pedido("executar", cid, s["u"])
    return _volta(cid, msg)


@app.post("/clientes/{cid}/criacoes/{crid}/continuar")
def continuar_criacao(req: Request, cid: str, crid: int, csrf: str = Form("")):
    s = _acao(req, cid, csrf)
    con = abrir(cid)
    try:
        criacao.continuar(con, relogio_padrao(), crid, s["u"], _permitidos(s, cid))
        msg = "Criação retomada: as peças já criadas são reaproveitadas, nada é duplicado."
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    _pedido("executar", cid, s["u"])
    return _volta(cid, msg)


@app.post("/clientes/{cid}/ativar/{plataforma}/{entidade}")
def pedir_ativar(req: Request, cid: str, plataforma: str, entidade: str, csrf: str = Form("")):
    """Cria o pedido 'ativar' de uma campanha pausada. Ele passa pelo teto e espera o clique em 'Aprovar'."""
    s = _acao(req, cid, csrf)
    if s["u"] not in _permitidos(s, cid):
        raise HTTPException(403, "Só quem aprova pode pedir para ativar.")
    con = abrir(cid)
    try:
        r = executor.propor(con, relogio_padrao(), cid, plataforma, entidade, "ativar", None, "humano",
                            f"pedido pelo painel ({s['u']})")
        msg = ("Pedido de ativação criado: confira o impacto e aprove em 'Esperando sua decisão'."
               if r["estado"] != "rejeitada" else f"Ativação recusada pelas regras: {r['motivo']}")
    except Bloqueado as b:
        msg = f"Não foi possível: {b.motivo}"
    finally:
        con.close()
    return _volta(cid, msg)


def _pedido(tipo: str, cid: str, por: str, motivo: str = "") -> None:
    d = dir_dados() / "pedidos"
    d.mkdir(parents=True, exist_ok=True)
    gravar_json_atomico(d / f"{tipo}-{cid}-{int(time.time() * 1000)}.json",
                        {"tipo": tipo, "cliente": cid, "por": por, "motivo": motivo, "t": time.time()})


@app.post("/clientes/{cid}/parar")
def parar(req: Request, cid: str, csrf: str = Form(""), motivo: str = Form("parada pelo painel")):
    s = _acao(req, cid, csrf)
    con = abrir(cid)
    if not controle.travado(con):
        controle.travar(con, relogio_padrao(), motivo[:200] or "parada pelo painel", s["u"])
    con.close()
    _pedido("parar", cid, s["u"], motivo[:200])
    return _volta(cid, "PARADO. Nenhuma escrita sai mais; o núcleo está pausando as campanhas agora.")


@app.post("/parar-tudo")
def parar_tudo(req: Request, csrf: str = Form(""), motivo: str = Form("parar tudo pelo painel")):
    s = _exigir(req)
    if s["p"] != "admin":
        raise HTTPException(403, "Só administrador.")
    if not _csrf_ok(s, csrf):
        raise HTTPException(403, "Formulário vencido (CSRF).")
    rel = relogio_padrao()
    controle.travar_global(rel, motivo[:200], s["u"])
    for c in listar_clientes():
        con = abrir(c)
        if not controle.travado(con) or controle.trava_global():
            controle.travar(con, rel, motivo[:200], s["u"])
        con.close()
        _pedido("parar", c, s["u"], motivo[:200])
    return RedirectResponse("/?msg=PARADO", 303)


@app.post("/clientes/{cid}/retomar")
def retomar(req: Request, cid: str, csrf: str = Form(""), confirmacao: str = Form("")):
    s = _acao(req, cid, csrf)
    admins = [u for u, d in _usuarios().items() if d.get("papel") == "admin"]
    try:
        controle.retomar(abrir(cid), relogio_padrao(), cid, s["u"], confirmacao.strip(), admins)
        msg = "Retomado. As campanhas continuam pausadas: reativar passa por aprovação."
    except Bloqueado as b:
        msg = f"Não retomado: {b.motivo}"
    return _volta(cid, msg)


@app.post("/retomar-tudo")
def retomar_tudo(req: Request, csrf: str = Form(""), confirmacao: str = Form("")):
    s = _exigir(req)
    if not _csrf_ok(s, csrf):
        raise HTTPException(403, "Formulário vencido (CSRF).")
    admins = [u for u, d in _usuarios().items() if d.get("papel") == "admin"]
    try:
        controle.retomar_global(relogio_padrao(), s["u"], confirmacao.strip(), admins)
        return RedirectResponse("/?msg=Trava+global+removida", 303)
    except Bloqueado as b:
        return RedirectResponse(f"/?msg={b.motivo}", 303)


@app.post("/clientes/{cid}/modo")
def mudar_modo(req: Request, cid: str, csrf: str = Form(""), nivel: str = Form(""), confirmacao: str = Form("")):
    s = _acao(req, cid, csrf)
    if s["p"] != "admin":
        raise HTTPException(403, "Só administrador muda a autonomia.")
    if confirmacao.strip() != f"{nivel.upper()} {cid}":
        return _volta(cid, f"Digite exatamente: {nivel.upper()} {cid}")
    try:
        controle.definir_modo(abrir(cid), relogio_padrao(), nivel, s["u"], "painel")
        msg = f"Autonomia agora: {nivel.upper()}"
    except Bloqueado as b:
        msg = f"Não mudou: {b.motivo}"
    return _volta(cid, msg)


@app.post("/clientes/{cid}/liberar/{plataforma}/{entidade}")
def liberar(req: Request, cid: str, plataforma: str, entidade: str, csrf: str = Form("")):
    s = _acao(req, cid, csrf)
    if s["p"] != "admin":
        raise HTTPException(403, "Só administrador.")
    con = abrir(cid)
    rel = relogio_padrao()
    from trafego.base import auditar
    con.execute("BEGIN IMMEDIATE")
    con.execute("UPDATE entidades SET congelada=0 WHERE plataforma=? AND entidade_id=?", (plataforma, entidade))
    auditar(con, rel, "liberada", {"plataforma": plataforma, "entidade": entidade, "por": s["u"]})
    con.execute("COMMIT")
    con.close()
    return _volta(cid, f"{entidade} liberada. A próxima coleta usa o valor atual como referência.")


def fmt_real(c):
    if c is None:
        return "—"
    c = int(c)
    sinal = "-" if c < 0 else ""
    c = abs(c)
    return f"{sinal}R$ {c // 100:,}".replace(",", ".") + f",{c % 100:02d}"


env.filters["real"] = fmt_real
env.filters["roas"] = ciclo._x
env.filters["num"] = ciclo._n
env.filters["md"] = lambda t: html.escape(t)
