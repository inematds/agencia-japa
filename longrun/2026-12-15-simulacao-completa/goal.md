# Goal — simulacao-completa

- **Início:** 2026-12-15 02:49 · **Agente:** Claude Code (sessões em sequência, retomada por `CONTINUAR.md` + este goal)
- **Tetos:** por fase ≤ 4 sessões; memória dos testes ≤ 2 G (`systemd-run --user --scope -p MemoryMax=2G`); sem API

## Resultado
As fases F1–F8 do `PLANO-SIMULACAO-COMPLETA.md` rodando contra o simulador (nada real), com testes, docs e guia
atualizados, e a VPS7 recebendo a versão nova só depois do fim das 48 h.

Ordem: pedido do Nei em 15/12/2026 ("certo então faça tudo", depois de "seria tudo feito inicialmente no simulador
ok"), com as sugestões aceitas: F1 → F4 → F2 → F3 → F5 → F6 → F7 → F8; criar e ativar em 2 cliques;
`criacoes_por_dia` = 2; criativos com imagem/vídeo pelo pipeline INEMA (Codex pela assinatura).

## Critérios de pronto (verificáveis)

**Função** — por fase, cenários novos no e2e
- [x] F1 (v0.3.0, eda3fc2): `python3 -m trafego e2e` → C18–C27 `ok` (criação pausada, timeout sem duplicar, parcial, nasceu ativa, reprovado, Parar no meio, duas mãos, teto, sem permissão, caos)
- [x] F4 (v0.4.0): e2e → cenários de conversão (atraso, deduplicação, ROAS) `ok`; relatório separa atribuída × confirmada × lucro
- [x] F2 (v0.5.0): e2e → palavras-chave, negativas, termos de pesquisa, geo `ok`
- [x] F3 (v0.6.0): biblioteca de criativos versionada; imagem gerada pelo Codex ou marcada "falta gerar" sem quebrar o fluxo
- [ ] F5: e2e → redistribuir, desfazer, autonomia por campanha `ok`; simulação histórica imprime comparação
- [ ] F6: painel: cadastro de cliente, onboarding por formulário, filtros, relatório semanal/mensal e PDF (teste de painel cobre cada rota)
- [ ] F7: `python3 -m trafego mercado --cliente SIM-A` → arquivo com fato/fonte/data/confiança, tudo marcado SIMULADO
- [ ] F8: docs da seção 22 existem; credenciais cifradas em repouso; carga com 50 clientes sintéticos sem violação

**Explicação** — pedido do Nei 15/12: "explique bem no guia e no readme"
- [ ] cada fase fechada tem seção própria no README (PT/EN/ES) e no guia (PT/EN/ES), em linguagem simples, dizendo o que faz, como usar no painel e o que a simulação não prova
- [ ] `python3 ~/projetos/wifi/scripts/pronto-para-revisar.py ~/projetos/agencia-japa` → PRONTO, e revisor independente aprovado (nota ≥ 8) a cada fase

**Regressão** — não quebrou o que já funcionava
- [ ] `python3 -m unittest discover -s testes -t .` → OK (≥ 114 testes, nenhum apagado: contagem só sobe)
- [ ] `python3 -m trafego e2e` → os 17 cenários originais `ok` e o hash de 30 dias = `9dbaf4ff305597ed` (C1–C17 inalterados)
- [ ] carga e caos (`testes/carga/`) → duplicadas=0, violacoes=0, em_voo=0

**Limite** — não mexeu onde não devia
- [ ] `grep -rn "TRAFEGO_PERMITE_REAL=1" operacao/ compose*.yml` → nada novo ligado; nenhum id real; `auditar-segredos` → ocorrencias=0
- [ ] pista do dinheiro (`trafego/{limites,executor,controle,coletor}.py`) sem import de IA
- [ ] simulador e adaptador de cada contrato novo escritos por autores diferentes (linha no DECISOES)
- [ ] VPS7 intocada até o vigia fechar as 48 h

**Teste rápido por ciclo**: `python3 -m unittest discover -s testes -t . -q`
**Teste completo no final de cada fase**: unittest + `python3 -m trafego e2e` + carga/caos + `pronto-para-revisar.py` do guia

## Restrições
- só pela assinatura (sem API sem autorização); nenhum modelo local novo
- não mexer em: inema-motores, outros contêineres da VPS7, config global do Codex, Vercel
- contrato do simulador muda só com linha no DECISOES e tag nova

## Portões humanos (parar e perguntar)
- qualquer coisa real (chave, conta, TRAFEGO_PERMITE_REAL)
- remoção no Telegram
- conflito entre requisitos que mude o que o Nei decidiu
