# Estado — atualizado 2026-12-15 07:00

## Funciona
- v0.2.0 (marco S) publicado: repo, guia PT/EN/ES, portal, Telegram
- Plano das fases: `PLANO-SIMULACAO-COMPLETA.md` (commit 3f7b770)
- README PT/EN/ES com a seção "Próximas fases" (commit a5a369b)

## Feito na F1
- contrato v1.2 (0e8cd9e, tag contrato-v1.2); simulador v1.2 por agente separado (88b377a, 25 testes)
- lado do sistema (0163267): criacao.py, adaptadores criar/pecas, painel (Campanhas para criar, aprovar, continuar, pedir para ativar), CLI (criar, criacoes, aprovar-criacao, continuar-criacao, executar-criacao), ciclo executa criações, semear com dominios_autorizados e pagina, exemplos SIM-A/criar
- e2e C18–C27 (bd), IA escreve spec (`ia-campanha`), testes painel de criação (81e5e2a)
- testes: 159 OK; e2e 27/27 hash 9dbaf4ff305597ed; carga e caos limpos
- docs v0.3.0 commitados localmente (68ec85b, c4e3cb0): README PT/EN/ES, guia PT/EN/ES, SIMULACAO, PLAYBOOK 6b, TORNAR-REAL, PLANO, CHANGELOG, VERSION 0.3.0
- playbook do zero (scratchpad/pb-zero.sh → pb-zero-v030): todos os passos OK (o passo 6 do script não copiava test_painel.py; corrigido)
- revisão do guia v0.3.0: PT reprovado 6 → corrigido → conferência aprovada 9; EN aprovado 9; ES reprovado 7 (seguros/Detener) → corrigido (5772f73) → conferência ES rodando; push depois
- F4 começada: contrato v1.3 (a25a2f5, tag contrato-v1.3 local), simulador v1.3 com agente Sonnet em segundo plano; lado do sistema: tabelas pedidos/receita_dia/paginas no esquema, `trafego/adaptadores/loja.py` (locais, sem commit)

## Falta
- F1 (em curso): contrato v1.2 do simulador → simulador (agente separado) → adaptadores Meta/Google `criar` → executor verbo `criar` (pacote, referência [ij:xxxx], parcial, nasce pausada) → limites (`criacoes_por_dia`=2, criar fora do intervalo de 72 h) → painel ("Campanhas para criar", "pedir para ativar") → IA gera especificação JSON → cenários C18–C27 → README/guia/PLAYBOOK/SIMULACAO
- F4, F2, F3, F5, F6, F7, F8 (nessa ordem)
- Guia: seção "Próximas fases" + F1 explicada entra junto com o fechamento da F1 (uma rodada de trava + revisor)

## Como retomar (comandos exatos)
```
cd ~/projetos/agencia-japa
python3 -m unittest discover -s testes -t . -q
python3 -m trafego e2e      # 17 ok, hash 9dbaf4ff305597ed
```

Ao retomar/após compactação: ler goal.md → state.md → plan.md → fim de progress.md e failures.md.

## 07:00 — F1 PUBLICADA; F4 parte 1 feita
- F1 publicada: push eda3fc2 (+ tags contrato-v1.2/v1.3); guia PT/EN/ES 200 com a seção nova; revisões PT 9, EN 9, ES 8
- F4 parte 1 (1e922b9, local): simulador v1.3 (agente), `trafego/conversoes.py`, `adaptadores/loja.py`, valores()/enviar_conversoes() nos adaptadores, tabelas pedidos/receita_dia/paginas, ciclo passo 2b, semear (loja, pixel, acao_conversao, margem_pct=35, loja_token), 7 cenários `e2e --cenarios conversao` (todos OK após 2 correções)
- unittest 184 OK; e2e 27/27 hash 9dbaf4ff305597ed com conversões ligadas
- Falta F4: relatório com os 3 números, painel (cards receita/ROAS), teste LGPD (sem user_data sem consentimento) com fake, docs (README 3 idiomas, guia, SIMULACAO, PLAYBOOK 6c, TORNAR-REAL L4 loja real, CHANGELOG v0.4.0), revisão, push

## 16/12 12:45 — F4 código e docs internos prontos; F2 em andamento
- Nei (16/12): "pode seguir, termina a F4 e vai para as próximas". `main` = publicado (eda3fc2) até o vigia das 48 h terminar.
- Pastas (worktrees): `agencia-japa-f4` (branch f4-conversoes, v0.4.0), `agencia-japa-f2` (f2-google, sobre a F4), `agencia-japa-sim` (sim-v1.4, agente separado).
- F4: relatório e painel com 3 números, LGPD, 198 testes, 34/34, hash igual, carga e caos limpos. Falta: README 3 idiomas,
  guia 3 idiomas, revisor, merge e push — SÓ depois de existir `CONTINUAR.resultado` na pasta principal (o vigia mexe em README/guia/VALIDACAO).
- F2: contrato v1.4 (tag local), lado do sistema em `trafego/pesquisa.py` com 17 testes; falta juntar o simulador, rodar `e2e --cenarios pesquisa`, docs, revisor.
- Codex (conta inematds, `~/.codex-2`) voltou a responder em 16/12: capa/banners do guia e imagens da F3 podem sair por ele.

## 16/12 13:05 — F2 e F3 com código e docs internos prontos
- Worktree `agencia-japa-f2`: branch `f2-google` (v0.5.0) e, por cima, `f3-criativos` (v0.6.0). 264 testes, 44/44, hash igual, carga e caos limpos.
- Falta nas três (F4, F2, F3): README 3 idiomas, guia 3 idiomas, revisor, merge e push, só depois do `CONTINUAR.resultado`.
- F3: `gerar-criativos` com o Codex real NÃO foi testado (permissão negada em 16/12); só o teste avulso do Codex em modo só leitura, sem `--ignore-user-config`, gerou imagem. Pedir ao Nei antes de rodar.
- Depois: F5, F6, F7, F8.

## 16/12 ~13:45 — F4, F2 e F3 no main; guia e READMEs v0.6.0 aprovados (PT 8, EN 9,5, ES 9,5)
- F3 com código pronto; falta só o teste do `gerar-criativos` com o Codex real (espera o sim do Nei).
- Espera o Nei: atualizar a VPS7 e refazer as 48 h (passos no topo do CONTINUAR.md).
- Próxima fase: F5 (redistribuir verba, A/B, desfazer, autonomia por campanha, simulação histórica), em branch próprio.

## 17/12 ~00:50 — VPS7 na v0.6.0, F3 fechada
- VPS7 atualizada e versão antiga apagada (ordens do Nei). 48 h recomeçadas 2026-12-17T03:33:42Z; vigia `agencia-japa-48h#t2`, fecha 19/12 ~00:33 de Brasília.
- `gerar-criativos` testado com o Codex real (ok do Nei em 17/12): 1 imagem em 33 s.
- Textos dos 3 idiomas atualizados (c77fe00, local); falta a conferência do revisor, a checagem da 1ª hora e o push.
- Próxima: F5. Worktree `~/projetos/agencia-japa-f5` (branch `f5-otimizacao`) só tem o desenho no state.md dela; trazer o main para lá antes de codar.
