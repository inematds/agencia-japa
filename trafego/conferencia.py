"""Ferramentas para a fase real (marco R): sonda, gravação de respostas reais de LEITURA e comparação com o contrato,
conferência da coleta com o export do Gerenciador. Nenhuma escreve na plataforma."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from . import ciclo
from .adaptadores.base import Http
from .base import RAIZ, abrir, dir_dados

TOKEN_RX = re.compile(r"(access_token=)[^&]+")


class HttpGravador(Http):
    """Grava cada resposta (sem token na URL) para comparar com o contrato."""

    def __init__(self, destino: Path, **kw):
        super().__init__(**kw)
        self.destino = destino
        self.n = 0

    def _uma(self, metodo, url, corpo, cab):
        status, dados, cabs = super()._uma(metodo, url, corpo, cab)
        if metodo == "GET" or (corpo and b"googleAds:search" in url.encode()):
            self.n += 1
            self.destino.mkdir(parents=True, exist_ok=True)
            (self.destino / f"{self.n:03d}.json").write_text(json.dumps(
                {"metodo": metodo, "url": TOKEN_RX.sub(r"\1***", url), "status": status, "dados": dados},
                ensure_ascii=False, indent=1))
        return status, dados, cabs


def sonda(cliente: str, plataforma: str) -> dict:
    ad, conta = ciclo.adaptadores_do_cliente(cliente)[plataforma]
    r = ad.sonda(conta)
    return {"cliente": cliente, "plataforma": plataforma, "modo": ad.modo, **r}


def gravar(cliente: str, plataforma: str, rel) -> Path:
    import datetime as dt
    destino = dir_dados() / "contrato-gravado" / cliente / plataforma
    http = HttpGravador(destino)
    ad, conta = ciclo.adaptadores_do_cliente(cliente, http=http)[plataforma]
    ad.sonda(conta)
    ad.listar(conta)
    hoje = rel.hoje()
    ad.metricas(conta, (hoje - dt.timedelta(days=2)).isoformat(), hoje.isoformat())
    return destino


def _chaves(o, pref="") -> set[str]:
    s = set()
    if isinstance(o, dict):
        for k, v in o.items():
            s.add(pref + k)
            s |= _chaves(v, pref + k + ".")
    elif isinstance(o, list) and o:
        s |= _chaves(o[0], pref + "[].")
    return s


def comparar(cliente: str, plataforma: str) -> list[str]:
    """Campos que o contrato promete (exemplos de resposta) e que não apareceram nas respostas gravadas."""
    c = json.loads((RAIZ / "simulador" / "contrato" / plataforma / "contrato.json").read_text())
    esperadas = set()
    for e in c["endpoints"]:
        for k, v in e.items():
            if k.startswith("resposta") and isinstance(v, dict):
                esperadas |= _chaves(v)
    vistas = set()
    for p in sorted((dir_dados() / "contrato-gravado" / cliente / plataforma).glob("*.json")):
        vistas |= _chaves(json.loads(p.read_text())["dados"])
    if not vistas:
        return ["nenhuma resposta gravada: rode trafego contrato --gravar antes"]
    ignorar = ("paging.", "nextPageToken", "fieldMask", "success", "error")
    return sorted(k for k in esperadas - vistas if not k.startswith(ignorar))


def conferir_csv(cliente: str, plataforma: str, caminho: str) -> list[dict]:
    """CSV do Gerenciador com colunas de campanha e valor gasto (período = o do export). Compara com o coletado."""
    con = abrir(cliente)
    linhas = []
    with open(caminho, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            nome = next((r[k] for k in r if k and ("campanha" in k.lower() or "campaign" in k.lower())), None)
            gasto = next((r[k] for k in r if k and ("valor" in k.lower() or "cost" in k.lower() or "spend" in k.lower()
                                                     or "custo" in k.lower())), None)
            ini = next((r[k] for k in r if k and ("início" in k.lower() or "start" in k.lower())), None)
            fim = next((r[k] for k in r if k and ("fim" in k.lower() or "término" in k.lower() or "end" in k.lower())), None)
            if not nome or gasto is None:
                continue
            centavos = round(float(str(gasto).replace("R$", "").replace(".", "").replace(",", ".").strip() or 0) * 100)
            e = con.execute("SELECT entidade_id FROM entidades WHERE plataforma=? AND tipo='campanha' AND nome=?",
                            (plataforma, nome)).fetchone()
            nosso = None
            if e:
                q = "SELECT COALESCE(SUM(gasto_centavos),0) s FROM metricas_dia WHERE plataforma=? AND entidade_id=?"
                args = [plataforma, e["entidade_id"]]
                if ini and fim:
                    q += " AND dia BETWEEN ? AND ?"
                    args += [ini[:10], fim[:10]]
                nosso = con.execute(q, args).fetchone()["s"]
            dif = None if nosso is None or not centavos else round(abs(nosso - centavos) * 100 / centavos, 2)
            linhas.append({"campanha": nome, "export": centavos, "coletado": nosso, "diferenca_pct": dif})
    return linhas
