# PLAYBOOK — construir o INEMA Traffic AI do zero

[README](README.md) · [Guia](https://inematds.github.io/agencia-japa/guia/) · [Simulação](SIMULACAO.md) · [Tornar real](TORNAR-REAL.md)

## 1. O que você vai construir

Uma agência de tráfego pago para o Meta Ads e o Google Ads em que **a IA sugere e quem mexe no dinheiro é código com
regra fixa**. No fim, três serviços rodam numa VPS (ou no seu computador):

- **simulador:** um Meta e um Google de mentira, com o mesmo formato das APIs oficiais;
- **núcleo:** a cada 5 minutos coleta os números, julga os anúncios, propõe mudanças e executa as que você aprovou,
  dentro dos limites que você assinou;
- **painel:** a página web onde você aprova, recusa, para e retoma.

```
  você ── HTTPS ──► painel ──pedidos──► núcleo (a cada 5 min) ──HTTP──► simulador (/meta, /google)
                    aprovar/parar       coleta · juiz · limites            ou, depois das chaves,
                                        execução · livro-caixa             a API real
```

## 2. Antes de começar

| Precisa | Versão testada | Custo |
|---|---|---|
| Python | 3.12 (o núcleo usa só a biblioteca padrão) | grátis |
| FastAPI, Uvicorn, Jinja2, python-multipart (só o painel) | 0.129 / 0.40 / 3.1.6 / 0.0.22 | grátis |
| Claude Code ou Codex (para os passos 🤖) | pela sua assinatura, nunca por API | a sua assinatura |
| Para a VPS: Docker com Compose, nginx, certbot | Ubuntu 24.04, Docker 27 | o aluguel da VPS |

Testado em Linux (aarch64) com Python 3.12 e numa VPS Ubuntu com Docker, em 14/12/2026.

Quem faz cada passo: 🧠 você · ⚙️ script · 🤖 Claude Code ou Codex.

O texto do pedido original e o plano completo estão em `PROMPT_INEMA_TRAFFIC_AI.md` e em `PLANO.md`. Os prompts
abaixo mandam o agente ler o `PLANO.md`, então copie-o para a sua pasta no passo 1.

## 3. A árvore final

```
agencia-japa/
├── PLANO.md                    plano: arquitetura, regras do dinheiro, critérios de pronto
├── simulador/
│   ├── contrato/CONTROLE.md     contrato do simulador: endpoints de controle e cenários de falha
│   ├── contrato/CRIACAO-v1.2.md criação de campanhas (v0.3.0): endpoints, revisão simulada, cenários
│   ├── contrato/meta/contrato.json, google/contrato.json   formato das respostas das APIs
│   └── servidor.py              o Meta e o Google de mentira (biblioteca padrão)
├── trafego/                     o núcleo (biblioteca padrão)
│   ├── relogio.py base.py esquema.sql   relógio real ou simulado, banco por cliente, livro-caixa com hash
│   ├── limites.py controle.py   limites assinados, pior caso, autonomia, travas
│   ├── adaptadores/             Meta (Graph API) e Google (REST); o mesmo código fala com simulador e real
│   ├── executor.py              propor, aprovar, executar uma vez só, reconciliar
│   ├── criacao.py               criar campanha pausada: validar, aprovar por hash, peças sem duplicar
│   ├── coletor.py               coleta com portões (dado velho, gasto que diminui, mexida por fora)
│   ├── freio.py juiz.py         regras de corte e de vencedor
│   ├── ia.py                    propostas da IA, validadas; conteúdo com fonte
│   ├── ciclo.py daemon.py       o ciclo de 5 min e o laço
│   ├── semear.py cli.py         clientes simulados e a linha de comando
│   └── e2e.py conferencia.py pendencias.py   ponta a ponta, conferência com o real, lista do que falta
├── ia/respostas_simuladas/      respostas prontas da IA para a simulação
├── exemplos/SIM-A/criar/        campanhas de exemplo (Meta e Google) para criar no painel
├── painel/                      FastAPI + Jinja2: login, aprovação, parar, retomar
├── testes/                      contrato, unidade, carga, caos
└── operacao/                    Docker, Compose, instalador da VPS, backup, demo local
```

## 4. Passos

### Passo 1 — Pasta e plano 🧠

Objetivo: uma pasta com git e o plano que os agentes vão seguir.

```bash
mkdir -p ~/projetos/agencia-japa && cd ~/projetos/agencia-japa && git init
cp <caminho>/PLANO.md .      # baixe do repositório inematds/agencia-japa
```

Conferência: `test -f PLANO.md && echo ok` → `ok`

### Passo 2 — O contrato do simulador 🤖

Objetivo: escrever, **antes de qualquer código**, como o Meta e o Google respondem: endpoints, campos, erros e
cenários de falha. O simulador e os adaptadores são escritos depois, cada um só a partir deste contrato.

Prompt:
```
Leia o PLANO.md (§2.3). Escreva o contrato do simulador em simulador/contrato/: CONTROLE.md (estado, relógio
simulado, clientes e tokens sintéticos, modelo de geração de gasto/cliques/conversões por hora, endpoints de
controle /__reset /__relogio /__cenario /__mexer /__estado /__saude, a tabela de cenários com o comportamento de
cada um, e o Telegram falso) e meta/contrato.json e google/contrato.json (cada endpoint com método, caminho,
parâmetros, exemplo de resposta e erros, seguindo a documentação pública da Graph API v24 e da Google Ads API v22).
Dinheiro em centavos; Google em micros. Não escreva código.
```

Arquivos: `simulador/contrato/CONTROLE.md`, `meta/contrato.json`, `google/contrato.json` (no repo). Congele com uma tag:
`git add -A && git commit -m contrato && git tag contrato-v1`.

Conferência:
```bash
python3 -c "import json;[json.load(open(f'simulador/contrato/{p}/contrato.json')) for p in ('meta','google')];print('contrato ok')"
```
→ `contrato ok`

### Passo 3 — O simulador 🤖 (outro agente)

Objetivo: o Meta e o Google de mentira. Use **um agente que não escreveu os adaptadores** (outra sessão, ou o Codex):
ele só lê o contrato, então um erro de leitura do contrato não se repete dos dois lados.

Prompt: o texto completo está em `longrun/pedido-codex-simulador.md`. O começo:
```
Você vai escrever o SIMULADOR do projeto agencia-japa (pasta atual). Leia inteiros e siga à risca (são o contrato
congelado; NÃO os altere): simulador/contrato/CONTROLE.md, simulador/contrato/meta/contrato.json,
simulador/contrato/google/contrato.json. Entregue simulador/servidor.py (só biblioteca padrão, ThreadingHTTPServer,
python3 -m simulador.servidor --porta 8701 --semente 42 [--estado arq.json]) e testes/contrato/test_simulador.py …
```
Pelo Codex, passe o pedido pela entrada padrão (sem isso ele fica esperando): `codex exec - < longrun/pedido-codex-simulador.md`.

Arquivos: `simulador/__init__.py`, `simulador/servidor.py`, `testes/__init__.py`, `testes/contrato/__init__.py`,
`testes/contrato/test_simulador.py`.

Conferência: `python3 -m unittest testes.contrato.test_simulador 2>&1 | tail -1` → `OK`

### Passo 4 — O núcleo do dinheiro 🤖

Objetivo: a parte que nunca usa IA. Banco por cliente, livro-caixa que só acrescenta, limites assinados por hash,
conta do pior caso, execução uma vez só e as travas.

Prompt:
```
Leia o PLANO.md §3 (motor financeiro) e §4 (módulos) e o contrato em simulador/contrato/. Escreva em trafego/, só
com a biblioteca padrão do Python 3.12:
- relogio.py (real, fixo e simulado lendo /__relogio), base.py (configuração por variáveis TRAFEGO_*, abrir(cliente)
  com um SQLite WAL por cliente, auditoria em cadeia de hash, alertas), esquema.sql (dinheiro em centavos inteiros;
  triggers que impedem UPDATE/DELETE no livro-caixa e na auditoria);
- limites.py: carregar, aprovar (grava o sha256 do limites.json), exigir_aprovados, exposição no pior caso =
  orçamento × fator de estouro (Meta 1,75; Google 2,0) contando as operações pendentes, validar_operacao;
- controle.py: modos al3/shadow/al4/al5 (subir só humano, descer automático), trava por cliente e global
  (arquivo dados/PARAR_TUDO), retomar só com a frase "RETOMAR <cliente>";
- adaptadores/: base.py (Http: leitura com retry; escrita NUNCA repetida; 5xx/429 na escrita vira ErroIncerto),
  meta.py (Graph API) e google.py (REST + GAQL, micros ÷ 10.000), __init__.py (obter: modo real só com
  TRAFEGO_PERMITE_REAL=1);
- executor.py: propor; decidir (aprovação com hash, validade 30 min, uso único, remetente autorizado); executar
  (lock flock por cliente, trava conferida de novo antes do envio, chave de idempotência sha256, leitura antes e
  leitura de volta); reconciliar operações 'incerta'; varrer_em_voo após queda; aumentar e ativar SEMPRE humanos.
Escreva testes/unidade/test_nucleo.py cobrindo cada regra com um adaptador falso. Rode até passar.
```

Arquivos (no repo; o que importa em cada um está no topo dele): `trafego/{__init__,relogio,base,limites,controle,executor}.py`,
`trafego/esquema.sql`, `trafego/adaptadores/{__init__,base,meta,google}.py`.

Trecho que segura o dinheiro (`trafego/limites.py`): a exposição soma, para cada campanha, o maior orçamento entre o
atual e o das operações pendentes, vezes o fator de estouro da plataforma, e compara com o teto do dia.

Conferência (depois do passo 5, porque o teste importa o ciclo inteiro): ver passo 5.

### Passo 5 — Coleta, juiz, IA e ciclo 🤖

Objetivo: o ciclo de 5 minutos e a linha de comando.

Prompt:
```
Leia o PLANO.md §2.2, §3.4, §3.5 e §4. Em trafego/, escreva:
- coletor.py: coleta com portões (credencial vencida → AL3; gasto que diminui → coleta inválida; dado velho só
  olhando campanhas ativas; mexida por fora → congela a entidade) e conferir_estouro (trava pelo fator da campanha
  e pelos tetos diário, por plataforma e mensal);
- freio.py (regras do kit meta-ads-com-freio: 72 h sem tocar, corte por custo, fadiga, vencedor) e juiz.py
  (PAUSAR → pausar; VENCEDOR → aumentar 20% arredondando para baixo);
- ia.py: validar propostas (schema, 4 verbos, valor inteiro, entidade existente); no modo simulado lê
  ia/respostas_simuladas/; no modo assinatura chama `claude -p` isolado, sem ferramentas e sem MCP;
- ciclo.py (varrer, reconciliar, coletar, estouro, expirar, juiz, executar aprovadas, sombra), daemon.py (laço com
  pulso em dados/pulso.jsonl e atendimento de pedidos do painel), semear.py (clientes SIM-A e SIM-B), cli.py e
  __main__.py, e2e.py (mundo próprio com simulador em thread, 17 cenários e N dias acelerados), conferencia.py e
  pendencias.py.
Rode os testes e o e2e até passar.
```

Arquivos: `trafego/{coletor,freio,juiz,ia,ciclo,daemon,semear,cli,__main__,e2e,conferencia,pendencias,criacao}.py`
(o `criacao.py` é explicado no passo 6b; o ciclo já o importa), `exemplos/SIM-A/{criar,criativos}/`,
`ia/respostas_simuladas/*.json`, `testes/unidade/{test_nucleo,test_freio}.py`, `testes/unidade/exemplos_freio/`.

Conferência:
```bash
python3 -m unittest testes.unidade.test_nucleo testes.unidade.test_freio 2>&1 | tail -1     # → OK
python3 -m trafego e2e --dias 30 --cenarios todos --semente 42 | tail -2
# → cenarios=44/44 OK   (17 de falha + 10 de criação, 6b, + 7 de conversão, 6c, + 7 de pesquisa, 6d, + 3 de criativos, 6e)
# → dias=30 operacoes=11 estados={"confirmada": 11} violacoes_de_limite=0 duplicadas=0 hash=9dbaf4ff305597ed
```
O hash é o mesmo em qualquer máquina com a mesma semente: é a prova de que o resultado não depende de sorte.

### Passo 6 — O painel 🤖

Objetivo: a página onde a pessoa aprova e para. O painel não guarda chave de plataforma: o Parar grava a trava na hora
e deixa um pedido que o núcleo atende em até 2 s.

Prompt:
```
Leia o PLANO.md §4 (painel). Escreva painel/app.py (FastAPI + Jinja2): login com senha PBKDF2, sessão em cookie
assinado (HMAC), CSRF por sessão, papéis admin e cliente:<id> (o cliente só vê o próprio), páginas início, cliente,
relatório e operação; ações aprovar/recusar, parar, parar tudo, retomar (com a frase), mudar autonomia (só admin,
digitando o nível e o cliente). Recuse a senha de demonstração quando TRAFEGO_PERMITE_REAL=1. Escreva
painel/usuarios.py (add/del/listar, senha pela entrada padrão, mínimo 12 letras) e testes/unidade/test_painel.py.
```

Arquivos: `painel/{__init__,app,usuarios}.py`, `painel/templates/*.html`, `testes/unidade/test_painel.py`.

Conferência:
```bash
pip install fastapi uvicorn jinja2 python-multipart httpx
python3 -m unittest testes.unidade.test_painel 2>&1 | tail -1      # → OK
```

### Passo 6b — Criar campanha pausada (v0.3.0) 🤖

Objetivo: o sistema cria campanhas no Meta e no Google, sempre pausadas e com o seu clique.

Prompt (dois agentes, como no passo 3: quem escreve o simulador não escreve o cliente):
```
Agente 1 (simulador): leia simulador/contrato/CRIACAO-v1.2.md e implemente em simulador/servidor.py os endpoints
de criação, a revisão simulada, os 4 cenários novos e o /__estado novo. Regra de ouro: o e2e antigo continua com
o mesmo hash. Escreva testes/unidade/test_simulador_criacao.py.

Agente 2 (sistema): leia o mesmo contrato e o PLANO-SIMULACAO-COMPLETA.md §3. Escreva trafego/criacao.py
(validar a especificação por código, preparar, decidir por hash, executar peça por peça com [ij:ref] no nome,
'parcial' na falha, Parar antes de cada peça, campanha pausada e conferida na leitura de volta), criar() e
pecas() nos adaptadores, as tabelas criacoes e criacao_passos, o bloco "Campanhas para criar" e o botão
"pedir para ativar" no painel, os comandos da CLI e os cenários C18–C27 no e2e.
```

Arquivos: `simulador/contrato/CRIACAO-v1.2.md`, `trafego/criacao.py`, `trafego/adaptadores/{meta,google}.py`,
`trafego/esquema.sql`, `painel/app.py`, `painel/templates/cliente.html`, `exemplos/SIM-A/criar/*.json`,
`ia/respostas_simuladas/spec_*.json`, `testes/unidade/{test_criacao,test_simulador_criacao}.py`.

Conferência:
```bash
python3 -m unittest testes.unidade.test_criacao testes.unidade.test_simulador_criacao 2>&1 | tail -1   # → OK
python3 -m trafego e2e --cenarios criacao --dias 0 | tail -1                                           # → cenarios=10/10 OK
python3 -m trafego e2e --dias 30 --cenarios todos --semente 42 | tail -1                              # → … hash=9dbaf4ff305597ed
```

### Passo 6c — Conversões e receita (v0.4.0) 🤖

Objetivo: saber se o anúncio vendeu, com a loja como verdade, e mostrar atribuída × confirmada × lucro separados.

Prompt (dois agentes, como no passo 3):
```
Agente 1 (simulador): leia simulador/contrato/CONVERSOES-v1.3.md e implemente a loja, a página de destino, o valor
atribuído, o recebimento de conversões com deduplicação e os 5 cenários novos. O e2e antigo mantém o mesmo hash.
Escreva testes/unidade/test_simulador_conversoes.py.

Agente 2 (sistema): leia o mesmo contrato. Escreva trafego/adaptadores/loja.py e trafego/conversoes.py (importar
pedidos, guardar e enviar o hash do e-mail só com consentimento, enviar cada venda uma vez, vigiar a página, resumo de
7 dias fechados em que o que não foi medido é None e não zero), valores() e enviar_conversoes() nos adaptadores, as
tabelas pedidos, receita_dia e paginas, a seção de receita no relatório, o bloco no painel e os 7 cenários de conversão.
```

Arquivos: `simulador/contrato/CONVERSOES-v1.3.md`, `trafego/conversoes.py`, `trafego/adaptadores/loja.py`,
`trafego/{ciclo,semear}.py`, `trafego/esquema.sql`, `painel/app.py`, `painel/templates/cliente.html`,
`testes/unidade/{test_conversoes,test_simulador_conversoes}.py`.

Conferência:
```bash
python3 -m unittest testes.unidade.test_conversoes testes.unidade.test_simulador_conversoes 2>&1 | tail -1   # → OK
python3 -m trafego e2e --cenarios conversao --dias 0 | tail -1                                              # → cenarios=7/7 OK
```

### Passo 6d — Google Pesquisa completo (v0.5.0) 🤖

Objetivo: ver em que buscas o dinheiro foi gasto e cortar, com um clique, as que não vendem.

Prompt (dois agentes, como no passo 3):
```
Agente 1 (simulador): leia simulador/contrato/GOOGLE-v1.4.md e implemente as 4 consultas novas, a repartição por termo,
palavra e região (que fecha com o total da campanha), o update de palavra e os 2 cenários. O e2e antigo mantém o hash.
Escreva testes/unidade/test_simulador_google.py. Não leia trafego/ nem painel/.

Agente 2 (sistema): leia o mesmo contrato. Escreva trafego/pesquisa.py (coletar a cada 6 h, sugerir por regra fixa,
decidir por hash, executar com leitura antes e depois, nunca reenviar sem ler), palavras(), reparticao() e
mudar_palavra() no adaptador Google, as tabelas pesquisa_dia, palavras e ajustes, o bloco no painel, os comandos da CLI
e os 7 cenários de pesquisa. Todo ajuste espera uma pessoa, até em AL5.
```

Arquivos: `simulador/contrato/GOOGLE-v1.4.md`, `trafego/pesquisa.py`, `trafego/adaptadores/google.py`,
`trafego/{ciclo,limites,cli,e2e}.py`, `trafego/esquema.sql`, `painel/app.py`, `painel/templates/cliente.html`,
`testes/unidade/{test_pesquisa,test_simulador_google}.py`.

Conferência:
```bash
python3 -m unittest testes.unidade.test_pesquisa testes.unidade.test_simulador_google 2>&1 | tail -1   # → OK
python3 -m trafego e2e --cenarios pesquisa --dias 0 | tail -1                                         # → cenarios=7/7 OK
```

### Passo 6e — Biblioteca de criativos (v0.6.0) 🤖

Objetivo: imagens com versão, aprovadas por uma pessoa e ligadas ao resultado do anúncio.

Prompt:
```
Escreva trafego/criativos.py: pedir (nova versão em 'falta_gerar'), gerar (Codex pela assinatura, isolado: pasta vazia, só
leitura, --ignore-user-config, ambiente sem chaves; imagem achada pelo thread_id em generated_images), decidir pelo
sha256 dos bytes, conferir_uso (a criação de campanha recusa imagem não aprovada ou trocada) e listar com o desempenho.
Tabelas criativos e criativo_uso, bloco no painel, comandos da CLI e os 3 cenários. Falha do gerador nunca trava o resto.
```

Arquivos: `trafego/criativos.py`, `trafego/{criacao,semear,cli,e2e}.py`, `trafego/esquema.sql`, `painel/app.py`,
`painel/templates/cliente.html`, `testes/unidade/test_criativos.py`.

Conferência:
```bash
python3 -m unittest testes.unidade.test_criativos 2>&1 | tail -1          # → OK
python3 -m trafego e2e --cenarios criativo --dias 0 | tail -1            # → cenarios=3/3 OK
```

### Passo 7 — Carga e caos ⚙️

Objetivo: provar que várias mãos ao mesmo tempo e quedas no meio não furam o limite nem duplicam.

Arquivos: `testes/carga/duas_maos.py`, `testes/caos/mata_no_meio.py`.

Conferência:
```bash
python3 testes/carga/duas_maos.py --processos 8 --ops 200 | tail -1   # → duplicadas=0 … violacoes=0
python3 testes/caos/mata_no_meio.py --rodadas 50 | tail -1            # → … duplicadas=0 em_voo=0
```

### Passo 8 — Rodar no seu computador ⚙️

Objetivo: a simulação inteira, sem Docker e sem VPS.

Arquivos: `operacao/demo-local.sh`, `VERSION` e `exemplos/` (o conteúdo de exemplo dos clientes simulados), no repo.

```bash
operacao/demo-local.sh
```
Conferência: abrir http://127.0.0.1:8710 e entrar com `admin` / `simulacao123` → a tela mostra SIM-A e SIM-B.
Ctrl+C para tudo. Os dados ficam em `./demo/`.

### Passo 9 — Docker e VPS 🧠

Objetivo: os 3 serviços no ar 24 horas, com HTTPS, sem internet no núcleo.

Arquivos: `operacao/Dockerfile` (13 linhas: python:3.12-slim + FastAPI, usuário 10001), `operacao/compose.yml`
(3 serviços só leitura, sem privilégio, memória 160/256/192 MB, rede `interna` sem saída, painel só em 127.0.0.1:8710),
`operacao/instalar.sh`, `operacao/nginx/agencia-japa.conf`, `operacao/backup.sh`, `operacao/restaurar.sh`.

```bash
cp operacao/alvo.env.exemplo operacao/alvo.env     # VPS_ALVO, VPS_CHAVE, DOMINIO
operacao/instalar.sh --primeira
# na VPS: nginx com operacao/nginx/agencia-japa.conf, certbot --nginx -d <DOMINIO>, ufw allow 22,80,443
```
Conferência (na VPS):
```bash
docker compose -p agencia-japa --env-file .env -f operacao/compose.yml ps --format '{{.Service}} {{.Health}}'
# → simulador healthy / nucleo healthy / painel healthy
docker compose -p agencia-japa exec nucleo python3 -m trafego conferir-fila   # → duplicadas=0 em_voo_sem_desfecho=0
```

## 5. Agendamento e monitoramento

- **O ciclo:** o serviço `nucleo` roda `trafego daemon --intervalo 300`; não precisa de cron. O Compose reinicia
  sozinho (`restart: unless-stopped`).
- **Saber se rodou:** cada ciclo grava uma linha em `dados/pulso.jsonl`. O healthcheck do núcleo falha se o último
  pulso tem mais de 15 min. `trafego saude --janela 48h` mostra ciclos válidos e reinícios.
- **Backup:** timer systemd `agencia-japa-backup.timer` → `operacao/backup.sh` (diário, criptografado, 14 dias).
- **Parar:** botão Parar do painel (um cliente) ou Parar tudo; pela linha de comando, `trafego parar --tudo`.
  Desligar tudo: `docker compose -p agencia-japa down`.

## 6. Quando der errado (do `FALHAS.md`)

| Sintoma | Correção |
|---|---|
| Dado "velho" no primeiro dia, ou com anúncio ativo em campanha pausada | o instalador adianta o relógio simulado em 30 h; o portão olha só campanhas ativas |
| Aumento de orçamento furava o teto do dia | a conta do pior caso tem de incluir a própria operação que está sendo validada |
| Backup copiado sem o arquivo `-wal` perdia escritas | copiar com `sqlite3 .backup` e conferir `integrity_check` |
| `trafego integridade` falhava numa cópia só leitura | abrir o banco com `mode=ro` (e `immutable=1`) |
| `codex exec` em segundo plano ficava parado | passar o pedido pela entrada padrão: `codex exec - < pedido.md` |

## 7. Próximos passos

- **Ligar nas contas reais:** [`TORNAR-REAL.md`](TORNAR-REAL.md), uma plataforma e um cliente por vez, começando só
  lendo.
- **Outra plataforma (TikTok Ads, por exemplo):** escreva o contrato dela (passo 2), um simulador para ela (passo 3)
  e um adaptador com os mesmos métodos de `adaptadores/base.py`. O resto do núcleo não muda.
- **Outras regras de juiz:** troque os números de corte em `clientes/<id>/cliente.json` (bloco `numero`) ou as regras
  em `trafego/freio.py`, e rode o e2e de novo: o hash muda, e o resto tem de continuar com `violacoes_de_limite=0`.
