# CONTINUAR — INEMA Traffic AI (agencia-japa) — handoff 14/12/2026 ~12:45

Ler: este arquivo → `PLANO.md` §5/§11 → `DECISOES.md` → `FALHAS.md`. Sessão anterior acabou por contexto cheio.

## Ordens do Nei (citadas)
- 13/12: "analise este prompt e me faça um plano com o fable alto" (base: `PROMPT_INEMA_TRAFFIC_AI.md`, `agencia_autonoma_ia.md`)
- 13/12: "quero que rode na vps e valide tudo até o final e publique no portal e no inema.vibe"
- 13/12: "instale em uma das vps e simule tudo; depois de operacional eu atualizo as chaves definitivas"
- 14/12: "vc pode usar a vps7 para testar. e podemos criar um dominio japa.inema.club, aprovacoes por hora no painel, me avise quando estiver tudo ok no v3 em vermelho"

## PERGUNTAS PENDENTES AO NEI (feitas em 14/12 ~12:40, sem resposta ainda)
1. G4: repo `inematds/agencia-japa` público pode levar ANALISE.md, PLANO.md e os 2 arquivos originais do prompt? (sem resposta → deixar fora do repo público)
2. G2: pode reiniciar a VPS7 uma vez (inema-motores cai 1–2 min)? (sem resposta → S8 "não validado")
Avisos já dados: DNS A japa.inema.club criado (Cloudflare, sem proxy) + HTTPS certbot; ufw ligado (22/80/443). Conferido: inventario `faltando=0 reinicios_terceiros=0`, inema-motores 8202=200, internet ok (8090 dá ConnectionReset a GET / — loopback, ufw não filtra lo; conferir se era assim antes).

## VPS7 (endereço em `operacao/alvo.env`, fora do git)
- 1 vCPU, 1,9 GB + 2 GB swap, Ubuntu 26.04 x86_64. Vizinho `inema-motores` (não tocar). Base de vizinhos gravada (`/opt/agencia-japa/operacao/inventario-base.txt`).
- Já feito: nginx + certbot + sqlite3 instalados; `/etc/nginx/sites-enabled/agencia-japa.conf` → 127.0.0.1:8710, HTTPS ok, timer certbot; ufw ativo.
- AINDA NÃO: código/compose não enviados (`operacao/instalar.sh --primeira`).

## Estado do código (commit 9af62a2 + trabalho NÃO commitado)
- Núcleo `trafego/` completo; testes: `python3 -m unittest discover -s testes/unidade -t .` → OK (24 núcleo + 29 freio + 8 painel); carga `testes/carga/duas_maos.py --processos 8 --ops 200` → duplicadas=0 violacoes=0 (122 confirmadas/78 barradas).
- Novos não commitados: README, CLAUDE.md, DECISOES/FALHAS/SEGURANCA/CHANGELOG, VALIDAR-COM-CHAVES.md, trafego/conferencia.py (sonda, contrato --gravar/--comparar, conferir --csv), operacao/*.sh, painel/usuarios.py, test_painel.py, exemplos/.
- Simulador: sendo escrito por agente Sonnet (só lê o contrato) → `simulador/servidor.py` + `testes/contrato/test_simulador.py`. Codex não respondeu (LIMITES.md).
- Conteúdo SIM-A gerado por `claude -p` em `longrun/conteudo-sim-a.out` → dividir pelo separador `=====ARQUIVO=====` em `exemplos/SIM-A/conteudo/{diagnostico,estrategia,criativos}.md` e conferir `python3 -m trafego onboarding --cliente SIM-A` (fatos_sem_fonte=0).

## A FAZER (ordem) — inclui achados do revisor (advisor) de 14/12
1. **Recuperação de queda**: varredura no início de `ciclo.rodar`: op `enviada` → ler plataforma → confirmada/falhou; `reservada` (nunca enviada) → volta `aprovada` ou `falhou`. `pausar_tudo` insere direto em `enviada`: coberto pela varredura. `conferir-fila` contar todo estado não final em voo. Escrever `testes/caos/mata_no_meio.py` (mata no meio 50x → duplicadas=0).
2. **Enxurrada de propostas**: `chave_idem` usa snapshot_id → daemon repropõe a cada 5 min. Em `executor.propor`/`ciclo`: pular se já existe op aberta (proposta/validada/aprovada/reservada/enviada/incerta) mesma entidade+verbo; pular se rejeitada igual nas últimas 24 h. Teste: N ciclos sem aprovar → 1 pendente.
3. **Segredos no histórico**: commit 9af62a2 tem IP da VPS no CONTINUAR.md; `cli.py PADROES_SEGREDO` tem IPs fixos → carregar do `operacao/alvo.env`. Antes do 1º push: apagar `.git`, `git init` de novo, commit único limpo (tag `contrato-v1` de novo). Este arquivo também não pode ter IP.
4. **Simulador**: quando chegar, mover para `CONTROLE.md` as expectativas extras que dei ao agente (formato de IDs SIM-MC-A-1, forma do `/__estado` com `clientes/<id>/<plat>/campanhas[].orcamento_centavos` e `ativas`), linha no DECISOES, retag. Corrigir DECISOES ("simulador escrito pelo Codex" → agente Sonnet). Contradição: CONTROLE diz teto 1,75× mas cenário `estouro-diario` usa 1,9 → o cenário vence o teto (escrever no contrato).
5. **e2e**: `_bloqueio_por_dado` com `gasto-diminuiu` precisa avançar >24 h e coletar antes (precisa de dia passado). Rodar `python3 -m trafego e2e --dias 30 --cenarios todos --semente 42` → 17/17 OK, violacoes=0, duplicadas=0, hash igual em 2 execuções. NÃO afrouxar portão para passar.
6. **instalar.sh --primeira**: chamar `POST /__reset {semente:42, clientes:[SIM-A,SIM-B]}` antes de semear (se o simulador não se autossemear). Conferir conflito do `run -v segredos:/segredos` com o `:ro` do serviço.
7. Reconciliar PLANO §5 (nomes de comando, contagens) com a CLI real antes da validação na VPS.
8. README/CHANGELOG: trocar "validado em simulação" por "em construção" até o e2e passar NA VPS.
9. Deploy VPS7 (`operacao/instalar.sh --primeira`); validar S1–S12 do PLANO §5.1 na VPS; 48 h de operação → registrar no vigia `continua`; reboot só com G2.
10. Auditoria (C8): revisor independente (Agent general-purpose novo) com a lista fixa do PLANO §9; `/claudex:review` precisa do Codex — testar antes; se fora, S14 fica pendente e dizer.
11. C15: README EN/ES (`inema-traduz`), guia via skill `projetos-landing-guia` (3 idiomas, revisor), PLAYBOOK (skill `playbook-implementacao`), repo público (conforme G4), portal (skill `atualiza-portal`), INEMA.VIBE (skill `postar-telegram`).
12. Aviso final no v3 em vermelho: `~/projetos/wifi/scripts/avisa-v3.sh "🔴 ..."` — antes ver `recall "avisa-v3"` / `recall "vermelho no v3"` como foi feito antes. Só depois das 48 h. Nunca mandar senha do painel.

## Travas
- Não tocar `inema-motores` nem nada fora de `/opt/agencia-japa`, `agencia-japa.conf`, timer `agencia-japa-backup`.
- Nenhuma API real de anúncios; nenhuma API de modelo (IA só `claude -p` / `codex exec`).
- Marco R (chaves reais) depende do Nei: `ANALISE.md` perguntas 6–18.
