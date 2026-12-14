"""Adaptador Meta Marketing API (Graph API). Contrato: simulador/contrato/meta/contrato.json."""
from __future__ import annotations

import json
import os
import urllib.parse

from .base import (Adaptador, ErroLimite, ErroParametro, ErroPermissao, ErroToken, ErroTransitorio, qs)

CAMPOS_CAMP = "id,name,status,effective_status,daily_budget,objective,updated_time"
CAMPOS_AD = "id,name,campaign_id,adset_id,status,effective_status,created_time,updated_time"
CAMPOS_INS = "ad_id,campaign_id,spend,impressions,clicks,ctr,frequency,actions"
CONVERSOES = {"purchase", "offsite_conversion.fb_pixel_purchase", "lead", "onsite_conversion.lead_grouped"}


def _status(effective: str, status: str) -> str:
    if effective == "DISAPPROVED":
        return "REJEITADO"
    if status == "ACTIVE":
        return "ATIVO"
    if status == "PAUSED":
        return "PAUSADO"
    return "OUTRO"


def centavos_de_unidade(txt) -> int:
    """'123.45' -> 12345, sem float."""
    s = str(txt or "0").strip()
    neg = s.startswith("-")
    s = s.lstrip("-")
    inteiro, _, frac = s.partition(".")
    frac = (frac + "00")[:2]
    v = int(inteiro or 0) * 100 + int(frac)
    return -v if neg else v


class AdaptadorMeta(Adaptador):
    plataforma = "meta"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.versao = self.versao or os.environ.get("META_API_VERSAO", "v24.0")

    def _classificar(self, status: int, dados: dict):
        e = dados.get("error", {}) if isinstance(dados, dict) else {}
        code, msg = e.get("code"), e.get("message", f"HTTP {status}")
        if code == 190:
            return ErroToken(msg, status, dados)
        if code in (200, 10) or (isinstance(code, int) and 200 <= code < 300):
            return ErroPermissao(msg, status, dados)
        if code in (4, 17, 32, 613, 80000, 80003, 80004, 80014):
            return ErroLimite(msg, status, dados)
        if status >= 500 or e.get("is_transient") or code in (1, 2):
            return ErroTransitorio(msg, status, dados)
        return ErroParametro(msg, status, dados)

    def _get(self, caminho: str, params: dict) -> dict:
        url = f"{self.url_base}/{self.versao}/{caminho}?{qs({**params, 'access_token': self.token})}"
        dados, _ = self.http.pedir("GET", url, None, {}, False, self._classificar)
        return dados

    def _paginar(self, caminho: str, params: dict) -> list[dict]:
        saida, depois, voltas = [], None, 0
        while True:
            voltas += 1
            if voltas > 500:
                raise ErroTransitorio("paginação sem fim")
            p = dict(params, limit=100)
            if depois:
                p["after"] = depois
            dados = self._get(caminho, p)
            saida.extend(dados.get("data", []))
            pag = dados.get("paging", {})
            depois = pag.get("cursors", {}).get("after")
            if not pag.get("next") or not depois:
                return saida

    def sonda(self, conta: str) -> dict:
        self._conferir_id(conta)
        d = self._get(conta, {"fields": "id,name,account_status,currency,amount_spent,spend_cap,timezone_name"})
        return {"conta": d.get("id"), "nome": d.get("name"), "ativa": d.get("account_status") == 1,
                "moeda": d.get("currency")}

    def listar(self, conta: str) -> list[dict]:
        self._conferir_id(conta)
        ents = []
        for c in self._paginar(f"{conta}/campaigns", {"fields": CAMPOS_CAMP}):
            ents.append({"entidade_id": c["id"], "tipo": "campanha", "nome": c.get("name", ""), "pai_id": None,
                         "status": _status(c.get("effective_status", ""), c.get("status", "")),
                         "status_plataforma": c.get("effective_status") or c.get("status"),
                         "orcamento_centavos": int(c["daily_budget"]) if c.get("daily_budget") else None,
                         "orcamento_ref": None, "criado_em": None})
        for a in self._paginar(f"{conta}/ads", {"fields": CAMPOS_AD}):
            ents.append({"entidade_id": a["id"], "tipo": "anuncio", "nome": a.get("name", ""),
                         "pai_id": a.get("campaign_id"),
                         "status": _status(a.get("effective_status", ""), a.get("status", "")),
                         "status_plataforma": a.get("effective_status") or a.get("status"),
                         "orcamento_centavos": None, "orcamento_ref": None,
                         "criado_em": (a.get("created_time") or "")[:10] or None})
        return ents

    def metricas(self, conta: str, desde: str, ate: str) -> list[dict]:
        self._conferir_id(conta)
        linhas = self._paginar(f"{conta}/insights", {
            "level": "ad", "fields": CAMPOS_INS, "time_increment": "1",
            "time_range": json.dumps({"since": desde, "until": ate}, separators=(",", ":"))})
        saida = []
        for l in linhas:
            conv = sum(float(a.get("value", 0)) for a in l.get("actions", []) or [] if a.get("action_type") in CONVERSOES)
            saida.append({"entidade_id": l["ad_id"], "pai_id": l.get("campaign_id"), "dia": l["date_start"],
                          "gasto_centavos": centavos_de_unidade(l.get("spend")),
                          "impressoes": int(l.get("impressions") or 0), "cliques": int(l.get("clicks") or 0),
                          "conversoes": conv, "frequencia": float(l["frequency"]) if l.get("frequency") else None})
        return saida

    def ler(self, conta: str, entidade: dict) -> dict:
        self._conferir_id(conta, entidade["entidade_id"])
        d = self._get(entidade["entidade_id"], {"fields": "id,status,effective_status,daily_budget,updated_time"})
        return {"status": _status(d.get("effective_status", ""), d.get("status", "")),
                "orcamento_centavos": int(d["daily_budget"]) if d.get("daily_budget") else None}

    def escrever(self, conta, entidade, status=None, orcamento_centavos=None, chave=None) -> None:
        self._conferir_id(conta, entidade["entidade_id"])
        form = {}
        if status is not None:
            form["status"] = {"ATIVO": "ACTIVE", "PAUSADO": "PAUSED"}[status]
        if orcamento_centavos is not None:
            if entidade["tipo"] != "campanha":
                raise ErroParametro("orçamento só em campanha")
            form["daily_budget"] = str(int(orcamento_centavos))
        if not form:
            raise ErroParametro("escrita vazia")
        url = f"{self.url_base}/{self.versao}/{entidade['entidade_id']}"
        corpo = urllib.parse.urlencode({**form, "access_token": self.token}).encode()
        cab = {"Content-Type": "application/x-www-form-urlencoded"}
        if chave:
            cab["X-Idempotencia"] = chave
        dados, _ = self.http.pedir("POST", url, corpo, cab, True, self._classificar)
        if not dados.get("success"):
            raise ErroParametro(f"escrita não confirmada: {dados}")
