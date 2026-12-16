# CONTINUAR — INEMA Traffic AI (agencia-japa)

> Sessão nova chamada pelo vigia `continua` quando as 48 h de operação na VPS7 fecharam (`operacao/soak_pronto.sh` → pronto).
> Faça SÓ o que está em "Tarefa do vigia". Endereço da VPS em `operacao/alvo.env` (fora do git; nunca escrever no git).

## ESTADO EM 16/12/2026: S3 REPROVADO, aguarda o ok do Nei

48 h medidas: `ciclos_validos=0.0%` (causa e prova em `VALIDACAO.md`, seção "S3 — 48 h"). Correção já no `main`, a VPS7
ainda não. S8 (reboot), v0.3.0 na VPS7 e troca dos textos do guia/README NÃO foram feitos: dependem do S3 passar.
Com o ok do Nei: (1) `operacao/instalar.sh`; (2) regravar `dados/soak_inicio` com a hora UTC; (3) depois de 1 h,
`trafego saude --janela 1h` tem de dar ≥95%, senão parar; (4) registrar de novo no `continua`; (5) 48 h depois,
"Tarefa do vigia" abaixo. O guia e os READMEs ainda dizem que a medição termina em 16/12: acertar a data nessa hora.

## Execução longa em curso: simulação completa (15/12/2026)

Nei: "seria tudo feito inicialmente no simulador ok" → "certo então faça tudo" → "explique bem no guia e no readme".
Ler `longrun/2026-12-15-simulacao-completa/goal.md` → `state.md` → `PLANO-SIMULACAO-COMPLETA.md`. Fases F1 → F4 →
F2 → F3 → F5 → F6 → F7 → F8, só simulador; VPS7 só depois das 48 h.

## Depois do S8 (reboot), para o vigia: VPS7 na v0.3.0

O guia e o README dizem que a criação de campanha chega ao painel de teste depois de 16/12/2026. Depois de fechar as
48 h e o S8: `operacao/instalar.sh` (atualiza `/opt/agencia-japa` para o `main`), conferir login em
https://japa.inema.club, o bloco "Campanhas para criar" no SIM-A com os exemplos `serum-meta` e `pesquisa-google`,
e `docker compose -p agencia-japa exec nucleo python3 -m trafego e2e --cenarios criacao --dias 0` → `cenarios=10/10 OK`.
Registrar no VALIDACAO.md (seção v0.3.0, "na VPS7") e avisar no v3. Depois, trocar no guia (corpo PT em ~/projetos/output/agencia-japa-guia, seções criar, FAQ e cartão "Quer só ver?") e nos 3 READMEs o texto "no painel de teste depois de 16/12" por "também no painel de teste"; `novo-guia.py agencia-japa --idiomas`, trava, conferência curta, push.

## Ordens do Nei (citadas)
- 13/12/2026: "quero que rode na vps e valide tudo até o final e publique no portal e no inema.vibe"
- 13/12/2026: "instale em uma das vps e simule tudo; depois de operacional eu atualizo as chaves definitivas"
- 14/12/2026 (respostas G4/G2/Codex): "sim para todos" — repo público com ANALISE/PLANO/prompts; pode reiniciar a VPS7 (S8); Codex: tentar também a conta inematec.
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
   sem falha" — só se passou. Commit (autor inematds); push pelo SSH (`git push origin main`; o origin `git@github.com:inematds/agencia-japa.git` existe desde 15/12/2026, repo público, guia e portal publicados).
3. Avisar o Nei no v3 com tarja vermelha: `~/projetos/wifi/scripts/avisa-v3.sh "🟥🟥🟥 agencia-japa (INEMA Traffic AI): ..."`
   dizendo o resultado das 48 h, o link https://japa.inema.club, o link do guia, e que as chaves reais seguem pendentes
   (VALIDAR-COM-CHAVES.md). NUNCA mandar senha. Se falhou: dizer o que falhou, com a saída.
3b. **S8 — reinício (autorizado pelo Nei em 14/12), SÓ DEPOIS de medir o S3 do passo 1:** na VPS, `sudo systemctl reboot`;
   esperar até 5 min o SSH voltar; repetir os comandos do passo 1 (menos o `saude --janela 48h`) → 3 healthy,
   `duplicadas=0 em_voo_sem_desfecho=0`, `inventario.sh --comparar` → `faltando=0 reinicios_terceiros=0`, e
   `curl -s -o /dev/null -w '%{http_code}' https://japa.inema.club/login` → 200. Resultado na seção "S8" do `VALIDACAO.md`
   e no aviso do v3. Se o inema-motores não voltar sozinho em 5 min: avisar no v3 na hora, sem mexer nele.
4. Gravar `CONTINUAR.resultado` ("FEITO: …" ou "FALHOU: …").

## Travas
- Não mexer em nada além de ler/medir na VPS e do reinício único do passo 3b; não tocar `inema-motores`.
- Nenhuma API real de anúncios; nenhuma API de modelo. Não trocar modo para real.
- Não afrouxar critério para passar.

## Estado do projeto (14/12/2026)
- Validado na VPS7 em simulação: S1 serviços saudáveis · S2 e2e 17/17 + 30 dias hash 9dbaf4ff305597ed (igual ao local)
  · S4 botão Parar do painel 4→0 ativas em 0,6 s · S5 isolamento (no e2e) · S6 backup/restauração hash igual · S7 kill +
  up sem duplicada · S9 núcleo sem internet · S10 vizinho intacto · S11/S12 nada real, 0 segredos.
- S8 (reinício da máquina): autorizado pelo Nei em 14/12; feito pelo vigia no passo 3b, depois do S3 (antes zeraria `reinicios=0`).
- G4 e G2 respondidos (sim). Pendente: marco R (chaves: ANALISE.md 6–18); `gh auth login` (token do gh vencido, repo ainda não criado); Codex travado nas duas contas (guia sem capa).
