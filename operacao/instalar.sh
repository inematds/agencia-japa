#!/usr/bin/env bash
# Implanta/atualiza na VPS (roda na máquina local). Endereço em operacao/alvo.env (fora do git).
#   operacao/instalar.sh            atualiza código, reconstrói a imagem e sobe o compose
#   operacao/instalar.sh --primeira também semeia os clientes SIMULADOS e cria os usuários do painel
# Nunca mexe em contêiner, rede ou arquivo de nginx que não seja do projeto.
set -euo pipefail
cd "$(dirname "$0")/.."
. operacao/alvo.env
CHAVE=${VPS_CHAVE/#\~/$HOME}
S=(ssh -o BatchMode=yes -i "$CHAVE" "$VPS_ALVO")
VERSAO=$(cat VERSION)
R=/opt/agencia-japa

echo "== enviando código v$VERSAO (só arquivos versionados)"
git ls-files -z | rsync -a --from0 --files-from=- -e "ssh -o BatchMode=yes -i $CHAVE" ./ "$VPS_ALVO:$R/"

echo "== preparando pastas e imagem"
"${S[@]}" "set -e; cd $R; mkdir -p dados clientes segredos backups logs
  chown -R 10001:10001 dados clientes; chown 10001:10001 segredos; chmod 700 segredos backups
  grep -q '^VERSAO=' .env 2>/dev/null && sed -i 's/^VERSAO=.*/VERSAO=$VERSAO/' .env || echo 'VERSAO=$VERSAO' >> .env
  chmod 600 .env
  docker build -q -f operacao/Dockerfile -t agencia-japa:$VERSAO . >/dev/null && echo imagem=agencia-japa:$VERSAO"

DC="docker compose -p agencia-japa --env-file $R/.env -f $R/operacao/compose.yml"
if [ "${1:-}" = "--primeira" ]; then
  echo "== primeira instalação: simulador, clientes SIMULADOS e usuários"
  "${S[@]}" "set -e; cd $R; $DC up -d simulador; for i in \$(seq 1 30); do $DC ps simulador --format '{{.Health}}' | grep -q healthy && break; sleep 2; done
    $DC run --rm --no-deps nucleo python3 -c \"import json,urllib.request as u; r=u.Request('http://simulador:8701/__reset', data=json.dumps({'semente':42,'clientes':['SIM-A','SIM-B']}).encode(), headers={'Content-Type':'application/json'}, method='POST'); print('reset', u.urlopen(r, timeout=30).status); r=u.Request('http://simulador:8701/__relogio', data=json.dumps({'avancar_horas':30}).encode(), headers={'Content-Type':'application/json'}, method='POST'); print('relogio', u.urlopen(r, timeout=120).status)\"
    $DC run --rm --no-deps -v $R/segredos:/segredos-rw -e TRAFEGO_SEGREDOS=/segredos-rw nucleo python3 -m trafego semear --clientes SIM-A,SIM-B --modo al4
    chown -R 10001:10001 dados clientes segredos
    for u in 'nei admin' 'cliente-a cliente:SIM-A'; do set -- \$u
      [ -f segredos/painel-\$1.txt ] || (umask 077; openssl rand -base64 18 | tr -d '/+=' > segredos/painel-\$1.txt)
      $DC run --rm --no-deps -T painel python3 -m painel.usuarios add \$1 --papel \$2 < segredos/painel-\$1.txt
    done
    for u in 'admin admin' 'cliente cliente:SIM-A'; do set -- \$u
      printf 'simulacao123\\n' | $DC run --rm --no-deps -T painel python3 -m painel.usuarios add \$1 --papel \$2
    done
    chown -R 10001:10001 dados; chmod 600 segredos/painel-*.txt; chown root:root segredos/painel-*.txt"
fi

echo "== subindo"
"${S[@]}" "cd $R; $DC up -d --remove-orphans 2>&1 | tail -3; sleep 20; $DC ps --format '{{.Service}} {{.State}} {{.Health}}'"

echo "== backup diário (timer do host)"
"${S[@]}" "cat > /etc/systemd/system/agencia-japa-backup.service <<'EOF'
[Unit]
Description=INEMA Traffic AI - backup criptografado
[Service]
Type=oneshot
ExecStart=$R/operacao/backup.sh
EOF
cat > /etc/systemd/system/agencia-japa-backup.timer <<'EOF'
[Unit]
Description=INEMA Traffic AI - backup diário
[Timer]
OnCalendar=*-*-* 06:30:00
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload; systemctl enable --now agencia-japa-backup.timer >/dev/null 2>&1; systemctl is-enabled agencia-japa-backup.timer"
echo "pronto: https://$DOMINIO"
