"""Adaptador da loja do cliente (contrato v1.3): pedidos e página de destino. É a VERDADE da receita.

No simulado: /loja/<cliente>/... do simulador, token SIMLOJA-<cliente>. No real, cada loja (Shopify, WooCommerce,
planilha) precisa de um adaptador próprio com os mesmos métodos — lacuna L4 do TORNAR-REAL.md.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .base import ErroParametro, ErroPermissao, ErroToken, ErroTransitorio


class AdaptadorLoja:
    def __init__(self, url_base: str, cliente_id: str, token: str, modo: str = "simulado", timeout: float = 20):
        if modo != "simulado":
            raise ErroParametro("loja real ainda não tem adaptador (lacuna L4)")
        self.base = f"{url_base.rstrip('/')}/loja/{urllib.parse.quote(cliente_id)}"
        self.token, self.modo, self.timeout = token, modo, timeout

    def _get(self, caminho: str):
        req = urllib.request.Request(self.base + caminho, headers={"Authorization": f"Bearer {self.token}"})
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, r.read(), dict(r.headers), int((time.monotonic() - t0) * 1000)
        except urllib.error.HTTPError as e:
            corpo = e.read()
            if e.code == 401:
                raise ErroToken("loja: sem token", e.code)
            if e.code == 403:
                raise ErroPermissao("loja: sem permissão", e.code)
            if e.code >= 500:
                return e.code, corpo, dict(e.headers), int((time.monotonic() - t0) * 1000)
            raise ErroParametro(f"loja: HTTP {e.code}", e.code)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise ErroTransitorio(f"loja: {type(e).__name__}")

    def pedidos(self, desde: str, ate: str) -> list[dict]:
        st, corpo, _, _ = self._get("/pedidos?" + urllib.parse.urlencode({"desde": desde, "ate": ate}))
        if st >= 500:
            raise ErroTransitorio(f"loja: HTTP {st}", st)
        return json.loads(corpo).get("pedidos", [])

    def pagina(self) -> dict:
        """Confere a página de destino: {'ok', 'status', 'tempo_ms'} (tempo do cabeçalho X-Tempo-Ms no simulado)."""
        try:
            st, _, cab, medido = self._get("/pagina")
        except ErroTransitorio as e:
            return {"ok": False, "status": None, "tempo_ms": None, "motivo": str(e)}
        tempo = int(cab.get("X-Tempo-Ms") or medido)
        return {"ok": st == 200, "status": st, "tempo_ms": tempo, "motivo": None if st == 200 else f"HTTP {st}"}
