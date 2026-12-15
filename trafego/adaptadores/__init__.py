"""Fábrica de adaptadores. Token vem de segredos/<cliente>.json (fora do git, modo 600) e nunca vai para log ou IA."""
from __future__ import annotations

import json
import os

from ..base import Bloqueado, cliente_cfg, dir_segredos, url_simulador, validar_id
from .base import Adaptador, Http
from .google import AdaptadorGoogle
from .meta import AdaptadorMeta

URL_REAL = {"meta": "https://graph.facebook.com", "google": "https://googleads.googleapis.com"}


def segredo(cliente_id: str) -> dict:
    p = dir_segredos() / f"{validar_id(cliente_id)}.json"
    if not p.exists():
        raise Bloqueado("sem_credencial")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def obter_loja(cliente_id: str):
    """Loja do cliente (contrato v1.3) ou None se o cliente não tem loja ligada."""
    from .loja import AdaptadorLoja
    cfg = cliente_cfg(cliente_id)
    lj = cfg.get("loja")
    if not lj:
        return None
    if lj.get("modo", "simulado") != "simulado":
        raise Bloqueado("loja_real_sem_adaptador")  # lacuna L4 do TORNAR-REAL.md
    token = segredo(cliente_id).get("loja_token")
    if not token or not token.startswith("SIMLOJA-"):
        raise Bloqueado("sem_credencial_loja")
    return AdaptadorLoja(url_simulador(), cliente_id, token, "simulado")


def obter(cliente_id: str, plataforma: str, http: Http | None = None) -> tuple[Adaptador, str]:
    cfg = cliente_cfg(cliente_id)
    p = cfg.get("plataformas", {}).get(plataforma)
    if not p:
        raise Bloqueado(f"plataforma_nao_vinculada:{plataforma}")
    modo = p.get("modo", "simulado")
    sec = segredo(cliente_id)
    token = sec.get(f"{plataforma}_token")
    if not token:
        raise Bloqueado("sem_credencial")
    if modo == "simulado":
        if not token.startswith("SIMTOKEN-"):
            raise Bloqueado("token_real_em_modo_simulado")
        url = url_simulador().rstrip("/") + f"/{plataforma}"
    elif modo == "real":
        if os.environ.get("TRAFEGO_PERMITE_REAL") != "1":
            raise Bloqueado("modo_real_desligado_nesta_instalacao")
        url = URL_REAL[plataforma]
    else:
        raise Bloqueado("modo_invalido")
    if plataforma == "meta":
        return AdaptadorMeta(url, token, modo, http=http), p["conta"]
    return AdaptadorGoogle(url, token, modo, http=http, developer_token=sec.get("google_developer_token"),
                           login_customer_id=sec.get("google_login_customer_id")), p["conta"]
