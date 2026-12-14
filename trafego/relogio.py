"""Relógio injetável. O núcleo nunca chama datetime.now() direto: pede ao relógio.

- RelogioReal: hora do sistema, em UTC.
- RelogioFixo: hora parada que só anda por comando (testes).
- RelogioSimulador: pergunta a hora ao simulador (GET /__relogio), fonte única do tempo simulado.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.request

FUSO_PADRAO = dt.timezone(dt.timedelta(hours=-3))  # America/Sao_Paulo, sem horário de verão desde 2019


class Relogio:
    def agora(self) -> dt.datetime:  # sempre com fuso
        raise NotImplementedError

    def hoje(self) -> dt.date:
        return self.agora().astimezone(FUSO_PADRAO).date()


class RelogioReal(Relogio):
    def agora(self) -> dt.datetime:
        return dt.datetime.now(dt.timezone.utc)


class RelogioFixo(Relogio):
    def __init__(self, inicio: dt.datetime | str = "2026-12-01T00:00:00-03:00"):
        self._t = dt.datetime.fromisoformat(inicio) if isinstance(inicio, str) else inicio
        if self._t.tzinfo is None:
            raise ValueError("relógio precisa de fuso")

    def agora(self) -> dt.datetime:
        return self._t

    def avancar(self, horas: float = 0, minutos: float = 0) -> None:
        self._t = self._t + dt.timedelta(hours=horas, minutes=minutos)


class RelogioSimulador(Relogio):
    def __init__(self, url_base: str, timeout: float = 5):
        self.url = url_base.rstrip("/")
        self.timeout = timeout

    def agora(self) -> dt.datetime:
        with urllib.request.urlopen(self.url + "/__relogio", timeout=self.timeout) as r:
            return dt.datetime.fromisoformat(json.loads(r.read())["agora"])

    def avancar(self, horas: float) -> dt.datetime:
        req = urllib.request.Request(self.url + "/__relogio", data=json.dumps({"avancar_horas": horas}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=max(self.timeout, 60)) as r:
            return dt.datetime.fromisoformat(json.loads(r.read())["agora"])


def iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def ler_iso(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)
