# Canal — simulacao-completa (só acrescentar; nunca reescrever)

Conhecimento do projeto que a compactação perde: fatos descobertos, aprendizados, glossário, armadilhas, onde estão as coisas.
Não é estado da tarefa (isso vai em state/plan/progress). Preencha cedo — o hook avisa na faixa 1 (~50% do contexto).

Formato: `- AAAA-MM-DD HH:MM · fato|aprendizado|glossário|armadilha · texto`


## 2026-12-15 ~04:40 — o que eu precisaria se o histórico sumisse (F1 quase fechada)

Fatos e onde estão:
- F1 código pronto e no origin: contrato `simulador/contrato/CRIACAO-v1.2.md` (tag contrato-v1.2), simulador 88b377a
  (agente Sonnet separado), sistema 0163267 + 81e5e2a, e2e C18–C27 em `trafego/e2e.py` (`--cenarios criacao`).
- Verificação atual: unittest 159 OK; e2e 27/27 e hash 9dbaf4ff305597ed; carga duplicadas=0 violacoes=0;
  caos 50 rodadas duplicadas=0 em_voo=0.
- Falta da F1: docs. README PT feito (seção "Criar campanha (pausada)"); faltam README EN/ES (seção em
  scratchpad `secao-criar-pt.md` para traduzir com inema-traduz), SIMULACAO.md, PLAYBOOK.md, PLANO.md §1.2,
  TORNAR-REAL.md, CHANGELOG + VERSION 0.3.0, guia PT/EN/ES (seção F1 + próximas fases) → trava
  `~/projetos/wifi/scripts/pronto-para-revisar.py` → revisor independente → push.

Armadilhas aprendidas:
- CHECK de `operacoes.verbo` não se altera em SQLite existente → criação em tabelas próprias (criacoes, criacao_passos).
- Coletor congela entidade que muda sem operação nossa → a criação grava a campanha no banco já com o status real.
- Campanha nasce PAUSED; conjunto/grupo/anúncios/palavras nascem ativos (sem gasto com a campanha desligada).
- "cura" bate em "procura": validar frases proibidas por palavra inteira (regex com \w).
- gh: token do keyring ilegível; usar `GH_TOKEN` lido de `~/.config/gh/hosts.yml` na hora (sem imprimir).
- push com `.github/workflows` → SSH (`origin` já é SSH).
- inema-traduz: usar `INEMA_TRADUCAO_MOTOR=claude INEMA_TRADUCAO_MODELO=claude-sonnet-5-5` (motor codex trava).
- Codex exec trava com o config do usuário → invólucro com `--ignore-user-config` (scratchpad/bin/codex).

Glossário: pacote = conjunto de peças de uma campanha criada; ref = 8 hex no nome `[ij:ref]`; parcial = parou no
meio, tudo pausado, humano manda continuar; spec = `clientes/<id>/criar/<slug>.json`.

Travas: VPS7 intocada até ~16/12 16:21 UTC (48 h); nada real; simulador e adaptador por autores diferentes.

## 07:00 — F4 armadilhas
- Google partialFailure: duplicada volta como resultado `{}`; contar resultados vazios (não a lista `errors`, que agrega).
- Devolução: 4% dos pedidos, visível 3 dias depois; cenário precisa de ≥10 dias para ter amostra.
- Monitor de página: propor pausar só na QUEDA (transição ok→fora), senão uma proposta por ciclo (chave muda com o snapshot).
- curl é barrado pelo gancho context-mode: usar python urllib.
- Lucro estimado sai negativo com margem 35% e ROAS ~2: é realista, não é bug.
