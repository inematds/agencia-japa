# SEGURANÇA

- **Credenciais**: `segredos/<cliente>.json` (fora do git, pasta 700, arquivo 600), montado só leitura no `nucleo`. O
  painel não monta essa pasta. A pista da IA (`claude -p`) roda em pasta temporária vazia, com ambiente mínimo (sem
  variáveis `TRAFEGO_*`), sem ferramentas embutidas (`--tools=`), sem MCP (`--strict-mcp-config` com lista vazia) e
  sem settings/plugins/hooks do usuário (`--setting-sources=`); o prompt vai pela entrada padrão. Só devolve texto. Ela roda na máquina local (a imagem da VPS
  não tem o `claude`); no mesmo usuário, o isolamento é por processo, não por permissão de arquivo. `python3 -m trafego auditar-segredos` procura tokens e o endereço da VPS em
  repositório e logs.
- **Isolamento entre clientes**: um banco por cliente, que guarda o próprio id e recusa abrir em outra pasta; token de
  um cliente na conta de outro é recusado pela plataforma (provado no simulador); painel devolve 403 entre clientes.
- **Painel**: senha PBKDF2-SHA256 (240 mil iterações), cookie assinado HMAC com `HttpOnly`, `Secure`, `SameSite=Strict`,
  CSRF por sessão em todo POST autenticado (login é público por natureza; `/sair` também confere), limite de tentativas de login (app + nginx), CSP, `X-Frame-Options: DENY`.
- **Rede**: em simulação o núcleo não tem rota para a internet (rede `internal` do Docker). Só o painel publica porta,
  em `127.0.0.1`. Firewall do host: 22, 80, 443.
- **Contêineres**: usuário sem privilégio (10001), `read_only`, `cap_drop: ALL`, `no-new-privileges`, limites de memória e CPU.
- **Prompt injection**: texto externo entra no prompt entre marcadores, como dado. Proposta da IA é JSON validado
  (4 verbos, ids do último snapshot, inteiro em centavos) e passa pelos mesmos limites do juiz. Teste: `e2e --cenario injecao-ia`.
- **Auditoria**: tabela só de acréscimo com cadeia de hash; gatilhos impedem UPDATE/DELETE. `trafego integridade --db <arquivo>`.
- **Backup**: diário, AES-256 (openssl, PBKDF2), chave em `segredos/backup.key`, retenção 14 dias.
- **Dinheiro**: centavos inteiros, alvo absoluto (repetir não acumula), chave de idempotência interna (a mesma
  operação nunca é enviada duas vezes por nós; o cabeçalho `X-Idempotencia` só o simulador entende, Meta e Google
  reais o ignoram), operação incerta ou com 5xx na escrita nunca reenviada sem ler a plataforma, um executor por
  cliente de cada vez, parada geral em camadas (trava conferida também imediatamente antes do envio; a pausa usa o
  status lido na plataforma e é reaplicada a cada ciclo enquanto houver campanha ativa), aumento e ativação sempre
  com humano, tetos diário, por plataforma e mensal travam o cliente se o gasto em curso passar. Nenhum teto é prometido como inviolável: a plataforma pode gastar um resto depois da pausa.
