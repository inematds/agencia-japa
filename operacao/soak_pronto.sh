#!/usr/bin/env bash
# Confere do vigia `continua`: imprime "pronto" quando a operação de 48 h na VPS fechou (início em dados/soak_inicio).
cd "$(dirname "$0")/.." && . operacao/alvo.env
ini=$(ssh -o BatchMode=yes -o ConnectTimeout=10 -i "${VPS_CHAVE/#\~/$HOME}" "$VPS_ALVO" 'cat /opt/agencia-japa/dados/soak_inicio 2>/dev/null')
[ -n "$ini" ] || { echo "sem soak_inicio"; exit 0; }
falta=$(( $(date -d "$ini" +%s) + 48*3600 - $(date +%s) ))
if [ "$falta" -le 0 ]; then echo pronto; else echo "faltam $((falta/3600)) h"; fi
