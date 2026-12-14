# SEGURANÇA

- **Credenciais**: `segredos/<cliente>.json` (fora do git, pasta 700, arquivo 600), montado só leitura no `nucleo`. O
  painel e a pista da IA não têm acesso. `python3 -m trafego auditar-segredos` procura tokens e o endereço da VPS em
  repositório e logs.
- **Isolamento entre clientes**: um banco por cliente, que guarda o próprio id e recusa abrir em outra pasta; token de
  um cliente na conta de outro é recusado pela plataforma (provado no simulador); painel devolve 403 entre clientes.
- **Painel**: senha PBKDF2-SHA256 (240 mil iterações), cookie assinado HMAC com `HttpOnly`, `Secure`, `SameSite=Strict`,
  CSRF por sessão em todo POST, limite de tentativas de login (app + nginx), CSP, `X-Frame-Options: DENY`.
- **Rede**: em simulação o núcleo não tem rota para a internet (rede `internal` do Docker). Só o painel publica porta,
  em `127.0.0.1`. Firewall do host: 22, 80, 443.
- **Contêineres**: usuário sem privilégio (10001), `read_only`, `cap_drop: ALL`, `no-new-privileges`, limites de memória e CPU.
- **Prompt injection**: texto externo entra no prompt entre marcadores, como dado. Proposta da IA é JSON validado
  (4 verbos, ids do último snapshot, inteiro em centavos) e passa pelos mesmos limites do juiz. Teste: `e2e --cenario injecao-ia`.
- **Auditoria**: tabela só de acréscimo com cadeia de hash; gatilhos impedem UPDATE/DELETE. `trafego integridade --db <arquivo>`.
- **Backup**: diário, AES-256 (openssl, PBKDF2), chave em `segredos/backup.key`, retenção 14 dias.
- **Dinheiro**: centavos inteiros, alvo absoluto, chave de idempotência, operação incerta nunca reenviada sem ler a
  plataforma, parada geral em camadas. Nenhum teto é prometido como inviolável: a plataforma pode gastar um resto depois da pausa.
