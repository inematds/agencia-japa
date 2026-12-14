#!/usr/bin/env bash
# Inventário SÓ LEITURA da VPS. Roda na VPS como root.
#   inventario.sh --gravar   grava /opt/agencia-japa/operacao/inventario-base.txt (vizinhos antes de mexer)
#   inventario.sh --comparar compara os vizinhos de agora com a base: faltando=0 e reinicios_terceiros=0
#   inventario.sh --resumo   memória, disco, nginx, porta do painel
set -uo pipefail
BASE=/opt/agencia-japa/operacao/inventario-base.txt
PORTA_PAINEL=${PORTA_PAINEL:-8710}

vizinhos() {  # contêineres que NÃO são deste projeto: nome|imagem|política|início
  docker ps -a --format '{{.Names}}' | grep -v '^agencia-japa-' | sort | while read -r n; do
    docker inspect -f '{{.Name}}|{{.Config.Image}}|{{.HostConfig.RestartPolicy.Name}}|{{.State.StartedAt}}|{{.State.Status}}' "$n"
  done
}

case "${1:---resumo}" in
  --gravar)
    mkdir -p "$(dirname "$BASE")"
    { vizinhos; echo "#portas"; ss -ltnH | awk '{print $4}' | sort -u; } > "$BASE"
    echo "base gravada: $(grep -vc '^#\|^[0-9\[]' "$BASE") vizinhos"; ;;
  --comparar)
    [ -f "$BASE" ] || { echo "sem base"; exit 3; }
    faltando=0; reinicios=0
    while IFS='|' read -r nome img pol ini st; do
      [ -z "$nome" ] && continue; [[ "$nome" == \#* ]] && break
      agora=$(docker inspect -f '{{.State.StartedAt}}|{{.State.Status}}' "${nome#/}" 2>/dev/null) || { faltando=$((faltando+1)); echo "faltando: $nome"; continue; }
      [ "${agora%%|*}" != "$ini" ] && { reinicios=$((reinicios+1)); echo "reiniciou: $nome"; }
      [ "${agora##*|}" != "running" ] && [ "$st" = "running" ] && { faltando=$((faltando+1)); echo "parado: $nome"; }
    done < "$BASE"
    echo "faltando=$faltando reinicios_terceiros=$reinicios"
    [ "$faltando" = 0 ]; ;;
  --resumo)
    mem=$(free -m | awk '/Mem/{print $7}'); disco=$(df -BG / | awk 'NR==2{gsub("G","",$4);print $4}')
    ng=$(command -v nginx >/dev/null && (nginx -t >/dev/null 2>&1 && echo ok || echo FALHA) || echo ausente)
    porta=$(ss -ltnH | awk '{print $4}' | grep -c ":$PORTA_PAINEL\$")
    echo "memoria_livre_mb=$mem disco_livre_gb=$disco nginx=$ng porta_${PORTA_PAINEL}_em_uso=$porta docker=$(docker --version | cut -d' ' -f3 | tr -d ,) compose=$(docker compose version --short)"
    vizinhos | sed 's/^/vizinho: /'; ;;
esac
