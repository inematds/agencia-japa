# Contrato do simulador — controle, dados sintéticos e cenários

Congelado na tag `contrato-v1`. Mudança só com linha no `DECISOES.md`.

O simulador é UM servidor HTTP (biblioteca padrão do Python, `http.server.ThreadingHTTPServer`), arquivo
`simulador/servidor.py`, iniciado com `python3 -m simulador.servidor --porta 8701 --semente 42 [--estado <arquivo.json>]`.
Ele serve, no mesmo processo:

- Meta em `/meta/{versao}/...` (ver `meta/contrato.json`; o adaptador usa URL-base `http://host:porta/meta`)
- Google em `/google/{versao}/...` (ver `google/contrato.json`; URL-base `http://host:porta/google`)
- Telegram em `/telegram/bot{token}/{metodo}` (`sendMessage`, `getUpdates`; mínimo)
- Controle em `/__*` (abaixo)

Nada é real. Todo ID começa com `SIM-` (Google: `customer_id` `SIM-G-…`, ids numéricos de campanha/orçamento
aceitos por serem do contrato; as contas e nomes têm `SIMULADO`). Toda resposta leva o cabeçalho `X-Simulado: 1`.

## Estado e persistência

- Estado inteiro em memória, gravado em JSON (`--estado`) a cada escrita e a cada avanço de relógio, para sobreviver
  a reinício do contêiner. Sem `--estado`, só memória.
- Determinístico: mesma semente + mesma sequência de chamadas de controle ⇒ mesmos dados (usar `random.Random(semente)`
  por entidade/dia, nunca o `random` global, nunca a hora do sistema).

## Relógio simulado

- O simulador é a fonte do tempo simulado. Começa em `2026-12-01T00:00:00-03:00` (fuso `America/Sao_Paulo`) salvo
  `POST /__reset`.
- `GET /__relogio` → `{"agora": "<ISO8601 com fuso>", "dia": "AAAA-MM-DD"}`
- `POST /__relogio` corpo `{"avancar_horas": N}` → gera o gasto/métricas das horas avançadas e devolve o novo `agora`.

## Clientes, contas e tokens sintéticos

`POST /__reset` corpo `{"semente": 42, "clientes": ["SIM-A","SIM-B"]}` recria tudo. Para cada cliente `X`:

| Plataforma | Conta | Token válido | Entidades |
|---|---|---|---|
| Meta | `act_SIM-META-<X sem SIM->1` (ex.: `act_SIM-META-A1`) | `SIMTOKEN-<X>` | 2 campanhas (`daily_budget` 10000 e 15000 centavos), 3 anúncios por campanha, todos `ACTIVE`, `created_time` = início − 10 dias |
| Google | `SIM-G-<X sem SIM->1` | `SIMTOKEN-<X>` | 2 campanhas de Pesquisa `ENABLED`, cada uma com orçamento próprio (50 e 80 reais/dia em micros) |

Token de um cliente em conta de outro → erro `sem-permissao` do contrato da plataforma (isolamento).
Token que não começa com `SIMTOKEN-` → `token-expirado`.

## Modelo de geração (por entidade ativa, por hora avançada)

- Gasto/hora = orçamento_diário/24 × fator, fator ~ U(0,8; 1,2) pela semente. Na Meta o orçamento é da campanha e se
  reparte entre os anúncios ativos dela com pesos fixos por semente. Entidade pausada não gasta (salvo cenário
  `pausa-lenta`).
- Gasto de um dia nunca passa de 1,75 × orçamento diário (Meta) e 2,0 × (Google) — parâmetro `fator_estouro`
  exposto em `GET /__estado`. Fora de cenário, a soma diária fica ≤ 1,2 ×.
- Impressões = gasto × U(60;120) por real; cliques = impressões × CTR do anúncio (CTR base por semente 0,3%–2,5%);
  frequência sobe 0,05 por dia de veiculação a partir de 1,2.
- Conversões: custo por conversão base por anúncio/campanha entre R$ 15 e R$ 150 (semente). As conversões de um dia
  são atribuídas assim: 60% aparecem no próprio dia, 30% no dia seguinte, 10% dois dias depois (atraso de
  atribuição), sempre ao dia de origem (o número de um dia passado SOBE).
- Métricas por dia de calendário no fuso da conta.

## Endpoints de controle

| Método e caminho | Corpo / query | Efeito / resposta |
|---|---|---|
| `POST /__reset` | `{"semente", "clientes"}` | recria o mundo; zera chamadas e cenários |
| `GET /__relogio` / `POST /__relogio` | `{"avancar_horas"}` | ver acima |
| `POST /__cenario` | `{"nome": "<cenário>", "alvo": {...opcional}, "params": {...opcional}}` | arma um cenário; `{"armado": nome, "id": n}` |
| `DELETE /__cenario` | — | desarma todos |
| `GET /__estado` | `?cliente=SIM-A` opcional | entidades, status, orçamento, gasto por dia, `fator_estouro`, `ativas` (contagem de entidades com status ativo por cliente) |
| `GET /__chamadas` | `?op=<chave>` ou `?metodo=POST&plataforma=meta` | `{"total": n, "chamadas": [...]}`. Cada escrita recebida com cabeçalho `X-Idempotencia: <chave>` é contada por chave. `?op=` devolve só o número em `total` |
| `POST /__mexer` | `{"plataforma","objeto_id","status"?,"orcamento_centavos"?}` | simula alguém mexendo "no Gerenciador" por fora (para o cenário de deriva) |
| `GET /__saude` | — | `{"ok": true}` |

## Cenários (cada um tem teste com saída esperada no PLANO §5)

| Nome | Alvo/params | Comportamento do simulador |
|---|---|---|
| `token-expirado` | `{"cliente"}` | todas as chamadas daquele token respondem o erro `token-expirado` até desarmar |
| `anuncio-rejeitado` | `{"objeto_id"}` | `effective_status=DISAPPROVED`; POST `status=ACTIVE` nele → `parametro-invalido` |
| `conversao-atrasada` | — | muda a distribuição para 10% / 50% / 40% (dia, +1, +2) |
| `estouro-diario` | `{"objeto_id","fator"}` | gasto do dia corrente daquela entidade = orçamento × fator (ex.: 1,9) |
| `limite-frequencia` | `{"plataforma","n": 3}` | as próximas n chamadas daquela plataforma recebem o erro `limite-frequencia` |
| `timeout-pos-escrita` | `{"plataforma","n": 1}` | as próximas n escritas são APLICADAS e então a conexão é fechada sem resposta (o cliente vê timeout/erro de conexão) |
| `deriva` | — | equivalente a `POST /__mexer` armado na próxima leitura; útil em e2e |
| `dados-velhos` | `{"plataforma"}` | insights/métricas param no dia anterior (não incluem as últimas 24 h) |
| `gasto-diminuiu` | `{"plataforma"}` | a próxima leitura de métricas devolve o gasto de um dia passado 30% menor |
| `pausa-lenta` | `{"horas": 2}` | entidade pausada continua gastando por N horas simuladas (gasto residual) |
| `erro-500` | `{"plataforma","n": 2}` | as próximas n chamadas respondem 500 transitório |
| `paginacao-longa` | `{"tamanho": 2}` | listas paginadas com `limit` efetivo pequeno, exigindo vários cursores |

## Telegram falso

- `POST /telegram/bot<token>/sendMessage` (form ou JSON: `chat_id`, `text`, `reply_markup` opcional) →
  `{"ok":true,"result":{"message_id":n,...}}`; guarda em `/__telegram/enviadas`.
- `POST /__telegram/clicar` `{"callback_data","de": <user_id>}` → enfileira um `callback_query`.
- `GET|POST /telegram/bot<token>/getUpdates` → devolve a fila.

## Adendo v1.1 (14/12/2026) — detalhes que o consumidor usa, registrados depois da v1

Passados ao autor do simulador no pedido e agora parte do contrato (linha no `DECISOES.md`):
- IDs Meta: campanhas `SIM-MC-<X>-<n>`, anúncios `SIM-MA-<X>-<n>`, conta `act_SIM-META-<X>1`; Google: customer
  `SIM-G-<X>1`, campanhas e orçamentos numéricos únicos por cliente (A: 1001/2001…, B: 1101/2101…).
- `GET /__estado` → `{"agora", "fator_estouro", "clientes": {"<id>": {"meta": {"conta", "campanhas": [{"id","name",
  "status","orcamento_centavos",…}], "anuncios": [...]}, "google": {"conta", "campanhas": [{"id","status",
  "orcamento_centavos","budget_id",…}]}}}, "ativas": {"<id>": <campanhas ativas>}}`.
- `estouro-diario` respeita o fator máximo da plataforma (1,75 / 2,0): o cenário prova o gatilho do **teto diário do
  cliente** (soma do dia acima do teto → parada), não o de uma campanha acima do fator.
- Conversões da Meta são inteiras (arredondadas para baixo, só sobem); no Google, double.

## Adendo v1.2 (15/12/2026) — criação de campanhas

Em [`CRIACAO-v1.2.md`](CRIACAO-v1.2.md): endpoints de criação do Meta (campanha, conjunto, imagem, criativo, anúncio) e do
Google (orçamento, campanha, grupo, anúncio responsivo, palavras-chave, região e negativas), revisão simulada, 4
cenários novos e a regra de compatibilidade (nada da v1/v1.1 muda; e2e antigo com o mesmo hash).

## Adendo v1.3 (15/12/2026) — conversões, receita e página de destino

Em [`CONVERSOES-v1.3.md`](CONVERSOES-v1.3.md): a loja simulada do cliente (pedidos com valor, status, UTM e
consentimento), o valor das conversões nas plataformas (com atribuição de visualização na Meta), o envio de
conversões (Conversions API e conversões offline do Google) com deduplicação, a página de destino e 5 cenários.
