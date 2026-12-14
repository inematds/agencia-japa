"""Configuração, banco por cliente, auditoria encadeada e alertas."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path

from .relogio import Relogio, RelogioReal, RelogioSimulador, iso

RAIZ = Path(__file__).resolve().parent.parent
ID_CLIENTE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,40}$")


class Bloqueado(Exception):
    """Operação recusada por regra. codigo vai para a saída do CLI."""

    def __init__(self, motivo: str, codigo: int = 3):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo = codigo


def dir_dados() -> Path:
    return Path(os.environ.get("TRAFEGO_DADOS", RAIZ / "dados"))


def dir_clientes() -> Path:
    return Path(os.environ.get("TRAFEGO_CLIENTES", RAIZ / "clientes"))


def dir_segredos() -> Path:
    return Path(os.environ.get("TRAFEGO_SEGREDOS", RAIZ / "segredos"))


def url_simulador() -> str:
    return os.environ.get("TRAFEGO_SIMULADOR_URL", "http://127.0.0.1:8701")


def relogio_padrao() -> Relogio:
    if os.environ.get("TRAFEGO_RELOGIO", "simulador") == "real":
        return RelogioReal()
    return RelogioSimulador(url_simulador())


def validar_id(cliente_id: str) -> str:
    if not ID_CLIENTE.match(cliente_id or ""):
        raise Bloqueado(f"id_cliente_invalido:{cliente_id!r}", 2)
    return cliente_id


def listar_clientes() -> list[str]:
    d = dir_clientes()
    if not d.exists():
        return []
    return sorted(p.name for p in d.iterdir() if (p / "cliente.json").exists() and ID_CLIENTE.match(p.name))


def ler_json(p: Path) -> dict:
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def cliente_cfg(cliente_id: str) -> dict:
    validar_id(cliente_id)
    return ler_json(dir_clientes() / cliente_id / "cliente.json")


def gravar_json_atomico(p: Path, dados: dict, modo: int | None = None) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    if modo is not None:
        os.chmod(tmp, modo)
    os.replace(tmp, p)


_ESQUEMA = (Path(__file__).parent / "esquema.sql").read_text(encoding="utf-8")


def caminho_db(cliente_id: str) -> Path:
    return dir_dados() / validar_id(cliente_id) / "trafego.db"


def abrir(cliente_id: str, caminho: Path | None = None) -> sqlite3.Connection:
    p = caminho or caminho_db(cliente_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=30, isolation_level=None)  # autocommit; transações explícitas
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 30000")
    con.executescript(_ESQUEMA)
    if caminho is None:
        con.execute("INSERT OR IGNORE INTO meta(chave, valor) VALUES ('cliente_id', ?)", (cliente_id,))
        dono = con.execute("SELECT valor FROM meta WHERE chave='cliente_id'").fetchone()["valor"]
        if dono != cliente_id:  # banco trocado de pasta: recusa, isolamento
            con.close()
            raise Bloqueado(f"banco_de_outro_cliente:{dono}", 2)
    return con


def _hash(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def auditar(con: sqlite3.Connection, relogio: Relogio, tipo: str, dados: dict) -> None:
    """Acrescenta à cadeia. Chamar dentro da mesma transação da mudança que se registra."""
    ant = con.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
    hash_ant = ant["hash"] if ant else "0" * 64
    em = iso(relogio.agora())
    corpo = json.dumps(dados, ensure_ascii=False, sort_keys=True)
    h = _hash(f"{hash_ant}|{em}|{tipo}|{corpo}")
    con.execute("INSERT INTO auditoria(em, tipo, dados, hash_ant, hash) VALUES (?,?,?,?,?)",
                (em, tipo, corpo, hash_ant, h))


def conferir_cadeia(con: sqlite3.Connection) -> tuple[bool, int, str]:
    ant = "0" * 64
    n = 0
    for r in con.execute("SELECT * FROM auditoria ORDER BY id"):
        if r["hash_ant"] != ant or _hash(f"{ant}|{r['em']}|{r['tipo']}|{r['dados']}") != r["hash"]:
            return False, r["id"], ant
        ant = r["hash"]
        n += 1
    return True, n, ant


def hash_ledger(con: sqlite3.Connection) -> str:
    """Impressão digital do que importa para dinheiro: operações + aprovações + auditoria."""
    h = hashlib.sha256()
    for tabela, ordem in (("operacoes", "id"), ("aprovacoes", "id"), ("auditoria", "id"), ("travas", "id")):
        for r in con.execute(f"SELECT * FROM {tabela} ORDER BY {ordem}"):
            h.update(json.dumps(dict(r), sort_keys=True, default=str).encode())
    return h.hexdigest()


def alertar(con: sqlite3.Connection, relogio: Relogio, nivel: str, texto: str) -> None:
    con.execute("INSERT INTO alertas(em, nivel, texto) VALUES (?,?,?)", (iso(relogio.agora()), nivel, texto))


def meta_get(con: sqlite3.Connection, chave: str, padrao: str | None = None) -> str | None:
    r = con.execute("SELECT valor FROM meta WHERE chave=?", (chave,)).fetchone()
    return r["valor"] if r else padrao


def meta_set(con: sqlite3.Connection, chave: str, valor: str) -> None:
    con.execute("INSERT INTO meta(chave, valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                (chave, valor))
