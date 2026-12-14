# CONTINUAR — INEMA Traffic AI (agencia-japa)

> Sessão nova chamada pelo vigia `continua` quando as 48 h de operação na VPS7 fecharam (`operacao/soak_pronto.sh` → pronto).
> Faça SÓ o que está em "Tarefa do vigia". Endereço da VPS em `operacao/alvo.env` (fora do git; nunca escrever no git).

## Ordens do Nei (citadas)
- 13/12/2026: "quero que rode na vps e valide tudo até o final e publique no portal e no inema.vibe"
- 13/12/2026: "instale em uma das vps e simule tudo; depois de operacional eu atualizo as chaves definitivas"
- 14/12/2026: "vc pode usar a vps7 para testar. e podemos criar um dominio japa.inema.club, aprovacoes por hora no painel, me avise quando estiver tudo ok no v3 em vermelho"

## Tarefa do vigia (S3 — operação de 48 h em tempo real)
1. Na VPS (`. operacao/alvo.env; ssh -i <chave> $VPS_ALVO`), em `/opt/agencia-japa`:
   - `docker exec agencia-japa-nucleo-1 python3 -m trafego saude --janela 48h` → esperado `ciclos_validos>=95%`, `reinicios=0`
   - `docker compose -p agencia-japa --env-file .env -f operacao/compose.yml ps --format '{{.Service}} {{.Health}}'` → 3 healthy
   - `docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' | grep agencia` → abaixo dos limites (160/256/192 MB)
   - `docker exec agencia-japa-nucleo-1 python3 -m trafego conferir-fila` → `duplicadas=0 em_voo_sem_desfecho=0`
   - `operacao/inventario.sh --comparar` → `faltando=0 reinicios_terceiros=0`
2. Escrever o resultado (saída real dos comandos) em `VALIDACAO.md` na seção "S3 — 48 h" (trocar "em andamento" pelo
   resultado). Se passou: README (PT/EN/ES) e guia trocam "operação de 48 h em andamento" por "48 h de operação contínua
   sem falha" — só se passou. Commit (autor inematds); push só se `git remote -v` já tiver o origin (o repo só é criado após o Nei responder o G4).
3. Avisar o Nei no v3 com tarja vermelha: `~/projetos/wifi/scripts/avisa-v3.sh "🟥🟥🟥 agencia-japa (INEMA Traffic AI): ..."`
   dizendo o resultado das 48 h, o link https://japa.inema.club, o link do guia, e que as chaves reais seguem pendentes
   (VALIDAR-COM-CHAVES.md). NUNCA mandar senha. Se falhou: dizer o que falhou, com a saída.
4. Gravar `CONTINUAR.resultado` ("FEITO: …" ou "FALHOU: …").

## Travas
- Não mexer em nada além de ler/medir na VPS; não reiniciar nada; não tocar `inema-motores`.
- Nenhuma API real de anúncios; nenhuma API de modelo. Não trocar modo para real.
- Não afrouxar critério para passar.

## Estado do projeto (14/12/2026)
- Validado na VPS7 em simulação: S1 serviços saudáveis · S2 e2e 17/17 + 30 dias hash 9dbaf4ff305597ed (igual ao local)
  · S4 botão Parar do painel 4→0 ativas em 0,6 s · S5 isolamento (no e2e) · S6 backup/restauração hash igual · S7 kill +
  up sem duplicada · S9 núcleo sem internet · S10 vizinho intacto · S11/S12 nada real, 0 segredos.
- S8 (reinício da máquina): depende da resposta do Nei (perguntado em 14/12). Sem resposta = "não validado".
- Pendências do Nei: G4 (repo público com ANALISE/PLANO/prompts originais?), G2 (reboot), marco R (chaves: ANALISE.md 6–18).
