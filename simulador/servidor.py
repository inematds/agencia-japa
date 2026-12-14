#!/usr/bin/env python3
"""Simulador HTTP (Meta, Google Ads, Telegram falso) da agencia-japa.

Implementa o contrato congelado em simulador/contrato/ (CONTROLE.md, meta/, google/).
Somente biblioteca padrao. Nada e real: todo ID comeca com SIM-.

Uso:
    python3 -m simulador.servidor --porta 8701 --semente 42 [--estado arq.json] [--host 127.0.0.1]

Decisoes onde o contrato deixa margem estao comentadas junto do codigo e no
resumo entregue ao fim da tarefa.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import re
import socket
import tempfile
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlencode, urlparse

FUSO = timezone(timedelta(hours=-3))  # America/Sao_Paulo (sem horario de verao em dez/2026)
INICIO = datetime(2026, 12, 1, 0, 0, 0, tzinfo=FUSO)
FATOR_ESTOURO = {"meta": 1.75, "google": 2.0}
CLIENTES_PADRAO = ["SIM-A", "SIM-B"]
LIMITE_CHAMADAS_LOG = 20000

CENARIOS_VALIDOS = {
    "token-expirado", "anuncio-rejeitado", "conversao-atrasada", "estouro-diario",
    "limite-frequencia", "timeout-pos-escrita", "deriva", "dados-velhos",
    "gasto-diminuiu", "pausa-lenta", "erro-500", "paginacao-longa",
}
# Cenarios com contador "n" de chamadas e o padrao quando n nao vem.
N_PADRAO = {"limite-frequencia": 3, "timeout-pos-escrita": 1, "erro-500": 2}

# Consultas nomeadas do Google (copia do contrato; {x} vira grupo de captura).
CONSULTAS_GOOGLE = {
    "campanhas": "SELECT campaign.id, campaign.name, campaign.status, campaign.campaign_budget, "
                 "campaign_budget.amount_micros FROM campaign WHERE campaign.status != 'REMOVED'",
    "metricas_dia": "SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, "
                    "metrics.clicks, metrics.conversions FROM campaign WHERE segments.date BETWEEN "
                    "'{since}' AND '{until}'",
    "campanha_uma": "SELECT campaign.id, campaign.status, campaign.campaign_budget, "
                    "campaign_budget.amount_micros FROM campaign WHERE campaign.id = {campanha_id}",
}


def _norm(texto: str) -> str:
    return " ".join(texto.split()).rstrip(";").strip().lower()


def _compilar_consulta(modelo: str) -> re.Pattern:
    esc = re.escape(_norm(modelo))
    esc = esc.replace(re.escape("{since}"), r"(?P<since>\d{4}-\d{2}-\d{2})")
    esc = esc.replace(re.escape("{until}"), r"(?P<until>\d{4}-\d{2}-\d{2})")
    esc = esc.replace(re.escape("{campanha_id}"), r"(?P<campanha_id>\d+)")
    return re.compile(esc)


CONSULTAS_RE = {nome: _compilar_consulta(m) for nome, m in CONSULTAS_GOOGLE.items()}


# ---------------------------------------------------------------- utilidades

def rng(*partes) -> random.Random:
    """Gerador proprio por entidade/dia/hora. Semente textual: deterministica entre processos."""
    return random.Random("|".join(str(p) for p in partes))


def sufixo(cliente: str) -> str:
    return cliente[4:] if cliente.upper().startswith("SIM-") else cliente


def cod(n: int) -> str:
    return base64.urlsafe_b64encode(f"SIM:{n}".encode()).decode()


def decod(texto: str | None) -> int:
    if not texto:
        return 0
    try:
        bruto = base64.urlsafe_b64decode(texto.encode()).decode()
        if not bruto.startswith("SIM:"):
            raise ValueError
        n = int(bruto[4:])
        if n < 0:
            raise ValueError
        return n
    except Exception:
        raise ValueError("cursor invalido")


def iso_utc(hora_abs: int) -> str:
    return (INICIO + timedelta(hours=hora_abs)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


class Resposta:
    def __init__(self, status=200, corpo=None, cabecalhos=None, fechar=False):
        self.status = status
        self.corpo = corpo
        self.cabecalhos = cabecalhos or {}
        self.fechar = fechar  # fecha a conexao sem responder (timeout-pos-escrita)


class Erro(Exception):
    def __init__(self, resposta: Resposta):
        super().__init__(resposta.status)
        self.resposta = resposta


def criar_mundo(semente: int, clientes: list[str]) -> dict:
    m = {
        "semente": semente, "horas": 0, "ordem": list(clientes), "clientes": {},
        "gasto": {}, "cenarios": [], "prox_cenario": 1, "chamadas": [], "seq": 0, "ops": {},
        "pausas": {}, "reducao": {"meta": False, "google": False},
        "telegram": {"enviadas": [], "fila": [], "prox_msg": 1, "prox_upd": 1},
    }
    for i, cli in enumerate(clientes):
        s = sufixo(cli)
        r_meta = rng(semente, cli, "meta")
        mcamps, mads = [], []
        for n, orc in enumerate((10000, 15000), 1):
            cid = f"SIM-MC-{s}-{n}"
            mcamps.append({"id": cid, "name": f"SIMULADO Campanha {n}", "status": "ACTIVE",
                           "orcamento_centavos": orc, "objective": "OUTCOME_SALES", "updated_hora": 0})
            for k in range(1, 4):
                num = (n - 1) * 3 + k
                aid = f"SIM-MA-{s}-{num}"
                mads.append({"id": aid, "name": f"SIMULADO Anúncio {num}", "campaign_id": cid,
                             "adset_id": f"SIM-MS-{s}-{n}", "status": "ACTIVE",
                             "peso": round(r_meta.uniform(0.5, 1.5), 4),
                             "ctr": round(r_meta.uniform(0.003, 0.025), 5),
                             "cpa": round(r_meta.uniform(15, 150), 2), "updated_hora": 0})
        r_g = rng(semente, cli, "google")
        gcamps = []
        for n, reais in enumerate((50, 80), 1):
            gcamps.append({"id": str(1001 + 100 * i + n - 1), "name": f"SIMULADO Pesquisa {n}",
                           "status": "ENABLED", "budget_id": str(2001 + 100 * i + n - 1),
                           "orcamento_micros": reais * 1_000_000,
                           "ctr": round(r_g.uniform(0.003, 0.025), 5),
                           "cpa": round(r_g.uniform(15, 150), 2)})
        m["clientes"][cli] = {
            "meta": {"conta": f"act_SIM-META-{s}1", "nome": f"SIMULADO Conta {s}",
                     "campanhas": mcamps, "anuncios": mads},
            "google": {"conta": f"SIM-G-{s}1", "campanhas": gcamps},
        }
    return m


# ---------------------------------------------------------------- o mundo

class Mundo:
    def __init__(self, semente: int, estado: str | None = None, clientes=None):
        self.lock = threading.RLock()
        self.caminho_estado = estado
        if estado and os.path.exists(estado):
            with open(estado, encoding="utf-8") as f:
                self.m = json.load(f)
        else:
            self.m = criar_mundo(semente, clientes or CLIENTES_PADRAO)
            self.salvar()

    # -- persistencia (gravacao atomica: tmp + os.replace)
    def salvar(self):
        if not self.caminho_estado:
            return
        pasta = os.path.dirname(os.path.abspath(self.caminho_estado))
        fd, tmp = tempfile.mkstemp(prefix=".sim-", suffix=".tmp", dir=pasta)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.m, f, ensure_ascii=False)
            os.replace(tmp, self.caminho_estado)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    # -- tempo
    def agora(self) -> datetime:
        return INICIO + timedelta(hours=self.m["horas"])

    @staticmethod
    def dia_da_hora(h: int) -> str:
        return (INICIO + timedelta(hours=h)).date().isoformat()

    def hoje(self) -> str:
        return self.agora().date().isoformat()

    # -- busca de entidades
    def meta_camp(self, oid):
        for cli, c in self.m["clientes"].items():
            for x in c["meta"]["campanhas"]:
                if x["id"] == oid:
                    return cli, x
        return None, None

    def meta_ad(self, oid):
        for cli, c in self.m["clientes"].items():
            for x in c["meta"]["anuncios"]:
                if x["id"] == oid:
                    return cli, x
        return None, None

    def google_camp(self, oid):
        """Acha por id de campanha OU de orcamento (orcamento e 1:1 com a campanha)."""
        oid = str(oid)
        for cli, c in self.m["clientes"].items():
            for x in c["google"]["campanhas"]:
                if x["id"] == oid or x["budget_id"] == oid:
                    return cli, x
        return None, None

    def dono_conta(self, plat, conta):
        for cli, c in self.m["clientes"].items():
            if c[plat]["conta"] == conta:
                return cli
        return None

    @staticmethod
    def centavos(ent) -> int:
        if "orcamento_centavos" in ent:
            return ent["orcamento_centavos"]
        return ent["orcamento_micros"] // 10000

    # -- cenarios
    def cens(self, nome, plat=None):
        out = []
        for c in self.m["cenarios"]:
            if c["nome"] != nome:
                continue
            p = c["cfg"].get("plataforma")
            if plat is None or not p or p == plat:
                out.append(c)
        return out

    def consumir(self, nome, plat):
        for c in self.cens(nome, plat):
            if c.get("restante") is None:
                continue
            c["restante"] -= 1
            if c["restante"] <= 0:
                self.m["cenarios"].remove(c)
            return True
        return False

    def rejeitado(self, oid):
        return any(c["cfg"].get("objeto_id") == oid for c in self.cens("anuncio-rejeitado"))

    # -- geracao de gasto
    def _gasto_dia(self, eid, dia) -> float:
        return self.m["gasto"].get(eid, {}).get(dia, 0.0)

    def _add_gasto(self, eid, dia, v):
        d = self.m["gasto"].setdefault(eid, {})
        d[dia] = round(d.get(dia, 0.0) + v, 6)

    def _mult(self, ent, ativo, h) -> float:
        """1 = gasta normal; 0.3 = gasto residual da pausa-lenta; 0 = nao gasta."""
        if ent["status"] == ativo:
            return 1.0
        cen = self.cens("pausa-lenta")
        if cen:
            ph = self.m["pausas"].get(ent["id"])
            horas = max(float(c["cfg"].get("horas", 2)) for c in cen)
            if ph is not None and h < ph + horas:
                return 0.3
        return 0.0

    def avancar(self, n: int):
        m = self.m
        h0 = m["horas"]
        for h in range(h0, h0 + n):
            dia = self.dia_da_hora(h)
            for cli, c in m["clientes"].items():
                for camp in c["meta"]["campanhas"]:
                    mult = self._mult(camp, "ACTIVE", h)
                    if mult <= 0:
                        continue
                    orc = camp["orcamento_centavos"] / 100.0
                    g = orc / 24 * rng(m["semente"], camp["id"], h).uniform(0.8, 1.2) * mult
                    ads = [a for a in c["meta"]["anuncios"] if a["campaign_id"] == camp["id"]
                           and a["status"] == "ACTIVE" and not self.rejeitado(a["id"])]
                    if not ads:
                        continue
                    ja = sum(self._gasto_dia(a["id"], dia)
                             for a in c["meta"]["anuncios"] if a["campaign_id"] == camp["id"])
                    g = min(g, max(0.0, orc * FATOR_ESTOURO["meta"] - ja))
                    soma = sum(a["peso"] for a in ads)
                    for a in ads:
                        self._add_gasto(a["id"], dia, g * a["peso"] / soma)
                for camp in c["google"]["campanhas"]:
                    mult = self._mult(camp, "ENABLED", h)
                    if mult <= 0:
                        continue
                    orc = self.centavos(camp) / 100.0
                    g = orc / 24 * rng(m["semente"], camp["id"], h).uniform(0.8, 1.2) * mult
                    g = min(g, max(0.0, orc * FATOR_ESTOURO["google"] - self._gasto_dia(camp["id"], dia)))
                    self._add_gasto(camp["id"], dia, g)
        m["horas"] = h0 + n
        if n > 0:
            self._aplicar_estouros(self.dia_da_hora(h0 + n - 1))

    def _aplicar_estouros(self, dia):
        """estouro-diario: o gasto do ultimo dia gerado da campanha-alvo vira orcamento x fator,
        limitado ao teto fator_estouro da plataforma."""
        for cen in self.cens("estouro-diario"):
            oid = str(cen["cfg"].get("objeto_id", ""))
            fator = float(cen["cfg"].get("fator", 1.9))
            cli, camp = self.meta_camp(oid)
            if camp is not None:
                if camp["status"] != "ACTIVE":
                    continue
                alvo = min(camp["orcamento_centavos"] / 100.0 * fator,
                           camp["orcamento_centavos"] / 100.0 * FATOR_ESTOURO["meta"])
                todos = [a for a in self.m["clientes"][cli]["meta"]["anuncios"] if a["campaign_id"] == oid]
                ativos = [a for a in todos if a["status"] == "ACTIVE" and not self.rejeitado(a["id"])]
                if not ativos:
                    continue
                fora = sum(self._gasto_dia(a["id"], dia) for a in todos if a not in ativos)
                resto = max(0.0, alvo - fora)
                soma = sum(a["peso"] for a in ativos)
                for a in ativos:
                    self.m["gasto"].setdefault(a["id"], {})[dia] = round(resto * a["peso"] / soma, 6)
                continue
            cli, camp = self.google_camp(oid)
            if camp is not None and camp["status"] == "ENABLED":
                orc = self.centavos(camp) / 100.0
                self.m["gasto"].setdefault(camp["id"], {})[dia] = round(min(orc * fator, orc * FATOR_ESTOURO["google"]), 6)

    # -- metricas derivadas do gasto (por dia)
    def _dist(self):
        return (0.1, 0.5, 0.4) if self.cens("conversao-atrasada") else (0.6, 0.3, 0.1)

    def _share(self, dia: str) -> float:
        atraso = (date.fromisoformat(self.hoje()) - date.fromisoformat(dia)).days
        if atraso < 0:
            return 0.0
        return min(1.0, round(sum(self._dist()[:atraso + 1]), 6))

    def _metricas(self, eid, dia, ctr, cpa, inteiro: bool):
        gasto = self._gasto_dia(eid, dia)
        r = rng(self.m["semente"], eid, dia)
        imp = int(gasto * r.uniform(60, 120))
        clicks = int(imp * ctr)
        origem = gasto / cpa
        if inteiro:
            origem = int(origem + r.random())
            conv = int(origem * self._share(dia) + 1e-9)
        else:
            conv = round(origem * self._share(dia), 4)
        idx = (date.fromisoformat(dia) - INICIO.date()).days
        return {"gasto": gasto, "imp": imp, "clicks": clicks, "conv": conv,
                "freq": round(1.2 + 0.05 * idx, 2)}

    # -- erros
    def uso_meta(self, conta, call=5, regain=0):
        return json.dumps({conta or "SIM": [{"type": "ads_management", "call_count": call,
                                              "total_cputime": 3, "total_time": 4,
                                              "estimated_time_to_regain_access": regain}]})

    def erro(self, plat, nome, conta=None, msg=None) -> Resposta:
        if plat == "meta":
            tab = {
                "token-expirado": (400, {"message": "Error validating access token: Session has expired.",
                                         "type": "OAuthException", "code": 190, "error_subcode": 463}),
                "sem-permissao": (400, {"message": "(#200) Ad account owner has NOT grant ads_management or ads_read permission",
                                        "type": "OAuthException", "code": 200}),
                "limite-frequencia": (400, {"message": "(#80004) There have been too many calls to this ad-account.",
                                            "type": "OAuthException", "code": 80004, "error_subcode": 2446079}),
                "parametro-invalido": (400, {"message": msg or "(#100) Invalid parameter",
                                             "type": "OAuthException", "code": 100}),
                "erro-500": (500, {"message": "An unknown error occurred", "type": "OAuthException",
                                   "code": 1, "is_transient": True}),
            }
            st, corpo = tab[nome]
            corpo = dict(corpo, fbtrace_id="SIM")
            cab = {}
            if nome == "limite-frequencia":
                cab["X-Business-Use-Case-Usage"] = self.uso_meta(conta, 100, 5)
            return Resposta(st, {"error": corpo}, cab)
        det = lambda tipo, chave, valor, texto: [{
            "@type": "type.googleapis.com/google.ads.googleads.v22.errors.GoogleAdsFailure",
            "errors": [{"errorCode": {tipo: valor}, "message": texto}]}]
        tab = {
            "token-expirado": (401, {"code": 401, "message": "Request had invalid authentication credentials.",
                                     "status": "UNAUTHENTICATED"}),
            "sem-permissao": (403, {"code": 403, "message": "The caller does not have permission",
                                    "status": "PERMISSION_DENIED",
                                    "details": det("authorizationError", 0, "USER_PERMISSION_DENIED",
                                                   "User doesn't have permission to access customer.")}),
            "limite-frequencia": (429, {"code": 429, "message": "Resource has been exhausted (e.g. check quota).",
                                        "status": "RESOURCE_EXHAUSTED",
                                        "details": det("quotaError", 0, "RESOURCE_EXHAUSTED",
                                                       "Too many requests. Retry in 30 seconds.")}),
            "parametro-invalido": (400, {"code": 400, "message": msg or "Request contains an invalid argument.",
                                         "status": "INVALID_ARGUMENT"}),
            "erro-500": (500, {"code": 500, "message": "Internal error encountered.", "status": "INTERNAL"}),
        }
        st, corpo = tab[nome]
        return Resposta(st, {"error": corpo})

    # ------------------------------------------------------------ roteamento
    def processar(self, metodo, caminho, qs, corpo, hdrs, host) -> Resposta:
        with self.lock:
            try:
                return self._rotear(metodo, caminho, qs, corpo, hdrs, host)
            except Erro as e:
                return e.resposta

    @staticmethod
    def _corpo(corpo: bytes, hdrs) -> dict:
        if not corpo or not corpo.strip():
            return {}
        tipo = (hdrs.get("content-type") or "").lower()
        txt = corpo.decode("utf-8", "replace")
        if "json" in tipo or txt.lstrip().startswith(("{", "[")):
            try:
                d = json.loads(txt)
            except ValueError:
                raise ValueError("JSON invalido")
            if not isinstance(d, dict):
                raise ValueError("corpo deve ser objeto")
            return d
        return dict(parse_qsl(txt, keep_blank_values=True))

    def _rotear(self, metodo, caminho, qs, corpo, hdrs, host) -> Resposta:
        partes = [unquote(p) for p in caminho.split("/") if p]
        q = dict(parse_qsl(qs, keep_blank_values=True))
        if not partes:
            return Resposta(404, {"erro": "rota inexistente"})
        raiz = partes[0]
        try:
            dados = self._corpo(corpo, hdrs) if metodo in ("POST", "PUT", "DELETE") else {}
        except ValueError as e:
            if raiz in ("meta", "google"):
                return self.erro(raiz, "parametro-invalido", msg=str(e))
            return Resposta(400, {"erro": str(e)})
        if raiz.startswith("__"):
            return self._controle(metodo, raiz, q, dados)
        if raiz == "telegram":
            return self._telegram(metodo, partes, {**q, **dados})
        if raiz in ("meta", "google"):
            return self._plataforma(raiz, metodo, partes, caminho, qs, q, dados, hdrs, host)
        return Resposta(404, {"erro": "rota inexistente"})

    # ------------------------------------------------------------ plataformas
    def _plataforma(self, plat, metodo, partes, caminho, qs, q, dados, hdrs, host):
        escrita = metodo == "POST" and not (plat == "google" and caminho.endswith("googleAds:search"))
        op = hdrs.get("x-idempotencia")
        m = self.m
        m["seq"] += 1
        entrada = {"n": m["seq"], "metodo": metodo, "plataforma": plat, "caminho": caminho,
                   "op": op, "status": None, "aplicada": False}
        m["chamadas"].append(entrada)
        if len(m["chamadas"]) > LIMITE_CHAMADAS_LOG:
            del m["chamadas"][:1000]
        if escrita and op:
            m["ops"][op] = m["ops"].get(op, 0) + 1  # conta toda escrita RECEBIDA com a chave
        try:
            resp = self._plat_interna(plat, metodo, partes, q, dados, hdrs, host, escrita)
        except Erro as e:
            resp = e.resposta
        entrada["status"] = 0 if resp.fechar else resp.status
        entrada["aplicada"] = bool(escrita and resp.status == 200)
        if plat == "meta" and "X-Business-Use-Case-Usage" not in resp.cabecalhos:
            cli = self._cliente_do_token(q, dados, hdrs)
            conta = self.m["clientes"].get(cli, {}).get("meta", {}).get("conta") if cli else None
            resp.cabecalhos["X-Business-Use-Case-Usage"] = self.uso_meta(conta)
        if escrita:
            self.salvar()
        return resp

    @staticmethod
    def _token(q, dados, hdrs):
        tok = q.get("access_token") or (dados.get("access_token") if isinstance(dados, dict) else None)
        aut = hdrs.get("authorization") or ""
        if not tok and aut.lower().startswith("bearer "):
            tok = aut[7:].strip()
        return tok

    def _cliente_do_token(self, q, dados, hdrs):
        tok = self._token(q, dados, hdrs)
        if tok and tok.startswith("SIMTOKEN-"):
            return tok[len("SIMTOKEN-"):]
        return None

    def _plat_interna(self, plat, metodo, partes, q, dados, hdrs, host, escrita):
        cli = self._cliente_do_token(q, dados, hdrs)
        if cli is None:
            raise Erro(self.erro(plat, "token-expirado"))
        for c in self.cens("token-expirado"):
            alvo = c["cfg"].get("cliente")
            if not alvo or sufixo(str(alvo)) == sufixo(cli):
                raise Erro(self.erro(plat, "token-expirado"))
        conta = self.m["clientes"].get(cli, {}).get(plat, {}).get("conta")
        for nome in ("limite-frequencia", "erro-500"):
            if self.consumir(nome, plat):
                raise Erro(self.erro(plat, nome, conta))
        if metodo == "GET":
            self._derivas(plat)
        if plat == "meta":
            resp = self._meta(metodo, partes, {**q, **dados}, host, q, cli)
        else:
            resp = self._google(metodo, partes, q, dados, cli)
        if escrita and resp.status == 200 and self.consumir("timeout-pos-escrita", plat):
            resp.fechar = True  # a escrita ja foi aplicada; a conexao cai sem resposta
        return resp

    def _derivas(self, plat):
        """deriva: aplica um /__mexer armado, na proxima leitura da plataforma."""
        for c in list(self.cens("deriva")):
            cfg = c["cfg"]
            oid = cfg.get("objeto_id")
            if not oid:
                continue
            p = cfg.get("plataforma") or ("meta" if str(oid).startswith("SIM-M") else "google")
            if p != plat:
                continue
            self.m["cenarios"].remove(c)
            status = cfg.get("status") or ("PAUSED")
            self._mexer({"plataforma": p, "objeto_id": oid, "status": status,
                         "orcamento_centavos": cfg.get("orcamento_centavos")})

    # ---- mudancas de estado (compartilhadas por Meta, Google e /__mexer)
    def _mudar(self, ent, status=None, centavos=None):
        if status is not None:
            ativo = "ENABLED" if "orcamento_micros" in ent else "ACTIVE"
            if status == "PAUSED" and ent["status"] == ativo:
                self.m["pausas"][ent["id"]] = self.m["horas"]
            elif status != "PAUSED":
                self.m["pausas"].pop(ent["id"], None)
            ent["status"] = status
        if centavos is not None:
            if "orcamento_micros" in ent:
                ent["orcamento_micros"] = int(centavos) * 10000
            else:
                ent["orcamento_centavos"] = int(centavos)
        ent["updated_hora"] = self.m["horas"]

    # ---- Meta
    def _eff_anuncio(self, ad, camp_status):
        if self.rejeitado(ad["id"]):
            return "DISAPPROVED"
        if ad["status"] != "ACTIVE":
            return ad["status"]
        if camp_status != "ACTIVE":
            return "CAMPAIGN_PAUSED"
        return "ACTIVE"

    def _dict_camp(self, c):
        return {"id": c["id"], "name": c["name"], "status": c["status"], "effective_status": c["status"],
                "daily_budget": str(c["orcamento_centavos"]), "objective": c["objective"],
                "updated_time": iso_utc(c["updated_hora"])}

    def _dict_ad(self, ad, camps):
        cs = next(c["status"] for c in camps if c["id"] == ad["campaign_id"])
        return {"id": ad["id"], "name": ad["name"], "campaign_id": ad["campaign_id"],
                "adset_id": ad["adset_id"], "status": ad["status"],
                "effective_status": self._eff_anuncio(ad, cs), "created_time": iso_utc(-240),
                "updated_time": iso_utc(ad["updated_hora"])}

    @staticmethod
    def _campos(d, fields, sempre=("id",)):
        if not fields:
            return d
        pedidos = {f.strip() for f in fields.split(",")}
        return {k: v for k, v in d.items() if k in pedidos or k in sempre}

    def _limite(self, plat, valor, padrao):
        cen = self.cens("paginacao-longa")
        if cen:
            return max(1, int(cen[0]["cfg"].get("tamanho", 2)))
        if valor in (None, ""):
            return padrao
        try:
            v = int(valor)
        except (TypeError, ValueError):
            raise Erro(self.erro(plat, "parametro-invalido", msg="(#100) limit invalido"))
        if v < 1:
            raise Erro(self.erro(plat, "parametro-invalido", msg="(#100) limit invalido"))
        return min(v, 100)

    def _meta(self, metodo, partes, params, host, q, cli):
        if len(partes) < 3:
            return Resposta(404, {"erro": "rota inexistente"})
        versao, rest = partes[1], partes[2:]
        prim = rest[0]
        if prim.startswith("act_"):
            dono = self.dono_conta("meta", prim)
            if dono is None:
                return self.erro("meta", "parametro-invalido", msg="(#100) conta inexistente")
            if dono != cli:
                return self.erro("meta", "sem-permissao")
            if metodo != "GET" or len(rest) > 2:
                return Resposta(404, {"erro": "rota inexistente"})
            sub = rest[1] if len(rest) > 1 else None
            c = self.m["clientes"][dono]["meta"]
            fields = params.get("fields")
            if sub is None:
                total = sum(sum(self.m["gasto"].get(a["id"], {}).values()) for a in c["anuncios"])
                corpo = {"id": prim, "name": c["nome"], "account_status": 1, "currency": "BRL",
                         "amount_spent": str(int(round(total * 100))), "spend_cap": "0",
                         "timezone_name": "America/Sao_Paulo"}
                return Resposta(200, self._campos(corpo, fields))
            if sub == "campaigns":
                itens = [self._campos(self._dict_camp(x), fields) for x in c["campanhas"]]
            elif sub == "ads":
                itens = [self._campos(self._dict_ad(a, c["campanhas"]), fields) for a in c["anuncios"]]
            elif sub == "insights":
                itens = self._insights_meta(dono, params)
            else:
                return Resposta(404, {"erro": "rota inexistente"})
            return Resposta(200, self._paginar_meta(itens, params, host, partes, q))
        # objeto avulso (campanha ou anuncio)
        dono, camp = self.meta_camp(prim)
        ad = None
        if camp is None:
            dono, ad = self.meta_ad(prim)
        if camp is None and ad is None:
            return self.erro("meta", "parametro-invalido", msg="(#100) objeto inexistente")
        if dono != cli:
            return self.erro("meta", "sem-permissao")
        camps = self.m["clientes"][dono]["meta"]["campanhas"]
        if metodo == "GET":
            d = self._dict_camp(camp) if camp else self._dict_ad(ad, camps)
            return Resposta(200, self._campos(d, params.get("fields")))
        if metodo != "POST":
            return Resposta(404, {"erro": "rota inexistente"})
        status, db = params.get("status"), params.get("daily_budget")
        if status in (None, "") and db in (None, ""):
            return self.erro("meta", "parametro-invalido")
        if status not in (None, "") and status not in ("ACTIVE", "PAUSED"):
            return self.erro("meta", "parametro-invalido")
        cent = None
        if db not in (None, ""):
            if ad is not None:
                return self.erro("meta", "parametro-invalido")
            try:
                cent = int(str(db))
            except ValueError:
                return self.erro("meta", "parametro-invalido")
            if cent <= 0:
                return self.erro("meta", "parametro-invalido")
        if ad is not None and status == "ACTIVE" and self.rejeitado(ad["id"]):
            return self.erro("meta", "parametro-invalido")
        self._mudar(camp or ad, status or None, cent)
        return Resposta(200, {"success": True})

    def _paginar_meta(self, itens, params, host, partes, q):
        lim = self._limite("meta", params.get("limit"), 25)
        try:
            off = decod(params.get("after"))
        except ValueError:
            raise Erro(self.erro("meta", "parametro-invalido", msg="(#100) cursor invalido"))
        fatia = itens[off:off + lim]
        pag = {"cursors": {"before": cod(off), "after": cod(off + len(fatia))}}
        if off + lim < len(itens):
            novo = dict(q)
            novo["after"] = pag["cursors"]["after"]
            pag["next"] = f"http://{host}/{'/'.join(partes)}?{urlencode(novo)}"
        return {"data": fatia, "paging": pag}

    def _intervalo(self, plat, since, until):
        try:
            a, b = date.fromisoformat(since), date.fromisoformat(until)
        except (TypeError, ValueError):
            raise Erro(self.erro(plat, "parametro-invalido", msg="(#100) intervalo invalido"))
        b = min(b, date.fromisoformat(self.hoje()))
        dias = []
        while a <= b:
            dias.append(a.isoformat())
            a += timedelta(days=1)
        return dias

    def _reducao(self, plat, primeira, linhas):
        """gasto-diminuiu: UMA leitura (todas as paginas dela) devolve o dia anterior 30% menor."""
        ontem = (date.fromisoformat(self.hoje()) - timedelta(days=1)).isoformat()
        if primeira:
            ativa = False
            cens = self.cens("gasto-diminuiu", plat)
            if cens and any(l["dia"] == ontem for l in linhas):
                ativa = True
                self.m["cenarios"].remove(cens[0])
            self.m["reducao"][plat] = ativa
        if self.m["reducao"][plat]:
            for l in linhas:
                if l["dia"] == ontem:
                    l["gasto"] *= 0.7

    def _insights_meta(self, cli, params):
        tr = params.get("time_range")
        since = until = None
        if tr:
            try:
                o = json.loads(tr)
                since, until = o["since"], o["until"]
            except (ValueError, KeyError, TypeError):
                raise Erro(self.erro("meta", "parametro-invalido", msg="(#100) time_range invalido"))
        since = since or params.get("since") or INICIO.date().isoformat()
        until = until or params.get("until") or self.hoje()
        nivel = params.get("level", "ad")
        if nivel not in ("ad", "campaign"):
            raise Erro(self.erro("meta", "parametro-invalido", msg="(#100) level invalido"))
        c = self.m["clientes"][cli]["meta"]
        hoje = self.hoje()
        velhos = bool(self.cens("dados-velhos", "meta"))
        linhas = []
        for dia in self._intervalo("meta", since, until):
            if velhos and dia >= hoje:
                continue  # dados-velhos: sem o dia corrente (nem as ultimas 24 h)
            if nivel == "ad":
                for ad in c["anuncios"]:
                    camp = ad["campaign_id"]
                    x = self._metricas(ad["id"], dia, ad["ctr"], ad["cpa"], True)
                    linhas.append({"dia": dia, "ad_id": ad["id"], "campaign_id": camp, **x})
            else:
                for camp in c["campanhas"]:
                    soma = {"gasto": 0.0, "imp": 0, "clicks": 0, "conv": 0, "freq": 0.0}
                    for ad in c["anuncios"]:
                        if ad["campaign_id"] != camp["id"]:
                            continue
                        x = self._metricas(ad["id"], dia, ad["ctr"], ad["cpa"], True)
                        for k in ("gasto", "imp", "clicks", "conv"):
                            soma[k] += x[k]
                        soma["freq"] = x["freq"]
                    linhas.append({"dia": dia, "campaign_id": camp["id"], **soma})
        linhas = [l for l in linhas if l["gasto"] > 0 or l["conv"] > 0]
        self._reducao("meta", not params.get("after"), linhas)
        fields = params.get("fields")
        saida = []
        for l in linhas:
            ctr = (l["clicks"] / l["imp"] * 100) if l["imp"] else 0.0
            d = {"spend": "%.2f" % l["gasto"], "impressions": str(l["imp"]), "clicks": str(l["clicks"]),
                 "ctr": str(round(ctr, 4)), "frequency": "%.2f" % l["freq"],
                 "actions": [{"action_type": "purchase", "value": str(l["conv"])}]}
            if "ad_id" in l:
                d = {"ad_id": l["ad_id"], **d}
            d = {"campaign_id": l["campaign_id"], **d}
            d = self._campos(d, fields, sempre=())
            d["date_start"] = d["date_stop"] = l["dia"]
            saida.append(d)
        return saida

    # ---- Google
    def _res_camp(self, cli, camp):
        cust = self.m["clientes"][cli]["google"]["conta"]
        return {
            "campaign": {"resourceName": f"customers/{cust}/campaigns/{camp['id']}", "id": camp["id"],
                         "name": camp["name"], "status": camp["status"],
                         "campaignBudget": f"customers/{cust}/campaignBudgets/{camp['budget_id']}"},
            "campaignBudget": {"resourceName": f"customers/{cust}/campaignBudgets/{camp['budget_id']}",
                               "amountMicros": str(camp["orcamento_micros"])},
        }

    def _google(self, metodo, partes, q, dados, cli):
        # /google/{versao}/customers/{cid}/{googleAds:search|campaigns:mutate|campaignBudgets:mutate}
        if metodo != "POST" or len(partes) != 5 or partes[2] != "customers":
            return Resposta(404, {"erro": "rota inexistente"})
        cust, rec = partes[3], partes[4]
        dono = self.dono_conta("google", cust)
        if dono is None or dono != cli:
            return self.erro("google", "sem-permissao")
        if rec == "googleAds:search":
            return self._g_search(dono, dados)
        if rec in ("campaigns:mutate", "campaignBudgets:mutate"):
            return self._g_mutate(dono, cust, rec, dados)
        return Resposta(404, {"erro": "rota inexistente"})

    def _g_paginar(self, itens, dados, extra=None):
        tam = dados.get("pageSize")
        lim = self._limite("google", tam, 10000)
        try:
            off = decod(dados.get("pageToken"))
        except ValueError:
            raise Erro(self.erro("google", "parametro-invalido", msg="pageToken invalido"))
        corpo = {"results": itens[off:off + lim]}
        if off + lim < len(itens):
            corpo["nextPageToken"] = cod(off + lim)
        if extra:
            corpo.update(extra)
        return Resposta(200, corpo)

    def _g_search(self, cli, dados):
        consulta = dados.get("query")
        if not isinstance(consulta, str):
            return self.erro("google", "parametro-invalido")
        nq = _norm(consulta)
        camps = self.m["clientes"][cli]["google"]["campanhas"]
        mt = CONSULTAS_RE["campanhas"].fullmatch(nq)
        if mt:
            itens = [self._res_camp(cli, c) for c in camps]
            return self._g_paginar(itens, dados, {
                "fieldMask": "campaign.id,campaign.name,campaign.status,campaign.campaignBudget,campaignBudget.amountMicros"})
        mt = CONSULTAS_RE["campanha_uma"].fullmatch(nq)
        if mt:
            itens = []
            for c in camps:
                if c["id"] == mt["campanha_id"]:
                    r = self._res_camp(cli, c)
                    r["campaign"].pop("name")
                    itens.append(r)
            return self._g_paginar(itens, dados)
        mt = CONSULTAS_RE["metricas_dia"].fullmatch(nq)
        if mt:
            hoje, velhos = self.hoje(), bool(self.cens("dados-velhos", "google"))
            cust = self.m["clientes"][cli]["google"]["conta"]
            linhas = []
            for dia in self._intervalo("google", mt["since"], mt["until"]):
                if velhos and dia >= hoje:
                    continue
                for c in camps:
                    x = self._metricas(c["id"], dia, c["ctr"], c["cpa"], False)
                    if x["gasto"] > 0 or x["conv"] > 0:
                        linhas.append({"dia": dia, "id": c["id"], **x})
            self._reducao("google", not dados.get("pageToken"), linhas)
            itens = [{"campaign": {"resourceName": f"customers/{cust}/campaigns/{l['id']}", "id": l["id"]},
                      "segments": {"date": l["dia"]},
                      "metrics": {"costMicros": str(int(round(l["gasto"] * 1_000_000))),
                                  "impressions": str(l["imp"]), "clicks": str(l["clicks"]),
                                  "conversions": float(l["conv"])}} for l in linhas]
            return self._g_paginar(itens, dados)
        return self.erro("google", "parametro-invalido", msg="Consulta nao reconhecida pelo simulador.")

    def _g_mutate(self, cli, cust, rec, dados):
        ops = dados.get("operations")
        if not isinstance(ops, list) or not ops:
            return self.erro("google", "parametro-invalido")
        tipo = "campaigns" if rec == "campaigns:mutate" else "campaignBudgets"
        plano, resultados = [], []
        for op in ops:  # valida tudo antes de aplicar (atomico)
            upd = op.get("update") if isinstance(op, dict) else None
            if not isinstance(upd, dict):
                return self.erro("google", "parametro-invalido")
            mt = re.fullmatch(r"customers/([^/]+)/%s/(\d+)" % tipo, str(upd.get("resourceName", "")))
            if not mt or mt[1] != cust:
                return self.erro("google", "parametro-invalido")
            _, camp = self.google_camp(mt[2])
            if camp is None or (tipo == "campaigns" and camp["id"] != mt[2]) or \
               (tipo == "campaignBudgets" and camp["budget_id"] != mt[2]) or \
               camp not in self.m["clientes"][cli]["google"]["campanhas"]:
                return self.erro("google", "parametro-invalido")
            if tipo == "campaigns":
                if upd.get("status") not in ("ENABLED", "PAUSED"):
                    return self.erro("google", "parametro-invalido")
                plano.append((camp, upd["status"], None))
            else:
                bruto = upd.get("amountMicros", upd.get("amount_micros"))
                try:
                    micros = int(str(bruto))
                except ValueError:
                    return self.erro("google", "parametro-invalido")
                if micros <= 0:
                    return self.erro("google", "parametro-invalido")
                plano.append((camp, None, micros))
            resultados.append({"resourceName": upd["resourceName"]})
        for camp, status, micros in plano:
            self._mudar(camp, status, None)
            if micros is not None:
                camp["orcamento_micros"] = micros
        return Resposta(200, {"results": resultados})

    # ------------------------------------------------------------ controle
    def _controle(self, metodo, raiz, q, d):
        m = self.m
        if raiz == "__saude":
            return Resposta(200, {"ok": True})
        if raiz == "__relogio":
            if metodo == "POST":
                n = d.get("avancar_horas")
                if isinstance(n, bool) or not isinstance(n, (int, float)) or n < 0 or n != int(n) or n > 24 * 400:
                    return Resposta(400, {"erro": "avancar_horas deve ser inteiro >= 0"})
                self.avancar(int(n))
                self.salvar()
            return Resposta(200, {"agora": self.agora().isoformat(), "dia": self.hoje()})
        if raiz == "__reset" and metodo == "POST":
            clientes = d.get("clientes") or m["ordem"]
            if not isinstance(clientes, list) or not all(isinstance(c, str) and c for c in clientes):
                return Resposta(400, {"erro": "clientes deve ser lista de textos"})
            sem = d.get("semente", m["semente"])
            self.m = criar_mundo(int(sem), clientes)
            self.salvar()
            return Resposta(200, {"ok": True, "semente": self.m["semente"], "clientes": clientes,
                                  "agora": self.agora().isoformat()})
        if raiz == "__cenario":
            if metodo == "DELETE":
                m["cenarios"].clear()
                m["reducao"] = {"meta": False, "google": False}
                self.salvar()
                return Resposta(200, {"ok": True})
            if metodo == "POST":
                return self._armar(d)
        if raiz == "__estado" and metodo == "GET":
            return self._estado(q.get("cliente"))
        if raiz == "__chamadas" and metodo == "GET":
            if "op" in q:
                return Resposta(200, {"total": m["ops"].get(q["op"], 0)})
            lista = [c for c in m["chamadas"]
                     if (not q.get("metodo") or c["metodo"] == q["metodo"].upper())
                     and (not q.get("plataforma") or c["plataforma"] == q["plataforma"])]
            return Resposta(200, {"total": len(lista), "chamadas": lista})
        if raiz == "__mexer" and metodo == "POST":
            return self._mexer(d, resposta=True)
        if raiz == "__telegram" and metodo == "GET":
            env = m["telegram"]["enviadas"]
            return Resposta(200, {"total": len(env), "enviadas": env, "mensagens": env})
        if raiz == "__telegram":
            return Resposta(404, {"erro": "rota inexistente"})
        return Resposta(404, {"erro": "rota inexistente"})

    def _armar(self, d):
        nome = d.get("nome")
        if nome not in CENARIOS_VALIDOS:
            return Resposta(400, {"erro": f"cenario desconhecido: {nome}"})
        cfg = {k: v for k, v in d.items() if k not in ("nome", "alvo", "params")}
        for chave in ("alvo", "params"):
            if isinstance(d.get(chave), dict):
                cfg.update(d[chave])
        if nome in ("anuncio-rejeitado", "estouro-diario") and not cfg.get("objeto_id"):
            return Resposta(400, {"erro": "objeto_id obrigatorio"})
        cen = {"id": self.m["prox_cenario"], "nome": nome, "cfg": cfg, "restante": None}
        if nome in N_PADRAO:
            try:
                cen["restante"] = int(cfg.get("n", N_PADRAO[nome]))
            except (TypeError, ValueError):
                return Resposta(400, {"erro": "n invalido"})
        self.m["prox_cenario"] += 1
        self.m["cenarios"].append(cen)
        self.salvar()
        return Resposta(200, {"armado": nome, "id": cen["id"]})

    def _mexer(self, d, resposta=False):
        oid = d.get("objeto_id")
        if not oid:
            return Resposta(400, {"erro": "objeto_id obrigatorio"}) if resposta else None
        oid = str(oid)
        plat = d.get("plataforma") or ("meta" if oid.startswith("SIM-M") else "google")
        if plat == "meta":
            _, ent = self.meta_camp(oid)
            if ent is None:
                _, ent = self.meta_ad(oid)
        elif plat == "google":
            _, ent = self.google_camp(oid)
        else:
            ent = None
        if ent is None:
            return Resposta(404, {"erro": "objeto inexistente"}) if resposta else None
        st = d.get("status")
        if st is not None:
            st = {"ACTIVE": "ENABLED" if plat == "google" else "ACTIVE",
                  "ENABLED": "ENABLED" if plat == "google" else "ACTIVE", "PAUSED": "PAUSED"}.get(st)
            if st is None:
                return Resposta(400, {"erro": "status invalido"}) if resposta else None
        cent = d.get("orcamento_centavos")
        if cent is not None:
            if isinstance(cent, bool) or not isinstance(cent, int) or cent <= 0 or \
               (plat == "meta" and "campaign_id" in ent):
                return Resposta(400, {"erro": "orcamento_centavos invalido"}) if resposta else None
        self._mudar(ent, st, cent)
        self.salvar()
        return Resposta(200, {"ok": True, "objeto_id": oid, "status": ent["status"],
                              "orcamento_centavos": None if "campaign_id" in ent else self.centavos(ent)})

    def _estado(self, cliente):
        m = self.m
        if cliente and cliente not in m["clientes"]:
            return Resposta(404, {"erro": "cliente desconhecido"})
        nomes = [cliente] if cliente else m["ordem"]
        clientes, ativas = {}, {}
        for cli in nomes:
            c = m["clientes"][cli]
            camps = c["meta"]["campanhas"]
            mc = [{"id": x["id"], "name": x["name"], "status": x["status"],
                   "effective_status": x["status"], "orcamento_centavos": x["orcamento_centavos"],
                   "gasto_por_dia": dict(sorted({k: round(v, 4) for k, v in
                       self._soma_dias([a["id"] for a in c["meta"]["anuncios"] if a["campaign_id"] == x["id"]]).items()}.items()))}
                  for x in camps]
            ma = [{"id": a["id"], "name": a["name"], "status": a["status"],
                   "effective_status": self._eff_anuncio(a, next(k["status"] for k in camps if k["id"] == a["campaign_id"])),
                   "campaign_id": a["campaign_id"],
                   "gasto_por_dia": {k: round(v, 4) for k, v in sorted(m["gasto"].get(a["id"], {}).items())}}
                  for a in c["meta"]["anuncios"]]
            gc = [{"id": x["id"], "name": x["name"], "status": x["status"],
                   "orcamento_centavos": self.centavos(x), "budget_id": x["budget_id"],
                   "gasto_por_dia": {k: round(v, 4) for k, v in sorted(m["gasto"].get(x["id"], {}).items())}}
                  for x in c["google"]["campanhas"]]
            clientes[cli] = {"meta": {"conta": c["meta"]["conta"], "campanhas": mc, "anuncios": ma},
                             "google": {"conta": c["google"]["conta"], "campanhas": gc}}
            ativas[cli] = (sum(1 for x in mc if x["status"] == "ACTIVE")
                           + sum(1 for x in gc if x["status"] == "ENABLED"))
        return Resposta(200, {"agora": self.agora().isoformat(), "semente": m["semente"],
                              "fator_estouro": dict(FATOR_ESTOURO), "clientes": clientes, "ativas": ativas,
                              "cenarios": [{"id": c["id"], "nome": c["nome"], "alvo": c["cfg"]} for c in m["cenarios"]]})

    def _soma_dias(self, ids):
        out = {}
        for i in ids:
            for dia, v in self.m["gasto"].get(i, {}).items():
                out[dia] = out.get(dia, 0.0) + v
        return out

    # ------------------------------------------------------------ Telegram falso
    def _telegram(self, metodo, partes, p):
        if len(partes) != 3 or not partes[1].startswith("bot"):
            return Resposta(404, {"ok": False, "error_code": 404, "description": "Not Found"})
        tg, metodo_tg = self.m["telegram"], partes[2]
        if metodo_tg == "sendMessage":
            if not p.get("chat_id"):
                return Resposta(400, {"ok": False, "error_code": 400, "description": "Bad Request: chat_id is empty"})
            rm = p.get("reply_markup")
            if isinstance(rm, str):
                try:
                    rm = json.loads(rm)
                except ValueError:
                    pass
            cid = p["chat_id"]
            try:
                cid = int(cid)
            except (TypeError, ValueError):
                pass
            msg = {"message_id": tg["prox_msg"], "date": int(self.agora().timestamp()),
                   "chat": {"id": cid}, "text": p.get("text", "")}
            if rm is not None:
                msg["reply_markup"] = rm
            tg["prox_msg"] += 1
            tg["enviadas"].append(msg)
            self.salvar()
            return Resposta(200, {"ok": True, "result": msg})
        if metodo_tg == "getUpdates":
            try:
                off = int(p["offset"]) if p.get("offset") not in (None, "") else None
            except ValueError:
                off = None
            if off is not None:
                tg["fila"] = [u for u in tg["fila"] if u["update_id"] >= off]
                self.salvar()
            return Resposta(200, {"ok": True, "result": list(tg["fila"])})
        if metodo_tg in ("answerCallbackQuery", "editMessageText"):
            return Resposta(200, {"ok": True, "result": True})
        return Resposta(404, {"ok": False, "error_code": 404, "description": "Not Found"})

    def clicar(self, d):
        tg = self.m["telegram"]
        if not d.get("callback_data"):
            return Resposta(400, {"erro": "callback_data obrigatorio"})
        uid = tg["prox_upd"]
        tg["prox_upd"] += 1
        de = d.get("de", 1)
        upd = {"update_id": uid, "callback_query": {
            "id": str(uid), "from": {"id": de, "is_bot": False}, "chat_instance": "SIM",
            "data": d["callback_data"]}}
        if tg["enviadas"]:
            upd["callback_query"]["message"] = tg["enviadas"][-1]
        tg["fila"].append(upd)
        self.salvar()
        return Resposta(200, {"ok": True, "update_id": uid})


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SimuladorAgencia/1"

    def log_message(self, *a):  # silencioso
        pass

    def do_GET(self):
        self._tratar("GET")

    def do_POST(self):
        self._tratar("POST")

    def do_DELETE(self):
        self._tratar("DELETE")

    def do_PUT(self):
        self._tratar("PUT")

    def _tratar(self, metodo):
        n = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(n) if n > 0 else b""
        u = urlparse(self.path)
        hdrs = {k.lower(): v for k, v in self.headers.items()}
        host = self.headers.get("Host") or "%s:%s" % self.server.server_address[:2]
        mundo: Mundo = self.server.mundo
        if u.path.rstrip("/") == "/__telegram/clicar" and metodo == "POST":
            with mundo.lock:
                try:
                    d = mundo._corpo(corpo, hdrs)
                    r = mundo.clicar(d)
                except ValueError as e:
                    r = Resposta(400, {"erro": str(e)})
        else:
            r = mundo.processar(metodo, u.path, u.query, corpo, hdrs, host)
        if r.fechar:
            self.close_connection = True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return
        dados = json.dumps(r.corpo).encode()
        self.send_response(r.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("X-Simulado", "1")
        for k, v in r.cabecalhos.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dados)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def criar_servidor(host="127.0.0.1", porta=8701, semente=42, estado=None) -> Servidor:
    """Devolve o servidor SEM iniciar o serve_forever (quem chama inicia, em thread)."""
    srv = Servidor((host, porta), Handler)
    srv.mundo = Mundo(semente, estado)
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description="Simulador HTTP da agencia-japa (Meta, Google, Telegram)")
    ap.add_argument("--porta", type=int, default=8701)
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--estado", default=None, help="arquivo JSON de persistencia")
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)
    srv = criar_servidor(a.host, a.porta, a.semente, a.estado)
    print(f"simulador ouvindo em http://{a.host}:{srv.server_address[1]} (semente {srv.mundo.m['semente']})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
