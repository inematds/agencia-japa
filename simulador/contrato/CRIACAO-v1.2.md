# Contrato v1.2 — criação de campanhas (adendo, 15/12/2026)

Parte do contrato do simulador desde a tag `contrato-v1.2` (linha no `DECISOES.md`). Escrito a partir da documentação
pública do Meta Marketing API e do Google Ads API (REST), consultada em 15/12/2026, sem ver resposta real. Prova a
lógica do nosso lado, não a fidelidade. Tudo o que está na v1 e na v1.1 continua valendo, **sem mudança**.

## 0. Regra de compatibilidade (a mais importante)

- Nenhum comportamento da v1/v1.1 muda. As entidades semeadas por `/__reset` não ganham filhos novos, e o gasto delas
  segue exatamente o mesmo modelo. Teste de aceitação: o e2e antigo (17 cenários, 30 dias) produz o mesmo hash
  antes e depois desta versão.
- Toda geração aleatória nova usa `random.Random` próprio, com semente derivada de (semente, cliente, id da entidade
  criada). Nunca consome o gerador de uma entidade antiga.

## 1. Meta — novos endpoints (Graph API, `/{versao}/...`)

Escritas de criação aceitam corpo `application/x-www-form-urlencoded` (como as escritas da v1). Campos JSON vão como
string JSON dentro do formulário (como na API real). Todas aceitam o cabeçalho `X-Idempotencia` e são contadas em
`/__chamadas` como as outras escritas.

| id | Método e caminho | Campos obrigatórios | Resposta |
|---|---|---|---|
| criar_campanha | `POST /{v}/act_{conta}/campaigns` | `name`, `objective` (`OUTCOME_SALES`, `OUTCOME_LEADS`, `OUTCOME_TRAFFIC`, `OUTCOME_AWARENESS`, `OUTCOME_ENGAGEMENT`), `status` (`PAUSED`\|`ACTIVE`), `special_ad_categories` (JSON lista, pode ser `[]`), `daily_budget` (centavos, string de inteiro, ≥ 500) | `{"id": "SIM-MC-<X>-<n>"}` |
| criar_conjunto | `POST /{v}/act_{conta}/adsets` | `name`, `campaign_id` (da mesma conta), `status`, `optimization_goal` (`OFFSITE_CONVERSIONS`, `LEAD_GENERATION`, `LINK_CLICKS`, `REACH`), `billing_event` (`IMPRESSIONS`), `targeting` (JSON: `{"geo_locations": {"countries": ["BR"]} \| {"regions": [...]} , "age_min": 18–65, "age_max": 18–65, "genders": [1,2] opcional}`) | `{"id": "SIM-MS-<X>-<n>"}` |
| enviar_imagem | `POST /{v}/act_{conta}/adimages` | `bytes` (base64 de até 2 MB) e `name` | `{"images": {"<name>": {"hash": "SIMHASH-<8 hex do sha256 dos bytes>", "url": "sim://imagem/<hash>"}}}` |
| criar_criativo | `POST /{v}/act_{conta}/adcreatives` | `name`, `object_story_spec` (JSON: `{"page_id": "SIM-PAGE-<X>", "link_data": {"link": "<https URL>", "message": "<texto>", "name": "<título>", "image_hash": "<hash de adimages>" opcional, "call_to_action": {"type": "SHOP_NOW"\|"LEARN_MORE"\|"SIGN_UP"\|"CONTACT_US"}}}`) | `{"id": "SIM-MK-<X>-<n>"}` |
| criar_anuncio | `POST /{v}/act_{conta}/ads` | `name`, `adset_id` (da mesma conta), `creative` (JSON `{"creative_id": "..."}`), `status` | `{"id": "SIM-MA-<X>-<n>"}` |
| conjuntos | `GET /{v}/act_{conta}/adsets` | `fields` (ex.: `id,name,campaign_id,status,effective_status`), paginação igual a `/campaigns` | lista paginada |
| criativos | `GET /{v}/act_{conta}/adcreatives` | `fields` (ex.: `id,name`), paginação | lista paginada |

Numeração: `<n>` continua a sequência do tipo dentro do cliente (campanhas semeadas são 1 e 2 → a primeira criada é
3; anúncios semeados vão até 6 → o primeiro criado é 7; conjuntos semeados não existem como objeto, mas os ids
`SIM-MS-<X>-1` e `-2` estão reservados → o primeiro criado é 3; criativos começam em 1). `page_id` válido do cliente
X é `SIM-PAGE-<X sem SIM->` (ex.: `SIM-PAGE-A`).

Validações (falha → erro `parametro-invalido` da v1, `(#100)` com mensagem curta dizendo o campo):
campo obrigatório faltando; enum fora da lista; `daily_budget` < 500 ou não inteiro; `campaign_id`/`adset_id`/
`creative_id`/`image_hash` inexistentes ou de outro cliente; `page_id` de outro cliente; `link` que não começa com
`https://`; `age_min` > `age_max`; `name` com mais de 400 caracteres. Conta de outro cliente → `sem-permissao`
(como v1).

Leituras da v1 passam a incluir as entidades criadas: `GET act_/campaigns` e `GET act_/ads` listam as novas; `GET
/{v}/{id}` funciona para campanha, conjunto, anúncio e criativo criados; o `POST /{v}/{id}` da v1 (status e
`daily_budget`) funciona também para campanha criada e para **conjunto** criado (só `status`).

Revisão de anúncio criado: `effective_status = PENDING_REVIEW` por 2 horas simuladas a partir da criação; depois
`ACTIVE`/`PAUSED` conforme o `status` (ou `CAMPAIGN_PAUSED`/`ADSET_PAUSED` conforme os pais, como a v1), ou
`DISAPPROVED` se o cenário `revisao-reprova` estiver armado na criação. Pedir `status=ACTIVE` num anúncio em
`PENDING_REVIEW` é aceito (ele fica `ACTIVE` depois da revisão).

Gasto das entidades criadas: uma campanha criada gasta só se ela estiver `ACTIVE` **e** tiver ao menos um conjunto
`ACTIVE` com ao menos um anúncio `ACTIVE` já revisado e aprovado. O orçamento é o `daily_budget` da campanha,
repartido entre esses anúncios com pesos da semente. CTR e custo por conversão base de cada anúncio criado são
sorteados nas mesmas faixas da v1 com o gerador próprio (seção 0). Campanha semeada continua sem conjunto-objeto e
gasta como na v1.

## 2. Google — novos endpoints (REST, `/{versao}/customers/{customer_id}/...`)

Todos usam `{"operations": [...]}` com operações `create` (e `update` onde a v1 já aceitava). Uma chamada é
atômica: valida tudo antes, aplica tudo ou nada (como `_g_mutate` da v1). Aceitam `X-Idempotencia`.

| id | Caminho | `create` | Resposta |
|---|---|---|---|
| criar_orcamento | `campaignBudgets:mutate` | `{"name", "amountMicros": "<int64 string, ≥ 1000000>", "deliveryMethod": "STANDARD", "explicitlyShared": false}` | `{"results": [{"resourceName": "customers/{cid}/campaignBudgets/{id}"}]}` |
| criar_campanha | `campaigns:mutate` | `{"name", "status": "PAUSED"\|"ENABLED", "advertisingChannelType": "SEARCH", "campaignBudget": "<resourceName do orçamento, do mesmo cliente, ainda sem campanha>", "manualCpc": {} \| "maximizeConversions": {}, "networkSettings": {"targetGoogleSearch": true, "targetSearchNetwork": false, "targetContentNetwork": false}}` | idem, `campaigns/{id}` |
| criar_grupo | `adGroups:mutate` | `{"name", "campaign": "<resourceName>", "status", "type": "SEARCH_STANDARD", "cpcBidMicros": "<int64 string>" opcional}` | `adGroups/{id}` |
| criar_anuncio | `adGroupAds:mutate` | `{"adGroup": "<resourceName>", "status", "ad": {"finalUrls": ["https://…"], "responsiveSearchAd": {"headlines": [{"text"}…3 a 15, cada ≤ 30 caracteres], "descriptions": [{"text"}…2 a 4, cada ≤ 90]}}}` | `adGroupAds/{adGroupId}~{adId}` |
| criar_palavra | `adGroupCriteria:mutate` | `{"adGroup", "status": "ENABLED"\|"PAUSED", "keyword": {"text": "≤ 80 caracteres", "matchType": "EXACT"\|"PHRASE"\|"BROAD"}, "negative": false\|true}` | `adGroupCriteria/{adGroupId}~{criterionId}` |
| criar_criterio_campanha | `campaignCriteria:mutate` | região: `{"campaign", "location": {"geoTargetConstant": "geoTargetConstants/<id>"}}`; negativa: `{"campaign", "negative": true, "keyword": {"text", "matchType"}}` | `campaignCriteria/{campaignId}~{criterionId}` |

IDs: numéricos, únicos e determinísticos pela ordem de criação, dentro da faixa do cliente de índice `i` (A=0, B=1…):
campanhas `1001 + 100·i + k` com k ≥ 2; orçamentos `2001 + 100·i + k` com k ≥ 2; grupos `3001 + 100·i + k`;
anúncios `4001 + 100·i + k`; critérios `5001 + 100·i + k` (k começa em 0 nos tipos novos). Até 98 por tipo e cliente
(depois → `parametro-invalido`). Regiões válidas: `geoTargetConstants/1001773` (São Paulo, estado),
`geoTargetConstants/1001566` (Rio de Janeiro), `geoTargetConstants/2076` (Brasil).

Validações → erro `parametro-invalido` da v1, com o campo na mensagem: as regras da tabela; `resourceName` de outro
cliente; orçamento já usado por outra campanha; texto vazio.

Consultas nomeadas novas para `googleAds:search` (no mesmo formato das da v1; o simulador reconhece pelo texto):
- `grupos`: `SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.campaign FROM ad_group`
- `anuncios`: `SELECT ad_group_ad.ad.id, ad_group_ad.ad_group, ad_group_ad.status, ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.review_status FROM ad_group_ad`
- `palavras`: `SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type, ad_group_criterion.negative, ad_group_criterion.status FROM ad_group_criterion`
- `orcamentos`: `SELECT campaign_budget.id, campaign_budget.name, campaign_budget.amount_micros FROM campaign_budget`
- `criterios_campanha`: `SELECT campaign_criterion.criterion_id, campaign_criterion.campaign, campaign_criterion.negative, campaign_criterion.location.geo_target_constant, campaign_criterion.keyword.text, campaign_criterion.keyword.match_type FROM campaign_criterion`
- Formato das linhas: como na API REST (camelCase), ex.: `{"adGroup": {"resourceName", "id", "name", "status", "campaign"}}`, `{"adGroupAd": {"resourceName", "adGroup", "status", "ad": {"id"}, "policySummary": {"approvalStatus", "reviewStatus"}}}`, `{"adGroupCriterion": {"resourceName", "criterionId", "adGroup", "negative", "status", "keyword": {"text", "matchType"}}}`, `{"campaignBudget": {"resourceName", "id", "name", "amountMicros"}}`, `{"campaignCriterion": {"resourceName", "criterionId", "campaign", "negative", "location": {"geoTargetConstant"}, "keyword": {...}}}`. A consulta de campanhas da v1 já traz `campaign.name`.
A consulta de campanhas da v1 passa a incluir as campanhas criadas.

Revisão: anúncio criado fica `reviewStatus = REVIEW_IN_PROGRESS`, `approvalStatus = UNKNOWN` por 2 horas simuladas,
depois `REVIEWED` + `APPROVED` (ou `DISAPPROVED` com o cenário `revisao-reprova`).

Gasto: campanha criada gasta só se `ENABLED` com ao menos um grupo `ENABLED` contendo ao menos um anúncio `ENABLED`
e `APPROVED` e ao menos uma palavra-chave positiva `ENABLED`. Orçamento = o `amountMicros` do orçamento dela.
Campanha semeada continua sem grupo e gasta como na v1.

## 3. Cenários novos (`POST /__cenario`)

| Nome | Params | Comportamento |
|---|---|---|
| `nasce-ativa` | `{"plataforma", "n": 1}` | as próximas n criações de campanha daquela plataforma ignoram `status=PAUSED` e criam ativa (`ACTIVE`/`ENABLED`) |
| `revisao-reprova` | `{"plataforma", "n": 1}` | os próximos n anúncios criados saem da revisão como reprovados |
| `sem-permissao-criacao` | `{"cliente"}` | toda criação (POST de criação ou `create`) daquele cliente → erro `sem-permissao`; leituras e as escritas da v1 continuam normais |
| `erro-recurso` | `{"plataforma", "recurso", "n": 1}` | as próximas n chamadas de criação naquele recurso (`campaigns`, `adsets`, `adcreatives`, `ads`, `adimages`, `campaignBudgets`, `adGroups`, `adGroupAds`, `adGroupCriteria`, `campaignCriteria`) → 500 transitório, **sem aplicar** |

Os cenários da v1 valem também para criação: `timeout-pos-escrita` aplica a criação e fecha a conexão sem resposta;
`erro-500`, `limite-frequencia` e `token-expirado` valem para os POST de criação.

## 4. `/__estado`

Por cliente, acrescenta (sem mudar as chaves da v1.1): em `meta`, `conjuntos` (`id`, `name`, `campaign_id`,
`status`), `criativos` (`id`, `name`), `imagens` (hashes) e, em cada anúncio criado, `revisao` (`pendente`,
`aprovado`, `reprovado`); em `google`, `orcamentos` (`id`, `name`, `orcamento_centavos`, `campanha_id`), `grupos`,
`anuncios` (`id`, `grupo_id`, `status`, `aprovacao`), `criterios` (`id`, `tipo`, `texto`, `negativo`, `alvo_id`).
A contagem `ativas` continua contando só campanhas ativas.

## Notas do autor do simulador

- Conjunto, anúncio, grupo, palavra e critério só aceitam pai **criado** (campanha semeada não ganha filhos, regra 0): pai semeado → `parametro-invalido`.
- `nasce-ativa` e `revisao-reprova` consomem 1 do `n` a cada criação (campanha / anúncio) daquela plataforma, mesmo se `status` já era ativo.
- `sem-permissao-criacao` e `erro-recurso` valem antes da validação; `erro-recurso` consome o `n` ainda que o corpo fosse inválido, e não queima id.
- Anúncio criado com cenário `anuncio-rejeitado` da v1 também sai como `DISAPPROVED`; `POST status=ACTIVE` em anúncio reprovado após a revisão → `parametro-invalido` (como a v1).
- Google: chamada de criação é atômica (rollback inclusive de ids); uma chamada não mistura `create` e `update`; só `campaigns` e `campaignBudgets` aceitam `update` (como na v1); grupo/anúncio/palavra não têm `update`. Referência a recurso criado na mesma chamada não existe (sem ids temporários).
- `update` de `amountMicros` do orçamento só funciona depois que o orçamento está ligado a uma campanha (herdado da v1).
- Grupo e anúncio: a cadeia de gasto exige a palavra positiva ativa no MESMO grupo do anúncio aprovado.
- Consulta `orcamentos` lista também os orçamentos semeados (nome `Orcamento <campanha>`), como a API real; o `/__estado` google `orcamentos` lista só os criados. `criterios` do estado junta palavras de grupo (`tipo: palavra`) e critérios de campanha (`regiao`/`negativa`); `alvo_id` = grupo ou campanha.
- Ids de critério (grupo e campanha) compartilham um contador por cliente. Nomes duplicados de campanha são aceitos. `explicitlyShared` tem de ser `false`; `networkSettings` exige os três booleanos.
- Meta: `targeting` exige `geo_locations` com `countries` XOR `regions`, `age_min` e `age_max`; `message`, `link_data.name` e `call_to_action` do criativo são obrigatórios. `creative` aceito como JSON no formulário. Imagem repetida (mesmos bytes) devolve o mesmo hash sem erro.
- Anúncio criado herda a campanha do conjunto; `effective_status` do conjunto: `CAMPAIGN_PAUSED` se a campanha não está ativa.
