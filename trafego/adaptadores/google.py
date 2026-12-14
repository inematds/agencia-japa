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
}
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
