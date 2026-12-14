# ANÁLISE — prompt "INEMA Traffic AI" e visão "Agência autônoma"

Data: 13/12/2026. Fontes: `PROMPT_INEMA_TRAFFIC_AI.md` (29 seções), `agencia_autonoma_ia.md` (12 seções), os projetos
locais citados na seção 6 e a documentação oficial de Meta e Google consultada hoje (seção 7). Nada foi implementado.

## 0. Atualização de 13/12/2026: ordem do Nei

Repassada pelo coordenador depois desta análise: **"instale em uma das VPS e simule tudo; depois de operacional eu
atualizo as chaves definitivas."** Alvo: VPS6 (Hostinger).

O que isso responde e o que muda na leitura abaixo:

| Ponto da análise | Situação |
|---|---|
| Pergunta 8 (onde roda) | **Respondida**: VPS6, em `/opt/agencia-japa`, ao lado de 9 contêineres que não podem ser tocados. |
| Perguntas 1–7, 9, 13 (conta, quem paga, autorização de API, orçamento, caixa, limites) | **Adiadas** para a entrada das chaves. Deixam de bloquear o começo; continuam bloqueando qualquer coisa real. |
| §3.2 "critérios inviáveis sem o Nei" | Resolvido por separação: o `PLANO.md` tem critérios de simulação (verificáveis agora) e critérios "só com chave real" (lista entregue no fim). |
| §4 cortes | Google e painel mínimo **voltam** ao escopo, em simulação. Docker Compose e nginx voltam, por ordem. Postgres, Redis e React continuam fora. |
| §7 caminho crítico de acesso | Sai do caminho da entrega atual e passa para o momento das chaves. Os fatos continuam valendo. |

Risco novo que a ordem cria, e que o plano trata como o principal: **um simulador escrito a partir da documentação
testa as nossas suposições contra elas mesmas.** Tudo pode passar em simulação e quebrar na primeira resposta real.
O prompt original já avisa ("simulação não comprova integração real", §24). Consequências no plano: adaptador e
simulador escritos por motores diferentes a partir do mesmo contrato; o primeiro passo com chave é gravar respostas
reais de leitura e comparar; com chave real todo cliente nasce em shadow; nada da entrega atual é chamado de
"integração validada".

Perguntas novas (pequenas) que a ordem traz: domínio ou subdomínio do painel; janela para reiniciar a VPS6 (o teste de
reinício derruba os outros 9 contêineres por minutos); se o repositório pode ser público com estes dois documentos
dentro; token de bot do Telegram para aprovação (opcional agora).

## 1. Veredito em 6 linhas

1. O prompt descreve um **produto de time, de meses**, e pede que um agente o entregue de uma vez. Do jeito que está,
   o resultado provável é o que ele mesmo proíbe: muito código em mock, 14 documentos e nenhuma conta real tocada.
2. As partes boas são as de **controle**: "IA recomenda, código determinístico valida e executa", shadow mode antes de
   gastar, não prometer teto inviolável, rebaixar autonomia. Essas ficam e viram o núcleo do MVP.
3. Quase todo critério de aceitação depende de algo que **só o Nei pode dar** (conta de anúncios, permissão, orçamento,
   máquina). O prompt reconhece isso no fim, mas não ordena o trabalho em volta desses portões.
4. O enunciado do caminho crítico **está defasado**: o "developer token" do Google foi extinto em 09/09/2026, e o Meta
   tem servidor MCP oficial desde 29/04/2026. A pergunta que decide o prazo é outra: **de quem é a conta do piloto**.
5. Nada no ecossistema INEMA tocou uma conta de anúncios de verdade até hoje (`meta-mcp` só rodou em mock; o
   `meta-ads-com-freio` declara isso no `LIMITES.md`). O primeiro passo real é uma leitura, feita com o Nei.
6. Recomendação original: cortar para **um cliente, só Meta, leitura + shadow, depois 4 verbos de escrita com
   aprovação**, e o resto por gatilho. Com a ordem de 13/12 (seção 0), a entrega passa a ser o sistema inteiro
   **operacional em simulação na VPS**; o corte de verbos, o shadow e os portões continuam valendo para o real.
   Detalhe no `PLANO.md`.

## 2. Pontos fortes do prompt (manter)

| Trecho | Por que é bom |
|---|---|
| §13 "IA recomenda; código determinístico valida e executa" | Separa o que pode errar (modelo) do que não pode (dinheiro). É a decisão de arquitetura mais importante do texto. |
| §14 limites, idempotência, reconciliação, bloqueio emergencial, "não prometer teto inviolável" | Realista: a plataforma gasta, não nós; o texto admite atraso de gasto reportado e de pausa. |
| §16 shadow mode antes de execução financeira | Permite validar com conta real sem risco. Dá para tornar impossível escrever (token só de leitura). |
| §15 rebaixamento de autonomia por falha, dado inconsistente, perda de credencial | Autonomia como estado revogável, não como conquista. |
| §12 "não decidir com dados inválidos"; §13 volume mínimo, atraso de conversão, aprendizado | Evita o erro clássico de reagir a amostra pequena. Já existe em código testado (`freio.py juiz`). |
| §7 "simulações nunca apresentadas como integrações reais"; §27 "registrar critérios não validados" | Protege contra o relatório otimista. |
| §23 conteúdo externo é dado, não instrução | Certo e necessário: site do cliente e biblioteca de anúncios entram em prompt. |
| §29 e orientação final: "um cliente experimental e orçamento reduzido" | É o MVP. O problema é que as outras 28 seções não obedecem a essa frase. |

## 3. Problemas

### 3.1 Escopo: uma agência inteira num prompt só

- São ~150 requisitos em 29 seções: duas plataformas com escrita completa, multi-tenant com RBAC, onboarding, inteligência
  de mercado contínua, criativos de imagem e vídeo, landing pages com A/B, CRM, Pixel/CAPI/GTM/conversões offline,
  painel administrativo, portal do cliente, PDF, VPS com HTTPS e backups, 16 tipos de teste e 14 arquivos de documentação.
- O `meta-mcp/PLAN.md` já mostrou onde isso termina: 14 rodadas de revisão adversarial, 770 linhas, 82 itens, e o próprio
  README conclui que "implementar tudo é trabalho de meses de time". O código entregue foi "só a casca", em mock.
- O prompt se contradiz: "evitar complexidade desnecessária" e "validar primeiro um cliente real" (§4, §29) × "preparar
  para centenas de clientes", "não entregar protótipo", Postgres + Redis + React + Docker + Nginx (§3, §4).
- "Prosseguir autonomamente até os critérios de aceitação" com critérios que dependem de terceiros leva a dois finais
  ruins: o agente para no primeiro portão, ou segue construindo em mock o que não pode validar.

### 3.2 Critérios de aceitação inviáveis sem o Nei

| Critério do §27 | O que falta para ser verificável |
|---|---|
| "Sistema instalado na VPS" | Qual VPS, que acesso, o que já roda lá. Não está dito. |
| "Integrações autorizadas funcionais", "consulta real de campanhas" | Conta de anúncios, app Meta, token, e a autorização explícita do Nei para usar a API (regra dura do ambiente). |
| "Criação segura", "limites financeiros validados" | Orçamento-teste e limites assinados pelo Nei. Sem conta real só se valida contra adaptador falso. |
| "Isolamento multiclientes validado" | Só existe um cliente. Dá para testar com dois clientes sintéticos, o que prova o código, não a operação. |
| "Nenhuma falha crítica conhecida" | Não é testável; quem não procura não conhece. |
| "Documentação completa" | Sem definição de completo. Nível 1 na escala do `execucao-longa` (o agente se autoaprova). |

Nenhum critério está no formato `comando → saída esperada`, e nenhum tem trava contra atalho.

### 3.3 Ambiguidades

- **Quem é o cliente?** O próprio INEMA anunciando, ou um terceiro? Muda tudo (seção 7).
- **Quem paga a mídia?** Cartão do cliente na conta do cliente, ou a agência intermedia o gasto? O segundo caso cria
  risco fiscal e de inadimplência que o prompt não menciona.
- **"VPS"**: nenhuma indicada. A máquina atual é local (arm64, 20 núcleos, 118 GB) e teve quedas por memória em novembro.
- **"Motor independente para auditoria", "agente autorizado para implantação"**: não definidos. No ambiente existem o
  revisor independente (`~/.claude/runbooks/revisor-independente.md`) e o `claudex:review` (Codex revisa o que o Claude fez).
- **"Vigia"**: não é um sistema. Há `continua` (espera e chama sessão nova), `longrun-vigia` (execução parada),
  `vistoria` (confere os bots) e `vigia-plugins`. Nenhum monitora campanha.
- **"EngineBridge"**: existe (`~/projetos/enginebridge`, 1.4.1), mas o README diz "integração com os sistemas reais
  ainda pendente". Não pode ser dependência do caminho do dinheiro.
- **"Custos de IA" no painel**: o ambiente só usa assinatura (`claude -p`, `codex exec`). Não há custo por chamada; o que
  existe é cota, e ela pode acabar no meio de um ciclo.
- **"Modelos locais"** (§20) × regra dura de nenhum modelo local novo sem aprovação.
- **"RPA" (§26 fase 8)**: automatizar a interface do Gerenciador de Anúncios é frágil e conflita com "não evadir
  bloqueios" (§6). Sem definição, cortar.
- **AL3/AL4/AL5 por "cliente, campanha e operação"**: três dimensões de configuração para um cliente e quatro verbos.
  No MVP basta por classe de operação.

### 3.4 Riscos financeiros

- **A plataforma pode gastar acima do orçamento diário.** Meta e Google entregam acima do diário em dias bons e
  compensam na semana/mês (fatores a confirmar na doc vigente com a chave de leitura, item V5 do plano; o `meta-mcp/PLAN.md` de maio usa 1,25× para
  Meta e 2× para Google). O teto real é o **limite nativo** da conta/campanha, não o nosso código.
- **Pausa não é instantânea e o gasto reportado atrasa** (horas). Um kill switch que depende de um servidor nosso
  vivo não protege se o servidor cair. O prompt pede watchdog, mas não diz onde ele roda.
- **Retry de operação financeira** sem ler a plataforma antes duplica efeito (dois aumentos de 20% = 44%).
- **Mudança externa**: o Nei ou o cliente mexe no Gerenciador e o ledger local fica errado. Precisa de detecção de
  deriva e bloqueio, não de "sincronização".
- **O MCP do Meta cria pausado, mas a edição alcança entidades vivas** (fonte secundária, a confirmar): "nasce pausado"
  não cobre aumento de orçamento. O freio tem de estar no nosso código e na permissão do token.
- **Cota da assinatura acaba no meio**: se a decisão de pausar depender do `claude -p`, ela não acontece. O caminho de
  proteção não pode ter LLM.
- **Aprendizado do algoritmo**: cada mudança recomeça o aprendizado; otimizador ativo demais piora o resultado. É risco
  de desempenho, não de teto, e o prompt o trata só de passagem.

### 3.5 Políticas Meta e Google

- **Acesso a contas de terceiros é revisado.** Meta: acesso avançado por permissão via App Review, com verificação do
  negócio. Google: níveis por projeto Cloud; o Standard tem auditoria manual e exige a Required Minimum Functionality.
  O prompt diz "não podem ser garantidas pelo agente", mas não põe isso no começo do plano.
- **Rejeição de anúncio e restrição de conta** por criativo gerado em volume: promessa de resultado, antes/depois,
  atributos pessoais, uso de marca/imagem de terceiros. Conta restrita para o piloto inteiro.
- **Categorias especiais e profissões reguladas**: o segundo documento propõe verticais (advocacia, contabilidade,
  seguros, imobiliárias) que têm regra de publicidade do conselho de classe e, em alguns casos, categoria especial de
  anúncio na plataforma. Conferir por vertical antes de aceitar o cliente.
- **"Bibliotecas públicas de anúncios" (§8)**: ler a Ad Library é permitido; raspagem em volume e cópia de criativo, não.
- **Assinatura como motor de serviço comercial**: operar clientes pagantes 24 h com `claude -p`/`codex exec` por
  assinatura levanta cota e termos de uso. Decisão do Nei; não é técnica.

### 3.6 LGPD

- A agência vira **operadora** de dados do cliente (controlador). Falta contrato com cláusula de tratamento, base legal
  e subprocessadores (Meta, Google, Anthropic, OpenAI, Telegram, hospedagem).
- **§11 (Pixel, CAPI, conversões offline, CRM, formulários, WhatsApp)** envolve dado pessoal de lead: consentimento de
  cookies, hash de e-mail/telefone, retenção, exclusão a pedido. É um projeto à parte.
- **Dado de cliente em prompt**: o que vai para o modelo sai da máquina. Enviar só métrica agregada e texto público;
  nunca lista de clientes, lead ou credencial. Precisa estar escrito e testado.
- **Público personalizado por lista de clientes**: fora do MVP.
- O MVP proposto evita dado pessoal: trabalha com métrica agregada de anúncio e com o caixa agregado por campanha.

### 3.7 Excesso de documentação e de teste

- 14 arquivos obrigatórios (§22). `STATUS`, `CONTINUAR` e `PLANO` se sobrepõem; `ARQUITETURA`, `INTEGRACOES`, `DEPLOY`
  e `OPERACAO` cabem no README de um sistema pequeno. Documento que ninguém lê envelhece e passa a mentir.
- A lista de testes do §24 é boa como **catálogo de cenários do motor financeiro** (estouro, duplicação, dois agentes na
  mesma campanha, credencial expirada, dado incompleto). "Reinicialização da VPS" e "desempenho" não cabem antes de
  existir operação.

## 4. O que cortar ou adiar

| Item do prompt | Decisão | Gatilho para voltar |
|---|---|---|
| Google Ads com escrita (§7) | ~~Adiar.~~ **Revertido pela ordem de 13/12 (§0):** entra agora, em simulação, com os mesmos 4 verbos. Real só depois do Meta. | Meta em AL4 real estável por 14 dias. |
| TikTok, vídeo/Display/PMax | Cortar. | Pedido do Nei com cliente que precise. |
| Multi-tenant com RBAC, usuários, permissões (§4) | Adiar. Manter `cliente_id` em toda tabela e credencial por cliente desde o dia 1. | Segundo cliente assinado. |
| "Centenas de clientes", Postgres, Redis, React (§3) | Cortar. SQLite em WAL + Python. **Docker Compose revertido pela ordem de 13/12 (§0):** entra, com projeto próprio na VPS6. | Dois processos escrevendo ao mesmo tempo sem dar conta, ou > 10 clientes. |
| Painel administrativo (§17) | ~~Trocar por relatório no Telegram.~~ **Revertido pela ordem de 13/12 (§0):** painel mínimo (ver, aprovar, parar), HTML no servidor, sem React. | Nei pedir para consultar algo que o relatório não mostra, 3 vezes. |
| Portal do cliente (§18), PDF (§19) | Adiar. Relatório semanal em HTML/Markdown enviado pelo Nei. | Primeiro cliente terceiro pagante. |
| Landing pages, A/B, CRM, CAPI, GTM, offline (§11) | Cortar do MVP. Só UTM padronizada e conferência com o caixa. | Cliente sem página que converta; LGPD resolvida em contrato. |
| Inteligência de mercado contínua (§8) | Reduzir a um diagnóstico no onboarding, com fontes e datas. | Estratégia pedir dado que o diagnóstico não tem. |
| Criação de campanha por código (§6) | Adiar. Campanha nasce pausada em sessão assistida (MCP oficial ou Gerenciador); o código só faz 4 verbos. | Volume de criação tornar a sessão assistida o gargalo. |
| AL5 amplo (redistribuição, expansão, testes) | Reduzir a **AL5 só para ação protetora** (pausar, reduzir). Aumento é sempre AL4. | 30 dias de AL4 sem incidente e pedido explícito do Nei. |
| RPA (§26 fase 8) | Cortar. | Não previsto. |
| Quarentena de troca de modelo (§20) | Simplificar: modelo não está no caminho do dinheiro; a proposta dele passa pelo validador. | Proposta de modelo passar a executar sem validador (não deve acontecer). |
| 14 documentos (§22) | Reduzir a README (com "O processo, do início ao fim"), PLANO, DECISOES, FALHAS, SEGURANCA, CHANGELOG e CONTINUAR quando houver espera. | — |
| Backups/restauração, HTTPS, Nginx (§25) | ~~Adiar.~~ **Revertido pela ordem de 13/12 (§0):** backup, restauração e um server block novo entram. Firewall não é tocado; portas só em `127.0.0.1`. | Painel ou portal publicado. |

## 5. O que falta especificar

1. **Dono da conta do piloto** e forma de acesso (conta própria; conta de cliente compartilhada como parceiro; cliente
   dá acesso ao próprio usuário).
2. **Quem paga a mídia** e em que meio de pagamento.
3. **Número de corte do piloto**: ticket, custo de servir, fatia, evento otimizado. Sem isso não há regra de juiz nem
   orçamento mínimo (o `freio.py corte` calcula: no exemplo do kit, R$ 198/dia).
4. **Fonte de verdade do resultado**: de onde vem o caixa (planilha, ERP, WhatsApp) e com que atraso.
5. **Limites assinados**: teto diário e mensal, % máximo por mudança, intervalo mínimo, o que nunca é automático.
6. **Onde roda o guarda** (coleta, limites, kill switch): máquina local ou VPS, e quem avisa se ele cair.
7. **Canal de aprovação**: bot de Telegram dedicado ou o inemaccbot; quem pode aprovar; validade.
8. **Critério de saída do shadow**: dias, número de decisões, o que conta como decisão prejudicial.
9. **Definição de incidente** que rebaixa a autonomia e quem promove de volta.
10. **Destino do produto**: uso interno do INEMA, serviço para terceiros, ou kit aberto. Define repositório privado ou
    público, contrato e LGPD.
11. **Política de criativos**: quem aprova, o que é proibido prometer, de onde vêm imagem e depoimento reais.
12. **O que o cliente vê e o que ele pode mandar parar**.

## 6. Reaproveitamento (investigado em 13/12/2026)

Classes: **copiar** (usar como está) · **portar** (reescrever a ideia no novo projeto) · **desenho** (só o conceito) ·
**nada**.

| Projeto | O que é de fato | Classe | O que aproveitar | Ressalva |
|---|---|---|---|---|
| `meta-ads-com-freio` | Kit Python, biblioteca padrão, 606 linhas, **29 testes passando** (rodei hoje; o `LIMITES.md` diz 24, está defasado). `freio.py corte/juiz/caixa/funil/diario/relatorio`. | **Copiar** | Regras do juiz (72 h, 2× sem conversão, 2,5× com 4+, vencedor, fadiga, +20% a cada 3 dias), `meu-numero.json`, conferência Meta × caixa, `CHECKLIST-ANTES-DE-ATIVAR`, `INSTRUCOES.md`, pedidos 00–10. | Lê CSV exportado; nunca falou com o Meta. O conector não foi testado em conta real. Importar como biblioteca e alimentar pela coleta. |
| `meta-mcp` (AdCopilot) | Referência didática em TypeScript/Next.js, 1.421 linhas, só mock. `PLAN.md` de 722 linhas. | **Desenho** | Saga do ledger (reservar → outbox → executar → confirmar/compensar), aprovação tipada com hash e validade, interface do adaptador (`createPaused/fetchEntity/activate/pause`), "Fase −1" do PLAN (modo concierge e leitura antes de escrita), tabela de contenção por tipo de orçamento. | Usa o SDK da Anthropic (proibido aqui), Graph v22.0, sem autenticação, sem reconciliação, sem sonda antes de compensar, sem kill switch (o README lista tudo isso como ausente). Não copiar código; não repetir as 14 rodadas. |
| `anunciostop` | 4 skills do Claude Code: `/espiona-ads`, `/video-ia`, `/auditor-video-ia`, `/anuncio-edita`. | **Copiar** (como skill) | Produção de anúncio em vídeo com auditoria antes de publicar; ficha de marca. | Gera vídeo com gerador externo: cada uso é crédito e autorização à parte. |
| `viralads`, `curso-videos-ads` | Cursos em HTML. | **Nada** (código) | Método "caçar → estudar → lançar" como conhecimento para o prompt de estratégia. | Sem código. |
| `imkt4` / `timesmkt3` | Pipeline Node de conteúdo social com 5 etapas e portão de aprovação; cockpit web. | **Desenho** | Portão por etapa, modos de aprovação (humano/auto/agente), Ad Creative Designer (HTML → PNG). | Depende de Tavily, KIE e Pollinations (APIs sem autorização). `timesmkt3` está em produção: não tocar. |
| `enginebridge` | Resolvedor local de motor (Claude/Codex) por etapa, com suspensão por cota. | **Copiar** (fora do caminho do dinheiro) | Escolher motor para onboarding, estratégia e texto; trocar quando a cota acaba. | "Integração com os sistemas reais ainda pendente." Não decide idempotência de efeito externo (o próprio `ADOCAO.md` diz). |
| `wifi/continua` | Vigia por timer: espera, confere um comando e abre `claude -p` novo que lê `CONTINUAR.md`. | **Copiar** | Esperas de calendário: janela do shadow, App Review, acesso Google. `vistoria` como modelo de "quem vigia o vigia". | Feito para render/HeyGen; a fase 2 dele tem teto de 3 h. Não serve de monitor de campanha. |
| `execucao-longa` | Método e ferramentas para execução longa: `novo-longrun.sh`, `goal.md` com critério nível 3+, `loop-longrun.sh`. | **Copiar** | Uma pasta `longrun/` por fase de construção. Ver `PLANO.md` §10. | — |
| `inemaccbot` | Bot Telegram com fila durável em SQLite (lease, heartbeat), fluxos com portão humano (`pausa_apos`, `portao.respostas`). | **Desenho** + plugar depois | Padrão de fila e portão; plugar onboarding e criativos como fluxo. | Plugar fluxo por manifesto é "novo em 0.6.x, ainda sem uso em produção". Aprovação de dinheiro fica num bot mínimo próprio, sem agente no meio. |
| `inemaccbot-vps` | Instalador systemd para VPS com assinatura. | **Desenho** | Como instalar `claude`/`codex` por assinatura num servidor, serviços desligados por padrão. | "Ainda não testado numa VPS x86 com logins reais." |
| `openpcbotv2` / v3 | Assistente pessoal no Telegram; destino dos avisos. | **Copiar** (canal) | Avisos e relatório diário para o Nei. | Não usar o `.env` dele sem autorização. |
| `atende-leads` | Atendimento de leads no WhatsApp com passagem para humano; Python + SQLite. | **Adiar** | Fecha o ciclo lead → venda, que é a "fonte de verdade" do caixa. | Traz dado pessoal: só com LGPD resolvida. |
| Repositórios do GitHub do 2º documento | 10 coleções de skills/agentes de marketing, não auditadas. | **Nada** no MVP | Biblioteca de conhecimento para estratégia e copy, depois de auditar licença. | Nenhum resolve dinheiro, API ou operação. O próprio documento avisa que não foram executados. |

Conclusão: o que existe e é sólido é **regra de decisão** (`freio.py`) e **método de execução** (execucao-longa,
continua, revisor). O que não existe em lugar nenhum é: leitura real da plataforma, ledger com reconciliação, executor
com idempotência e kill switch. É isso que o MVP constrói.

## 7. Caminho crítico: o que a documentação oficial diz hoje

Consultado em 13/12/2026. Onde não achei número oficial, está dito.

### Meta

- **Dois eixos independentes** (não misturar):
  - *Permissão* `ads_read` / `ads_management`: acesso padrão basta "se o app só administra a sua conta de anúncios";
    para "contas de anúncios de outras pessoas" é preciso **acesso avançado**, aprovado por App Review, permissão por
    permissão. Acesso avançado exige verificação do negócio e ao menos 1 chamada bem-sucedida por permissão nos 30 dias
    antes do pedido.
  - *Nível de acesso da API de marketing* (antigo "Ads Management Standard Access", renomeado em 04/05/2026): **acesso
    limitado** (padrão, limite de frequência restritivo, "só para desenvolvimento") × **acesso completo** (após App
    Review). Requisito revisado: **500 chamadas** em 15 dias (antes 1.500) e taxa de erro < 15% nas últimas 500.
- **Servidor MCP oficial** (`https://mcp.facebook.com/ads`): beta aberto desde 29/04/2026, aberto a apps de
  desenvolvedor em 16/07/2026. Sete famílias de ferramentas (relatórios, criação e gestão, catálogo, sinais, ajuda,
  testes, registro de atividade). Aceita OAuth ou **token de usuário do sistema com papel de funcionário** (o de
  administrador não entra). Permissões mínimas: `ads_mcp_management` + `ads_read` ou `ads_management`. "Se você
  administra dados em nome de outros negócios (agências ou parceiros), deve enviar o app à revisão" (acesso avançado em
  `ads_mcp_management`). As ferramentas são liberadas aos poucos, conta por conta.
- **Prazo do App Review**: não achei prazo oficial. O `meta-mcp/PLAN.md` usa "30–90 dias, iterativo", que é estimativa
  interna de maio/2026, não dado da Meta.
- **Não confirmado**: se uma conta de cliente compartilhada como parceiro com o Business do INEMA, acessada por usuário
  do sistema desse Business, conta como "conta de outras pessoas". Testa-se em minutos na sonda de leitura (portão R1, item V7 do plano).

Consequência: **conta própria do INEMA → a permissão dispensa App Review** e a leitura do shadow começa em horas.
Isso **não** vale para o nível da API: o app nasce em acesso limitado ("só para desenvolvimento", não adequado a
anúncios ao vivo) e o acesso completo vem por App Review. Ou seja, mesmo com conta própria há uma revisão do Meta
antes de operar em AL4; ela só não bloqueia o shadow. **Cliente terceiro → além disso, acesso avançado por App Review
+ verificação do negócio**, semanas, sem garantia. As 500 chamadas do acesso completo saem naturalmente do coletor do
shadow mode: o shadow também serve para qualificar o app.

### Google

- **O developer token foi extinto em 09/09/2026.** O nível de acesso agora é do **projeto do Google Cloud**.
- Quatro níveis: **Test** (ao ativar a API; só contas de teste) → **Explorer** (contas de produção, **2.880
  operações/dia**; pode ser concedido automaticamente ao pedir) → **Basic** (15.000/dia; exige verificação de marca) →
  **Standard** (ilimitado; auditoria manual, RMF, **10 dias úteis**, único prazo publicado).
- **Explorer restringe**: criação e vinculação de contas, serviços de planejamento de palavras-chave e de alcance
  (`KeywordPlan*`, `AudienceInsightsService`, `ReachPlanService`) e cobrança. Gestão de campanha e relatório têm os
  mesmos recursos de Basic e Standard.
- Em 06/02/2026 o Google avisou que os pedidos estavam demorando mais que o normal por excesso de demanda. Explorer e
  Basic **não têm prazo publicado**.
- Existe servidor MCP oficial da Google Ads API; não verifiquei o que ele permite escrever.

Consequência: para um piloto, **Explorer basta** (um cliente consultado de hora em hora gasta dezenas de operações por
dia). Pesquisa de palavra-chave por API fica de fora até o Basic. O pedido custa minutos e deve ser feito já, em
paralelo, mesmo com Google fora do MVP.

### Fontes

- https://developers.google.com/google-ads/api/docs/api-policy/access-levels (atualizada em 02/12/2026)
- https://developers.google.com/ads/blog/posts/2026/02/an-update-on-google-ads-api-developer
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/get-started/authorization (05/05/2026)
- https://developers.meta.com/blog/updates-to-ads-management-standard-access-feature/ (04/05/2026)
- https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-overview (14/07/2026)
- https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-get-started (04/09/2026)
- https://developers.facebook.com/blog/post/2026/07/16/meta-ads-mcp-server/

## 8. Onde os dois arquivos divergem e onde se completam

| Tema | `PROMPT_INEMA_TRAFFIC_AI.md` | `agencia_autonoma_ia.md` | Leitura |
|---|---|---|---|
| Escopo | Só tráfego pago (Meta + Google), ponta a ponta. | Agência inteira: 8 departamentos, incluindo comercial, CRM, redes, e-mail. | O segundo é a visão; o primeiro é um departamento dela. Começar pelo primeiro e, dentro dele, por uma fatia. |
| Ponto de partida | "Construir do zero"; código, API real, VPS. | Clonar 3 repositórios de skills, inventariar, adaptar. "70–85% da camada de conhecimento é reaproveitável." | **Divergem.** O segundo investe em conhecimento; o primeiro, em execução. Para dinheiro, vale o primeiro: skill de marketing não controla gasto. |
| Autonomia em campanhas pagas | AL5 para otimização, pausa, redistribuição. | Tabela dá **AL4** para "campanhas pagas" e para "otimização de campanhas" (viabilidade 90% e 80%). | **Divergem.** O segundo é mais prudente e está certo para o começo. Recomendo AL5 só para ação protetora. |
| Definição de AL | AL3 construir, AL4 aprovar, AL5 operar. | AL1 a AL5, com a mesma lógica. | Compatíveis; o segundo dá a escala inteira. |
| Agentes | "Não construir uma coleção de agentes que falam sobre marketing." | "Dezenas de agentes em arquivos não equivalem a trabalhadores autônomos." | **Concordam**, e é a frase mais importante dos dois. |
| Piloto | "Cliente experimental e orçamento reduzido"; simulação nunca vale como integração. | "Piloto de ponta a ponta com cliente de teste, dados autorizados e publicação simulada." | Completam-se se o simulado vier rotulado. O piloto real é leitura real + shadow. |
| Infraestrutura INEMA | "Avaliar EngineBridge, Vigia, filas…" | "Reutilizar EngineBridge, Vigia, filas, CONTINUAR.md, aprovação pelo Telegram." | Concordam, e os dois superestimam o que está pronto (seção 6). |
| Prazo | Não dá prazo; 8 fases. | Protótipo em 2–5 dias; "operação comercial robusta" em 20–40 dias. | 20–40 dias é plausível só para **um cliente, só Meta**. Para o escopo do prompt, não. |
| Negócio | Ausente: sem preço, contrato, quem paga a mídia. | Serviço recorrente; 6 verticais (Imob, Legal, Contábil, Seguros, Commerce, Marketing). | O segundo completa o primeiro, mas as verticais escolhidas são justamente as de publicidade regulada. |
| Custos | "Custos de IA" no painel. | "Custo marginal baixo não comprova o custo total"; lista assinaturas, hospedagem, revisão, mídia. | O segundo é mais honesto. Falta em ambos o custo do tempo do Nei como aprovador. |
| Números | Sem estimativas. | Viabilidade 70–98%, "95%", "90%". | O próprio texto diz que são subjetivos. Não usar como critério de decisão. |
| Risco financeiro e LGPD | Detalhado (§14, §23). | Uma linha ("impedir gastos fora do orçamento"). | O primeiro cobre; o segundo depende dele. |

## 9. Perguntas que só o Nei pode responder

**Bloqueiam a entrada das chaves de leitura (portão R1 do plano; antes da ordem de 13/12 bloqueavam o começo):**

1. **Quem é o cliente piloto?** O próprio INEMA (conta sua) ou um terceiro? "Japa" é esse cliente?
2. **A conta de anúncios Meta do piloto**: de quem é o Business Manager, já tem campanha no ar, quanto gasta por dia
   hoje, pixel e página estão ligados?
3. **Quem paga a mídia?** Meio de pagamento do cliente na conta do cliente (recomendado), ou a agência intermedia?
4. **Você autoriza explicitamente o uso da API do Meta para leitura** (Marketing API e/ou servidor MCP oficial) na
   conta do piloto? Sem isso o projeto fica no adaptador falso.
5. **Existe app de desenvolvedor Meta e Business verificado?** Se não, você cria (o agente não pode).
6. **Orçamento-teste**: quanto por dia e por mês, por quantos dias? O `freio.py corte` dá o mínimo para o Meta aprender;
   quais são ticket, custo de servir e fatia do piloto?
7. **De onde vem o caixa** (vendas reais) e com que frequência dá para exportar?

**Bloqueiam a escrita real (portão R3) e a implantação:**

8. **Onde roda o guarda**: respondido em 13/12 (VPS6). Falta: **quem recebe o alerta se a VPS cair**, e por qual canal
   independente dela.
9. **Limites que você assina**: teto diário, teto mensal, % máximo por mudança, o que nunca é automático.
10. **Canal de aprovação**: bot novo do BotFather só para isso (portão G3), ou o inemaccbot? Só você aprova?
11. **Domínio ou subdomínio do painel** (portão G1). Com a VPS e o server block do nginx, passou a ser necessário
    para ativar o acesso por HTTPS; sem ele o painel fica por túnel SSH.
11a. **Janela para reiniciar a VPS6** (portão G2): o teste de reinício derruba por minutos os 9 contêineres dos outros
    projetos. Você autoriza, em que horário, ou dispensa esse teste?
11b. **Repositório público** (portão G4): `inematds/agencia-japa` pode ser público com `ANALISE.md` e `PLANO.md`
    dentro, ou esses dois ficam fora?

**Definem o rumo (podem esperar o shadow):**

12. **Para quem é isso?** Uso interno, serviço para terceiros, ou kit aberto no INEMA.CLUB? Repositório privado ou público?
13. **Google Ads**: existe conta gerente (MCC) e projeto no Google Cloud? Posso deixar o pedido de Explorer preparado
    para você enviar?
14. **Assinatura como motor de serviço para cliente pagante**: você aceita o risco de cota e de termos de uso, ou a
    operação comercial fica para quando houver outro arranjo?
15. **Vertical do primeiro cliente terceiro**: alguma das seis do segundo documento? (define regra de publicidade.)
16. **Quanto do seu tempo por dia** para aprovar no período AL4? O plano assume 10 minutos.
