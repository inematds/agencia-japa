#!/usr/bin/env bash
# Restaura um backup para uma pasta (NÃO sobrescreve a operação):  restaurar.sh --para /tmp/restauro [arquivo.enc]
set -euo pipefail
R=${RAIZ:-/opt/agencia-japa}
[ "${1:-}" = "--para" ] || { echo "uso: restaurar.sh --para <pasta> [arquivo]"; exit 2; }
PARA=$2; ARQ=${3:-$(ls -1t "$R"/backups/agencia-japa-*.tar.gz.enc | head -1)}
mkdir -p "$PARA"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$R/segredos/backup.key" -in "$ARQ" | tar -C "$PARA" -xzf -
for db in "$PARA"/dados/*/trafego.db; do
  echo "$(basename "$(dirname "$db")"): $(sqlite3 "$db" 'PRAGMA integrity_check;')"
done
echo "restaurado_em=$PARA de=$(basename "$ARQ")"
