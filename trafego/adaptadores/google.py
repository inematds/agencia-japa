"""Adaptador Google Ads API (REST), campanhas de Pesquisa. Contrato: simulador/contrato/google/contrato.json."""
from __future__ import annotations

import json
import os

from .base import (Adaptador, ErroLimite, ErroParametro, ErroPermissao, ErroToken, ErroTransitorio)

CONSULTAS = {
    "campanhas": ("SELECT campaign.id, campaign.name, campaign.status, campaign.campaign_budget, "
                  "campaign_budget.amount_micros FROM campaign WHERE campaign.status != 'REMOVED'"),
    "metricas_dia": ("SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, "
                     "metrics.conversions FROM campaign WHERE segments.date BETWEEN '{since}' AND '{until}'"),
    "campanha_uma": ("SELECT campaign.id, campaign.status, campaign.campaign_budget, campaign_budget.amount_micros "
                     "FROM campaign WHERE campaign.id = {campanha_id}"),
    # contrato v1.2 (criação)
    "grupos": "SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.campaign FROM ad_group",
    "anuncios": ("SELECT ad_group_ad.ad.id, ad_group_ad.ad_group, ad_group_ad.status, "
                 "ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.review_status FROM ad_group_ad"),
    "palavras": ("SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, ad_group_criterion.keyword.text, "
                 "ad_group_criterion.keyword.match_type, ad_group_criterion.negative, ad_group_criterion.status "
                 "FROM ad_group_criterion"),
    "metricas_valor": ("SELECT campaign.id, segments.date, metrics.cost_micros, metrics.conversions, "
                       "metrics.conversions_value FROM campaign WHERE segments.date BETWEEN '{since}' AND '{until}'"),
    # contrato v1.4 (Pesquisa completa)
    "termo": ("SELECT campaign.id, ad_group.id, search_term_view.search_term, segments.keyword.ad_group_criterion, segments.date, "
              "metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions FROM search_term_view "
              "WHERE segments.date BETWEEN '{since}' AND '{until}'"),
    "palavra": ("SELECT campaign.id, ad_group.id, ad_group_criterion.criterion_id, segments.date, metrics.cost_micros, "
                "metrics.impressions, metrics.clicks, metrics.conversions FROM keyword_view "
                "WHERE segments.date BETWEEN '{since}' AND '{until}'"),
    "regiao": ("SELECT campaign.id, segments.geo_target_region, segments.date, metrics.cost_micros, metrics.impressions, "
               "metrics.clicks, metrics.conversions FROM geographic_view WHERE segments.date BETWEEN '{since}' AND '{until}'"),
    "palavras_lance": ("SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, ad_group_criterion.keyword.text, "
                       "ad_group_criterion.keyword.match_type, ad_group_criterion.negative, ad_group_criterion.status, "
                       "ad_group_criterion.cpc_bid_micros FROM ad_group_criterion"),
    "orcamentos": "SELECT campaign_budget.id, campaign_budget.name, campaign_budget.amount_micros FROM campaign_budget",
    "criterios_campanha": ("SELECT campaign_criterion.criterion_id, campaign_criterion.campaign, campaign_criterion.negative, "
                           "campaign_criterion.location.geo_target_constant, campaign_criterion.keyword.text, "
                           "campaign_criterion.keyword.match_type FROM campaign_criterion"),
}
RECURSOS_CRIACAO = ("campaignBudgets", "campaigns", "adGroups", "adGroupAds", "adGroupCriteria", "campaignCriteria")
MICROS_POR_CENTAVO = 10_000


def _status(s: str) -> str:
    return {"ENABLED": "ATIVO", "PAUSED": "PAUSADO"}.get(s, "OUTRO")


def _cid(conta: str) -> str:
    return conta.replace("-", "") if not conta.startswith("SIM-") else conta


class AdaptadorGoogle(Adaptador):
    plataforma = "google"

    def __init__(self, *a, developer_token: str | None = None, login_customer_id: str | None = None, **kw):
        super().__init__(*a, **kw)
        self.versao = self.versao or os.environ.get("GOOGLE_ADS_API_VERSAO", "v22")
        self.developer_token = developer_token
        self.login_customer_id = login_customer_id

    def _classificar(self, status: int, dados: dict):
        e = dados.get("error", {}) if isinstance(dados, dict) else {}
        msg = e.get("message", f"HTTP {status}")
        st = e.get("status", "")
        if status == 401 or st == "UNAUTHENTICATED":
            return ErroToken(msg, status, dados)
        if status == 403 or st == "PERMISSION_DENIED":
            return ErroPermissao(msg, status, dados)
        if status == 429 or st == "RESOURCE_EXHAUSTED":
            return ErroLimite(msg, status, dados)
        if status >= 500 or st in ("INTERNAL", "UNAVAILABLE", "DEADLINE_EXCEEDED"):
            return ErroTransitorio(msg, status, dados)
        return ErroParametro(msg, status, dados)

    def _cab(self, chave: str | None = None) -> dict:
        cab = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        if self.developer_token:
            cab["developer-token"] = self.developer_token
        if self.login_customer_id:
            cab["login-customer-id"] = self.login_customer_id
        if chave:
            cab["X-Idempotencia"] = chave
        return cab

    def _post(self, conta: str, sufixo: str, corpo: dict, escrita: bool, chave: str | None = None) -> dict:
        url = f"{self.url_base}/{self.versao}/customers/{_cid(conta)}/{sufixo}"
        dados, _ = self.http.pedir("POST", url, json.dumps(corpo).encode(), self._cab(chave), escrita, self._classificar)
        return dados

    def _buscar(self, conta: str, consulta: str) -> list[dict]:
        saida, token, voltas = [], None, 0
        while True:
            voltas += 1
            if voltas > 500:
                raise ErroTransitorio("paginação sem fim")
            corpo = {"query": consulta}
            if token:
                corpo["pageToken"] = token
            d = self._post(conta, "googleAds:search", corpo, False)
            saida.extend(d.get("results", []))
            token = d.get("nextPageToken")
            if not token:
                return saida

    def sonda(self, conta: str) -> dict:
        self._conferir_id(conta)
        n = len(self._buscar(conta, CONSULTAS["campanhas"]))
        return {"conta": conta, "ativa": True, "campanhas": n}

    def listar(self, conta: str) -> list[dict]:
        self._conferir_id(conta)
        ents = []
        for r in self._buscar(conta, CONSULTAS["campanhas"]):
            c, b = r.get("campaign", {}), r.get("campaignBudget", {})
            ents.append({"entidade_id": str(c["id"]), "tipo": "campanha", "nome": c.get("name", ""), "pai_id": None,
                         "status": _status(c.get("status", "")), "status_plataforma": c.get("status", ""),
                         "orcamento_centavos": int(b["amountMicros"]) // MICROS_POR_CENTAVO if b.get("amountMicros") else None,
                         "orcamento_ref": c.get("campaignBudget") or b.get("resourceName"), "criado_em": None})
        return ents

    def metricas(self, conta: str, desde: str, ate: str) -> list[dict]:
        self._conferir_id(conta)
        saida = []
        for r in self._buscar(conta, CONSULTAS["metricas_dia"].format(since=desde, until=ate)):
            m = r.get("metrics", {})
            saida.append({"entidade_id": str(r["campaign"]["id"]), "pai_id": None, "dia": r["segments"]["date"],
                          "gasto_centavos": int(m.get("costMicros") or 0) // MICROS_POR_CENTAVO,
                          "impressoes": int(m.get("impressions") or 0), "cliques": int(m.get("clicks") or 0),
                          "conversoes": float(m.get("conversions") or 0), "frequencia": None})
        return saida

    def ler(self, conta: str, entidade: dict) -> dict:
        self._conferir_id(conta)
        rs = self._buscar(conta, CONSULTAS["campanha_uma"].format(campanha_id=int(entidade["entidade_id"])))
        if not rs:
            raise ErroParametro("campanha não encontrada")
        c, b = rs[0].get("campaign", {}), rs[0].get("campaignBudget", {})
        return {"status": _status(c.get("status", "")),
                "orcamento_centavos": int(b["amountMicros"]) // MICROS_POR_CENTAVO if b.get("amountMicros") else None}

    def escrever(self, conta, entidade, status=None, orcamento_centavos=None, chave=None) -> None:
        self._conferir_id(conta)
        cid = _cid(conta)
        if status is not None and orcamento_centavos is not None:
            raise ErroParametro("uma mudança por operação")
        if status is not None:
            corpo = {"operations": [{"update": {"resourceName": f"customers/{cid}/campaigns/{entidade['entidade_id']}",
                                                "status": {"ATIVO": "ENABLED", "PAUSADO": "PAUSED"}[status]},
                                     "updateMask": "status"}]}
            d = self._post(conta, "campaigns:mutate", corpo, True, chave)
        elif orcamento_centavos is not None:
            ref = entidade.get("orcamento_ref")
            if not ref:
                raise ErroParametro("campanha sem orçamento conhecido")
            corpo = {"operations": [{"update": {"resourceName": ref,
                                                "amountMicros": str(int(orcamento_centavos) * MICROS_POR_CENTAVO)},
                                     "updateMask": "amount_micros"}]}
            d = self._post(conta, "campaignBudgets:mutate", corpo, True, chave)
        else:
            raise ErroParametro("escrita vazia")
        if not d.get("results"):
            raise ErroParametro(f"escrita não confirmada: {d}")

    # --- criação (contrato v1.2): uma operação create por chamada; devolve o resourceName
    def criar(self, conta: str, recurso: str, campos: dict, chave: str | None = None) -> str:
        self._conferir_id(conta)
        if recurso not in RECURSOS_CRIACAO:
            raise ErroParametro(f"recurso de criação desconhecido: {recurso}")
        d = self._post(conta, f"{recurso}:mutate", {"operations": [{"create": campos}]}, True, chave)
        rs = d.get("results") or []
        if not rs or not rs[0].get("resourceName"):
            raise ErroParametro(f"criação não confirmada: {d}")
        return rs[0]["resourceName"]

    def pecas(self, conta: str) -> dict[str, list[dict]]:
        """Tudo o que existe na conta, por recurso (para achar peças pela referência ou pelo conteúdo)."""
        self._conferir_id(conta)
        out = {k: [] for k in RECURSOS_CRIACAO}
        for r in self._buscar(conta, CONSULTAS["campanhas"]):
            c = r.get("campaign", {})
            out["campaigns"].append({"id": c.get("resourceName") or str(c.get("id")), "num": str(c.get("id")),
                                     "nome": c.get("name", ""), "status": _status(c.get("status", "")),
                                     "pai": c.get("campaignBudget")})
        for r in self._buscar(conta, CONSULTAS["orcamentos"]):
            b = r.get("campaignBudget", {})
            out["campaignBudgets"].append({"id": b.get("resourceName"), "nome": b.get("name", ""), "status": None, "pai": None})
        for r in self._buscar(conta, CONSULTAS["grupos"]):
            g = r.get("adGroup", {})
            out["adGroups"].append({"id": g.get("resourceName"), "nome": g.get("name", ""),
                                    "status": _status(g.get("status", "")), "pai": g.get("campaign")})
        for r in self._buscar(conta, CONSULTAS["anuncios"]):
            a = r.get("adGroupAd", {})
            ps = a.get("policySummary", {}) or {}
            out["adGroupAds"].append({"id": a.get("resourceName"), "nome": "", "status": _status(a.get("status", "")),
                                      "pai": a.get("adGroup"), "aprovacao": ps.get("approvalStatus"),
                                      "revisao": ps.get("reviewStatus")})
        for r in self._buscar(conta, CONSULTAS["palavras"]):
            k = r.get("adGroupCriterion", {})
            kw = k.get("keyword", {}) or {}
            out["adGroupCriteria"].append({"id": k.get("resourceName"), "nome": f"{kw.get('text', '')}|{kw.get('matchType', '')}|{bool(k.get('negative'))}",
                                           "status": _status(k.get("status", "")), "pai": k.get("adGroup")})
        for r in self._buscar(conta, CONSULTAS["criterios_campanha"]):
            k = r.get("campaignCriterion", {})
            loc = (k.get("location") or {}).get("geoTargetConstant")
            kw = k.get("keyword") or {}
            nome = f"geo|{loc}" if loc else f"{kw.get('text', '')}|{kw.get('matchType', '')}|True"
            out["campaignCriteria"].append({"id": k.get("resourceName"), "nome": nome, "status": None, "pai": k.get("campaign")})
        return out

    # --- conversões (contrato v1.3)
    def valores(self, conta: str, desde: str, ate: str) -> list[dict]:
        """Conversões e valor ATRIBUÍDOS pelo Google, por campanha e dia."""
        self._conferir_id(conta)
        saida = []
        for r in self._buscar(conta, CONSULTAS["metricas_valor"].format(since=desde, until=ate)):
            m = r.get("metrics", {})
            reais = float(m.get("conversionsValue") or 0)
            saida.append({"campanha_id": str(r["campaign"]["id"]), "dia": r["segments"]["date"],
                          "conversoes": float(m.get("conversions") or 0), "valor_centavos": int(round(reais * 100))})
        return saida

    def enviar_conversoes(self, conta: str, conversoes: list[dict], chave: str | None = None) -> dict:
        """Conversões offline (uploadClickConversions, partialFailure): duplicadas voltam em partialFailureError."""
        self._conferir_id(conta)
        if not conversoes:
            return {"results": []}
        url = f"{self.url_base}/{self.versao}/customers/{_cid(conta)}:uploadClickConversions"
        dados, _ = self.http.pedir("POST", url, json.dumps({"conversions": conversoes, "partialFailure": True}).encode(),
                                   self._cab(chave), True, self._classificar)
        return dados

    # --- Pesquisa completa (contrato v1.4)
    def palavras(self, conta: str) -> list[dict]:
        """Palavras e negativas da conta, com a campanha de cada uma, o status e o lance próprio."""
        self._conferir_id(conta)
        grupos = {g.get("resourceName"): str(g.get("campaign", "")).rsplit("/", 1)[-1]
                  for g in (r.get("adGroup", {}) for r in self._buscar(conta, CONSULTAS["grupos"]))}
        out = []
        for r in self._buscar(conta, CONSULTAS["palavras_lance"]):
            k = r.get("adGroupCriterion", {})
            kw = k.get("keyword") or {}
            if not kw or k.get("adGroup") not in grupos:
                continue
            lance = k.get("cpcBidMicros")
            out.append({"ref": k["resourceName"], "campanha_id": grupos[k["adGroup"]], "grupo": k["adGroup"],
                        "texto": kw.get("text", ""), "tipo": kw.get("matchType", ""), "negativa": bool(k.get("negative")),
                        "status": _status(k.get("status", "")),
                        "lance_centavos": int(lance) // MICROS_POR_CENTAVO if lance else None})
        for r in self._buscar(conta, CONSULTAS["criterios_campanha"]):
            k = r.get("campaignCriterion", {})
            kw = k.get("keyword") or {}
            if kw and k.get("negative"):
                out.append({"ref": k["resourceName"], "campanha_id": str(k.get("campaign", "")).rsplit("/", 1)[-1], "grupo": None,
                            "texto": kw.get("text", ""), "tipo": kw.get("matchType", ""), "negativa": True, "status": "ATIVO",
                            "lance_centavos": None})
        return out

    def reparticao(self, conta: str, visao: str, desde: str, ate: str) -> list[dict]:
        """Gasto, cliques e conversões por campanha e dia, repartidos por termo, palavra ou região."""
        self._conferir_id(conta)
        saida = []
        for r in self._buscar(conta, CONSULTAS[visao].format(since=desde, until=ate)):
            m, seg = r.get("metrics", {}), r.get("segments", {})
            item = {"termo": lambda: r["searchTermView"]["searchTerm"], "palavra": lambda: r["adGroupCriterion"]["resourceName"],
                    "regiao": lambda: seg["geoTargetRegion"]}[visao]()
            saida.append({"campanha_id": str(r["campaign"]["id"]), "item": item, "dia": seg["date"],
                          "gasto_centavos": round(int(m.get("costMicros") or 0) / MICROS_POR_CENTAVO),
                          "impressoes": int(m.get("impressions") or 0), "cliques": int(m.get("clicks") or 0),
                          "conversoes": float(m.get("conversions") or 0)})
        return saida

    def mudar_palavra(self, conta: str, ref: str, status: str | None = None, lance_centavos: int | None = None,
                      chave: str | None = None) -> None:
        self._conferir_id(conta)
        if not ref.startswith(f"customers/{_cid(conta)}/adGroupCriteria/"):
            raise ErroParametro("palavra de outra conta")
        if (status is None) == (lance_centavos is None):
            raise ErroParametro("uma mudança por operação")
        if status is not None:
            campo, mascara = {"status": {"ATIVO": "ENABLED", "PAUSADO": "PAUSED"}[status]}, "status"
        else:
            campo, mascara = {"cpcBidMicros": str(int(lance_centavos) * MICROS_POR_CENTAVO)}, "cpc_bid_micros"
        d = self._post(conta, "adGroupCriteria:mutate", {"operations": [{"update": {"resourceName": ref, **campo}, "updateMask": mascara}]},
                       True, chave)
        if not d.get("results"):
            raise ErroParametro(f"escrita não confirmada: {d}")
