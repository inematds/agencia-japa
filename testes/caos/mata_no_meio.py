"""Caos: mata o processo do ciclo (SIGKILL) em momentos aleatórios, N rodadas. Depois um ciclo normal faz a varredura.
Prova: nenhuma chave enviada duas vezes e nenhuma operação presa em voo.

python3 testes/caos/mata_no_meio.py --rodadas 50  ->  duplicadas=0 em_voo=0
"""
import argparse
import os
import random
import signal
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from trafego.e2e import Mundo  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rodadas", type=int, default=50)
    ap.add_argument("--semente", type=int, default=7)
    a = ap.parse_args()
    rnd = random.Random(a.semente)
    with Mundo(42, ("SIM-A",)) as m:
        con = m.con("SIM-A")
        con.execute("UPDATE meta SET valor='al5' WHERE chave='modo'")  # pausar/reduzir automáticos (limites.json)
        con.close()
        mortos = 0
        for i in range(a.rodadas):
            m.sim.avancar(6)
            # proposta humana aprovada para haver escrita em voo a cada rodada
            from trafego.e2e import _uma_campanha, _op_aprovada
            camp = _uma_campanha(m, "SIM-A", rnd.choice(["meta", "google"]))
            if camp:
                _op_aprovada(m, "SIM-A", camp["plataforma"], camp["entidade_id"], "reduzir",
                             camp["orcamento_centavos"] * 95 // 100)
            p = subprocess.Popen([sys.executable, "-m", "trafego", "ciclo", "--cliente", "SIM-A"], cwd=RAIZ,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=os.environ.copy())
            time.sleep(rnd.uniform(0.0, 0.6))
            if p.poll() is None:
                p.send_signal(signal.SIGKILL)
                mortos += 1
            p.wait()
        m.ciclo("SIM-A")  # varredura de recuperação
        con = m.con("SIM-A")
        dup = sum(1 for (k,) in con.execute("SELECT chave FROM operacoes WHERE estado IN ('confirmada','falhou')")
                  if m.sim.chamadas_op(k) > 1)
        em_voo = con.execute("SELECT COUNT(*) FROM operacoes WHERE estado IN ('reservada','enviada','incerta')").fetchone()[0]
        est = dict(con.execute("SELECT estado, COUNT(*) FROM operacoes GROUP BY estado").fetchall())
        con.close()
    print(f"rodadas={a.rodadas} mortos_no_meio={mortos} estados={est} duplicadas={dup} em_voo={em_voo}")
    return 0 if dup == 0 and em_voo == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
