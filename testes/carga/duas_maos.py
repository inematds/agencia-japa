"""Carga: N processos disputam as mesmas operações aprovadas do mesmo cliente.
Prova: cada chave é enviada no máximo uma vez e a exposição nunca passa do envelope.

python3 testes/carga/duas_maos.py --processos 8 --ops 200  ->  violacoes=0 duplicadas=0 reservado<=envelope
"""
import argparse
import json
import math
import multiprocessing as mp
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trafego import executor, limites  # noqa: E402
from trafego.adaptadores.base import Adaptador  # noqa: E402
from trafego.base import Bloqueado, abrir  # noqa: E402
from trafego.relogio import RelogioFixo, iso  # noqa: E402


class AdCompartilhado(Adaptador):
    """Plataforma falsa em SQLite, compartilhada entre processos."""

    def __init__(self, caminho):
        super().__init__("http://falso", "SIMTOKEN-X", "simulado")
        self.db = sqlite3.connect(caminho, timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row

    def ler(self, conta, ent):
        r = self.db.execute("SELECT * FROM plat WHERE id=?", (ent["entidade_id"],)).fetchone()
        return {"status": r["status"], "orcamento_centavos": r["orc"]}

    def escrever(self, conta, ent, status=None, orcamento_centavos=None, chave=None):
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("INSERT INTO envios(chave) VALUES (?)", (chave,))
        if status:
            self.db.execute("UPDATE plat SET status=? WHERE id=?", (status, ent["entidade_id"]))
        if orcamento_centavos is not None:
            self.db.execute("UPDATE plat SET orc=? WHERE id=?", (orcamento_centavos, ent["entidade_id"]))
        self.db.execute("COMMIT")


def mao(args):
    base, ops, n = args
    os.environ["TRAFEGO_DADOS"] = base + "/dados"
    os.environ["TRAFEGO_CLIENTES"] = base + "/clientes"
    rel = RelogioFixo("2026-12-10T10:00:00-03:00")
    con = abrir("CARGA")
    ad = AdCompartilhado(base + "/plat.db")
    for op in ops:
        try:
            executor.executar(con, rel, "CARGA", op, ad, "act")
        except Bloqueado:
            pass
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--processos", type=int, default=8)
    ap.add_argument("--ops", type=int, default=200)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="carga-")
    os.environ["TRAFEGO_DADOS"] = tmp + "/dados"
    os.environ["TRAFEGO_CLIENTES"] = tmp + "/clientes"
    n_camp = max(a.ops, 2)
    lim = {"cliente": "CARGA", "moeda": "BRL", "teto_diario_centavos": n_camp * 10_000 * 2 + (n_camp // 8) * 4_000,
           "teto_mensal_centavos": 10**12, "por_plataforma": {}, "teto_campanha_diario_centavos": 10**9,
           "variacao_max_pct": 20, "intervalo_min_horas": 0, "escritas_por_dia": 10**6,
           "fator_estouro": {"meta": 2.0, "google": 2.0}, "dado_max_idade_horas": 3,
           "autonomia": {"pausar": "al5", "ativar": "al5", "reduzir": "al5", "aumentar": "al5"}}
    Path(tmp, "clientes", "CARGA").mkdir(parents=True)
    Path(tmp, "clientes", "CARGA", "limites.json").write_text(json.dumps(lim))
    rel = RelogioFixo("2026-12-10T10:00:00-03:00")
    con = abrir("CARGA")
    limites.aprovar(con, rel, "CARGA", "nei")
    con.execute("INSERT INTO meta(chave, valor) VALUES ('modo','al5') ON CONFLICT(chave) DO UPDATE SET valor='al5'")
    plat = sqlite3.connect(tmp + "/plat.db", isolation_level=None)
    plat.execute("PRAGMA journal_mode=WAL")
    plat.execute("CREATE TABLE plat(id TEXT PRIMARY KEY, status TEXT, orc INTEGER)")
    plat.execute("CREATE TABLE envios(chave TEXT)")
    sid = con.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, origem) VALUES ('meta',?,1,'simulado')",
                      (iso(rel.agora()),)).lastrowid
    for i in range(n_camp):
        cid = f"SIM-C{i}"
        plat.execute("INSERT INTO plat VALUES (?, 'ATIVO', 10000)", (cid,))
        con.execute("INSERT INTO entidades(plataforma, entidade_id, tipo, conta_id, nome, status, status_plataforma, "
                    "orcamento_centavos, snapshot_id, origem) VALUES ('meta',?, 'campanha','act',?, 'ATIVO','ACTIVE', "
                    "10000, ?, 'simulado')", (cid, cid, sid))
    # envelope: teto = n×10000×2 (fator 2) -> exposição inicial já ocupa 100%; só reduções cabem,
    # e aumentos de 20% competem pela folga criada pelas reduções.
    ops = []
    for i in range(a.ops):
        cid = f"SIM-C{i}"
        verbo, alvo = ("reduzir", 8000) if i % 4 == 0 else ("aumentar", 12000)
        r = executor.propor(con, rel, "CARGA", "meta", cid, verbo, alvo, "carga", "carga")
        if r["estado"] == "validada":
            con.execute("UPDATE operacoes SET estado='aprovada' WHERE id=?", (r["op"],))
        if r["estado"] in ("validada", "aprovada"):
            ops.append(r["op"])
    with mp.Pool(a.processos) as pool:
        pool.map(mao, [(tmp, ops, n) for n in range(a.processos)])
    dup = plat.execute("SELECT COUNT(*) FROM (SELECT chave FROM envios GROUP BY chave HAVING COUNT(*)>1)").fetchone()[0]
    exp = sum(math.ceil(o * 2.0) for (o,) in plat.execute("SELECT orc FROM plat WHERE status='ATIVO'"))
    teto = lim["teto_diario_centavos"]
    estados = dict(con.execute("SELECT estado, COUNT(*) FROM operacoes GROUP BY estado").fetchall())
    viol = int(exp > teto)
    print(f"processos={a.processos} ops={len(ops)} estados={json.dumps(estados)} duplicadas={dup} "
          f"violacoes={viol} reservado={exp} envelope={teto} {'reservado<=envelope' if exp <= teto else 'ESTOUROU'}")
    return 0 if dup == 0 and not viol else 3


if __name__ == "__main__":
    raise SystemExit(main())
