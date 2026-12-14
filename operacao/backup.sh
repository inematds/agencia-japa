#!/usr/bin/env bash
# Backup criptografado de dados/ (bancos por cópia consistente do SQLite) + clientes/. Roda no host como root.
# Chave: /opt/agencia-japa/segredos/backup.key (600). Retenção: 14 dias. Saída: /opt/agencia-japa/backups/
set -euo pipefail
R=${RAIZ:-/opt/agencia-japa}
CHAVE=$R/segredos/backup.key
DEST=$R/backups
[ -f "$CHAVE" ] || { umask 077; openssl rand -hex 32 > "$CHAVE"; }
mkdir -p "$DEST"; chmod 700 "$DEST"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/dados"
for db in "$R"/dados/*/trafego.db; do
  [ -f "$db" ] || continue
  c=$(basename "$(dirname "$db")"); mkdir -p "$T/dados/$c"
  sqlite3 "$db" ".backup '$T/dados/$c/trafego.db'"          # cópia consistente com o WAL
  sqlite3 "$T/dados/$c/trafego.db" "PRAGMA integrity_check;" | grep -qx ok || { echo "integridade falhou: $c"; exit 3; }
done
for f in usuarios.json simulador.json admins.json PARAR_TUDO; do [ -f "$R/dados/$f" ] && cp -p "$R/dados/$f" "$T/dados/"; done
cp -rp "$R/clientes" "$T/clientes"
ARQ="$DEST/agencia-japa-$(date -u +%Y%m%dT%H%M%SZ).tar.gz.enc"
tar -C "$T" -czf - dados clientes | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass "file:$CHAVE" -out "$ARQ"
chmod 600 "$ARQ"
find "$DEST" -name 'agencia-japa-*.tar.gz.enc' -mtime +14 -delete
echo "backup=$ARQ tamanho=$(du -h "$ARQ" | cut -f1)"
