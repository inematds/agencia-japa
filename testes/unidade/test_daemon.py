"""Laço do núcleo contra o simulador de verdade, com 48 h de tempo acelerado (576 ciclos de 5 min)."""
import contextlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from trafego import daemon
from trafego.relogio import RelogioSimulador
from trafego.semear import semear

RAIZ = Path(__file__).resolve().parents[2]
CICLOS = 576


class Laco48h(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{porta}"
        amb = {"TRAFEGO_DADOS": self.tmp.name + "/dados", "TRAFEGO_CLIENTES": self.tmp.name + "/clientes",
               "TRAFEGO_SEGREDOS": self.tmp.name + "/segredos", "TRAFEGO_SIMULADOR_URL": self.url,
               "TRAFEGO_RELOGIO": "simulador", "TRAFEGO_AVANCAR_RELOGIO": "1"}
        p = mock.patch.dict(os.environ, amb)
        p.start()
        self.addCleanup(p.stop)
        for s in (signal.SIGTERM, signal.SIGINT):
            self.addCleanup(signal.signal, s, signal.getsignal(s))
        for d in ("dados", "clientes", "segredos"):
            Path(self.tmp.name, d).mkdir()
        self.sim = subprocess.Popen([sys.executable, "-m", "simulador.servidor", "--host", "127.0.0.1", "--porta",
                                     str(porta), "--semente", "42"], cwd=RAIZ, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        self.addCleanup(self.sim.wait)
        self.addCleanup(self.sim.terminate)
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + "/__saude", timeout=2).close()
                break
            except OSError:
                time.sleep(0.1)
        self.post("/__reset", {"semente": 42, "clientes": ["SIM-A", "SIM-B"]})
        self.post("/__relogio", {"avancar_horas": 30})
        self.rel = RelogioSimulador(self.url)
        for c in ("SIM-A", "SIM-B"):
            semear(c, self.rel, modo="al4")

    def post(self, caminho, d):
        r = urllib.request.Request(self.url + caminho, data=json.dumps(d).encode(),
                                   headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(r, timeout=120).close()

    def test_48h_aceleradas(self):
        relogio = [1_800_000_000.0]

        def dormir(_):
            relogio[0] += 60
            if relogio[0] >= 1_800_000_000 + CICLOS * 300:
                daemon._parar = True

        inicio = self.rel.agora()
        falso = SimpleNamespace(time=lambda: relogio[0], sleep=dormir)
        self.addCleanup(setattr, daemon, "_parar", False)
        with mock.patch.object(daemon, "time", falso), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            daemon.laco(300)
        pulsos = [json.loads(x) for x in Path(self.tmp.name, "dados", "pulso.jsonl").read_text().splitlines()]
        ciclos = [p for p in pulsos if not p.get("inicio")]
        ruins = [(i, p["erros"]) for i, p in enumerate(ciclos) if not p["ok"]]
        self.assertEqual(len(ciclos), CICLOS)
        self.assertGreaterEqual(100 * (CICLOS - len(ruins)) / CICLOS, 95, f"{len(ruins)} inválidos: {ruins[:5]}")
        # o relógio simulado acompanhou o tempo real (o último ciclo começa 5 min antes de fechar a 48ª hora)
        self.assertEqual((self.rel.agora() - inicio).total_seconds(), 47 * 3600)


if __name__ == "__main__":
    unittest.main()
