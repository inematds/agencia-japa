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
import copy
import hashlib
import json
import os
import random
import re
import socket
import tempfile
import threading
import unicodedata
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
    # v1.2 (criacao)
    "nasce-ativa", "revisao-reprova", "sem-permissao-criacao", "erro-recurso",
    # v1.3 (conversoes e loja)
    "pagina-fora", "pagina-lenta", "atribuicao-inflada", "pixel-parado", "pedidos-fora",
    # v1.4 (Google: termos, palavras, regioes, lances)
    "termo-ruim", "sem-termos",
}
# Cenarios com contador "n" de chamadas e o padrao quando n nao vem.
N_PADRAO = {"limite-frequencia": 3, "timeout-pos-escrita": 1, "erro-500": 2,
            "nasce-ativa": 1, "revisao-reprova": 1, "erro-recurso": 1}

# Consultas nomeadas do Google (copia do contrato; {x} vira grupo de captura).
CONSULTAS_GOOGLE = {
    "campanhas": "SELECT campaign.id, campaign.name, campaign.status, campaign.campaign_budget, "
                 "campaign_budget.amount_micros FROM campaign WHERE campaign.status != 'REMOVED'",
    "metricas_dia": "SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, "
                    "metrics.clicks, metrics.conversions FROM campaign WHERE segments.date BETWEEN "
                    "'{since}' AND '{until}'",
    "campanha_uma": "SELECT campaign.id, campaign.status, campaign.campaign_budget, "
                    "campaign_budget.amount_micros FROM campaign WHERE campaign.id = {campanha_id}",
    # v1.2
    "grupos": "SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.campaign FROM ad_group",
    "anuncios": "SELECT ad_group_ad.ad.id, ad_group_ad.ad_group, ad_group_ad.status, "
                "ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.review_status "
                "FROM ad_group_ad",
    "palavras": "SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, "
                "ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type, "
                "ad_group_criterion.negative, ad_group_criterion.status FROM ad_group_criterion",
    "orcamentos": "SELECT campaign_budget.id, campaign_budget.name, campaign_budget.amount_micros "
                  "FROM campaign_budget",
    "criterios_campanha": "SELECT campaign_criterion.criterion_id, campaign_criterion.campaign, "
                          "campaign_criterion.negative, campaign_criterion.location.geo_target_constant, "
                          "campaign_criterion.keyword.text, campaign_criterion.keyword.match_type "
                          "FROM campaign_criterion",
    # v1.3
    "metricas_valor": "SELECT campaign.id, segments.date, metrics.cost_micros, metrics.conversions, "
                      "metrics.conversions_value FROM campaign WHERE segments.date BETWEEN "
                      "'{since}' AND '{until}'",
    "metricas_dia_valor": "SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, "
                          "metrics.clicks, metrics.conversions, metrics.conversions_value FROM campaign "
                          "WHERE segments.date BETWEEN '{since}' AND '{until}'",
    # v1.4
    "termos": "SELECT campaign.id, ad_group.id, search_term_view.search_term, "
              "segments.keyword.ad_group_criterion, segments.date, metrics.cost_micros, metrics.impressions, "
              "metrics.clicks, metrics.conversions FROM search_term_view WHERE segments.date BETWEEN "
              "'{since}' AND '{until}'",
    "palavras_metricas": "SELECT campaign.id, ad_group.id, ad_group_criterion.criterion_id, segments.date, "
                         "metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions "
                         "FROM keyword_view WHERE segments.date BETWEEN '{since}' AND '{until}'",
    "regioes_metricas": "SELECT campaign.id, segments.geo_target_region, segments.date, metrics.cost_micros, "
                        "metrics.impressions, metrics.clicks, metrics.conversions FROM geographic_view "
                        "WHERE segments.date BETWEEN '{since}' AND '{until}'",
    "palavras_lance": "SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, "
                      "ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type, "
                      "ad_group_criterion.negative, ad_group_criterion.status, "
                      "ad_group_criterion.cpc_bid_micros FROM ad_group_criterion",
}

REGIOES_GOOGLE = {"geoTargetConstants/1001773", "geoTargetConstants/1001566", "geoTargetConstants/2076"}
RECURSOS_META = {"campaigns", "adsets", "adcreatives", "ads", "adimages"}
RECURSOS_GOOGLE = {"campaignBudgets", "campaigns", "adGroups", "adGroupAds", "adGroupCriteria", "campaignCriteria"}
HORAS_REVISAO = 2

# v1.3: loja simulada e conversoes
PRODUTOS = (11900, 14900, 23900)
PESOS_PRODUTOS = (0.3, 0.5, 0.2)
VISUALIZACAO = 1.15          # Meta atribui tambem conversoes "de visualizacao" (so nos campos novos)
HORAS_DEDUP_META = 48
DIAS_DEVOLUCAO = 3
DIAS_EVENTO_MAX = 7
EPOCH_INICIO = int(INICIO.timestamp())
# v1.4: termos (sufixo, peso, converte?) de cada palavra positiva
TERMOS_MODELO = (("{k}", 0.50, True), ("{k} preço", 0.15, True), ("{k} perto de mim", 0.10, True),
                 ("{k} grátis", 0.10, False), ("como fazer {k}", 0.10, False), ("curso de {k}", 0.05, False))
PESO_TERMO_RUIM = 0.60
LANCE_MIN_MICROS = 10000
REGIAO_BRASIL = "geoTargetConstants/2076"
PARTES_BRASIL = (("geoTargetConstants/1001773", 0.45), ("geoTargetConstants/1001566", 0.20),
                 (REGIAO_BRASIL, 0.35))
RE_DATA_GOOGLE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}")


class _Inv(Exception):
    """Validacao de criacao recusada (vira parametro-invalido)."""


def _norm(texto: str) -> str:
    return " ".join(texto.split()).rstrip(";").strip().lower()


def _palavras(texto: str) -> list[str]:
    """Palavras minusculas e sem acento (comparacao das negativas da v1.4)."""
    bruto = unicodedata.normalize("NFKD", str(texto).lower())
    return re.findall(r"\w+", "".join(c for c in bruto if not unicodedata.combining(c)))


def _bloqueia(neg: str, match: str, termo: str) -> bool:
    n, t = _palavras(neg), _palavras(termo)
    if not n:
        return False
    if match == "EXACT":
        return n == t
    if match == "PHRASE":
        return any(t[i:i + len(n)] == n for i in range(len(t) - len(n) + 1))
    return all(p in t for p in n)  # BROAD


def _alocar(total: int, pesos: list[float]) -> list[int]:
    """Reparte um inteiro pelo maior resto: a soma fecha exatamente."""
    soma = sum(pesos)
    if not pesos:
        return []
    if soma <= 0:
        pesos, soma = [1.0] * len(pesos), float(len(pesos))
    bruto = [total * p / soma for p in pesos]
    out = [int(b) for b in bruto]
    falta = total - sum(out)
    ordem = sorted(range(len(pesos)), key=lambda i: (-(bruto[i] - out[i]), i))
    for i in ordem[:falta]:
        out[i] += 1
    return out


def _alocar_conv(total: float, pesos: list[float]) -> list[float]:
    soma = sum(pesos)
    if soma <= 0 or not pesos:
        return [0.0] * len(pesos)
    out = [round(total * p / soma, 4) for p in pesos]
    ult = max(i for i, p in enumerate(pesos) if p > 0)
    out[ult] = max(0.0, round(total - sum(v for i, v in enumerate(out) if i != ult), 4))
    return out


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

    def meta_conj(self, oid):
        for cli, c in self.m["clientes"].items():
            for x in c["meta"].get("conjuntos", []):
                if x["id"] == oid:
                    return cli, x
        return None, None

    def meta_criativo(self, oid):
        for cli, c in self.m["clientes"].items():
            for x in c["meta"].get("criativos", []):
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
                    if camp.get("criada"):
                        continue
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
                    if camp.get("criada"):
                        continue
                    mult = self._mult(camp, "ENABLED", h)
                    if mult <= 0:
                        continue
                    orc = self.centavos(camp) / 100.0
                    g = orc / 24 * rng(m["semente"], camp["id"], h).uniform(0.8, 1.2) * mult
                    g = min(g, max(0.0, orc * FATOR_ESTOURO["google"] - self._gasto_dia(camp["id"], dia)))
                    self._add_gasto(camp["id"], dia, g)
                self._gastar_criadas(cli, c, h, dia)
        m["horas"] = h0 + n
        if n > 0:
            self._aplicar_estouros(self.dia_da_hora(h0 + n - 1))
            self._materializar(h0, h0 + n)

    # -- v1.2: gasto das entidades CRIADAS (as semeadas nao passam por aqui)
    def _ad_gasta(self, a, h):
        if a["status"] != "ACTIVE" or self.rejeitado(a["id"]):
            return False
        if a.get("criado"):
            if h < a["criado_hora"] + HORAS_REVISAO or a.get("reprova"):
                return False
            conj = self.meta_conj(a["adset_id"])[1]
            if conj is None or conj["status"] != "ACTIVE":
                return False
        return True

    def _g_cadeia_ok(self, g, camp, h):
        for grp in g.get("grupos", []):
            if grp["campanha_id"] != camp["id"] or grp["status"] != "ENABLED":
                continue
            ads = any(a["grupo_id"] == grp["id"] and a["status"] == "ENABLED" and not a["reprova"]
                      and h >= a["criado_hora"] + HORAS_REVISAO for a in g.get("anuncios", []))
            kws = any(k["grupo_id"] == grp["id"] and not k["negativo"] and k["status"] == "ENABLED"
                      for k in g.get("palavras", []))
            if ads and kws:
                return True
        return False

    def _gastar_criadas(self, cli, c, h, dia):
        m = self.m
        for camp in c["meta"]["campanhas"]:
            if not camp.get("criada"):
                continue
            mult = self._mult(camp, "ACTIVE", h)
            if mult <= 0:
                continue
            ads = [a for a in c["meta"]["anuncios"] if a["campaign_id"] == camp["id"] and self._ad_gasta(a, h)]
            if not ads:
                continue
            orc = camp["orcamento_centavos"] / 100.0
            g = orc / 24 * rng(m["semente"], camp["id"], h).uniform(0.8, 1.2) * mult
            ja = sum(self._gasto_dia(a["id"], dia) for a in c["meta"]["anuncios"] if a["campaign_id"] == camp["id"])
            g = min(g, max(0.0, orc * FATOR_ESTOURO["meta"] - ja))
            soma = sum(a["peso"] for a in ads)
            for a in ads:
                self._add_gasto(a["id"], dia, g * a["peso"] / soma)
        for camp in c["google"]["campanhas"]:
            if not camp.get("criada"):
                continue
            mult = self._mult(camp, "ENABLED", h)
            if mult <= 0 or not self._g_cadeia_ok(c["google"], camp, h):
                continue
            orc = self.centavos(camp) / 100.0
            g = orc / 24 * rng(m["semente"], camp["id"], h).uniform(0.8, 1.2) * mult
            g = min(g, max(0.0, orc * FATOR_ESTOURO["google"] - self._gasto_dia(camp["id"], dia)))
            self._add_gasto(camp["id"], dia, g)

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
                ativos = [a for a in todos if self._ad_gasta(a, self.m["horas"])]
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
        if raiz == "loja":
            return self._loja_rota(metodo, partes, q, hdrs)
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
        if ad.get("criado"):
            if self.m["horas"] < ad["criado_hora"] + HORAS_REVISAO:
                return "PENDING_REVIEW"
            if ad.get("reprova"):
                return "DISAPPROVED"
        if ad["status"] != "ACTIVE":
            return ad["status"]
        if camp_status != "ACTIVE":
            return "CAMPAIGN_PAUSED"
        if ad.get("criado"):
            conj = self.meta_conj(ad["adset_id"])[1]
            if conj is not None and conj["status"] != "ACTIVE":
                return "ADSET_PAUSED"
        return "ACTIVE"

    def _dict_camp(self, c):
        return {"id": c["id"], "name": c["name"], "status": c["status"], "effective_status": c["status"],
                "daily_budget": str(c["orcamento_centavos"]), "objective": c["objective"],
                "updated_time": iso_utc(c["updated_hora"])}

    def _dict_ad(self, ad, camps):
        cs = next(c["status"] for c in camps if c["id"] == ad["campaign_id"])
        return {"id": ad["id"], "name": ad["name"], "campaign_id": ad["campaign_id"],
                "adset_id": ad["adset_id"], "status": ad["status"],
                "effective_status": self._eff_anuncio(ad, cs),
                "created_time": iso_utc(ad["criado_hora"] if ad.get("criado") else -240),
                "updated_time": iso_utc(ad["updated_hora"]),
                **({"creative": {"id": ad["creative_id"]}} if ad.get("criado") else {})}

    def _dict_conj(self, x, camps):
        cs = next((c["status"] for c in camps if c["id"] == x["campaign_id"]), "PAUSED")
        eff = x["status"] if x["status"] != "ACTIVE" else ("ACTIVE" if cs == "ACTIVE" else "CAMPAIGN_PAUSED")
        return {"id": x["id"], "name": x["name"], "campaign_id": x["campaign_id"], "status": x["status"],
                "effective_status": eff, "optimization_goal": x["optimization_goal"],
                "billing_event": x["billing_event"], "targeting": x["targeting"],
                "created_time": iso_utc(x["criado_hora"]), "updated_time": iso_utc(x["updated_hora"])}

    def _dict_criativo(self, x):
        return {"id": x["id"], "name": x["name"], "object_story_spec": x["object_story_spec"],
                "created_time": iso_utc(x["criado_hora"])}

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
            if metodo == "POST" and len(rest) == 2 and rest[1] in RECURSOS_META:
                return self._meta_criar(dono, rest[1], params)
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
            elif sub == "adsets":
                itens = [self._campos(self._dict_conj(x, c["campanhas"]), fields) for x in c.get("conjuntos", [])]
            elif sub == "adcreatives":
                itens = [self._campos(self._dict_criativo(x), fields) for x in c.get("criativos", [])]
            elif sub == "insights":
                itens = self._insights_meta(dono, params)
            else:
                return Resposta(404, {"erro": "rota inexistente"})
            return Resposta(200, self._paginar_meta(itens, params, host, partes, q))
        if prim.startswith("SIM-PIXEL-"):
            if metodo == "POST" and len(rest) == 2 and rest[1] == "events":
                return self._meta_eventos(cli, prim, params)
            return Resposta(404, {"erro": "rota inexistente"})
        # objeto avulso (campanha ou anuncio)
        dono, camp = self.meta_camp(prim)
        ad = conj = crit = None
        if camp is None:
            dono, ad = self.meta_ad(prim)
        if camp is None and ad is None:
            dono, conj = self.meta_conj(prim)
        if camp is None and ad is None and conj is None:
            dono, crit = self.meta_criativo(prim)
        if camp is None and ad is None and conj is None and crit is None:
            return self.erro("meta", "parametro-invalido", msg="(#100) objeto inexistente")
        if dono != cli:
            return self.erro("meta", "sem-permissao")
        camps = self.m["clientes"][dono]["meta"]["campanhas"]
        if metodo == "GET":
            if conj is not None:
                d = self._dict_conj(conj, camps)
            elif crit is not None:
                d = self._dict_criativo(crit)
            else:
                d = self._dict_camp(camp) if camp else self._dict_ad(ad, camps)
            return Resposta(200, self._campos(d, params.get("fields")))
        if metodo != "POST":
            return Resposta(404, {"erro": "rota inexistente"})
        if crit is not None:
            return self.erro("meta", "parametro-invalido", msg="(#100) criativo nao aceita alteracao")
        if conj is not None:
            st = params.get("status")
            if st not in ("ACTIVE", "PAUSED") or params.get("daily_budget") not in (None, ""):
                return self.erro("meta", "parametro-invalido", msg="(#100) conjunto aceita so status")
            self._mudar(conj, st, None)
            return Resposta(200, {"success": True})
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
        if ad is not None and status == "ACTIVE" and (self.rejeitado(ad["id"]) or (
                ad.get("criado") and ad.get("reprova") and self.m["horas"] >= ad["criado_hora"] + HORAS_REVISAO)):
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
        fields = params.get("fields")
        quer_valor = bool(fields) and "action_values" in {f.strip() for f in fields.split(",")}
        vals = self._valores_loja(cli) if quer_valor else {}
        parado = [cn["cfg"].get("desde_dia", "") for cn in self.cens("pixel-parado")
                  if self._cfg_cliente(cn, cli)]
        for dia in self._intervalo("meta", since, until):
            if velhos and dia >= hoje:
                continue  # dados-velhos: sem o dia corrente (nem as ultimas 24 h)
            sem_pixel = any(dia >= d0 for d0 in parado)
            if nivel == "ad":
                for ad in c["anuncios"]:
                    camp = ad["campaign_id"]
                    x = self._metricas(ad["id"], dia, ad["ctr"], ad["cpa"], True)
                    if sem_pixel:
                        x["conv"] = 0
                    x["valor"] = self._valor_meta(ad, dia, x["conv"], vals) if quer_valor else 0.0
                    linhas.append({"dia": dia, "ad_id": ad["id"], "campaign_id": camp, **x})
            else:
                for camp in c["campanhas"]:
                    soma = {"gasto": 0.0, "imp": 0, "clicks": 0, "conv": 0, "freq": 0.0, "valor": 0.0}
                    for ad in c["anuncios"]:
                        if ad["campaign_id"] != camp["id"]:
                            continue
                        x = self._metricas(ad["id"], dia, ad["ctr"], ad["cpa"], True)
                        if sem_pixel:
                            x["conv"] = 0
                        for k in ("gasto", "imp", "clicks", "conv"):
                            soma[k] += x[k]
                        soma["freq"] = x["freq"]
                        if quer_valor:
                            soma["valor"] += self._valor_meta(ad, dia, x["conv"], vals)
                    linhas.append({"dia": dia, "campaign_id": camp["id"], **soma})
        linhas = [l for l in linhas if l["gasto"] > 0 or l["conv"] > 0]
        self._reducao("meta", not params.get("after"), linhas)
        saida = []
        for l in linhas:
            ctr = (l["clicks"] / l["imp"] * 100) if l["imp"] else 0.0
            d = {"spend": "%.2f" % l["gasto"], "impressions": str(l["imp"]), "clicks": str(l["clicks"]),
                 "ctr": str(round(ctr, 4)), "frequency": "%.2f" % l["freq"],
                 "actions": [{"action_type": "purchase", "value": str(l["conv"])}]}
            if "ad_id" in l:
                d = {"ad_id": l["ad_id"], **d}
            d = {"campaign_id": l["campaign_id"], **d}
            if quer_valor:
                d["action_values"] = [{"action_type": "purchase", "value": "%.2f" % (l["valor"] / 100.0)}]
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
        if metodo == "POST" and len(partes) == 4 and partes[2] == "customers" \
                and partes[3].endswith(":uploadClickConversions"):
            cust = partes[3].split(":")[0]
            dono = self.dono_conta("google", cust)
            if dono is None or dono != cli:
                return self.erro("google", "sem-permissao")
            return self._g_upload(dono, cust, dados)
        if metodo != "POST" or len(partes) != 5 or partes[2] != "customers":
            return Resposta(404, {"erro": "rota inexistente"})
        cust, rec = partes[3], partes[4]
        dono = self.dono_conta("google", cust)
        if dono is None or dono != cli:
            return self.erro("google", "sem-permissao")
        if rec == "googleAds:search":
            return self._g_search(dono, dados)
        ops = dados.get("operations")
        criacao = isinstance(ops, list) and bool(ops) and any(isinstance(o, dict) and "create" in o for o in ops)
        if rec in ("campaigns:mutate", "campaignBudgets:mutate") and not criacao:
            return self._g_mutate(dono, cust, rec, dados)
        if rec == "adGroupCriteria:mutate" and isinstance(ops, list) and ops and not criacao \
                and any(isinstance(o, dict) and "update" in o for o in ops):
            return self._g_update(dono, cust, dados)
        if rec[:-len(":mutate")] in RECURSOS_GOOGLE and rec.endswith(":mutate"):
            return self._g_criar(dono, cust, rec[:-len(":mutate")], dados)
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
        mt = nome_m = None
        for nome_m in ("metricas_dia", "metricas_dia_valor", "metricas_valor"):
            mt = CONSULTAS_RE[nome_m].fullmatch(nq)
            if mt:
                break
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
            if nome_m != "metricas_dia":
                vals = self._valores_loja(cli)
                fat = self._fator_inflada("google")
                for it, l in zip(itens, linhas):
                    valor = sum(vals.get((l["id"], l["dia"]), [])) / 100.0 * self._share(l["dia"]) * fat
                    it["metrics"]["conversionsValue"] = round(valor, 2)
                    if nome_m == "metricas_valor":
                        it["metrics"] = {"costMicros": it["metrics"]["costMicros"],
                                         "conversions": round(float(l["conv"]) * fat, 4),
                                         "conversionsValue": it["metrics"]["conversionsValue"]}
            return self._g_paginar(itens, dados)
        for nome in ("termos", "palavras_metricas", "regioes_metricas"):
            mt = CONSULTAS_RE[nome].fullmatch(nq)
            if mt:
                if nome == "termos":
                    for c in self.cens("sem-termos"):
                        if self._cfg_cliente(c, cli):
                            return self.erro("google", "erro-500")
                itens = self._g_visao(cli, nome, mt["since"], mt["until"])
                return self._g_paginar(itens, dados)
        for nome in ("grupos", "anuncios", "palavras", "palavras_lance", "orcamentos", "criterios_campanha"):
            if CONSULTAS_RE[nome].fullmatch(nq):
                return self._g_paginar(self._g_linhas(cli, nome), dados)
        return self.erro("google", "parametro-invalido", msg="Consulta nao reconhecida pelo simulador.")

    # ------------------------------------------------------------ v1.4: termos, palavras, regioes
    def _g_dias_base(self, cli, since, until):
        """(dia, campanha criada, metricas) de cada campanha criada com movimento: as mesmas linhas de
        `metricas_dia` (dados-velhos e gasto-diminuiu incluidos), so que sem consumir o cenario."""
        hoje, velhos = self.hoje(), bool(self.cens("dados-velhos", "google"))
        ontem = (date.fromisoformat(hoje) - timedelta(days=1)).isoformat()
        out = []
        for dia in self._intervalo("google", since, until):
            if velhos and dia >= hoje:
                continue
            for c in self.m["clientes"][cli]["google"]["campanhas"]:
                if not c.get("criada"):
                    continue
                x = self._metricas(c["id"], dia, c["ctr"], c["cpa"], False)
                if self.m["reducao"]["google"] and dia == ontem:
                    x["gasto"] *= 0.7
                if x["gasto"] > 0 or x["conv"] > 0 or x["imp"] > 0 or x["clicks"] > 0:
                    x["micros"] = int(round(x["gasto"] * 1_000_000))
                    out.append((dia, c, x))
        return out

    @staticmethod
    def _g_status_em(k, dia):
        """Status da palavra para efeito de termos no dia (mudancas valem de D+1)."""
        hist = k.get("hist")
        if not hist:
            hist = [[Mundo.dia_da_hora(k.get("criado_hora", 0)), k["status"]]]
        st = None
        for d, s_ in hist:
            if d <= dia:
                st = s_
        return st

    def _g_negativas_em(self, g, camp, dia):
        """[(grupo_id|None, texto, match)] de negativas vigentes no dia (criadas ate D-1)."""
        out = []
        grupos = {x["id"] for x in g.get("grupos", []) if x["campanha_id"] == camp["id"]}
        for k in g.get("criterios_camp", []):
            if k["campanha_id"] == camp["id"] and k["negativo"] and self.dia_da_hora(k["criado_hora"]) < dia:
                out.append((None, k["texto"], k["match"]))
        for k in g.get("palavras", []):
            if k["negativo"] and k["grupo_id"] in grupos and self.dia_da_hora(k["criado_hora"]) < dia:
                out.append((k["grupo_id"], k["texto"], k["match"]))
        return out

    def _g_termos_dia(self, cli, camp, dia, x):
        """Reparte as metricas da campanha no dia entre os termos. Cada item:
        {grupo, kid, termo, micros, imp, clicks, conv}. Soma exata (inteiros) por construcao."""
        g = self.m["clientes"][cli]["google"]
        grupos = {gr["id"] for gr in g.get("grupos", []) if gr["campanha_id"] == camp["id"]}
        todas = sorted((k for k in g.get("palavras", []) if k["grupo_id"] in grupos and not k["negativo"]),
                       key=lambda k: int(k["id"]))
        if not todas:
            return []
        r = rng(self.m["semente"], cli, camp["id"], dia, "termos")
        peso_kw = {k["id"]: r.uniform(0.8, 1.2) for k in todas}  # sorteio para todas: pausar nao embaralha
        negs = self._g_negativas_em(g, camp, dia)
        ruins = [str(c["cfg"].get("termo", "")) for c in self.cens("termo-ruim")
                 if self._cfg_cliente(c, cli) and c["cfg"].get("desde_dia", "") <= dia]
        itens = []  # (palavra, termo, peso, converte)
        for k in todas:
            if self._g_status_em(k, dia) != "ENABLED":
                continue
            modelo = TERMOS_MODELO[:1] if k["match"] == "EXACT" else TERMOS_MODELO
            termos = [(t.format(k=k["texto"]), p, cv) for t, p, cv in modelo]
            if k["match"] != "EXACT":
                termos += [(f"{k['texto']} {t}", PESO_TERMO_RUIM, False) for t in ruins]
            nk = [n for n in negs if n[0] in (None, k["grupo_id"])]
            soma_t = sum(p for _, p, _ in termos)
            # peso do termo ja normalizado entre TODOS os termos da palavra; o bloqueio tira so o termo.
            livres = [(t, p, cv) for t, p, cv in termos if not any(_bloqueia(n[1], n[2], t) for n in nk)]
            if not livres:
                continue
            sl = sum(p for _, p, _ in livres)
            for t, p, cv in livres:
                itens.append((k, t, peso_kw[k["id"]] / 1.0 * p / sl, cv))
        if not itens:
            ativa = [k for k in todas if self._g_status_em(k, dia) == "ENABLED"] or todas
            k = ativa[0]
            return [{"grupo": k["grupo_id"], "kid": None, "kid_ref": k["id"], "termo": "(outros)",
                     "micros": x["micros"], "imp": x["imp"], "clicks": x["clicks"], "conv": 0.0}]
        # normaliza por palavra: cada palavra com termos livres leva peso_kw / soma das palavras livres
        soma_kw = sum({k["id"]: peso_kw[k["id"]] for k, *_ in itens}.values())
        pesos = []
        porkw = {}
        for k, t, p, cv in itens:
            porkw[k["id"]] = porkw.get(k["id"], 0.0) + p
        for k, t, p, cv in itens:
            pesos.append(p / porkw[k["id"]] * peso_kw[k["id"]] / soma_kw)
        micros = _alocar(x["micros"], pesos)
        imp = _alocar(x["imp"], pesos)
        cliques = _alocar(x["clicks"], pesos)
        conv = _alocar_conv(float(x["conv"]), [w if it[3] else 0.0 for w, it in zip(pesos, itens)])
        return [{"grupo": k["grupo_id"], "kid": k["id"], "kid_ref": k["id"], "termo": t, "micros": a,
                 "imp": b, "clicks": c_, "conv": v}
                for (k, t, _, _), a, b, c_, v in zip(itens, micros, imp, cliques, conv)]

    def _g_regioes_dia(self, cli, camp, dia, x):
        g = self.m["clientes"][cli]["google"]
        geos = [k["texto"] for k in g.get("criterios_camp", [])
                if k["campanha_id"] == camp["id"] and not k["negativo"]
                and self.dia_da_hora(k["criado_hora"]) <= dia]
        if not geos or REGIAO_BRASIL in geos:
            base = list(PARTES_BRASIL)
        else:
            geos = sorted(set(geos))
            base = [(gg, 1.0 / len(geos)) for gg in geos]
        r = rng(self.m["semente"], cli, camp["id"], dia, "regioes")
        pesos = [p * r.uniform(0.9, 1.1) for _, p in base]
        micros, imp = _alocar(x["micros"], pesos), _alocar(x["imp"], pesos)
        cliques, conv = _alocar(x["clicks"], pesos), _alocar_conv(float(x["conv"]), pesos)
        return [{"geo": gg, "micros": a, "imp": b, "clicks": c_, "conv": v}
                for (gg, _), a, b, c_, v in zip(base, micros, imp, cliques, conv)]

    def _g_visao(self, cli, nome, since, until):
        g = self.m["clientes"][cli]["google"]
        cust = g["conta"]
        rn = lambda t, i: f"customers/{cust}/{t}/{i}"
        met = lambda l: {"costMicros": str(l["micros"]), "impressions": str(l["imp"]),
                         "clicks": str(l["clicks"]), "conversions": float(l["conv"])}
        ativo = lambda l: l["micros"] > 0 or l["imp"] > 0 or l["clicks"] > 0 or l["conv"] > 0
        itens = []
        for dia, camp, x in self._g_dias_base(cli, since, until):
            if nome == "regioes_metricas":
                for l in self._g_regioes_dia(cli, camp, dia, x):
                    if ativo(l):
                        itens.append({"campaign": {"id": camp["id"]},
                                      "segments": {"geoTargetRegion": l["geo"], "date": dia}, "metrics": met(l)})
                continue
            linhas = self._g_termos_dia(cli, camp, dia, x)
            if nome == "termos":
                for l in linhas:
                    if not ativo(l):
                        continue
                    seg = {"date": dia}
                    if l["kid"]:
                        seg["keyword"] = {"adGroupCriterion": rn("adGroupCriteria", f"{l['grupo']}~{l['kid']}")}
                    itens.append({"campaign": {"id": camp["id"]}, "adGroup": {"id": l["grupo"]},
                                  "searchTermView": {"searchTerm": l["termo"]}, "segments": seg,
                                  "metrics": met(l)})
                continue
            # palavras_metricas: soma por palavra; "(outros)" vai para a palavra de menor criterionId
            if linhas and linhas[0]["termo"] == "(outros)":
                ids = sorted((k for k in g["palavras"] if not k["negativo"]
                              and k["grupo_id"] in {gr["id"] for gr in g["grupos"] if gr["campanha_id"] == camp["id"]}),
                             key=lambda k: int(k["id"]))
                alvo = ids[0]
                linhas = [dict(linhas[0], kid_ref=alvo["id"], grupo=alvo["grupo_id"])]
            acum = {}
            for l in linhas:
                a = acum.setdefault(l["kid_ref"], {"grupo": l["grupo"], "micros": 0, "imp": 0, "clicks": 0,
                                                   "conv": 0.0})
                for c_ in ("micros", "imp", "clicks"):
                    a[c_] += l[c_]
                a["conv"] = round(a["conv"] + l["conv"], 4)
            for kid in sorted(acum, key=int):
                a = acum[kid]
                if ativo(a):
                    itens.append({"campaign": {"id": camp["id"]}, "adGroup": {"id": a["grupo"]},
                                  "adGroupCriterion": {"resourceName": rn("adGroupCriteria", f"{a['grupo']}~{kid}"),
                                                       "criterionId": kid},
                                  "segments": {"date": dia}, "metrics": met(a)})
        return itens

    def _g_update(self, cli, cust, dados):
        """adGroupCriteria:mutate com update (status ou lance da palavra positiva criada). Atomico."""
        pre = self._gate_criacao("google", cli, "adGroupCriteria", permissao=False)
        if pre is not None:
            return pre
        ops = dados.get("operations")
        if not isinstance(ops, list) or not ops or not all(
                isinstance(o, dict) and isinstance(o.get("update"), dict) and set(o) == {"update", "updateMask"}
                for o in ops):
            return self.erro("google", "parametro-invalido", msg="operations invalido (so update, com updateMask)")
        g = self.m["clientes"][cli]["google"]
        plano = []
        try:
            for o in ops:
                u = o["update"]
                mt = re.fullmatch(r"customers/([^/]+)/adGroupCriteria/(\d+)~(\d+)", str(u.get("resourceName", "")))
                if not mt or mt[1] != cust:
                    raise _Inv("resourceName invalido")
                k = next((x for x in g.get("palavras", []) if x["id"] == mt[3] and x["grupo_id"] == mt[2]), None)
                if k is None:
                    raise _Inv("criterio inexistente")
                if k["negativo"]:
                    raise _Inv("criterio negativo nao aceita update")
                campos = [c for c in u if c != "resourceName"]
                if len(campos) != 1:
                    raise _Inv("um campo por operacao")
                if campos[0] == "status":
                    if o["updateMask"] != "status":
                        raise _Inv("updateMask deve ser status")
                    plano.append((k, "status", self._enum(u["status"], "status", ("ENABLED", "PAUSED"))))
                elif campos[0] == "cpcBidMicros":
                    if o["updateMask"] not in ("cpc_bid_micros", "cpcBidMicros"):
                        raise _Inv("updateMask deve ser cpc_bid_micros")
                    micros = self._int(u["cpcBidMicros"], "cpcBidMicros")
                    if micros < LANCE_MIN_MICROS:
                        raise _Inv(f"cpcBidMicros minimo {LANCE_MIN_MICROS}")
                    plano.append((k, "lance", micros))
                else:
                    raise _Inv("campo nao aceito no update")
        except _Inv as e:
            return self.erro("google", "parametro-invalido", msg=str(e))
        hoje = self.hoje()
        amanha = (date.fromisoformat(hoje) + timedelta(days=1)).isoformat()
        for k, campo, v in plano:
            if campo == "lance":
                k["cpc_micros"] = v
                continue
            k.setdefault("hist", [[self.dia_da_hora(k.get("criado_hora", 0)), k["status"]]]).append([amanha, v])
            k["status"] = v
        return Resposta(200, {"results": [{"resourceName": o["update"]["resourceName"]} for o in ops]})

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
                for o in self.m["clientes"][cli]["google"].get("orcamentos", []):
                    if o["id"] == camp["budget_id"]:
                        o["amount_micros"] = micros
        return Resposta(200, {"results": resultados})

    # ------------------------------------------------------------ v1.2: criacao
    def _gate_criacao(self, plat, cli, recurso, conta=None, permissao=True):
        """sem-permissao-criacao e erro-recurso (500 transitorio, sem aplicar)."""
        for c in self.cens("sem-permissao-criacao"):
            alvo = c["cfg"].get("cliente")
            if permissao and (not alvo or sufixo(str(alvo)) == sufixo(cli)):
                return self.erro(plat, "sem-permissao")
        for c in self.cens("erro-recurso", plat):
            if c["cfg"].get("recurso") == recurso and c.get("restante") is not None:
                c["restante"] -= 1
                if c["restante"] <= 0:
                    self.m["cenarios"].remove(c)
                return self.erro(plat, "erro-500", conta)
        return None

    @staticmethod
    def _txt(v, campo, maximo=400):
        if not isinstance(v, str) or not v.strip():
            raise _Inv(f"{campo} obrigatorio")
        if len(v) > maximo:
            raise _Inv(f"{campo} muito longo")
        return v

    @staticmethod
    def _enum(v, campo, validos):
        if v not in validos:
            raise _Inv(f"{campo} invalido")
        return v

    @staticmethod
    def _int(v, campo):
        if isinstance(v, bool):
            raise _Inv(f"{campo} invalido")
        if isinstance(v, int):
            return v
        if isinstance(v, str) and re.fullmatch(r"\d{1,18}", v.strip()):
            return int(v.strip())
        raise _Inv(f"{campo} invalido")

    @staticmethod
    def _json(v, campo, tipo=dict):
        if isinstance(v, tipo):
            return v
        if isinstance(v, str):
            try:
                o = json.loads(v)
            except ValueError:
                raise _Inv(f"{campo} JSON invalido")
            if isinstance(o, tipo):
                return o
        raise _Inv(f"{campo} invalido")

    def _consome_cenario(self, nome, plat):
        return self.consumir(nome, plat)

    # ---- Meta
    def _meta_criar(self, cli, sub, params):
        c = self.m["clientes"][cli]["meta"]
        pre = self._gate_criacao("meta", cli, sub, c["conta"])
        if pre is not None:
            return pre
        try:
            return getattr(self, "_mc_" + sub)(cli, c, params)
        except _Inv as e:
            return self.erro("meta", "parametro-invalido", msg=f"(#100) {e}")

    def _meta_id(self, cli, c, tipo):
        seq = c.setdefault("seq", {"MC": 2, "MS": 2, "MK": 0, "MA": 6})
        seq[tipo] += 1
        return f"SIM-{tipo}-{sufixo(cli)}-{seq[tipo]}"

    @staticmethod
    def _meta_prox(c, tipo):
        return c.get("seq", {"MC": 2, "MS": 2, "MK": 0, "MA": 6})[tipo] + 1

    def _mc_campaigns(self, cli, c, p):
        nome = self._txt(p.get("name"), "name")
        obj = self._enum(p.get("objective"), "objective", ("OUTCOME_SALES", "OUTCOME_LEADS", "OUTCOME_TRAFFIC",
                                                          "OUTCOME_AWARENESS", "OUTCOME_ENGAGEMENT"))
        st = self._enum(p.get("status"), "status", ("ACTIVE", "PAUSED"))
        if p.get("special_ad_categories") is None:
            raise _Inv("special_ad_categories obrigatorio")
        self._json(p["special_ad_categories"], "special_ad_categories", list)
        orc = self._int(p.get("daily_budget"), "daily_budget")
        if orc < 500:
            raise _Inv("daily_budget minimo 500")
        if self.consumir("nasce-ativa", "meta"):
            st = "ACTIVE"
        cid = self._meta_id(cli, c, "MC")
        c["campanhas"].append({"id": cid, "name": nome, "status": st, "orcamento_centavos": orc,
                               "objective": obj, "updated_hora": self.m["horas"], "criada": True,
                               "criado_hora": self.m["horas"]})
        return Resposta(200, {"id": cid})

    def _mc_adsets(self, cli, c, p):
        nome = self._txt(p.get("name"), "name")
        camp = next((x for x in c["campanhas"] if x["id"] == p.get("campaign_id") and x.get("criada")), None)
        if camp is None:
            raise _Inv("campaign_id inexistente")
        st = self._enum(p.get("status"), "status", ("ACTIVE", "PAUSED"))
        meta = self._enum(p.get("optimization_goal"), "optimization_goal",
                          ("OFFSITE_CONVERSIONS", "LEAD_GENERATION", "LINK_CLICKS", "REACH"))
        self._enum(p.get("billing_event"), "billing_event", ("IMPRESSIONS",))
        t = self._json(p.get("targeting"), "targeting")
        geo = t.get("geo_locations")
        if not isinstance(geo, dict):
            raise _Inv("targeting.geo_locations obrigatorio")
        lista = geo.get("countries") if "countries" in geo else geo.get("regions")
        if not isinstance(lista, list) or not lista or ("countries" in geo) == ("regions" in geo):
            raise _Inv("targeting.geo_locations invalido")
        if "age_min" not in t or "age_max" not in t:
            raise _Inv("targeting.age_min/age_max obrigatorios")
        a0, a1 = self._int(t["age_min"], "age_min"), self._int(t["age_max"], "age_max")
        if not (18 <= a0 <= 65 and 18 <= a1 <= 65):
            raise _Inv("age_min/age_max fora de 18-65")
        if a0 > a1:
            raise _Inv("age_min maior que age_max")
        if "genders" in t and (not isinstance(t["genders"], list) or not t["genders"]
                               or any(g not in (1, 2) or isinstance(g, bool) for g in t["genders"])):
            raise _Inv("targeting.genders invalido")
        sid = self._meta_id(cli, c, "MS")
        c.setdefault("conjuntos", []).append({
            "id": sid, "name": nome, "campaign_id": camp["id"], "status": st, "optimization_goal": meta,
            "billing_event": "IMPRESSIONS", "targeting": t, "updated_hora": self.m["horas"],
            "criado_hora": self.m["horas"]})
        return Resposta(200, {"id": sid})

    def _mc_adimages(self, cli, c, p):
        nome = self._txt(p.get("name"), "name")
        b = p.get("bytes")
        if not isinstance(b, str) or not b:
            raise _Inv("bytes obrigatorio")
        try:
            bruto = base64.b64decode(b, validate=True)
        except Exception:
            raise _Inv("bytes nao e base64")
        if not bruto or len(bruto) > 2 * 1024 * 1024:
            raise _Inv("bytes vazio ou maior que 2 MB")
        h = "SIMHASH-" + hashlib.sha256(bruto).hexdigest()[:8]
        c.setdefault("imagens", {})[h] = nome
        return Resposta(200, {"images": {nome: {"hash": h, "url": f"sim://imagem/{h}"}}})

    def _mc_adcreatives(self, cli, c, p):
        nome = self._txt(p.get("name"), "name")
        o = self._json(p.get("object_story_spec"), "object_story_spec")
        if o.get("page_id") != f"SIM-PAGE-{sufixo(cli)}":
            raise _Inv("page_id invalido")
        ld = o.get("link_data")
        if not isinstance(ld, dict):
            raise _Inv("link_data obrigatorio")
        link = self._txt(ld.get("link"), "link", 2000)
        if not link.startswith("https://"):
            raise _Inv("link deve comecar com https://")
        self._txt(ld.get("message"), "message", 2000)
        self._txt(ld.get("name"), "link_data.name")
        if ld.get("image_hash") is not None and ld["image_hash"] not in c.get("imagens", {}):
            raise _Inv("image_hash inexistente")
        cta = ld.get("call_to_action")
        if not isinstance(cta, dict):
            raise _Inv("call_to_action obrigatorio")
        self._enum(cta.get("type"), "call_to_action.type", ("SHOP_NOW", "LEARN_MORE", "SIGN_UP", "CONTACT_US"))
        kid = self._meta_id(cli, c, "MK")
        c.setdefault("criativos", []).append({"id": kid, "name": nome, "object_story_spec": o,
                                              "criado_hora": self.m["horas"]})
        return Resposta(200, {"id": kid})

    def _mc_ads(self, cli, c, p):
        nome = self._txt(p.get("name"), "name")
        conj = next((x for x in c.get("conjuntos", []) if x["id"] == p.get("adset_id")), None)
        if conj is None:
            raise _Inv("adset_id inexistente")
        cr = self._json(p.get("creative"), "creative")
        if not any(x["id"] == cr.get("creative_id") for x in c.get("criativos", [])):
            raise _Inv("creative_id inexistente")
        st = self._enum(p.get("status"), "status", ("ACTIVE", "PAUSED"))
        aid = self._meta_id(cli, c, "MA")
        r = rng(self.m["semente"], cli, aid, "criado")
        reprova = bool(self.consumir("revisao-reprova", "meta"))
        c["anuncios"].append({
            "id": aid, "name": nome, "campaign_id": conj["campaign_id"], "adset_id": conj["id"], "status": st,
            "peso": round(r.uniform(0.5, 1.5), 4), "ctr": round(r.uniform(0.003, 0.025), 5),
            "cpa": round(r.uniform(15, 150), 2), "updated_hora": self.m["horas"], "criado": True,
            "criado_hora": self.m["horas"], "creative_id": cr["creative_id"], "reprova": reprova})
        return Resposta(200, {"id": aid})

    # ---- Google
    def _g_aprov(self, ad):
        """(reviewStatus, approvalStatus) do anuncio criado."""
        if self.m["horas"] < ad["criado_hora"] + HORAS_REVISAO:
            return "REVIEW_IN_PROGRESS", "UNKNOWN"
        return "REVIEWED", ("DISAPPROVED" if ad["reprova"] else "APPROVED")

    def _g_criterios_estado(self, g):
        out = []
        for k in g.get("palavras", []):
            d = {"id": k["id"], "tipo": "palavra", "texto": k["texto"], "negativo": k["negativo"],
                 "alvo_id": k["grupo_id"]}
            if not k["negativo"]:
                d["status"] = k["status"]
                d["lance_centavos"] = k["cpc_micros"] // 10000 if k.get("cpc_micros") else None
            out.append(d)
        out += [{"id": k["id"], "tipo": "negativa" if k["negativo"] else "regiao", "texto": k["texto"],
                 "negativo": k["negativo"], "alvo_id": k["campanha_id"]} for k in g.get("criterios_camp", [])]
        return sorted(out, key=lambda x: int(x["id"]))

    def _g_linhas(self, cli, nome):
        g = self.m["clientes"][cli]["google"]
        cust = g["conta"]
        rn = lambda t, i: f"customers/{cust}/{t}/{i}"
        if nome == "grupos":
            return [{"adGroup": {"resourceName": rn("adGroups", x["id"]), "id": x["id"], "name": x["name"],
                                 "status": x["status"], "campaign": rn("campaigns", x["campanha_id"])}}
                    for x in g.get("grupos", [])]
        if nome == "anuncios":
            out = []
            for x in g.get("anuncios", []):
                rev, apr = self._g_aprov(x)
                out.append({"adGroupAd": {
                    "resourceName": rn("adGroupAds", f"{x['grupo_id']}~{x['id']}"),
                    "adGroup": rn("adGroups", x["grupo_id"]), "status": x["status"], "ad": {"id": x["id"]},
                    "policySummary": {"approvalStatus": apr, "reviewStatus": rev}}})
            return out
        if nome == "palavras_lance":
            out = self._g_linhas(cli, "palavras")
            for lin, x in zip(out, g.get("palavras", [])):
                if x.get("cpc_micros"):
                    lin["adGroupCriterion"]["cpcBidMicros"] = str(x["cpc_micros"])
            return out
        if nome == "palavras":
            return [{"adGroupCriterion": {
                "resourceName": rn("adGroupCriteria", f"{x['grupo_id']}~{x['id']}"), "criterionId": x["id"],
                "adGroup": rn("adGroups", x["grupo_id"]), "negative": x["negativo"], "status": x["status"],
                "keyword": {"text": x["texto"], "matchType": x["match"]}}} for x in g.get("palavras", [])]
        if nome == "orcamentos":
            out = [{"campaignBudget": {"resourceName": rn("campaignBudgets", x["budget_id"]),
                                       "id": x["budget_id"], "name": f"Orcamento {x['name']}",
                                       "amountMicros": str(x["orcamento_micros"])}}
                   for x in g["campanhas"] if not x.get("criada")]
            out += [{"campaignBudget": {"resourceName": rn("campaignBudgets", x["id"]), "id": x["id"],
                                        "name": x["name"], "amountMicros": str(x["amount_micros"])}}
                    for x in g.get("orcamentos", [])]
            return out
        out = []
        for x in g.get("criterios_camp", []):
            d = {"resourceName": rn("campaignCriteria", f"{x['campanha_id']}~{x['id']}"), "criterionId": x["id"],
                 "campaign": rn("campaigns", x["campanha_id"]), "negative": x["negativo"]}
            if x["negativo"]:
                d["keyword"] = {"text": x["texto"], "matchType": x["match"]}
            else:
                d["location"] = {"geoTargetConstant": x["texto"]}
            out.append({"campaignCriterion": d})
        return out

    def _g_id(self, cli, g, tipo):
        base, ini, maxk = {"camp": (1001, 2, 99), "orc": (2001, 2, 99), "grp": (3001, 0, 97),
                           "ad": (4001, 0, 97), "crit": (5001, 0, 97)}[tipo]
        seq = g.setdefault("seq", {"camp": 2, "orc": 2, "grp": 0, "ad": 0, "crit": 0})
        k = seq[tipo]
        if k > maxk:
            raise _Inv("limite de recursos por tipo atingido")
        seq[tipo] = k + 1
        return str(base + 100 * self.m["ordem"].index(cli) + k)

    def _g_res(self, cust, tipo, valor, campo):
        mt = re.fullmatch(r"customers/([^/]+)/%s/([^/]+)" % tipo, str(valor or ""))
        if not mt or mt[1] != cust:
            raise _Inv(f"{campo} invalido")
        return mt[2]

    def _g_criar(self, cli, cust, rec, dados):
        pre = self._gate_criacao("google", cli, rec)
        if pre is not None:
            return pre
        ops = dados.get("operations")
        if not isinstance(ops, list) or not ops or not all(isinstance(o, dict) and isinstance(o.get("create"), dict)
                                                          and set(o) == {"create"} for o in ops):
            return self.erro("google", "parametro-invalido", msg="operations invalido")
        g = self.m["clientes"][cli]["google"]
        snap = copy.deepcopy(g)
        try:
            res = [{"resourceName": f"customers/{cust}/{rec}/{getattr(self, '_gc_' + rec)(cli, cust, g, o['create'])}"}
                   for o in ops]
        except _Inv as e:
            self.m["clientes"][cli]["google"] = snap
            return self.erro("google", "parametro-invalido", msg=str(e))
        return Resposta(200, {"results": res})

    def _gc_campaignBudgets(self, cli, cust, g, d):
        nome = self._txt(d.get("name"), "name", 255)
        micros = self._int(d.get("amountMicros"), "amountMicros")
        if micros < 1_000_000:
            raise _Inv("amountMicros minimo 1000000")
        self._enum(d.get("deliveryMethod"), "deliveryMethod", ("STANDARD",))
        if d.get("explicitlyShared") is not False:
            raise _Inv("explicitlyShared deve ser false")
        oid = self._g_id(cli, g, "orc")
        g.setdefault("orcamentos", []).append({"id": oid, "name": nome, "amount_micros": micros,
                                               "campanha_id": None, "criado_hora": self.m["horas"]})
        return oid

    def _gc_campaigns(self, cli, cust, g, d):
        nome = self._txt(d.get("name"), "name", 255)
        st = self._enum(d.get("status"), "status", ("PAUSED", "ENABLED"))
        self._enum(d.get("advertisingChannelType"), "advertisingChannelType", ("SEARCH",))
        bid = self._g_res(cust, "campaignBudgets", d.get("campaignBudget"), "campaignBudget")
        orc = next((o for o in g.get("orcamentos", []) if o["id"] == bid), None)
        if orc is None:
            raise _Inv("campaignBudget inexistente")
        if orc["campanha_id"] is not None:
            raise _Inv("campaignBudget ja usado por outra campanha")
        if ("manualCpc" in d) == ("maximizeConversions" in d):
            raise _Inv("informe manualCpc ou maximizeConversions")
        lance = "manualCpc" if "manualCpc" in d else "maximizeConversions"
        if not isinstance(d[lance], dict):
            raise _Inv(f"{lance} invalido")
        ns = d.get("networkSettings")
        if not isinstance(ns, dict) or not all(isinstance(ns.get(k), bool) for k in
                                               ("targetGoogleSearch", "targetSearchNetwork", "targetContentNetwork")):
            raise _Inv("networkSettings invalido")
        if self.consumir("nasce-ativa", "google"):
            st = "ENABLED"
        cid = self._g_id(cli, g, "camp")
        r = rng(self.m["semente"], cli, cid, "criado")
        g["campanhas"].append({"id": cid, "name": nome, "status": st, "budget_id": bid,
                               "orcamento_micros": orc["amount_micros"],
                               "ctr": round(r.uniform(0.003, 0.025), 5), "cpa": round(r.uniform(15, 150), 2),
                               "criada": True, "criado_hora": self.m["horas"], "updated_hora": self.m["horas"],
                               "lance": lance, "rede": ns})
        orc["campanha_id"] = cid
        return cid

    def _camp_criada(self, g, cust, valor, campo):
        cid = self._g_res(cust, "campaigns", valor, campo)
        camp = next((x for x in g["campanhas"] if x["id"] == cid and x.get("criada")), None)
        if camp is None:
            raise _Inv(f"{campo} inexistente ou semeada")
        return camp

    def _grupo(self, g, cust, valor, campo="adGroup"):
        gid = self._g_res(cust, "adGroups", valor, campo)
        grp = next((x for x in g.get("grupos", []) if x["id"] == gid), None)
        if grp is None:
            raise _Inv(f"{campo} inexistente")
        return grp

    def _gc_adGroups(self, cli, cust, g, d):
        nome = self._txt(d.get("name"), "name", 255)
        camp = self._camp_criada(g, cust, d.get("campaign"), "campaign")
        st = self._enum(d.get("status"), "status", ("ENABLED", "PAUSED"))
        self._enum(d.get("type"), "type", ("SEARCH_STANDARD",))
        cpc = None
        if d.get("cpcBidMicros") is not None:
            cpc = self._int(d["cpcBidMicros"], "cpcBidMicros")
            if cpc <= 0:
                raise _Inv("cpcBidMicros invalido")
        gid = self._g_id(cli, g, "grp")
        g.setdefault("grupos", []).append({"id": gid, "name": nome, "campanha_id": camp["id"], "status": st,
                                           "cpc_micros": cpc, "criado_hora": self.m["horas"]})
        return gid

    def _gc_adGroupAds(self, cli, cust, g, d):
        grp = self._grupo(g, cust, d.get("adGroup"))
        st = self._enum(d.get("status"), "status", ("ENABLED", "PAUSED"))
        ad = d.get("ad")
        if not isinstance(ad, dict):
            raise _Inv("ad obrigatorio")
        urls = ad.get("finalUrls")
        if not isinstance(urls, list) or not urls or not all(isinstance(u, str) and u.startswith("https://") for u in urls):
            raise _Inv("finalUrls deve ter URLs https://")
        rsa = ad.get("responsiveSearchAd")
        if not isinstance(rsa, dict):
            raise _Inv("responsiveSearchAd obrigatorio")

        def textos(chave, lo, hi, maxc):
            lista = rsa.get(chave)
            if not isinstance(lista, list) or not lo <= len(lista) <= hi:
                raise _Inv(f"{chave} deve ter de {lo} a {hi} itens")
            out = []
            for t in lista:
                out.append(self._txt(t.get("text") if isinstance(t, dict) else None, f"{chave}.text", maxc))
            return out
        hs, ds = textos("headlines", 3, 15, 30), textos("descriptions", 2, 4, 90)
        aid = self._g_id(cli, g, "ad")
        g.setdefault("anuncios", []).append({
            "id": aid, "grupo_id": grp["id"], "status": st, "final_urls": urls, "headlines": hs, "descriptions": ds,
            "criado_hora": self.m["horas"], "reprova": bool(self.consumir("revisao-reprova", "google"))})
        return f"{grp['id']}~{aid}"

    def _kw(self, d, campo="keyword"):
        kw = d.get("keyword")
        if not isinstance(kw, dict):
            raise _Inv(f"{campo} obrigatorio")
        return (self._txt(kw.get("text"), f"{campo}.text", 80),
                self._enum(kw.get("matchType"), f"{campo}.matchType", ("EXACT", "PHRASE", "BROAD")))

    def _gc_adGroupCriteria(self, cli, cust, g, d):
        grp = self._grupo(g, cust, d.get("adGroup"))
        st = self._enum(d.get("status"), "status", ("ENABLED", "PAUSED"))
        neg = d.get("negative", False)
        if not isinstance(neg, bool):
            raise _Inv("negative invalido")
        texto, mt = self._kw(d)
        kid = self._g_id(cli, g, "crit")
        g.setdefault("palavras", []).append({"id": kid, "grupo_id": grp["id"], "status": st, "texto": texto,
                                             "match": mt, "negativo": neg, "criado_hora": self.m["horas"],
                                             "cpc_micros": None, "hist": [[self.hoje(), st]]})
        return f"{grp['id']}~{kid}"

    def _gc_campaignCriteria(self, cli, cust, g, d):
        camp = self._camp_criada(g, cust, d.get("campaign"), "campaign")
        neg = d.get("negative", False)
        if not isinstance(neg, bool):
            raise _Inv("negative invalido")
        if neg:
            if "location" in d:
                raise _Inv("location nao vale para negativa")
            texto, mt = self._kw(d)
        else:
            if "keyword" in d:
                raise _Inv("keyword so vale com negative=true")
            loc = d.get("location")
            geo = loc.get("geoTargetConstant") if isinstance(loc, dict) else None
            if geo not in REGIOES_GOOGLE:
                raise _Inv("location.geoTargetConstant invalido")
            texto, mt = geo, None
        kid = self._g_id(cli, g, "crit")
        g.setdefault("criterios_camp", []).append({"id": kid, "campanha_id": camp["id"], "negativo": neg,
                                                   "texto": texto, "match": mt, "criado_hora": self.m["horas"]})
        return f"{camp['id']}~{kid}"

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
        if nome in ("nasce-ativa", "revisao-reprova", "erro-recurso") and cfg.get("plataforma") not in ("meta", "google"):
            return Resposta(400, {"erro": "plataforma obrigatoria (meta ou google)"})
        if nome == "erro-recurso" and cfg.get("recurso") not in (RECURSOS_META | RECURSOS_GOOGLE):
            return Resposta(400, {"erro": "recurso invalido"})
        if nome in ("termo-ruim", "sem-termos"):
            if not cfg.get("cliente") or not any(sufixo(str(cfg["cliente"])) == sufixo(c)
                                                 for c in self.m["clientes"]):
                return Resposta(400, {"erro": "cliente obrigatorio (e existente)"})
            if nome == "termo-ruim":
                if not isinstance(cfg.get("termo"), str) or not cfg["termo"].strip():
                    return Resposta(400, {"erro": "termo obrigatorio"})
                cfg["desde_dia"] = self.hoje()
        if nome == "sem-permissao-criacao" and not cfg.get("cliente"):
            return Resposta(400, {"erro": "cliente obrigatorio"})
        if nome in ("pagina-fora", "pagina-lenta", "pixel-parado", "pedidos-fora"):
            if not cfg.get("cliente") or not any(sufixo(str(cfg["cliente"])) == sufixo(c)
                                                 for c in self.m["clientes"]):
                return Resposta(400, {"erro": "cliente obrigatorio (e existente)"})
            if nome == "pagina-lenta":
                try:
                    cfg["ms"] = int(cfg.get("ms", 6000))
                except (TypeError, ValueError):
                    return Resposta(400, {"erro": "ms invalido"})
                if cfg["ms"] < 0:
                    return Resposta(400, {"erro": "ms invalido"})
            if nome == "pixel-parado":
                cfg["desde_dia"] = self.hoje()
        if nome == "atribuicao-inflada":
            if cfg.get("plataforma") not in ("meta", "google"):
                return Resposta(400, {"erro": "plataforma obrigatoria (meta ou google)"})
            try:
                cfg["fator"] = float(cfg.get("fator", 2.0))
            except (TypeError, ValueError):
                return Resposta(400, {"erro": "fator invalido"})
            if cfg["fator"] <= 0:
                return Resposta(400, {"erro": "fator invalido"})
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
            for a, e in zip(c["meta"]["anuncios"], ma):
                if a.get("criado"):
                    e["adset_id"] = a["adset_id"]
                    e["revisao"] = ("reprovado" if a.get("reprova") else "aprovado") \
                        if m["horas"] >= a["criado_hora"] + HORAS_REVISAO else "pendente"
            cm, cg = c["meta"], c["google"]
            clientes[cli] = {"meta": {"conta": cm["conta"], "campanhas": mc, "anuncios": ma,
                                      "conjuntos": [{"id": x["id"], "name": x["name"], "campaign_id": x["campaign_id"],
                                                     "status": x["status"]} for x in cm.get("conjuntos", [])],
                                      "criativos": [{"id": x["id"], "name": x["name"]} for x in cm.get("criativos", [])],
                                      "imagens": list(cm.get("imagens", {}))},
                             "google": {"conta": cg["conta"], "campanhas": gc,
                                        "orcamentos": [{"id": o["id"], "name": o["name"],
                                                        "orcamento_centavos": o["amount_micros"] // 10000,
                                                        "campanha_id": o["campanha_id"]}
                                                       for o in cg.get("orcamentos", [])],
                                        "grupos": [{"id": x["id"], "name": x["name"], "campanha_id": x["campanha_id"],
                                                    "status": x["status"]} for x in cg.get("grupos", [])],
                                        "anuncios": [{"id": x["id"], "grupo_id": x["grupo_id"], "status": x["status"],
                                                      "aprovacao": self._g_aprov(x)[1]} for x in cg.get("anuncios", [])],
                                        "criterios": self._g_criterios_estado(cg)},
                             "loja": self._estado_loja(cli),
                             "conversoes_recebidas": self._estado_conv(cli)}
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

    # ------------------------------------------------------------ v1.3: loja, conversoes, valor
    @staticmethod
    def _cfg_cliente(cen, cli):
        alvo = cen["cfg"].get("cliente")
        return bool(alvo) and sufixo(str(alvo)) == sufixo(cli)

    def _lj(self, cli):
        return self.m.setdefault("loja", {}).setdefault(cli, {"pedidos": [], "feitos": {}, "prox": 1})

    def _cv(self, cli):
        cv = self.m.setdefault("conv", {}).setdefault(cli, {})
        cv.setdefault("meta", {"vistos": {}, "unicos": 0, "repetidos": 0})
        cv.setdefault("google", {"vistos": {}, "unicos": 0, "duplicados": 0})
        return cv

    def _fator_inflada(self, plat) -> float:
        cen = self.cens("atribuicao-inflada", plat)
        return float(cen[0]["cfg"].get("fator", 2.0)) if cen else 1.0

    def _n_verdadeiras(self, plat, eid, dia, cpa) -> int:
        """Conversoes VERDADEIRAS do dia (antes do atraso de atribuicao). Na Meta e o mesmo
        'origem' inteiro de _metricas (mesmo gerador, mesma ordem de sorteio)."""
        gasto = self._gasto_dia(eid, dia)
        if plat == "meta":
            r = rng(self.m["semente"], eid, dia)
            r.uniform(60, 120)
            return int(gasto / cpa + r.random())
        return int(gasto / cpa + rng(self.m["semente"], eid, dia, "loja").random())

    def _materializar(self, h0, h1):
        """Cria os pedidos das horas [h0, h1): um por conversao verdadeira nova + organicos."""
        m = self.m
        sem = m["semente"]
        d_ini = INICIO.date()
        for cli, c in m["clientes"].items():
            lj = self._lj(cli)
            novos = []
            dias = sorted({self.dia_da_hora(h) for h in (h0, h1 - 1)})
            if len(dias) == 2:
                a, b = date.fromisoformat(dias[0]), date.fromisoformat(dias[1])
                dias = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
            for dia in dias:
                dsh = (date.fromisoformat(dia) - d_ini).days * 24
                ini, fim = max(h0, dsh) * 3600, min(h1, dsh + 24) * 3600
                if fim <= ini:
                    continue
                ents = [("meta", a["id"], a["campaign_id"], a["cpa"]) for a in c["meta"]["anuncios"]]
                ents += [("google", g["id"], g["id"], g["cpa"]) for g in c["google"]["campanhas"]]
                for plat, eid, camp, cpa in ents:
                    n = self._n_verdadeiras(plat, eid, dia, cpa)
                    chave = f"{eid}|{dia}"
                    feitos = lj["feitos"].get(chave, 0)
                    for j in range(feitos, n):
                        t = ini + int(rng(sem, cli, "loja", "t", eid, dia, j).uniform(0, fim - ini))
                        novos.append({"t": min(t, fim - 1), "ent": eid, "j": j, "dia": dia,
                                      "plat": plat, "camp": camp})
                    lj["feitos"][chave] = max(feitos, n)
                no = rng(sem, cli, "loja", dia).randint(0, 3)  # organicos do dia (0 a 3)
                for j in range(no):
                    r = rng(sem, cli, "loja", dia, "org", j)
                    t = dsh * 3600 + r.randrange(24) * 3600 + r.randrange(3600)
                    if ini <= t < fim:
                        novos.append({"t": t, "ent": "~organico", "j": j, "dia": dia, "plat": None, "camp": None})
            novos.sort(key=lambda p: (p["t"], p["ent"], p["j"]))
            for p in novos:
                n = lj["prox"]
                lj["prox"] += 1
                pid = f"SIM-P-{sufixo(cli)}-{n}"
                r = rng(sem, cli, pid, p["dia"])
                p["id"], p["n"] = pid, n
                p["valor"] = r.choices(PRODUTOS, weights=PESOS_PRODUTOS)[0]
                x = r.random()
                p["final"] = "pago" if x < 0.90 else ("cancelado" if x < 0.96 else "devolvido")
                p["consent"] = r.random() < 0.80
                p["email"] = (hashlib.sha256(f"cliente{n}@sim.example".encode()).hexdigest()
                              if r.random() < 0.90 else None)
                if p["plat"] == "meta":
                    p["utm_source"], p["utm_campaign"] = "meta", p["camp"]
                    p["clique_id"] = f"fbclid-{r.getrandbits(32):08x}"
                elif p["plat"] == "google":
                    p["utm_source"], p["utm_campaign"] = "google", p["camp"]
                    p["clique_id"] = f"gclid-{r.getrandbits(32):08x}"
                else:
                    p["utm_source"] = p["utm_campaign"] = p["clique_id"] = None
                lj["pedidos"].append(p)

    def _status_pedido(self, p) -> str:
        if p["final"] == "devolvido" and self.m["horas"] * 3600 < p["t"] + DIAS_DEVOLUCAO * 86400:
            return "pago"
        return p["final"]

    def _valores_loja(self, cli) -> dict:
        """(entidade, dia) -> valores (centavos) dos pedidos, na ordem de criacao (todos os status)."""
        out = {}
        for p in sorted(self._lj(cli)["pedidos"], key=lambda p: (p["ent"], p["dia"], p["j"])):
            if p["ent"] != "~organico":
                out.setdefault((p["ent"], p["dia"]), []).append(p["valor"])
        return out

    def _valor_meta(self, ad, dia, conv, vals) -> float:
        """Valor (centavos) que a Meta 'acha': soma dos pedidos das conv atribuidas, x visualizacao."""
        lst = vals.get((ad["id"], dia), [])
        k = min(int(conv), len(lst))
        if k <= 0:
            return 0.0
        fat = self._fator_inflada("meta")
        f = fat if self.cens("atribuicao-inflada", "meta") else VISUALIZACAO
        u = rng(self.m["semente"], ad["id"], dia, "vis").uniform(0.97, 1.03)
        krep = int(k * f * u + 1e-9)
        return sum(lst[:k]) * krep / k

    def _estado_loja(self, cli):
        ps = self._lj(cli)["pedidos"]
        pagos = [p for p in ps if self._status_pedido(p) == "pago"]
        return {"pedidos": len(ps), "pagos": len(pagos), "receita_paga_centavos": sum(p["valor"] for p in pagos)}

    def _estado_conv(self, cli):
        cv = self._cv(cli)
        return {"meta": {"unicos": cv["meta"]["unicos"], "repetidos": cv["meta"]["repetidos"]},
                "google": {"unicos": cv["google"]["unicos"], "duplicados": cv["google"]["duplicados"]}}

    # -- rotas da loja
    def _loja_rota(self, metodo, partes, q, hdrs):
        if metodo != "GET" or len(partes) != 3 or partes[2] not in ("pedidos", "pagina"):
            return Resposta(404, {"erro": "rota inexistente"})
        cli, sub = partes[1], partes[2]
        if cli not in self.m["clientes"]:
            return Resposta(404, {"erro": "cliente desconhecido"})
        if sub == "pagina":
            if any(self._cfg_cliente(cn, cli) for cn in self.cens("pagina-fora")):
                return Resposta(503, {"erro": "pagina-fora"})
            ms = rng(self.m["semente"], cli, "loja", "pagina", self.m["horas"]).randint(300, 900)
            for cn in self.cens("pagina-lenta"):
                if self._cfg_cliente(cn, cli):
                    ms = int(cn["cfg"].get("ms", 6000))
            html = (f"<!doctype html><html><head><meta charset=\"utf-8\"><title>SIMULADO Loja {sufixo(cli)}"
                    f"</title></head><body>\n<!-- SIMULADO pixel SIM-PIXEL-{sufixo(cli)} -->\n"
                    f"<h1>SIMULADO Loja {sufixo(cli)}</h1><p>Pagina de destino simulada.</p></body></html>\n")
            return Resposta(200, html, {"X-Tempo-Ms": str(ms)})
        if any(self._cfg_cliente(cn, cli) for cn in self.cens("pedidos-fora")):
            return Resposta(503, {"erro": "pedidos-fora"})
        aut = hdrs.get("authorization") or ""
        if not aut.lower().startswith("bearer ") or not aut[7:].strip().startswith("SIMLOJA-"):
            return Resposta(401, {"erro": "sem-token"})
        if aut[7:].strip() != f"SIMLOJA-{cli}":
            return Resposta(403, {"erro": "sem-permissao"})
        try:
            desde = date.fromisoformat(q["desde"]) if q.get("desde") else None
            ate = date.fromisoformat(q["ate"]) if q.get("ate") else None
        except ValueError:
            return Resposta(400, {"erro": "data-invalida"})
        saida = []
        for p in sorted(self._lj(cli)["pedidos"], key=lambda p: (p["t"], p["n"])):
            if p["t"] > self.m["horas"] * 3600:
                continue
            quando = INICIO + timedelta(seconds=p["t"])
            if (desde and quando.date() < desde) or (ate and quando.date() > ate):
                continue
            saida.append({"id": p["id"], "criado_em": quando.isoformat(), "valor_centavos": p["valor"],
                          "status": self._status_pedido(p), "utm_source": p["utm_source"],
                          "utm_campaign": p["utm_campaign"], "clique_id": p["clique_id"],
                          "consentimento": p["consent"], "email_sha256": p["email"]})
        return Resposta(200, {"pedidos": saida})

    # -- envio de conversoes: Meta (Conversions API)
    def _meta_eventos(self, cli, pixel, params):
        dono = next((c for c in self.m["clientes"] if f"SIM-PIXEL-{sufixo(c)}" == pixel), None)
        if dono is None:
            return self.erro("meta", "parametro-invalido", msg="(#100) pixel inexistente")
        if dono != cli:
            return self.erro("meta", "sem-permissao")
        bruto = params.get("data")
        if isinstance(bruto, str):
            try:
                bruto = json.loads(bruto)
            except ValueError:
                return self.erro("meta", "parametro-invalido", msg="(#100) data nao e JSON")
        if not isinstance(bruto, list) or not bruto or len(bruto) > 1000:
            return self.erro("meta", "parametro-invalido", msg="(#100) data deve ser lista de 1 a 1000 eventos")
        t_now = self.m["horas"] * 3600
        epoch_now = EPOCH_INICIO + t_now
        for i, ev in enumerate(bruto):
            if not isinstance(ev, dict) or not isinstance(ev.get("event_name"), str) or not ev["event_name"]:
                return self.erro("meta", "parametro-invalido", msg=f"(#100) data[{i}].event_name invalido")
            et = ev.get("event_time")
            if isinstance(et, bool) or not isinstance(et, int):
                return self.erro("meta", "parametro-invalido", msg=f"(#100) data[{i}].event_time invalido")
            if et < epoch_now - DIAS_EVENTO_MAX * 86400:
                return self.erro("meta", "parametro-invalido",
                                 msg=f"(#100) data[{i}].event_time mais de {DIAS_EVENTO_MAX} dias no passado")
            cd = ev.get("custom_data")
            if cd is not None:
                if not isinstance(cd, dict):
                    return self.erro("meta", "parametro-invalido", msg=f"(#100) data[{i}].custom_data invalido")
                v = cd.get("value")
                if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                    return self.erro("meta", "parametro-invalido", msg=f"(#100) data[{i}].custom_data.value invalido")
            if ev.get("event_id") is not None and not isinstance(ev["event_id"], str):
                return self.erro("meta", "parametro-invalido", msg=f"(#100) data[{i}].event_id invalido")
        meta = self._cv(cli)["meta"]
        meta["vistos"] = {k: t for k, t in meta["vistos"].items() if t_now - t < HORAS_DEDUP_META * 3600}
        for ev in bruto:
            eid = ev.get("event_id")
            if eid and eid in meta["vistos"]:
                meta["repetidos"] += 1
            else:
                meta["unicos"] += 1
                if eid:
                    meta["vistos"][eid] = t_now
        return Resposta(200, {"events_received": len(bruto), "fbtrace_id": f"SIM{self.m['seq']:08d}"})

    # -- envio de conversoes: Google (conversoes offline por clique)
    def _g_upload(self, cli, cust, dados):
        convs = dados.get("conversions")
        if not isinstance(convs, list) or not convs or len(convs) > 2000:
            return self.erro("google", "parametro-invalido", msg="conversions deve ser lista de 1 a 2000")
        parcial = dados.get("partialFailure") is True
        for i, c in enumerate(convs):
            if not isinstance(c, dict):
                return self.erro("google", "parametro-invalido", msg=f"conversions[{i}] invalido")
            if not isinstance(c.get("gclid"), str) or not c["gclid"].startswith("gclid-"):
                return self.erro("google", "parametro-invalido", msg=f"conversions[{i}].gclid invalido")
            if not isinstance(c.get("conversionAction"), str) or \
                    not re.fullmatch(r"customers/%s/conversionActions/\d+" % re.escape(cust), c["conversionAction"]):
                return self.erro("google", "parametro-invalido", msg=f"conversions[{i}].conversionAction invalido")
            if not isinstance(c.get("conversionDateTime"), str) or not RE_DATA_GOOGLE.fullmatch(c["conversionDateTime"]):
                return self.erro("google", "parametro-invalido", msg=f"conversions[{i}].conversionDateTime invalido")
            v = c.get("conversionValue")
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                return self.erro("google", "parametro-invalido", msg=f"conversions[{i}].conversionValue invalido")
            if c.get("orderId") is not None and not isinstance(c["orderId"], str):
                return self.erro("google", "parametro-invalido", msg=f"conversions[{i}].orderId invalido")
        g = self._cv(cli)["google"]
        vistos, locais, plano = g["vistos"], set(), []
        for i, c in enumerate(convs):
            oid = c.get("orderId")
            chave = f"{c['conversionAction']}|{oid}" if oid else None
            dup = bool(chave) and (chave in vistos or chave in locais)
            if chave:
                locais.add(chave)
            plano.append((i, c, chave, dup))
        if not parcial and any(d for *_, d in plano):
            return self.erro("google", "parametro-invalido", msg="DUPLICATE_ORDER_ID")
        results, erros = [], []
        for i, c, chave, dup in plano:
            if dup:
                g["duplicados"] += 1
                results.append({})
                erros.append({"errorCode": {"conversionUploadError": "DUPLICATE_ORDER_ID"},
                              "message": "DUPLICATE_ORDER_ID: a conversion with this orderId was already uploaded.",
                              "location": {"fieldPathElements": [{"fieldName": "conversions", "index": i},
                                                                 {"fieldName": "order_id"}]}})
            else:
                g["unicos"] += 1
                if chave:
                    vistos[chave] = self.m["horas"] * 3600
                results.append({k: c[k] for k in ("orderId", "gclid") if c.get(k) is not None})
        corpo = {"results": results}
        if erros:
            corpo["partialFailureError"] = {
                "code": 3, "message": f"Partial failure: DUPLICATE_ORDER_ID em {len(erros)} conversao(oes).",
                "details": [{"@type": "type.googleapis.com/google.ads.googleads.v22.errors.GoogleAdsFailure",
                             "errors": erros}]}
        return Resposta(200, corpo)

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
        if isinstance(r.corpo, str):
            dados = r.corpo.encode("utf-8")
            tipo = "text/html; charset=utf-8"
        else:
            dados = json.dumps(r.corpo).encode()
            tipo = "application/json"
        self.send_response(r.status)
        self.send_header("Content-Type", tipo)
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
