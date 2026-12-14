#!/usr/bin/env bash
# Troca uma plataforma de um cliente para REAL (ou de volta para simulado). Roda em /opt/agencia-japa, como root.
#   operacao/modo.sh real meta <cliente> --por <nome-do-humano>
#   operacao/modo.sh simulado meta <cliente> --por <nome>
# Exige: token real em segredos/<cliente>.json (meta_token / google_token), TRAFEGO_PERMITE_REAL=1 no .env e o
# compose.real.yml (dá saída de internet ao núcleo). O cliente volta para SHADOW: nada é executado até um humano promover.
set -euo pipefail
R=${RAIZ:-/opt/agencia-japa}; cd "$R"
MODO=${1:?real|simulado}; PLAT=${2:?meta|google}; CLI=${3:?cliente}; [ "${4:-}" = "--por" ] || { echo "falta --por <humano>"; exit 2; }; POR=${5:?}
[[ "$MODO" =~ ^(real|simulado)$ && "$PLAT" =~ ^(meta|google)$ ]] || { echo "argumento inválido"; exit 2; }
SEG="segredos/$CLI.json"; CFG="clientes/$CLI/cliente.json"
[ -f "$CFG" ] || { echo "cliente não existe"; exit 2; }
if [ "$MODO" = real ]; then
  [ -f "$SEG" ] || { echo "RECUSADO: sem segredos/$CLI.json"; exit 3; }
  python3 - "$SEG" "$PLAT" <<'PY' || { echo "RECUSADO: token ausente ou simulado"; exit 3; }
import json,sys; t=json.load(open(sys.argv[1])).get(sys.argv[2]+"_token","")
sys.exit(0 if t and not t.startswith("SIMTOKEN-") else 1)
PY
  grep -q '^TRAFEGO_PERMITE_REAL=1$' .env 2>/dev/null || { echo "RECUSADO: TRAFEGO_PERMITE_REAL=1 ausente no .env"; exit 3; }
  [ -f operacao/compose.real.yml ] || { echo "RECUSADO: falta operacao/compose.real.yml"; exit 3; }
fi
python3 - "$CFG" "$PLAT" "$MODO" <<'PY'
import json,sys,os; p,plat,modo=sys.argv[1:]; c=json.load(open(p)); c["plataformas"][plat]["modo"]=modo
t=p+".tmp"; json.dump(c,open(t,"w"),ensure_ascii=False,indent=2,sort_keys=True); os.replace(t,p)
PY
EXTRA=(); [ "$MODO" = real ] && EXTRA=(-f operacao/compose.real.yml)
docker compose -p agencia-japa -f operacao/compose.yml "${EXTRA[@]}" exec -T nucleo python3 -m trafego modo --cliente "$CLI" shadow --por "$POR" --motivo "troca $PLAT para $MODO"
echo "cliente=$CLI plataforma=$PLAT modo=$MODO autonomia=SHADOW (promover só pelo painel, por humano)"
