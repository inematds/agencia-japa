"""Gerencia usuários do painel: python3 -m painel.usuarios add <nome> --papel admin|cliente:<id> (senha pela entrada padrão)."""
import argparse
import json
import os
import sys

from trafego.base import dir_dados, gravar_json_atomico

from .app import hash_senha


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("acao", choices=["add", "del", "listar"])
    ap.add_argument("nome", nargs="?")
    ap.add_argument("--papel", default="admin")
    a = ap.parse_args()
    p = dir_dados() / "usuarios.json"
    us = json.loads(p.read_text()) if p.exists() else {}
    if a.acao == "listar":
        for n, d in sorted(us.items()):
            print(n, d["papel"])
        return 0
    if a.acao == "del":
        us.pop(a.nome, None)
    else:
        if not (a.papel == "admin" or a.papel.startswith("cliente:")):
            print("papel inválido", file=sys.stderr)
            return 2
        senha = sys.stdin.readline().rstrip("\n")
        if len(senha) < 12:
            print("senha curta (mínimo 12)", file=sys.stderr)
            return 2
        us[a.nome] = {"hash": hash_senha(senha), "papel": a.papel}
    gravar_json_atomico(p, us, modo=0o600)
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
