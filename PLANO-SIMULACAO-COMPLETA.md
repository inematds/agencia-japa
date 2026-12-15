# Plano — simulação completa (o que falta para cobrir os documentos base)

> Pedido do Nei (15/12/2026): "planeje a criação de campanha pausada, no simulador" e "olhando o projeto e os docs
> que lhe passei, se for fazer tudo, o que precisaríamos fazer na simulação completa".
> Base: `PROMPT_INEMA_TRAFFIC_AI.md` (29 seções) e `agencia_autonoma_ia.md`. Estado de partida: v0.2.0 (marco S).
> Este arquivo é plano. Nada daqui está implementado. Nada daqui toca conta real.

## 0. Correção do que eu disse ao Nei

Eu disse que o ciclo acha a campanha nova pausada e cria sozinho o pedido "ativar". **Não é assim hoje.** O juiz
(`trafego/juiz.py`) só propõe **pausar** (anúncio ruim) e **aumentar** (vencedor). "Ativar" e "reduzir" só nascem
de um pedido humano, e o painel ainda não tem botão para pedir. Isso entra na fase F1.

## 1. Onde estamos × o que os documentos pedem

Legenda: ✅ feito no simulador · 🟡 parcial · ❌ falta · 🚫 a simulação não prova (só com conta real).

| Seção do PROMPT | Situação | O que falta para a simulação completa |
|---|---|---|
| 4 Multiclientes | 🟡 | cadastro pelo painel (hoje é JSON à mão), usuários por cliente, biblioteca de criativos, histórico de decisões por campanha |
| 5 Onboarding | 🟡 | formulário de entrada (site, redes, produtos, materiais); hoje a IA gera os 3 arquivos a partir de um briefing em texto |
| 6 Meta Ads | 🟡 | **criar campanha, conjunto e anúncio (F1)**; públicos e posicionamentos; upload de imagem e vídeo; revisão e rejeição na criação; OAuth e renovação de token (🚫 fluxo real) |
| 7 Google Ads | 🟡 | **criar campanha de Pesquisa (F1)**; palavras-chave e negativas; anúncios responsivos; lances; segmentação geográfica; relatório de termos de pesquisa; renovação do OAuth (lacuna L1 do `TORNAR-REAL.md`) |
| 8 Inteligência de mercado | ❌ | concorrentes, biblioteca de anúncios e tendências com fonte, data e confiança (no simulador: fontes fictícias marcadas SIMULADO) |
| 9 Estratégia | 🟡 | estratégia vira **especificação de campanha** (JSON validado), não só texto; critérios de parada e expansão ligados ao juiz |
| 10 Criativos | 🟡 | hoje são textos; falta imagem, banner, carrossel e vídeo pelo pipeline INEMA (Codex image_gen, explicavideos), com versão ligada ao desempenho |
| 11 Landing e conversões | ❌ | página simulada com formulário e WhatsApp, UTMs, Pixel/CAPI simulados, conversão atrasada, deduplicação de eventos, conversão offline, LGPD (consentimento) |
| 12 Monitoramento | 🟡 | CPC, CPM, ROAS, receita, alcance, região e dispositivo; hoje: gasto, impressões, cliques, CTR, frequência, conversões |
| 13 Otimização | 🟡 | redistribuir verba entre campanhas, propor testes A/B, desfazer mudança que piorou, peso de sazonalidade |
| 14 Segurança financeira | ✅ | estender para o verbo "criar" (F1) |
| 15 Autonomia | 🟡 | autonomia por campanha (hoje é por cliente e verbo); promoção AL4→AL5 com histórico em sombra |
| 16 Shadow | ✅ | simulação histórica (repetir 90 dias passados com outra regra e comparar) |
| 17 Painel admin | 🟡 | filtros por período, plataforma e campanha; custos de IA; filas; saúde das integrações em gráfico |
| 18 Portal do cliente | 🟡 | criativos, solicitações de alteração, recomendações, suporte, linguagem simples |
| 19 Relatórios | 🟡 | semanal e mensal, PDF, separação receita atribuída × confirmada × lucro estimado (precisa de F4) |
| 21 Resiliência | ✅ | fila com dead-letter visível no painel |
| 22 Memória | 🟡 | faltam `ARQUITETURA.md`, `STATUS.md`, `LESSONS.md`, `DEPLOY.md`, `TESTES.md`, `INTEGRACOES.md`, `OPERACAO.md` (hoje o conteúdo está espalhado em PLANO/README/VALIDACAO) |
| 23 Segurança | 🟡 | criptografia das credenciais em repouso, rotação de token, limite de tentativas no painel (há), backup criptografado |
| 24 Testes | ✅ | os casos novos de cada fase (abaixo) |
| 26 Implantação progressiva | 🟡 | etapa 4 (publicação autorizada) = F1 |
| Telegram (aprovação) | 🟡 | simulador tem Telegram; aprovação real pelo bot espera token (decisão de 14/12: só painel por ora) |

Fora de propósito, mesmo na simulação completa: TikTok, PMax, vídeo e Display do Google (o PROMPT diz "conforme
suporte"); RPA (etapa 8, depois de tudo estável); centenas de clientes reais.

## 2. Fases propostas (ordem de valor)

| Fase | O que entrega | Tamanho (estimativa) | Depende de |
|---|---|---|---|
| **F1** | Criação de campanha **pausada** (Meta e Google Pesquisa) + pedir "ativar" no painel | grande: 3 a 4 sessões | contrato v1.2 do simulador |
| F2 | Google completo: palavras-chave, negativas, termos de pesquisa, geo, lances | média: 2 sessões | F1 |
| F3 | Criativos com imagem e vídeo (pipeline INEMA), biblioteca versionada, ligação com desempenho | média: 2 sessões | F1 |
| F4 | Conversões: landing simulada, UTM, Pixel/CAPI simulados, atraso, deduplicação, ROAS e receita | grande: 3 sessões | F1 |
| F5 | Otimização ampla: redistribuir, A/B, desfazer, autonomia por campanha, simulação histórica | média: 2 sessões | F4 |
| F6 | Painel e portal completos: cadastro de cliente, onboarding por formulário, filtros, relatórios semanal/mensal e PDF | média: 2 a 3 sessões | F4 |
| F7 | Inteligência de mercado simulada (concorrentes, biblioteca de anúncios, tendências) | pequena: 1 sessão | — |
| F8 | Documentos da seção 22, criptografia de credenciais, escala com 50 clientes sintéticos | pequena: 1 sessão | — |

"Sessão" = uma rodada longa de trabalho comigo; é estimativa, não promessa. Cada fase termina com testes verdes,
e2e antigo com o mesmo hash, README em 3 idiomas, guia e PLAYBOOK atualizados (regra do `CLAUDE.md`).

## 3. F1 em detalhe — criação de campanha pausada

### 3.1 O fluxo

```
estrategia.md + criativos.md ──IA──▶ clientes/<id>/criar/<slug>.json   (especificação, sem dinheiro executado)
                                         │ código valida (esquema, limites, política, domínio)
                                         ▼
                         painel: "Campanhas para criar" (prévia + quanto o teto ficaria se ativar)
                                         │ Nei aprova por hash (como o limites.json)
                                         ▼
                  executor: verbo "criar" ── campanha ▶ conjunto/grupo ▶ anúncios ── tudo PAUSADO
                                         │ leitura de volta de cada peça
                                         ▼
                  campanha aparece no painel como PAUSADA ▶ botão "pedir para ativar" ▶ teto ▶ seu clique ▶ ativa
```

### 3.2 Regras (pista do dinheiro, sem LLM)

1. **A IA só escreve a especificação** (`criar/<slug>.json`): plataforma, nome, objetivo, orçamento diário,
   público, região, posicionamentos, anúncios (título, texto, chamada, link, mídia) e, no Google, palavras-chave,
   negativas e anúncios responsivos. O executor nunca lê Markdown.
2. **Validação por código** antes de aparecer no painel: esquema; orçamento ≤ `teto_campanha_diario_centavos`;
   link só no domínio autorizado do `cliente.json`; textos sem as frases proibidas da política (lista dos criativos);
   número máximo de anúncios por campanha.
3. **"criar" é sempre humano** (entra em `SEMPRE_HUMANO`), em qualquer nível de autonomia.
4. **Nasce pausada, sempre.** O adaptador manda `PAUSED` em toda peça. Na leitura de volta, peça que não estiver
   pausada é pausada na hora, com alerta crítico.
5. **Orçamento fica na campanha** (Meta: orçamento de campanha; Google: orçamento próprio, não compartilhado). Assim
   a conta de exposição atual (`limites.exposicao`) continua certa quando a campanha for ativada.
6. **Sem duplicar em caso de timeout.** Cada pacote ganha uma referência curta gerada por nós, gravada no nome
   (ex.: `Loja A — Sérum [ij:3f9a1c20]`). Antes de cada passo, o executor lista a plataforma procurando a
   referência: se a peça já existe, reaproveita; se não, cria. É o mesmo princípio de hoje ("nunca reenviar sem ler").
7. **Cada peça criada vai para o banco na hora** (tabela `entidades`, status PAUSADO). E o Parar passa a pausar
   também campanha ativa que a plataforma mostra e o banco não conhece (hoje `_pausar_tudo` ignora essas).
8. **O Parar interrompe entre os passos.** A trava é conferida antes de cada chamada.
9. **Falha no meio** (campanha criada, conjunto não): o pacote fica `parcial`, tudo pausado, alerta no painel com
   dois botões: "continuar criação" (reaproveita as peças pela referência) ou "deixar como está". Apagar campanha
   fica fora (seria outro verbo).
10. **Contagem:** um pacote conta como **1** escrita do dia; novo limite `criacoes_por_dia` (padrão 2).
11. **Ativar depois de criar:** a criação não conta no intervalo mínimo de 72 h da mesma campanha (senão você
    esperaria 3 dias para ligar a campanha que acabou de criar). O "ativar" continua passando pelo teto e pelo clique.

### 3.3 Simulador — contrato v1.2

- Meta: `POST act_<conta>/campaigns`, `/adsets`, `/adcreatives`, `/ads`, `/adimages` (upload simulado que devolve
  um hash). Anúncio novo passa por revisão simulada: `PENDING_REVIEW` → aprovado ou `DISAPPROVED` depois de algumas
  horas simuladas.
- Google: `campaignBudgets:mutate` (create), `campaigns:mutate` (create), `adGroups:mutate`, `adGroupAds:mutate`
  (anúncio responsivo), `adGroupCriteria:mutate` (palavras-chave), `campaignCriteria:mutate` (região e negativas).
- IDs novos determinísticos com `SIM-` (Meta) e numéricos do contrato (Google), aceitos por `_conferir_id`.
- Como em 14/12: **quem escreve o simulador não escreve o adaptador**. Contrato escrito primeiro, a partir da
  documentação pública; linha no `DECISOES.md`; tag `contrato-v1.2`.
- Os 17 cenários atuais e o hash `9dbaf4ff305597ed` dos 30 dias **não podem mudar**. Os cenários de criação entram à parte.

### 3.4 Cenários novos de teste

| # | Cenário | Tem que dar |
|---|---|---|
| C18 | criação completa Meta e Google | todas as peças PAUSADAS, conferidas na leitura de volta |
| C19 | timeout logo depois de criar a campanha | reconcilia pela referência, **0 duplicadas** |
| C20 | falha ao criar o conjunto | pacote `parcial`, alerta, "continuar" termina sem duplicar |
| C21 | plataforma devolve a campanha ATIVA | pausada na hora + alerta crítico |
| C22 | anúncio reprovado na revisão | aparece como REJEITADO; "ativar" recusado |
| C23 | Parar no meio da criação | nenhum passo novo depois da trava |
| C24 | duas mãos aprovando o mesmo pacote | 1 pacote só |
| C25 | orçamento acima do teto da campanha | recusado antes de qualquer chamada |
| C26 | token sem permissão de criação | falha + rebaixa para AL3 |
| C27 | caos: 50 rodadas matando o processo durante a criação | duplicadas=0, ativas sem autorização=0 |

### 3.5 Painel

- Bloco **"Campanhas para criar"**: prévia dos anúncios, público, orçamento, e a conta "se ativar, o teto do dia
  fica em R$ X de R$ Y". Botões aprovar e recusar.
- Bloco do pacote em andamento: passos feitos, pendentes, `parcial`.
- Em cada campanha pausada: botão **"pedir para ativar"** (cria a operação "ativar"; você aprova no mesmo lugar das
  outras).

### 3.6 O que a simulação NÃO prova (fica para a fase real)

Revisão real de anúncio pela Meta e pelo Google; upload real de imagem e vídeo; Página do Facebook e Instagram
ligados; Pixel; categorias especiais (crédito, emprego, moradia); orçamento mínimo de cada plataforma; fase de
aprendizado. No real, a criação só entra depois do Passo 4 do `TORNAR-REAL.md` (escrita real já provada com o
canário) e precisa da permissão `ads_management` no Meta e de acesso padrão no developer token do Google.

### 3.7 Pronto quando

`python3 -m unittest discover -s testes -t .` verde; `python3 -m trafego e2e` com os 17 antigos e o mesmo hash
+ C18–C27 passando; caos durante criação com duplicadas=0; README (3 idiomas), guia, PLAYBOOK, SIMULACAO e
`PLANO.md` §1.2 atualizados; revisor independente aprovado. VPS7 só recebe depois do fim das 48 h.

## 4. Decisões que são do Nei

1. **Ordem das fases.** Sugestão: F1 → F4 → F2 → F3 → F5 → F6 → F7 → F8 (conversões cedo porque sem elas não há
   ROAS nem relatório honesto).
2. **Criar e ativar em dois cliques** (sugestão) ou um clique só que cria e já pede a ativação.
3. **Limite de criações por dia** (sugestão: 2 por cliente).
4. **Criativo com imagem e vídeo** usa o pipeline INEMA (Codex pela assinatura) — confirma.
