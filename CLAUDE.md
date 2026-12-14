# CLAUDE.md — agencia-japa (INEMA Traffic AI)

- Repo `inematds/agencia-japa`; autor de commit `inematds <inematds@gmail.com>`.
- Retomar: ler `CONTINUAR.md` → `PLANO.md` §11 → `DECISOES.md`.
- **Pista do dinheiro sem LLM**: `trafego/{limites,executor,controle,coletor}.py` só biblioteca padrão. Toda escrita
  passa por `executor.executar` (trava, modo, limites por hash, dado fresco, leitura antes, idempotência, leitura de volta).
- **Nada real sem o Nei**: Meta/Google ficam em `simulado` até ele autorizar o serviço e a finalidade e entregar as
  chaves. `TRAFEGO_PERMITE_REAL=1` e `operacao/modo.sh real` só com essa autorização.
- IA só pela assinatura (`claude -p` / `codex exec`), nunca API; a IA nunca recebe token nem chama adaptador.
- VPS7: só `/opt/agencia-japa`, o server block `agencia-japa.conf` e o timer `agencia-japa-backup`. Não tocar
  `inema-motores` nem outro contêiner. Endereço em `operacao/alvo.env` (fora do git).
- Mudou regra/fluxo → testes (`python3 -m unittest discover -s testes -t .` e `python3 -m trafego e2e`) + README
  (3 idiomas) + guia no mesmo commit. Contrato do simulador congelado na tag `contrato-v1`: mudança só com linha no
  `DECISOES.md`.
- Falha corrigida → linha no topo do `FALHAS.md`.
