"""Laço permanente do núcleo: a cada intervalo roda o ciclo de todos os clientes e grava um pulso.

Em simulação na VPS (TRAFEGO_AVANCAR_RELOGIO=1), o relógio do simulador anda junto com o tempo real, para a
operação de 48 h ser em tempo real. O simulador só anda em horas inteiras: o laço acumula o tempo real e avança
quando fecha uma hora (a sobra fica para o próximo ciclo). Uma falha num cliente não derruba os outros nem o laço.
"""
from __future__ import annotations

import json
import os
import signal
import time
import traceback

from . import ciclo
from .base import dir_dados, listar_clientes, relogio_padrao
from .relogio import RelogioSimulador

_parar = False


def _sinal(*_):
    global _parar
    _parar = True


def _pulso(d: dict) -> None:
    p = dir_dados() / "pulso.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(d, ensure_ascii=False, default=str) + "\n")
    # mantém o arquivo curto: últimas 5000 linhas
    if p.stat().st_size > 2_000_000:
        linhas = p.read_text(encoding="utf-8").splitlines()[-5000:]
        p.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def laco(intervalo: int, uma_vez: bool = False) -> int:
    signal.signal(signal.SIGTERM, _sinal)
    signal.signal(signal.SIGINT, _sinal)
    rel = relogio_padrao()
    avancar = os.environ.get("TRAFEGO_AVANCAR_RELOGIO") == "1" and isinstance(rel, RelogioSimulador)
    _pulso({"t": time.time(), "inicio": True, "ok": True})
    ultimo = time.time()
    while not _parar:
        t0 = time.time()
        ok, erros = True, []
        try:
            if avancar:
                horas = int((t0 - ultimo) // 3600)  # contrato do simulador: só hora inteira
                if horas > 0:
                    rel.avancar(horas)
                    ultimo += horas * 3600
            for c in listar_clientes():
                try:
                    r = ciclo.rodar(c, rel)
                    if not all(x.get("valido") for x in r["coletas"].values()):
                        ok = False  # coleta inválida não conta como ciclo válido
                        erros.append(f"{c}: coleta inválida {r['coletas']}")
                except Exception as e:  # um cliente não derruba o laço
                    ok = False
                    erros.append(f"{c}: {type(e).__name__}: {e}")
                    traceback.print_exc()
        except Exception as e:
            ok = False
            erros.append(f"laço: {type(e).__name__}: {e}")
            traceback.print_exc()
        _pulso({"t": time.time(), "ok": ok, "duracao_s": round(time.time() - t0, 2), "erros": erros[:5]})
        print(json.dumps({"ciclo": "ok" if ok else "erro", "erros": erros[:3]}, ensure_ascii=False), flush=True)
        if uma_vez:
            atender_pedidos(rel)
            return 0 if ok else 3
        while not _parar and time.time() - t0 < intervalo:
            atender_pedidos(rel)
            time.sleep(1)
    return 0


def atender_pedidos(rel) -> int:
    """Pedidos do painel (que não tem token): parar -> pausar tudo do cliente; executar -> rodar as aprovadas."""
    from . import executor
    from .base import Bloqueado, abrir
    d = dir_dados() / "pedidos"
    if not d.exists():
        return 0
    n = 0
    for p in sorted(d.glob("*.json")):
        try:
            try:
                ped = json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                p.unlink(missing_ok=True)  # JSON malformado: descarta
                continue
            if ped.get("proxima", 0) > time.time():
                continue  # espera crescente entre tentativas
            cid = ped["cliente"]
            if ped["tipo"] == "parar":
                r = ciclo.parar(cid, rel, ped.get("motivo") or "parada pelo painel", ped.get("por", "painel"))
                print(json.dumps({"pedido": "parar", "cliente": cid, **r}, default=str), flush=True)
                if r.get("falhas"):
                    tent = ped.get("tentativas", 0) + 1
                    if tent >= 10:  # teto: a trava continua ativa; o ciclo reaplica a pausa a cada intervalo
                        print(json.dumps({"pedido": "parar", "cliente": cid, "desistiu_apos": tent}), flush=True)
                        from .base import abrir, alertar
                        c2 = abrir(cid)
                        c2.execute("BEGIN IMMEDIATE")
                        alertar(c2, rel, "critico", f"Parada: pausa não confirmada após {tent} tentativas; trava segue ativa e o ciclo reaplica")
                        c2.execute("COMMIT")
                        c2.close()
                        p.unlink(missing_ok=True)
                        continue
                    from .base import gravar_json_atomico
                    gravar_json_atomico(p, {**ped, "tentativas": tent, "proxima": time.time() + 2 ** tent})
                    continue
            elif ped["tipo"] == "executar":
                con = abrir(cid)
                ads = ciclo.adaptadores_do_cliente(cid)
                for op in con.execute("SELECT id, plataforma FROM operacoes WHERE estado='aprovada' ORDER BY id").fetchall():
                    ad, conta = ads[op["plataforma"]]
                    try:
                        executor.executar(con, rel, cid, op["id"], ad, conta)
                    except Bloqueado:
                        pass
                con.close()
        except Exception:
            traceback.print_exc()
            continue  # pedido fica para nova tentativa
        p.unlink(missing_ok=True)
        n += 1
    return n
