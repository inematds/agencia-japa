#!/usr/bin/env bash
# Simulação completa na SUA máquina, sem Docker e sem VPS: simulador Meta+Google, núcleo e painel.
#   operacao/demo-local.sh            # sobe tudo; painel em http://127.0.0.1:8710 (admin / simulacao123)
#   operacao/demo-local.sh --zerar    # apaga a pasta da demo e começa do zero
# Precisa: Python 3.11+ com fastapi, uvicorn e jinja2 (pip install fastapi uvicorn jinja2 python-multipart).
# Dados em ./demo/ (fora do git). Ctrl+C para tudo.
set -euo pipefail
cd "$(dirname "$0")/.."
D="${DEMO_DIR:-$PWD/demo}"; PS=${PORTA_SIM:-8701}; PP=${PORTA_PAINEL:-8710}; INT=${INTERVALO_S:-60}
[ "${1:-}" = "--zerar" ] && rm -rf "$D"
python3 -c "import fastapi, uvicorn, jinja2, multipart" 2>/dev/null || {
  echo "falta: pip install fastapi uvicorn jinja2 python-multipart"; exit 2; }
mkdir -p "$D"/{dados,clientes,segredos,logs}
export TRAFEGO_DADOS="$D/dados" TRAFEGO_CLIENTES="$D/clientes" TRAFEGO_SEGREDOS="$D/segredos" \
       TRAFEGO_SIMULADOR_URL="http://127.0.0.1:$PS" TRAFEGO_RELOGIO=simulador TRAFEGO_AVANCAR_RELOGIO=1 \
       TRAFEGO_INTERVALO_S="$INT" TRAFEGO_COOKIE_SEGURO=0
unset TRAFEGO_PERMITE_REAL

PIDS=()
parar() { echo; echo "parando..."; kill "${PIDS[@]}" 2>/dev/null || true; wait 2>/dev/null || true; }
trap parar EXIT INT TERM

python3 -m simulador.servidor --host 127.0.0.1 --porta "$PS" --semente 42 --estado "$D/dados/simulador.json" \
  >"$D/logs/simulador.log" 2>&1 & PIDS+=($!)
for _ in $(seq 1 30); do
  python3 -c "import urllib.request as u; u.urlopen('$TRAFEGO_SIMULADOR_URL/__saude', timeout=2)" 2>/dev/null && break; sleep 1
done

if [ ! -f "$D/clientes/SIM-A/cliente.json" ]; then
  echo "== primeira vez: zera o simulador, adianta o relógio 30 h (gera histórico), semeia SIM-A e SIM-B, cria usuários"
  python3 - <<PY
import json, urllib.request as u
def post(c, d):
    r = u.Request("$TRAFEGO_SIMULADOR_URL" + c, data=json.dumps(d).encode(), headers={"Content-Type": "application/json"}, method="POST")
    return u.urlopen(r, timeout=120).status
print("reset", post("/__reset", {"semente": 42, "clientes": ["SIM-A", "SIM-B"]}))
print("relogio", post("/__relogio", {"avancar_horas": 30}))
PY
  python3 -m trafego semear --clientes SIM-A,SIM-B --modo al4
  printf 'simulacao123\n' | python3 -m painel.usuarios add admin --papel admin
  printf 'simulacao123\n' | python3 -m painel.usuarios add cliente --papel cliente:SIM-A
fi

python3 -m trafego daemon --intervalo "$INT" >"$D/logs/nucleo.log" 2>&1 & PIDS+=($!)
python3 -m uvicorn painel.app:app --host 127.0.0.1 --port "$PP" --workers 1 >"$D/logs/painel.log" 2>&1 & PIDS+=($!)
sleep 3
cat <<TXT

  SIMULAÇÃO NO AR (nada real: Meta e Google são simuladores locais)
  Painel:   http://127.0.0.1:$PP
  Admin:    admin   / simulacao123   (aprova, para, retoma, muda autonomia)
  Cliente:  cliente / simulacao123   (só vê o SIM-A)
  Ciclo do núcleo a cada $INT s; o relógio simulado anda 1 h a cada hora real. Logs em $D/logs/. Ctrl+C para parar.

TXT
wait
