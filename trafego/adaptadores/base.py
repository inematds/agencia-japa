"""Interface única dos adaptadores de plataforma e o cliente HTTP comum.

O MESMO código fala com o simulador (URL-base do simulador) e com a plataforma real (URL-base oficial).
Leitura: tenta de novo com espera crescente em limite de frequência e erro transitório (teto de tentativas).
Escrita: NUNCA repete às cegas. Erro de conexão ou tempo esgotado depois de enviar => ErroIncerto.
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request


class ErroPlataforma(Exception):
    def __init__(self, msg: str, http: int | None = None, corpo: dict | None = None):
        super().__init__(msg)
        self.http = http
        self.corpo = corpo or {}


class ErroToken(ErroPlataforma):
    """Credencial vencida ou inválida: parar a escrita e rebaixar."""


class ErroPermissao(ErroPlataforma):
    """Token sem acesso à conta (inclui token de um cliente na conta de outro)."""


class ErroLimite(ErroPlataforma):
    """Limite de frequência da plataforma."""


class ErroTransitorio(ErroPlataforma):
    """5xx ou falha de rede ANTES de saber se algo foi aplicado (só em leitura)."""


class ErroParametro(ErroPlataforma):
    """Pedido recusado pela plataforma (ex.: ativar anúncio rejeitado)."""


class ErroIncerto(ErroPlataforma):
    """Escrita enviada sem resposta: pode ou não ter sido aplicada. Reconciliar lendo a plataforma."""


class Http:
    def __init__(self, timeout: float = 20, tentativas_leitura: int = 4, espera_base: float = 0.5, dormir=time.sleep):
        self.timeout = timeout
        self.tentativas = tentativas_leitura
        self.espera_base = espera_base
        self.dormir = dormir
        self.chamadas = 0

    def _uma(self, metodo: str, url: str, corpo: bytes | None, cab: dict) -> tuple[int, dict, dict]:
        self.chamadas += 1
        req = urllib.request.Request(url, data=corpo, headers=cab, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                bruto = r.read()
                return r.status, (json.loads(bruto) if bruto else {}), dict(r.headers)
        except urllib.error.HTTPError as e:
            bruto = e.read()
            try:
                dados = json.loads(bruto) if bruto else {}
            except ValueError:
                dados = {"bruto": bruto[:500].decode("utf-8", "replace")}
            return e.code, dados, dict(e.headers or {})

    def pedir(self, metodo: str, url: str, corpo: bytes | None, cab: dict, escrita: bool, classificar) -> tuple[dict, dict]:
        tentativa = 0
        while True:
            tentativa += 1
            try:
                status, dados, cabs = self._uma(metodo, url, corpo, cab)
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
                if escrita:
                    raise ErroIncerto(f"sem resposta depois de enviar: {e}") from e
                erro = ErroTransitorio(f"rede: {e}")
            else:
                if 200 <= status < 300:
                    return dados, cabs
                erro = classificar(status, dados)
            if escrita and isinstance(erro, (ErroLimite, ErroTransitorio)):
                # 5xx/429 numa escrita: não dá para saber se aplicou -> reconciliar lendo a plataforma
                raise ErroIncerto(f"escrita sem confirmação ({type(erro).__name__}: {erro})", erro.http, erro.corpo)
            if escrita or not isinstance(erro, (ErroLimite, ErroTransitorio)) or tentativa >= self.tentativas:
                raise erro
            self.dormir(min(self.espera_base * (2 ** (tentativa - 1)), 30))


class Adaptador:
    """Contrato que todo adaptador cumpre. Valores sempre em centavos inteiros; status normalizado:
    ATIVO | PAUSADO | REJEITADO | OUTRO."""

    plataforma = ""

    def __init__(self, url_base: str, token: str, modo: str, http: Http | None = None, versao: str | None = None):
        if modo not in ("simulado", "real"):
            raise ValueError("modo inválido")
        self.url_base = url_base.rstrip("/")
        self.token = token
        self.modo = modo
        self.http = http or Http()
        self.versao = versao

    def _conferir_id(self, *ids: str) -> None:
        for i in ids:
            if isinstance(i, bool) or i is None:
                raise ErroParametro("id inválido")
            sim = "SIM-" in str(i)
            if self.modo == "real" and sim:
                raise ErroParametro(f"modo real recusa id simulado: {i}")
            if self.modo == "simulado" and not sim and not str(i).isdigit():
                raise ErroParametro(f"modo simulado recusa id que não é SIM-: {i}")

    # --- leitura
    def sonda(self, conta: str) -> dict: ...
    def listar(self, conta: str) -> list[dict]: ...
    def metricas(self, conta: str, desde: str, ate: str) -> list[dict]: ...
    def ler(self, conta: str, entidade: dict) -> dict: ...

    # --- escrita (alvo absoluto)
    def escrever(self, conta: str, entidade: dict, status: str | None = None, orcamento_centavos: int | None = None,
                 chave: str | None = None) -> None: ...


def qs(d: dict) -> str:
    return urllib.parse.urlencode(d)
