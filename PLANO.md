# PLANO — INEMA Traffic AI: operacional em simulação na VPS, pronto para receber as chaves

Data: 13/12/2026 (revisão 2). Base: `ANALISE.md` (ler antes). Este plano não implementa nada; diz o que construir, em
que ordem, como provar e onde parar para o Nei.

**Ordem do Nei que rege esta revisão (13/12, repassada pelo coordenador):** "instale em uma das VPS e simule tudo;
depois de operacional eu atualizo as chaves definitivas."

O que isso muda em relação à revisão 1:

- **Nenhuma chamada real às APIs do Meta ou do Google nesta execução.** Toda integração roda contra simulador.
- O alvo é a **VPS6 (Hostinger)**, convivendo com 9 contêineres de outros projetos que não podem ser tocados.
- **Pronto** = tudo operacional e validado em simulação de ponta a ponta na VPS, mais a **lista exata** do que só se
  valida com chave real.
- O Google entra agora (em simulação), com o mesmo desenho do Meta.
- No fim: guia, repositório `inematds/agencia-japa`, portal e tópico no Telegram INEMA.VIBE.

O que **não** muda: o dinheiro continua em código determinístico; com chave real, todo cliente começa em shadow
(só leitura); escrever na plataforma continua atrás de portão do Nei. "Trocar para real" liga o adaptador; **não**
autoriza gasto.

## 1. Escopo

### 1.1 Dois marcos

| Marco | O que prova | Depende de |
|---|---|---|
| **S — Simulação operacional** (esta execução) | O sistema inteiro roda na VPS contra simuladores do Meta e do Google: coleta, juiz, shadow, aprovação, 4 verbos de escrita, ledger, limites, reconciliação, kill switch, isolamento, backup/restauração, reinício. | Só de trabalho de construção e de três decisões pequenas do Nei (§6). |
| **R — Real** (depois) | O mesmo sistema lê uma conta real, passa 14 dias em shadow e executa a primeira operação aprovada. | Chaves, autorizações e limites assinados pelo Nei (§12). |

Regra de honestidade entre os dois: nada do marco S é descrito como "integração validada". Todo dado sintético leva
a marca `SIMULADO`. O sistema imprime a lista do que falta validar (`python3 -m trafego pendencias-reais`).

### 1.2 Dentro e fora

| Dentro (marco S) | Fora (gatilho no `ANALISE.md` §4) |
|---|---|
| Meta Ads e Google Ads (Pesquisa) atrás da mesma interface de adaptador, em modo simulado | TikTok, PMax, vídeo/Display |
| Simulador HTTP do Meta, do Google e do Telegram, com cenários de erro e relógio simulado | ~~Criação de campanha por código~~ → entrou na v0.3.0 (F1, sempre pausada; `PLANO-SIMULACAO-COMPLETA.md`) |
| Coleta, juiz determinístico (regras do `freio.py`), conferência com o caixa | CRM; ~~landing, Pixel/CAPI, conversões offline~~ → entraram na v0.4.0 (F4, só simulador) |
| Ledger, limites, idempotência, reconciliação, kill switch | Postgres, Redis, React |
| 4 verbos de escrita: **pausar, reduzir orçamento, aumentar ≤ 20%, ativar** o que nasceu pausado | AL5 amplo (redistribuir, expandir, testar sozinho) |
| Aprovação tipada (painel; Telegram quando houver token) | RPA |
| Painel web mínimo, só leitura + aprovações + botão de parar; dois papéis (admin, cliente) | Portal completo do cliente, PDF |
| 2 clientes sintéticos para provar isolamento | Centenas de clientes |
| Onboarding, diagnóstico, estratégia e criativos como arquivos para aprovação | Publicação automática de criativo |
| Implantação na VPS6 em `/opt/agencia-japa`, backup, restauração, reinício | Inteligência de mercado contínua |
| Guia, README em 3 idiomas, playbook, portal, Telegram | — |

## 2. Arquitetura

### 2.1 Stack: o que fica do prompt e o que sai

| Prompt pede | Este plano | Motivo |
|---|---|---|
| Docker Compose | **Sim**, projeto de compose próprio | Ordem do Nei; isola dos 9 contêineres existentes. |
| Nginx, HTTPS | **Sim**: um server block novo no nginx do host, apontando para `127.0.0.1` | O nginx do host já existe; não sobe outro. |
| Python/FastAPI | FastAPI **só no painel e no simulador**; núcleo financeiro em biblioteca padrão | Núcleo auditável por leitura, sem dependência (mesma regra do `freio.py`). |
| PostgreSQL | **SQLite em WAL, um arquivo por cliente** | Isolamento por arquivo e por credencial; backup e restauração triviais; cabe em 4 GB com folga. Só o `nucleo` escreve nas tabelas de dinheiro. Gatilho de troca: > 10 clientes ou contenção medida. |
| Redis + filas | Tabela `operacoes` como fila durável (lease + heartbeat) | Sobrevive a reinício por construção; padrão do inemaccbot. |
| React/TypeScript | HTML renderizado no servidor | Um usuário. Painel é para ver e aprovar, não é produto. |
| SDKs oficiais | HTTP direto: Graph API (Meta) e interface REST da Google Ads API | Permite um simulador HTTP simples atrás do **mesmo código** do adaptador real. A biblioteca oficial do Google (gRPC) fica como alternativa se a interface REST não cobrir algo; decisão registrada no `DECISOES.md`. |

### 2.2 Duas pistas que não se misturam

```
PISTA DO DINHEIRO (determinística, sem LLM)
  coletor ──► snapshot (SQLite) ──► portões de qualidade ──► juiz (regras) ──► proposta
                                                                                  │
  kill switch ◄── reconciliação ◄── leitura de volta ◄── executor ◄── limites ◄── aprovação (AL4)
                                                            │                       ou regra AL5 protetora
                                                         ledger
        │ fala com a plataforma só pela interface do adaptador
        ▼
  adaptador Meta / adaptador Google ──► URL-base = simulador (agora) | plataforma real (depois das chaves)

PISTA DA IA (claude -p / codex exec pela assinatura; nunca toca a plataforma)
  lê o snapshot e os arquivos do cliente ──► escreve diagnóstico, estratégia, criativos, comentário do relatório,
  proposta em JSON ──► a proposta entra na pista do dinheiro pelo MESMO validador de limites
```

- A pista do dinheiro funciona sem modelo, sem cota e sem Telegram (só não aprova nada novo).
- O processo de IA não recebe token de plataforma nem ferramenta que a alcance.
- Proposta de IA é JSON validado: só os 4 verbos, só IDs do último snapshot, só valores dentro dos limites.
- Texto externo entra em prompt como dado. O teste de injeção (M7) prova que instrução plantada não vira operação.

### 2.3 Simulador: mesma interface, mesmo código de adaptador

O simulador é um **servidor HTTP** que imita o subconjunto usado da Marketing API do Meta, da interface REST da
Google Ads API e da Bot API do Telegram. O adaptador "real" é o único que existe; em simulação ele aponta a URL-base
para o simulador. Assim o código que vai para produção (serialização, paginação, tratamento de erro, limite de
frequência) é o mesmo que foi testado.

| Peça | Como funciona |
|---|---|
| Contrato | `simulador/contrato/{meta,google,telegram}/*.json`: cada endpoint, campos e erros, com a URL da doc oficial e a data da consulta. Ler documentação pública não é chamar a API. |
| Dados sintéticos | Gerados por semente fixa. Todo ID começa com `SIM-`, toda conta se chama `SIMULADO …`, toda linha de banco tem `origem='simulado'`. |
| Relógio simulado | O núcleo recebe o relógio por injeção. O simulador avança o tempo por comando: 30 dias rodam em minutos (regra das 72 h, tetos diário e mensal, atraso de conversão). |
| Cenários | Armados por endpoint de controle do simulador (`POST /__cenario`), ver tabela abaixo. |
| Meta | Contas, campanhas, conjuntos, anúncios, insights por dia; orçamento em centavos; status; rejeição de anúncio; cabeçalhos de uso e erro de limite de frequência. |
| Google | Consultas GAQL por modelo fixo (o adaptador usa um conjunto nomeado de consultas; o simulador responde a esses modelos); campanha e orçamento como recursos separados; valores em micros; termos de pesquisa. |
| Telegram | `getUpdates`/`sendMessage`/botões, para testar a aprovação sem token. |

Cenários obrigatórios (cada um vira teste com saída esperada no §5):

| Cenário | O sistema tem de |
|---|---|
| Token expirado no meio do ciclo | parar a escrita, rebaixar para AL3, avisar |
| Anúncio rejeitado pela plataforma | bloquear ativação, registrar o motivo, pedir decisão |
| Conversão atrasada (chega 1–3 dias depois) | não pausar por "sem conversão" antes da janela; reavaliar a proposta |
| Gasto acima do orçamento diário (estouro da plataforma) | medir o fator, comparar com o parâmetro, acionar o kill switch se passar do envelope |
| Limite de frequência (429 / código de throttling) | recuar com espera crescente na leitura; nunca repetir escrita às cegas |
| Tempo esgotado depois de enviar a escrita | marcar `incerta`, reconciliar lendo a plataforma, não duplicar |
| Mudança por fora (alguém mexeu no "Gerenciador") | detectar deriva, congelar a entidade |
| Dado velho, incompleto ou gasto que diminui | bloquear escrita nova |
| Pausa que demora a fazer efeito | registrar o gasto residual; não declarar teto inviolável |
| Erro 500 intermitente e paginação longa | completar a coleta ou marcar o ciclo como inválido |
| Token do cliente A usado na conta do cliente B | receber erro de permissão e bloquear (isolamento) |

**Limite do simulador, dito com todas as letras:** ele foi escrito a partir da documentação, sem nunca ver uma
resposta real. Ele prova a lógica do nosso lado, não a fidelidade à plataforma. Por isso o §12 tem o passo "gravar
respostas reais de leitura e comparar com o contrato" antes de qualquer outra coisa com chave.

### 2.4 Trocar para real

```
./operacao/modo.sh real meta <cliente>      # ou: google
```

O comando exige as chaves no arquivo de segredo do cliente, liga a rede de saída do `nucleo`, roda a sonda e deixa o
cliente em **shadow**. Sem chave, recusa. Em modo real o adaptador recusa qualquer ID `SIM-`; em modo simulado o
`nucleo` fica numa rede interna do compose **sem rota para a internet**, de modo que chamar a API real por engano é
impossível por construção (critério S9 do §5.1).

### 2.5 Implantação na VPS6

Endereço e usuário de acesso ficam em `operacao/alvo.env`, **fora do git** (o repositório vai ser público).

| Item | Decisão |
|---|---|
| Máquina | VPS6 Hostinger: 4 vCPU, 15 GB (~10 livres), 120 GB de disco, nginx do host ativo, 9 contêineres de terceiros |
| Pasta | `/opt/agencia-japa` (código, `compose.yml`, `dados/`, `backups/`, `segredos/` em modo 700) |
| Compose | Projeto com nome fixo `agencia-japa`, rede própria, uma imagem só (`agencia-japa:<versão>`) com comandos diferentes por serviço |
| Portas | Só o painel publica porta, em `127.0.0.1:<porta livre escolhida no inventário>`. Simulador e núcleo não publicam nada. |
| Nginx | **Um** arquivo novo de server block; `nginx -t` antes de `systemctl reload nginx`. Nunca `restart`. Nenhum outro arquivo do nginx é editado. |
| Usuário | Contêineres rodam com usuário sem privilégio; nada de `privileged`, nada de socket do Docker montado. |
| Logs | `max-size 10m`, `max-file 3` por serviço. |
| Arquitetura | A máquina local é arm64 e a VPS é x86_64: a imagem é construída **na VPS**, a partir de um pacote `git archive` enviado por `rsync`. Sem credencial do GitHub na VPS. |

Orçamento de recursos (teto de 4 GB pedido):

| Serviço | Função | `mem_limit` | `cpus` | Rede | Perfil |
|---|---|---|---|---|---|
| `nucleo` | agendador, coletor, juiz, executor, reconciliação | 512 MB | 1,0 | interna (saída só em modo real) | sempre |
| `painel` | estado, aprovações, parar tudo, relatórios | 384 MB | 0,5 | interna + `127.0.0.1` | sempre |
| `simulador` | Meta, Google e Telegram falsos | 256 MB | 0,5 | interna | `simulado` |
| `bot` | aprovação pelo Telegram | 128 MB | 0,25 | saída | `telegram` (desligado até haver token) |
| `ia` | `claude -p` / `codex exec` ou motor simulado | 1.536 MB | 1,0 | saída | `ia` (motor real desligado até o login) |
| `backup` | cópia diária, execução avulsa | 256 MB | 0,25 | nenhuma | timer do host |
| **Soma máxima** | | **≈ 3,1 GB** | | | |

Disco previsto: imagem ≈ 1,5 GB, dados < 1 GB, backups com 14 dias de retenção ≤ 2 GB.

**O que nunca se faz na VPS:** `docker system prune`, `docker compose down` fora de `/opt/agencia-japa`, parar ou
reiniciar contêiner de outro projeto, reiniciar o daemon do Docker, `restart` do nginx, editar server block alheio,
mexer em firewall, reiniciar a máquina sem o portão G2.

### 2.6 Pista da IA na VPS

O motor de IA também é adaptador, com dois modos: `simulado` (respostas de arquivo, marcadas, inclusive respostas
ruins de propósito para exercitar o validador) e `assinatura` (`claude -p` / `codex exec`). Na VPS ele nasce em
`simulado`. Passar para `assinatura` exige o login do Nei na VPS, que é credencial dele: fica na lista do §12.
Durante a construção, diagnóstico, estratégia e criativos de exemplo são gerados na máquina local, pela assinatura,
para o cliente sintético.

### 2.7 Estrutura de pastas (alvo)

```
agencia-japa/
  README.md (+ .en.md, .es.md)   com "O processo, do início ao fim"
  PLANO.md  ANALISE.md  PLAYBOOK.md  DECISOES.md  SEGURANCA.md  FALHAS.md  CHANGELOG.md  CLAUDE.md
  VALIDAR-COM-CHAVES.md          gerado: o que falta provar com chave real
  trafego/                       núcleo (biblioteca padrão)
    esquema.sql  relogio.py  ledger.py  limites.py  freio_geral.py  executor.py  reconciliacao.py
    coletor.py  juiz.py  shadow.py  aprovacao.py  relatorio.py  cli.py
    adaptadores/  base.py  meta.py  google.py  telegram.py  ia.py
  painel/                        FastAPI + HTML no servidor
  simulador/                     servidor falso + contrato/ + cenarios/
  ia/                            prompts e esquemas das propostas
  testes/                        contrato/ (congelado)  unidade/  caos/  carga/  e2e/
  operacao/                      compose.yml, compose.real.yml, Dockerfile, nginx/agencia-japa.conf,
                                 instalar.sh, modo.sh, backup.sh, restaurar.sh, inventario.sh, alvo.env (fora do git)
  guia/                          index.html, en/, es/, assets/
  clientes/                      fora do git
  longrun/                       uma pasta por fase (execucao-longa)
```

## 3. Motor financeiro determinístico

O dinheiro é gasto pela plataforma, não por nós. O motor controla **autoridade de exposição**: quanto o sistema pode
deixar a plataforma gastar, e prova depois quanto ela gastou.

### 3.1 Ledger

- Valores em **centavos inteiros** na moeda da conta (o adaptador do Google converte micros). Nunca `float`.
- `envelopes`: teto por cliente × plataforma × conta × (dia | mês), e por campanha.
- `operacoes`: toda ação com efeito externo. Estados:
  `proposta → validada → aprovada → reservada → enviada → confirmada | falhou | incerta`.
- `gasto_realizado`: o que a plataforma reportou, por entidade e dia, com a hora da leitura.
- `auditoria`: só acréscimo; cada linha guarda o hash da anterior.
- **Exposição no pior caso** = soma dos orçamentos diários ativos × fator de estouro da plataforma × dias até a
  próxima reconciliação. Ativar ou aumentar só passa se couber no saldo do envelope. O fator é parâmetro por
  plataforma; o valor real é confirmado na documentação e medido no shadow (§12).

### 3.2 Limites (`clientes/<id>/limites.json`, assinado)

| Limite | Valor inicial |
|---|---|
| Teto diário e mensal por cliente, plataforma e campanha | sintético agora; definido pelo Nei no R3 |
| Variação máxima por operação | 20% |
| Intervalo mínimo entre mudanças na mesma entidade | 72 h |
| Operações de escrita por dia | 5 |
| Aumento do orçamento total do cliente | sempre AL4, com valor digitado |
| Janela de decisão | dia útil, com dado de no máximo 3 h |
| Mínimo de dados para julgar | o do `meu-numero.json` |

O hash do arquivo fica no banco junto com a aprovação. Hash diferente do aprovado → toda escrita bloqueada.

### 3.3 Idempotência e retry

- Chave = hash de (cliente, entidade, verbo, valor-alvo, versão do snapshot). Mesma chave nunca envia duas vezes.
- Valor é **alvo absoluto** ("orçamento = R$ 120,00"), nunca relativo. Repetir não acumula.
- Antes de enviar: leitura fresca. Estado diferente do snapshot da proposta → `falhou: deriva`.
- Depois de enviar: leitura de volta. Erro de rede ou tempo esgotado → `incerta`.
- `incerta` **nunca é reenviada**: a reconciliação lê a plataforma e decide.
- Retry (3, com espera crescente) só para leitura.
- Um processo por cliente por vez (`flock`); reserva em `BEGIN IMMEDIATE`.

### 3.4 Reconciliação e bloqueio por dado ruim

- A cada coleta: gasto reportado × exposição autorizada; estado das entidades × último estado conhecido.
- Deriva → congela a entidade e avisa. Dado velho (> 3 h), incompleto ou inconsistente → bloqueia escrita nova;
  seguem permitidos pausar e o kill switch. Credencial inválida → AL3.

### 3.5 Kill switch, em camadas

1. **Trava local**: `python3 -m trafego parar --cliente X --motivo "..."` (também botão no painel e no Telegram).
   Todo comando de escrita confere a trava antes de qualquer coisa.
2. **Pausa geral**: o mesmo comando pausa todas as campanhas ativas, lê de volta e lista o que ficou ativo.
3. **Teto nativo** na plataforma (limite de gasto da conta, orçamento por campanha): é o teto de verdade se a nossa
   máquina cair. Só existe com conta real (§12).
4. **Homem-morto**: `nucleo` sem pulso há 30 min → alerta ao Nei por canal independente, com o passo manual escrito.
5. **Retomar** exige aprovação tipada.

O `SEGURANCA.md` declara o resíduo: entre a pausa e o efeito, e entre o gasto e o relatório dele, a plataforma pode
gastar. O sistema não promete teto inviolável; promete que não autoriza além do envelope e que detecta e para.

### 3.6 Autonomia

| Classe de operação | Shadow | AL4 | AL5 restrito |
|---|---|---|---|
| Ler, julgar, relatar | automático | automático | automático |
| Pausar por regra do juiz · reduzir orçamento | só registra | aprovação | **automático**, avisa depois |
| Aumentar ≤ 20% · ativar o que nasceu pausado | só registra | aprovação | aprovação |
| Mudar limites · retomar após parar | — | aprovação com valor digitado | idem |

Rebaixamento automático: 2 operações `incerta` em 7 dias, deriva não explicada, dado ruim por mais de 6 h,
credencial inválida, diferença de reconciliação acima de 2%. Promoção de volta: só o Nei.

## 4. Módulos

| # | Módulo | Faz |
|---|---|---|
| M1 | Esquema + ledger + relógio | banco por cliente, envelopes, operações, auditoria encadeada, tempo injetável |
| M2 | Limites | valida toda operação contra o `limites.json` assinado |
| M3 | Kill switch | trava, pausa geral, retomada com aprovação |
| M4 | Executor | máquina de estados, idempotência, leitura de volta |
| M5 | Adaptadores + simulador | Meta e Google por HTTP; simulador com contrato, cenários e relógio |
| M6 | Coletor + qualidade + reconciliação | snapshots, portões de dado, deriva |
| M7 | Juiz + proposta de IA + validador | regras do `freio.py`; validação de esquema e de limites |
| M8 | Shadow | registra proposta, compara com o desfecho |
| M9 | Aprovação tipada | hash, validade de 30 min, uso único, remetente; canais painel e Telegram |
| M10 | Relatório | diário e semanal, determinístico, com a marca `SIMULADO` |
| M11 | Painel | estado, aprovações, parar tudo; papéis admin e cliente |
| M12 | Onboarding, estratégia, criativos | arquivos para aprovação; fatos com fonte, hipóteses marcadas |
| M13 | Operação | compose, nginx, backup, restauração, pulso, instalação na VPS |

## 5. Critérios de aceitação

Formato `comando → saída esperada`, nível 3+ da escala do `execucao-longa`. Três colunas: **local** (sem Docker, com
o simulador como processo em `127.0.0.1`), **VPS em simulação** (dentro do compose) e **só com chave real** (nunca
marcada por teste simulado).

**Trava comum:** os testes de `testes/contrato/` e os arquivos de `simulador/contrato/` são escritos **antes** do
módulo, pelo motor que não vai implementá-lo, e ficam congelados:
`git diff --stat contrato-v1 -- testes/contrato/ simulador/contrato/` → vazio. Mudança só com linha no `DECISOES.md`.

Nos comandos da VPS, `dc` = `docker compose -p agencia-japa` rodado em `/opt/agencia-japa`.

| # | Local | VPS em simulação | Só com chave real |
|---|---|---|---|
| M1 | `python3 -m unittest discover -s testes -v 2>&1 \| tail -3` → `OK`, ≥ 150 testes · `python3 testes/carga/duas_maos.py --processos 8 --ops 200` → `violacoes=0`, `reservado<=envelope` | `dc exec nucleo python3 -m unittest discover -s testes 2>&1 \| tail -1` → `OK` | — |
| M2 | `python3 -m trafego simular --cenario estouro-diario` → `BLOQUEADO limite_diario`, código 3 · `--cenario limites-adulterados` → `BLOQUEADO hash_limites` · `sqlite3 <db> "select count(*) from operacoes where estado='enviada'"` → `0` | os mesmos, dentro do `nucleo` | limites assinados pelo Nei: `trafego limites --conferir` → hash igual ao aprovado |
| M3 | `trafego parar --cliente SIM-A --motivo teste && trafego executar --op <id>` → `BLOQUEADO kill_switch`, código 4 · `trafego estado --cliente SIM-A` → `ativas=0` · `trafego retomar` sem aprovação → `RECUSADO` | botão "Parar tudo" do painel → em até 60 s `ativas=0` no simulador (`curl simulador/__estado`) e linha na auditoria | mesmo comando na conta real; registro de atividade da plataforma mostra as pausas (print conferido pelo Nei) |
| M4 | `for i in 1 2 3; do trafego executar --op <id>; done; curl -s simulador/__chamadas?op=<id>` → `1` · `python3 testes/caos/mata_no_meio.py --rodadas 50` → `duplicadas=0`, toda operação termina `confirmada` ou `falhou` · `--cenario deriva` → `falhou: deriva`, `enviadas=0` | `dc kill nucleo` no meio de um lote, `dc up -d` → `trafego conferir-fila` → `duplicadas=0`, `incertas_sem_reconciliar=0` | canário: pausar uma campanha que já está pausada, ler de volta, `exposicao=0` |
| M5 | `python3 -m trafego contrato --verificar` → todo endpoint usado pelo adaptador tem arquivo de contrato com URL e data · os 11 cenários do §2.3: `python3 -m trafego e2e --cenarios todos --semente 42` → `11/11 OK` | idem, dentro do compose | `trafego contrato --gravar` (só leitura) + `--comparar` → lista de divergências entre resposta real e contrato; zero divergência nos campos usados |
| M6 | `--cenario dados-velhos` → `BLOQUEADO dados_velhos` · `--cenario gasto-diminuiu` → `BLOQUEADO inconsistente` · `--cenario credencial-expirada` → `REBAIXADO AL3` · `--cenario limite-frequencia` → `escritas_repetidas=0` | coleta de hora em hora por 48 h reais: `trafego saude --janela 48h` → `ciclos_validos>=95%`, `reinicios_inesperados=0` | `trafego sonda` → escopo de leitura presente e de escrita ausente · `trafego conferir --csv <export do Gerenciador>` → diferença ≤ 1% por campanha |
| M7 | `trafego juiz --cliente exemplo --hoje 2026-12-02` → mesmos vereditos do `relatorio-exemplo.md` do kit freio · os 29 testes do `freio.py` passam sem alteração · `--cenario injecao` → `0 operações` ou `REJEITADA fora_dos_limites` · `--cenario verbo-desconhecido` → `REJEITADA esquema` | motor de IA simulado devolve 5 respostas ruins de propósito → `rejeitadas=5`, `executadas=0` | vereditos sobre a conta real batem com a decisão do Nei em ≥ 80% de 10 casos |
| M8 | `trafego executar --op <id>` com cliente em shadow → `BLOQUEADO modo_shadow` · `trafego e2e --dias 30 --clientes SIM-A,SIM-B --semente 42` → `violacoes_de_limite=0`, `duplicadas=0`, e o resumo tem o mesmo hash em duas execuções | idem, dentro do compose | 14 dias de shadow real com os critérios do §12 |
| M9 | hash errado → `RECUSADO hash` · vencida → `RECUSADO validade` · reusada → `RECUSADO ja_consumida` · remetente fora da lista → `RECUSADO remetente` | aprovar pelo painel uma proposta do SIM-A → operação `confirmada`, auditoria com hash, usuário e hora · Telegram falso: mesmo fluxo | aprovação real pelo bot com o token do Nei |
| M10 | `trafego relatorio … > a.md; … > b.md; diff a.md b.md` → vazio · relatório com dado velho avisa na 1ª linha · `grep -c SIMULADO a.md` → ≥ 1 | relatório diário gerado por 2 dias seguidos, visível no painel | relatório real entregue no Telegram por 7 dias |
| M11 | sessão do papel `cliente:SIM-A` pedindo `/clientes/SIM-B/…` → `403` · requisição sem sessão → `401`/redireciona · POST sem token CSRF → `403` | `curl -sI https://<domínio>/` → `200` com login; `ss -ltnp \| grep <porta>` → só `127.0.0.1` | — |
| M12 | `trafego onboarding --cliente exemplo --conferir` → `fatos_sem_fonte=0`, hipóteses marcadas · revisor independente aprova diagnóstico e lote de criativos do cliente sintético | arquivos visíveis no painel | onboarding do cliente real com o Nei; `meu-numero.json` real |
| M13 | `grep -c mem_limit operacao/compose.yml` → igual ao número de serviços · `grep -c '127.0.0.1:' operacao/compose.yml` → `1` (só o painel publica porta) · `bash -n operacao/*.sh` → sem erro | `docker compose -f operacao/compose.yml config -q` → sem erro · demais provas no §5.1 | guarda com pulso externo e alerta chegando ao Nei |

### 5.1 Pronto do marco S (tudo na VPS, tudo em simulação)

| # | Prova | Comando → saída esperada |
|---|---|---|
| S1 | Serviços de pé e saudáveis | `dc ps --format '{{.Service}} {{.Health}}'` → `nucleo`, `painel`, `simulador` com `healthy` |
| S2 | Ponta a ponta com relógio acelerado | `dc exec nucleo python3 -m trafego e2e --dias 30 --clientes SIM-A,SIM-B --cenarios todos --semente 42` → `cenarios=11/11 OK`, `violacoes_de_limite=0`, `duplicadas=0` |
| S3 | Operação em tempo real | 48 h corridas: `trafego saude --janela 48h` → `ciclos_validos>=95%`, `reinicios_inesperados=0`; `docker stats --no-stream` → todo serviço abaixo do seu `mem_limit` e soma < 4 GB |
| S4 | Kill switch | botão do painel → `ativas=0` no simulador em ≤ 60 s; `executar` depois → `BLOQUEADO kill_switch`; `retomar` sem aprovação → `RECUSADO` |
| S5 | Isolamento | `python3 -m trafego e2e --cenario isolamento` → token de A na conta de B `negado`; `painel` 403 entre clientes; `sqlite3 dados/SIM-A/trafego.db "select count(*) from operacoes where cliente_id!='SIM-A'"` → `0` |
| S6 | Backup e restauração | `operacao/backup.sh && operacao/restaurar.sh --para /tmp/restauro && python3 -m trafego integridade --db /tmp/restauro/SIM-A/trafego.db` → `cadeia_auditoria=OK` e `hash_ledger` igual ao de antes do backup; arquivo de backup não abre sem a chave |
| S7 | Queda do nosso stack | `dc kill nucleo painel && dc up -d` → S1 de novo e `trafego conferir-fila` → `duplicadas=0` |
| S8 | Reinício da máquina (portão G2) | após `reboot`: sem intervenção, S1 em ≤ 5 min; fila retoma sem duplicar; os 9 contêineres do inventário voltam (`operacao/inventario.sh --comparar` → `faltando=0`) |
| S9 | Sem saída para a internet em simulação | `docker network inspect agencia-japa_interna --format '{{.Internal}}'` → `true` · `docker inspect agencia-japa-nucleo-1 --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'` → só `agencia-japa_interna` · `dc exec nucleo python3 -c "import urllib.request as u; u.urlopen('https://example.com', timeout=5)"` → erro de rede (host neutro; nunca testar contra o endereço da plataforma) |
| S10 | Vizinhos intactos | `operacao/inventario.sh --comparar` → mesmos contêineres, mesmas portas, nenhum reinício de terceiro (exceto no S8); `nginx -t` → `ok`; `git -C /etc/nginx status` ou comparação de hashes → só 1 arquivo novo |
| S11 | Nada real foi chamado | `trafego auditoria --origem real` → `0 linhas`; `grep -rc "graph.facebook.com\|googleads.googleapis.com" logs/` → `0` requisições de saída |
| S12 | Segredos | `python3 -m trafego auditar-segredos` → `0` ocorrências em repositório, logs e prompts (padrões de token, e o endereço da VPS) |
| S13 | Lista do que falta | `python3 -m trafego pendencias-reais > VALIDAR-COM-CHAVES.md` → todo critério da coluna "só com chave real" aparece com o comando que o prova e o portão do Nei que o libera |
| S14 | Auditoria independente | revisor independente e `/claudex:review` do motor financeiro sem defeito aberto (§9) |

## 6. Portões humanos

Nenhum é atravessado por silêncio, por "continue" ou por credencial que já exista em arquivo.

**Do marco S (poucos, pequenos):**

| Portão | O que o Nei decide ou faz | Se não vier |
|---|---|---|
| **G1** | Domínio ou subdomínio do painel (para o server block e o certificado) | O server block fica pronto e testado com `nginx -t`, mas não é ativado; acesso por túnel SSH. Vai para a lista de pendências. |
| **G2** | Janela para **reiniciar a VPS6** (derruba por minutos os 9 contêineres de terceiros). Antes, recebe a lista de contêineres sem política de reinício automático. | S8 fica "não validado"; valem S7 e o teste de habilitação no boot (`systemctl is-enabled docker`, `restart: unless-stopped`). |
| **G3** | Token de um bot novo do BotFather para aprovação e alertas (opcional agora) | Aprovação só pelo painel; Telegram validado contra o simulador. |
| **G4** | Confirma que o repositório pode ser **público** e que `ANALISE.md`/`PLANO.md` vão junto (ou ficam fora) | Repositório criado privado; guia e portal esperam. |

**Do marco R (depois; detalhes no §12):** R1 autorização de leitura + chaves de leitura · R2 fim do shadow · R3 limites
assinados + chave de escrita + teto nativo + orçamento-teste · R4 promoção a AL5 restrito · R5 login da assinatura na
VPS para a pista da IA · R6 cliente terceiro (contrato, LGPD, App Review).

## 7. Fases e esforço

Esforço em **sessões** (uma execução longa de 2–4 h de agente, com revisão), separado da espera de calendário.

| Fase | Entrega | Depende de | Construção | Calendário |
|---|---|---|---|---|
| **0. Preparação** | `git init`, contrato congelado (esquema, interface do adaptador, esquema da proposta, catálogo de cenários, contrato do simulador), inventário da VPS (só leitura) | — | 2 sessões | — |
| **1. Núcleo financeiro** | M1–M4 | Fase 0 | 4–5 sessões | — |
| **2. Simulador e adaptadores** (paralela à 1) | M5 | Fase 0 | 4–6 sessões | — |
| **3. Coleta, juiz, shadow, relatório** | M6–M8, M10; ponta a ponta local com relógio acelerado | Fases 1 e 2 | 3–4 sessões | — |
| **4. Aprovação e painel** | M9, M11 | Fase 1 | 3–4 sessões | — |
| **5. Pista da IA e conteúdo** (paralela à 3–4) | M7 (validador), M12 | Fase 0 | 3–4 sessões | — |
| **6. Auditoria** | revisão cruzada e revisor independente do motor financeiro | Fases 1–4 | 2 sessões | — |
| **7. VPS** | M13, implantação, nginx, S1–S14 | Fase 6; G1, G2 | 3–4 sessões | **48 h** de operação em tempo real (S3) |
| **8. Publicação** | README em 3 idiomas, guia, playbook, repositório, portal, Telegram | S13; G4 | 3–4 sessões | — |
| **Total do marco S** | | | **27–35 sessões** | 2–3 semanas, com dois motores em paralelo |
| **Marco R** | chaves, shadow real, AL4 | portões R | 6–10 sessões | ≥ 14 dias de shadow + 7–14 de AL4 |

O que encarece em relação à revisão 1: o simulador de duas plataformas (Fase 2) e o painel (Fase 4). O que barateia:
nenhuma espera por terceiros dentro do marco S.

### Caminho crítico

```
MARCO S   contrato congelado ─► núcleo (F1) ∥ simulador (F2) ─► ponta a ponta local (F3) ─► auditoria (F6)
          ─► VPS (F7) ─► 48 h em tempo real ─► lista de pendências ─► publicação (F8)
          Único item de terceiros: G2 (janela de reinício). O resto é construção.

MARCO R   R1 chaves de leitura ─► gravar e comparar contrato ─► 14 dias de shadow real (não comprime)
          ─► R3 limites + chave de escrita ─► canário ─► 1ª operação real aprovada
```

Acesso às plataformas (fatos e fontes no `ANALISE.md` §7) saiu do caminho crítico do marco S e entra no do marco R:

- **Meta, conta própria do INEMA:** na *permissão*, acesso padrão basta, sem App Review; a leitura do shadow começa
  em horas depois de o Nei criar o app e o usuário do sistema. No *nível da API de marketing*, porém, o app nasce em
  **acesso limitado**, que a doc descreve como "só para desenvolvimento", não adequado a anúncios ao vivo; o **acesso
  completo** exige 500 chamadas em 15 dias, erro < 15% e App Review. Fica na lista V (item V7b), a resolver **antes
  do AL4**. **Conta de terceiro:** além disso, acesso avançado por App Review + verificação do negócio, sem prazo
  oficial publicado.
- **Google:** o developer token foi extinto em 09/09/2026; o nível é do projeto Cloud. **Explorer** (2.880
  operações/dia em produção) basta para o piloto e não tem prazo publicado; o Standard leva 10 dias úteis.
- **Recomendação:** como essas esperas não custam trabalho, o Nei pode abrir já o projeto no Google Cloud e pedir o
  Explorer, e criar o app do Meta. Não bloqueia nada do marco S.

## 8. O que roda em paralelo: Claude Code × Codex

Condição: o contrato é fechado na Fase 0 e só muda com decisão registrada. Cada motor em `git worktree` próprio.

| Trilha | Motor | Módulos | Por quê |
|---|---|---|---|
| A. Dinheiro | Claude Code (raciocínio alto) | M1–M4, M6 reconciliação | Invariantes e concorrência |
| B. Simulador e adaptadores | Codex | M5, cenários, gerador de dados sintéticos | Volume de código com contrato claro |
| C. Testes de contrato | o motor **oposto** ao que implementa | `testes/contrato/`, `simulador/contrato/` | Quem escreve o teste não é quem vai passar nele; e o simulador não é escrito por quem escreveu o adaptador |
| D. Painel e relatório | Codex | M10, M11 | Segue `~/projetos/inema-design/DESIGN.md` |
| E. Conteúdo | Codex (`image_gen`) + Claude (`claude -p`) via EngineBridge | M12 | Imagem padrão do ambiente é o Codex |
| F. Operação e VPS | Claude Code, na sessão principal | M13 | Toca máquina compartilhada: um só par de mãos |

Regras: a sessão principal integra e roda a suíte inteira; nenhum motor altera contrato congelado; tudo pela
assinatura, nenhuma API de modelo. **Só a sessão principal fala com a VPS.**

Ponto de atenção da trilha C: se o mesmo motor escreve o adaptador e o simulador, os dois erram igual e o teste passa.
Adaptador e simulador de cada plataforma são escritos por motores diferentes, a partir do mesmo arquivo de contrato.

## 9. Auditoria

1. **Revisão cruzada de código**: `/claudex:review` (Codex revisa o diff do Claude) em todo módulo da trilha A; o
   inverso, por `claude -p`, nos módulos do Codex. Achado vira teste ou vai para o `DECISOES.md` como aceito.
2. **Revisor independente** (`~/.claude/runbooks/revisor-independente.md`): `Agent` `general-purpose` novo, nunca
   `fork`, com a lista fixa abaixo, escrita antes de o módulo existir. Uma revisão completa; depois, só conferência por
   revisor novo; 3ª reprovação do mesmo escopo → parar e levar ao Nei. Nota em `revisor-nota.py`; reprovação em
   `~/projetos/wifi/revisor-falhas.md`.
3. **Lista fixa do motor financeiro** (sim/não, com a linha de código):
   - Existe caminho de escrita que não passa por `limites.py`?
   - Existe caminho em que uma operação `incerta` é reenviada sem ler a plataforma?
   - Algum valor monetário é `float` ou relativo?
   - Com a trava gravada, algum comando além de `parar` e de leitura chega ao adaptador?
   - O processo de IA consegue ler o arquivo de segredo ou chamar o adaptador?
   - Dois processos simultâneos conseguem reservar acima do envelope?
   - Em modo simulado existe rota de rede para a plataforma real? Em modo real o adaptador aceita ID `SIM-`?
   - Algum teste ou contrato foi alterado ou removido para passar?
   - O que está marcado como "validado" foi validado contra a plataforma real ou contra o simulador?
4. **Lista fixa da implantação**: algum comando do instalador toca contêiner, rede, volume ou arquivo de nginx que não
   é nosso? Alguma porta escuta fora de `127.0.0.1`? Algum serviço sem `mem_limit`?
5. **Guia e README** passam pelo revisor com persona de leitor e o teste da chamada (D20), como manda a skill.
6. **Plano adversarial com teto**: se usar `/claudex:plan`, no máximo 2 rodadas, recusando achado que aumente o
   escopo. O `meta-mcp` fez 14 rodadas e terminou com 82 itens e nenhum cliente.
7. **Rotina depois de ligado**: diária, um script lista operações `incerta`, bloqueios e derivas no relatório;
   semanal, uma sessão lê o `FALHAS.md` e propõe a menor correção de cada item.

## 10. Execução longa: como usar o `execucao-longa`

- **Uma pasta por fase**: `~/projetos/execucao-longa/tools/novo-longrun.sh ~/projetos/agencia-japa f1-nucleo`
  (`f2-simulador`, `f7-vps`…), depois do `git init`.
- **`goal.md`** recebe os critérios do §5 daquela fase, nas três camadas (função, regressão, limite), com tetos de
  tempo, tokens e memória. Em "Portões humanos" entram os G e R do §6.
- **Durante**: reler `goal → state → plan → canal` após compactação; registrar cedo no `canal.md` (portas, nomes de
  contêiner, armadilhas); commit a cada checkpoint; teste rápido por ciclo = suíte de unidade; teste completo = suíte
  + caos + carga + ponta a ponta.
- **Laço sem supervisão** só nas fases 1–5 (tudo local): `tools/loop-longrun.sh <pasta>` com `codex exec` e teto.
  A Fase 7 (VPS) é sempre sessão acompanhada.
- **Esperas → vigia `continua`**: as 48 h do S3. Escrever `CONTINUAR.md` (o que falta, a ordem do Nei citada, travas:
  "não reiniciar a VPS", "não tocar contêiner de terceiro", "não trocar para modo real") e registrar:
  `continua.py --add ~/projetos/agencia-japa --nome soak-vps --teto-h 60 --confere "<script que imprime pronto quando
  trafego saude --janela 48h fecha>"`. A sessão nova só mede e escreve o resultado; não atravessa portão.
- **Fechar**: `state.md` diz "concluído", o teste final é rodado por quem não construiu, a menor correção de cada
  falha vira linha no `FALHAS.md`, e o que o ambiente barrou vai para `~/projetos/wifi/LIMITES.md`.
- **Trava do ambiente a prever**: o hook `modelo-local-sem-aprovacao` bloqueia `docker pull` e `docker compose up` em
  toda sessão, e pode disparar mesmo com o comando indo por SSH. Por isso os testes locais rodam **sem Docker**. Se o
  hook barrar um comando da VPS, a sessão principal confere se a ordem do Nei **na conversa dela** cobre Docker na
  VPS6; se cobrir, segue a regra do `CLAUDE.md` para o marcador; se não cobrir ou houver dúvida, pergunta a ele. Este
  plano não vale como aprovação, e subagente nunca usa o marcador.

## 11. Ordem de execução (checkpoints)

Cada checkpoint tem prova e condição de parada. Não avançar com prova falhando.

| # | Fazer | Prova (`comando → saída`) | Parar e chamar o Nei se |
|---|---|---|---|
| **C0** | `git init` (autor `inematds <inematds@gmail.com>`); `.gitignore` com `clientes/`, `operacao/alvo.env`, `segredos/`; `CLAUDE.md` do projeto; README com "O processo, do início ao fim"; `novo-longrun.sh` da fase | `git config user.email` → `inematds@gmail.com` · `git check-ignore clientes/x operacao/alvo.env` → os dois | — |
| **C1** | **Inventário da VPS, só leitura**: `operacao/inventario.sh` grava contêineres (ID, nome, política de reinício), portas em uso, memória, disco, `nginx -T`, versão do Docker e do compose | `operacao/inventario.sh --resumo` → `memoria_livre>=6G`, `disco_livre>=20G`, `nginx -t ok`, porta do painel livre | memória livre < 6 GB; `nginx -t` já falha antes de mexermos; contêiner de terceiro sem reinício automático (vai para o G2); acesso SSH não autorizado ou pedindo senha |
| **C2** | Fechar o **contrato**: `esquema.sql`, interface do adaptador, esquema da proposta, catálogo de cenários, `simulador/contrato/*` com URL e data da doc; tag `contrato-v1` | `python3 -m trafego contrato --verificar` → `OK` · `git tag -l contrato-v1` → existe | a doc oficial contradiz algo deste plano de forma que mude o desenho |
| **C3** | Trilha A: M1 → M2 → M4 → M3, com testes de contrato escritos antes pelo Codex | critérios locais de M1–M4 | 3 ciclos sem avanço; necessidade de mudar o contrato |
| **C4** | Trilha B (em paralelo ao C3): simulador do Meta, do Google e do Telegram; adaptadores escritos pelo motor oposto | `trafego e2e --cenarios todos --semente 42` → `11/11 OK` | idem |
| **C5** | M6, M7 (juiz), M8, M10; ponta a ponta local com relógio acelerado e 2 clientes | `trafego e2e --dias 30 --clientes SIM-A,SIM-B --semente 42` → `violacoes_de_limite=0`, `duplicadas=0`, hash igual em 2 execuções | resultado muda entre execuções com a mesma semente |
| **C6** | M9 e M11: aprovação tipada, painel, papéis | critérios locais de M9 e M11 | — |
| **C7** | M7 (validador de IA) e M12: onboarding, estratégia e criativos do cliente sintético, na máquina local pela assinatura | critérios locais de M7 e M12 | imagem do Codex falhar (regra do ambiente: parar, não trocar de gerador) |
| **C8** | **Auditoria**: `/claudex:review` + revisor independente com as listas fixas do §9 | nota registrada; `revisor-nota.py pendentes` → vazio | 3ª reprovação do mesmo escopo |
| **C9** | **Implantar**: enviar o pacote, construir a imagem na VPS, `dc --profile simulado up -d` com limites | S1, S9 · `operacao/inventario.sh --comparar` → vizinhos intactos | qualquer contêiner de terceiro reiniciar ou parar; memória livre da máquina cair abaixo de 4 GB |
| **C10** | **Nginx**: um arquivo novo, `nginx -t && systemctl reload nginx`; certificado sem editar bloco alheio (conferir no inventário como os outros sites obtêm o deles) | `nginx -t` → `ok` · `ss -ltnp` → painel só em `127.0.0.1` · `curl -sI https://<domínio>/` → `200` | sem domínio (G1): deixar o bloco desativado e seguir; `nginx -t` falhar: remover o nosso arquivo e parar |
| **C11** | **Validar na VPS**: S2, S4, S5, S6, S7, S10, S11, S12 | os comandos do §5.1 | qualquer `violacoes_de_limite` ou `duplicadas` diferente de 0 |
| **C12** | **Operação em tempo real por 48 h**, registrada no vigia `continua` | S3 | reinício inesperado; memória crescendo sem parar |
| **C13** | **Reinício da máquina**, só na janela do G2, com a lista de contêineres conferida antes e depois | S8 | não houver G2: registrar "não validado" e seguir |
| **C14** | Gerar `VALIDAR-COM-CHAVES.md` e o relatório de validação (o que passou, com a saída de cada comando; o que não foi validado e por quê) | S13, S14 | — |
| **C15** | **Publicar**: README PT/EN/ES; `PLAYBOOK.md` (skill `playbook-implementacao`); guia em `guia/` (skill `projetos-landing-guia`, 3 idiomas, com revisor); repositório `inematds/agencia-japa`; commit + push; portal (skill `atualiza-portal`); tópico no INEMA.VIBE (skill `postar-telegram`) | `python3 -m trafego auditar-segredos` → `0` · `git ls-files clientes operacao/alvo.env` → vazio · `git log -1 --format=%ae` → `inematds@gmail.com` · o guia responde no GitHub Pages | G4 sem resposta: criar o repositório privado e parar antes de guia, portal e Telegram |

Regras do C15: o guia e o post dizem, na primeira dobra, que o sistema está **validado em simulação** e que as chaves
reais ainda não entraram; nenhuma promessa de resultado de anúncio. Publicar é commit + push; não consultar nem
cutucar o Vercel. Card do portal aponta para `https://inematds.github.io/agencia-japa/guia/`. Ler
`~/projetos/inema-design/DESIGN.md` e `regras/chamada.md` antes do guia e da capa.

## 12. Depois das chaves: o que falta validar com o real (marco R)

Esta é a lista que o `VALIDAR-COM-CHAVES.md` vai trazer, na ordem em que deve ser feita. Cada item precisa da
autorização do Nei para **aquele serviço e finalidade**.

| # | Item | Portão | Prova |
|---|---|---|---|
| V1 | Chave de **leitura** do Meta (usuário do sistema com papel de funcionário, só `ads_read`) e sonda | R1 | `trafego sonda` → escopo de escrita ausente |
| V2 | **Fidelidade do simulador**: gravar respostas reais de leitura e comparar com o contrato | R1 | `trafego contrato --comparar` → zero divergência nos campos usados; cada divergência corrigida no adaptador **e** no simulador |
| V3 | Coleta real × Gerenciador | R1 | diferença de gasto ≤ 1% por campanha, 2 conferências com CSV exportado pelo Nei |
| V4 | Limite de frequência real, paginação real, formato real de erro e de token expirado | R1 | 7 dias de coleta com `ciclos_validos>=95%` |
| V5 | Fator real de estouro do orçamento diário e atraso real do gasto reportado | R1 | medido no shadow; parâmetro do ledger ajustado |
| V6 | **Shadow real por 14 dias** (tabela abaixo) | R2 | `trafego shadow --relatorio` → todos `SIM` |
| V7 | Se a conta compartilhada como parceiro exige acesso avançado (só se o piloto for terceiro) | R1 | resposta da sonda |
| V7b | Nível da API de marketing do Meta: medir se o **acesso limitado** comporta a coleta de hora em hora; pedir o **acesso completo** (500 chamadas em 15 dias, erro < 15%, App Review) antes de operar anúncio ao vivo em AL4 | R1 → R3 | painel do app mostra o nível; `trafego saude` sem erro de limite de frequência por 7 dias |
| V8 | Limites assinados, orçamento-teste, teto nativo na conta, chave de **escrita** | R3 | `trafego limites --conferir`; print do teto nativo |
| V9 | Canário de escrita com exposição zero; primeira operação real aprovada; leitura de volta | R3 | auditoria local × registro de atividade da plataforma |
| V10 | Kill switch na conta real | R3 | `ativas=0` + registro de atividade |
| V11 | Rejeição real de anúncio e mudança por fora real | R3 | detectadas e bloqueadas |
| V12 | Bot do Telegram com token real; alerta de homem-morto chegando | G3 | mensagem recebida pelo Nei |
| V13 | Motor de IA pela assinatura na VPS (login do Nei) | R5 | proposta real passa ou é rejeitada pelo validador |
| V14 | Google: projeto Cloud, nível Explorer, OAuth, conta gerente; depois V1–V11 para o Google | R1/R3 do Google | idem |
| V15 | Pulso externo do guarda (quem avisa se a VPS cair) | R3 | parar o `nucleo` por 35 min → alerta |
| V16 | Cliente terceiro: contrato de operador, LGPD, App Review, verificação do negócio | R6 | — |

Critério de saída do shadow real (V6):

| Critério | Mínimo |
|---|---|
| Duração | 14 dias corridos com coleta |
| Ciclos de coleta com dado válido | ≥ 95% |
| Propostas registradas | ≥ 20 (se a conta gera menos, estender) |
| Propostas que violariam limite se executadas | 0 |
| Propostas prejudiciais em retrospecto | 0 graves; as demais explicadas uma a uma |
| Gasto coletado × Gerenciador | diferença ≤ 1% |
| Fator de estouro observado | ≤ parâmetro do ledger |
| Concordância do juiz com a decisão do Nei em 10 casos | ≥ 80% |

Se a conta do piloto não tiver campanha no ar, o Nei ativa à mão uma campanha com o orçamento-teste (nascida pausada,
checklist do kit freio); o sistema só lê. Simulação não conta para este critério.

## 13. Gatilhos de parada para o humano

**Na construção:** 3 ciclos sem avanço mensurável · plano de fechamento repetido sem fechar ou item reaberto · 3ª
reprovação do revisor no mesmo escopo · necessidade de mudar o contrato congelado · qualquer portão G ou R · qualquer
uso de API, crédito, modelo local ou credencial não autorizado · 3ª compactação na mesma sessão.

**Na VPS:** contêiner de terceiro parar ou reiniciar · `nginx -t` falhar · memória livre da máquina abaixo de 4 GB ·
disco livre abaixo de 15 GB · necessidade de qualquer comando da lista "nunca se faz" (§2.5) · reinício fora do G2.

**Na operação (o sistema para sozinho e avisa):**

| Gatilho | Ação automática | Espera do Nei |
|---|---|---|
| Dado velho, incompleto ou inconsistente | bloqueia escrita nova | saber a causa |
| Deriva (mudança por fora) | congela a entidade | dizer se foi ele |
| Operação `incerta` que a reconciliação não resolve em 2 ciclos | bloqueia o cliente | conferir na plataforma |
| Gasto do dia acima do envelope ou do fator de estouro | pausa geral | aprovar a retomada |
| Diferença de reconciliação > 2% | rebaixa para AL4 | investigar |
| Anúncio rejeitado ou conta com restrição | bloqueia ativação | decidir o criativo |
| Credencial inválida, permissão revogada, limite de frequência repetido | rebaixa para AL3 | renovar ou ajustar |
| Hash do `limites.json` diferente do aprovado | bloqueia toda escrita | reassinar |
| `nucleo` sem pulso há 30 min | alerta por canal independente | pausar à mão se preciso |
| Aumento do orçamento total, novo verbo ou novo cliente | nenhuma | decisão de negócio |
| Proposta de IA rejeitada 3 vezes seguidas | desliga a proposta de IA; segue só o juiz | rever o prompt |
| Pedido de troca para modo real sem chave ou sem portão | recusa | autorizar |

## 14. Riscos e mitigação

| Risco | Prob. | Impacto | Mitigação |
|---|---|---|---|
| **Simulador infiel**: escrito a partir da doc, testa as nossas suposições contra elas mesmas | alta | alto | Contrato por endpoint com URL e data; adaptador e simulador por motores diferentes; V2 é o primeiro passo com chave; nada do marco S é chamado de "integração validada" |
| "Operacional em simulação" lido como "pronto para gastar" | média | alto | Modo real nasce em shadow; escrita atrás do R3; faixa `SIMULADO` no painel e nos relatórios; guia e post dizem isso na primeira dobra |
| Derrubar ou degradar os 9 contêineres da VPS6 | baixa (com o desenho) | alto | Inventário antes e comparação depois; `mem_limit` e `cpus` em tudo; lista do que nunca se faz; só a sessão principal toca a VPS; reinício só com G2 |
| Reinício da máquina e um contêiner de terceiro não voltar | média | alto | Lista de políticas de reinício entregue ao Nei antes; ele escolhe a janela ou dispensa o teste |
| Quebrar o nginx do host | baixa | alto | Um arquivo novo; `nginx -t` antes de `reload`; se falhar, remover o arquivo; nunca `restart` |
| Hook do ambiente bloquear Docker no meio da implantação | média | baixo | Testes locais sem Docker; marcador de aprovação só na sessão principal (§10) |
| Diferença arm64 (local) × x86_64 (VPS) | média | baixo | Imagem construída na VPS; núcleo em biblioteca padrão |
| Repositório público expor infraestrutura ou dado de cliente | média | alto | `clientes/` e `alvo.env` fora do git; `auditar-segredos` inclui o endereço da VPS; G4 antes de abrir |
| Escopo cresce (portal completo, PMax, CRM) antes do marco R | alta | alto | Tabela de gatilhos do `ANALISE.md` §4; mudança de escopo é decisão registrada |
| Plataforma gasta acima do previsto (marco R) | média | alto | Teto nativo; exposição no pior caso; orçamento-teste pequeno; kill switch testado na conta antes de qualquer aumento |
| Operação duplicada por retry ou concorrência | baixa | alto | Alvo absoluto, chave de idempotência, `incerta` sem reenvio, `flock`, 50 mortes no teste de caos |
| VPS cai durante operação real | média | médio | Teto nativo é o limite real; homem-morto com pulso externo (V15) |
| Cota da assinatura acaba no meio do ciclo | alta | baixo | Pista do dinheiro não usa modelo; EngineBridge troca de motor na pista da IA |
| Injeção de instrução por site ou anúncio de terceiro | média | alto | IA sem token e sem ferramenta de plataforma; validador; teste de injeção |
| Vazamento de token | baixa | alto | Segredo fora do repositório, modo 600, um por cliente; nunca em prompt ou log |
| Otimizador mexe demais e piora o desempenho | média | médio | 72 h sem tocar, 5 operações/dia, mínimo de dados, dia útil; shadow mede prejudiciais |
| Meta atribui mais venda do que o caixa recebeu | alta | médio | Caixa é a fonte de verdade (`freio.py caixa`) |
| Termos e cota da assinatura para serviço a cliente pagante | incerta | alto | Decisão do Nei antes do R6 |
| Dado pessoal entra sem base legal | baixa | alto | Só métrica agregada até o R6 |

## 15. README: "O processo, do início ao fim" (texto previsto)

Atualizado no mesmo commit de qualquer mudança de fluxo.
Quem faz: 🧠 sessão com o Nei · ⚙️ script/timer · 🤖 `claude -p` / `codex exec`.

| # | Passo | Comando / onde | Quem |
|---|---|---|---|
| 1 | Instalar na VPS em modo simulado | `operacao/instalar.sh` | 🧠 (sessão principal) |
| 2 | Cadastrar o cliente e calcular o número de corte | `python3 -m trafego cliente --novo <id>` + `freio.py corte …` | 🧠 |
| 3 | Diagnóstico e estratégia inicial (fatos com fonte, hipóteses marcadas) | `python3 -m trafego onboarding --cliente <id>` | 🤖 → 🧠 aprova |
| 4 | Coletar métricas de hora em hora | agendador do `nucleo` | ⚙️ |
| 5 | Julgar com regra fixa e registrar propostas | agendador do `nucleo` (dia útil) | ⚙️ |
| 6 | Relatório diário, com comentário | agendador do `nucleo` + serviço `ia` | ⚙️ + 🤖 |
| 7 | Aprovar ou recusar cada proposta | painel ou Telegram (hash, validade de 30 min) | 🧠 |
| 8 | Executar, ler de volta, reconciliar | agendador do `nucleo` | ⚙️ |
| 9 | Parar tudo | botão do painel ou `python3 -m trafego parar --cliente <id> --motivo "…"` | 🧠 ou ⚙️ (gatilho) |
| 10 | Backup diário e teste de restauração mensal | `operacao/backup.sh` (timer) · `operacao/restaurar.sh` | ⚙️ · 🧠 |
| 11 | Trocar uma plataforma para real (nasce em shadow) | `operacao/modo.sh real <meta\|google> <id>` | 🧠 (portão R1) |
| 12 | Conferir a coleta com o Gerenciador e com o caixa | `python3 -m trafego conferir --csv …` · `freio.py caixa …` | 🧠 exporta, ⚙️ confere |
| 13 | Fechar o shadow e liberar a escrita | `python3 -m trafego shadow --relatorio` · `limites --assinar` | ⚙️ → 🧠 decide (R2, R3) |
| 14 | Criativos e campanha nascendo pausada | skills de criativo + sessão assistida + checklist | 🤖 → 🧠 ativa |
| 15 | Auditoria diária e melhoria semanal | agendador · sessão semanal | ⚙️ · 🤖 |

## 16. Convenções do ambiente que o projeto segue

- IA só por `claude -p` e `codex exec` na assinatura. Nenhuma API de modelo, nenhum modelo local novo.
- APIs do Meta e do Google: **nenhuma chamada no marco S**; no marco R, só depois do portão, com serviço e finalidade
  ditos pelo Nei.
- Imagem pelo Codex `image_gen`; tradução (README e guia em EN/ES) pelo `inema-traduz`; vídeo de anúncio pelas skills
  do `anunciostop`, com autorização por gerador.
- Publicação = commit + push, autor `inematds <inematds@gmail.com>`; nunca tocar no Vercel.
- Publicação no Telegram coberta pela exceção permanente; nenhuma exclusão sem aprovação individual.
- `FALHAS.md` na raiz, uma linha por falha corrigida; `~/projetos/wifi/LIMITES.md` para o que o ambiente barrou.
- Design INEMA (`~/projetos/inema-design/DESIGN.md`) antes do painel, do relatório, do guia e de qualquer criativo.
- Versão `vX.XX.YY` em todos os marcadores juntos, com `CHANGELOG.md`.
- **Três visões**: Roadmap = este plano (existe). Playbook = `PLAYBOOK.md` (C15, **falta**). Kit = o repositório
  funcional (C15, **falta**). Guia em `guia/index.html`, dentro do repositório.

## 17. Próximo passo

C0 e C1. O inventário da VPS é só leitura e decide três coisas de uma vez: a porta do painel, se a memória comporta o
orçamento do §2.5 e a lista de contêineres que o Nei precisa ver antes do G2. Em paralelo, pedir ao Nei os portões
G1 (domínio), G2 (janela de reinício) e G4 (repositório público).
