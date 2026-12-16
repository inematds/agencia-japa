# Contrato v1.4 — Google Pesquisa completo: termos, palavras, negativas, regiões, lances (adendo, 16/12/2026)

Parte do contrato do simulador desde a tag `contrato-v1.4` (linha no `DECISOES.md`). Escrito a partir do que se conhece
da documentação pública do Google Ads API (`search_term_view`, `keyword_view`, `geographic_view`,
`adGroupCriteria:mutate` com `update`), sem ver resposta real. Prova a lógica do nosso lado, não a fidelidade.
Tudo da v1, v1.1, v1.2 e v1.3 continua valendo.

## 0. Regra de compatibilidade

- Nenhum comportamento anterior muda; o e2e antigo mantém o hash `9dbaf4ff305597ed`. Gasto, cliques, impressões e
  conversões **por campanha** (`metricas_dia`, `metricas_valor`) não mudam por causa desta versão: as visões novas só
  **repartem** o total da campanha criada. Campanha semeada não tem grupo nem palavra e não aparece nas visões novas.
- Sorteio novo usa `random.Random` próprio, com semente derivada de (semente, cliente, campanha, dia, "termos"|"regioes").

## 1. Consultas novas (`googleAds:search`, reconhecidas pelo texto)

Datas em formato AAAA-MM-DD, inclusivas. Uma linha por item **e dia** com gasto, clique ou impressão > 0. Paginação da v1.

- `termos`: `SELECT campaign.id, ad_group.id, search_term_view.search_term, segments.keyword.ad_group_criterion, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions FROM search_term_view WHERE segments.date BETWEEN '{since}' AND '{until}'`
  → `{"campaign": {"id"}, "adGroup": {"id"}, "searchTermView": {"searchTerm"}, "segments": {"date", "keyword": {"adGroupCriterion": "<resourceName>"}}, "metrics": {"costMicros": "<int64 string>", "impressions": "<int64 string>", "clicks": "<int64 string>", "conversions": <double>}}`
- `palavras_metricas`: `SELECT campaign.id, ad_group.id, ad_group_criterion.criterion_id, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions FROM keyword_view WHERE segments.date BETWEEN '{since}' AND '{until}'`
  → `{"campaign", "adGroup", "adGroupCriterion": {"resourceName", "criterionId"}, "segments": {"date"}, "metrics"}`
- `regioes_metricas`: `SELECT campaign.id, segments.geo_target_region, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions FROM geographic_view WHERE segments.date BETWEEN '{since}' AND '{until}'`
  → `{"campaign", "segments": {"geoTargetRegion": "geoTargetConstants/<id>", "date"}, "metrics"}`
- `palavras_lance`: `SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type, ad_group_criterion.negative, ad_group_criterion.status, ad_group_criterion.cpc_bid_micros FROM ad_group_criterion`
  → como `palavras` da v1.2, mais `"cpcBidMicros": "<int64 string>"` quando houver lance próprio.

**Fechamento:** para cada campanha criada e dia, a soma de `costMicros`, `impressions` e `clicks` de `termos` é
exatamente igual à da campanha em `metricas_dia`; o mesmo para `palavras_metricas` e `regioes_metricas`. Conversões
somam igual com tolerância de 0,01.

## 2. Modelo dos termos (o que a pessoa digitou)

Cada palavra-chave positiva `ENABLED` de texto `K` gera estes termos, com peso e se pode converter:

| Termo | Peso | Converte? |
|---|---|---|
| `K` | 0,50 | sim |
| `K preço` | 0,15 | sim |
| `K perto de mim` | 0,10 | sim |
| `K grátis` | 0,10 | nunca |
| `como fazer K` | 0,10 | nunca |
| `curso de K` | 0,05 | nunca |

- Correspondência `EXACT` gera só o termo `K`. `PHRASE` e `BROAD` geram todos.
- O gasto da campanha no dia é repartido entre as palavras ativas (pesos sorteados na faixa 0,8–1,2) e, dentro de cada
  uma, entre os termos não bloqueados (pesos acima, normalizados). As conversões do dia vão só para termos que convertem.
- **Negativas** (de campanha ou de grupo) bloqueiam o termo conforme o tipo, sem diferenciar maiúscula nem acento:
  `EXACT` = termo idêntico; `PHRASE` = as palavras da negativa aparecem juntas e na ordem; `BROAD` = todas as palavras
  da negativa aparecem no termo, em qualquer ordem. Compara palavra inteira.
- Negativa criada, palavra pausada ou reativada no dia D vale para os termos a partir do dia **D+1**. O que já foi
  gasto não muda. (A regra de gasto da v1.2, sem palavra ativa não há gasto, continua valendo na hora.)
- Se todos os termos ficarem bloqueados e a campanha ainda gastar, o gasto aparece no termo `(outros)`, sem conversão
  e sem `segments.keyword`; em `palavras_metricas` ele vai para a palavra de menor `criterionId`.
- Limite honesto: aqui a negativa só muda **onde** o gasto aparece; o total de conversões da campanha não melhora. A
  simulação não prova ganho de resultado com negativas.

## 3. Modelo das regiões

- Campanha com `geoTargetConstants/2076` (Brasil): 45% São Paulo (`1001773`), 20% Rio de Janeiro (`1001566`), 35% o
  resto do país (aparece como `geoTargetConstants/2076`).
- Campanha só com estados: divide igualmente entre eles. Variação de ±10% por dia com o sorteio próprio.

## 4. Escrita nova

`adGroupCriteria:mutate` passa a aceitar `update` em palavra **positiva** criada (antes: só `create`):
`{"operations": [{"update": {"resourceName": "customers/{cid}/adGroupCriteria/{grupo}~{criterio}", "status": "PAUSED"|"ENABLED"}, "updateMask": "status"}]}`
ou `{"update": {"resourceName", "cpcBidMicros": "<int64 string ≥ 10000>"}, "updateMask": "cpc_bid_micros"}`.
Resposta: `{"results": [{"resourceName"}]}`. Atômica; aceita `X-Idempotencia` e conta em `/__chamadas`. Uma chamada não
mistura `create` e `update`. Um campo por operação. Erros `parametro-invalido`: critério inexistente, de outro
cliente, negativo; máscara diferente do campo; valor inválido. O lance é guardado e devolvido em `palavras_lance`; ele
**não** altera o gasto simulado.

Criar negativa (`campaignCriteria:mutate`) e palavra (`adGroupCriteria:mutate`) segue a v1.2. Como na v1.2, repetir um
`create` igual cria outro critério (é por isso que o nosso lado lê antes de reenviar).

## 5. Cenários novos (`POST /__cenario`)

| Nome | Params | Comportamento |
|---|---|---|
| `termo-ruim` | `{"cliente", "termo": "usado"}` | a partir do dia em que foi armado, cada palavra `PHRASE`/`BROAD` ganha o termo `K <termo>` com peso 0,60, que nunca converte |
| `sem-termos` | `{"cliente"}` | a consulta `termos` responde 500 transitório; as outras seguem normais |

`timeout-pos-escrita`, `erro-500`, `limite-frequencia` e `token-expirado` (v1) valem para o `update` novo;
`erro-recurso` com `recurso=adGroupCriteria` vale para `create` e `update`.

## 6. `/__estado`

Em `google.criterios`, cada palavra positiva ganha `status` e `lance_centavos` (null sem lance próprio).

## Notas do autor do simulador

- Vigência por dia: palavra criada vale no dia da criação; `update` de status e negativa (de campanha ou de grupo) valem de D+1 (histórico `hist` na palavra; estado salvo antigo sem `hist` usa o dia de criação e o status atual). O gasto da campanha continua seguindo o status na hora (v1.2).
- Pesos das palavras sorteados no dia para TODAS as positivas, em ordem de id, para pausar uma não embaralhar as outras. Palavra com todos os termos bloqueados sai da repartição (o gasto vai para as demais). Negativa de grupo vale só para as palavras daquele grupo.
- Conversão só cai em termo que converte e não bloqueado; se só restarem termos que nunca convertem (ou `(outros)`), as conversões do dia somem das visões (o total da campanha em `metricas_dia` não muda). Fechamento de conversões vale sem negativas que bloqueiem todos os conversores.
- `(outros)`: usado também quando não há palavra ativa no dia dos termos (ex.: criada pausada e ativada no mesmo dia); vai para a palavra ativa de menor id (ou a de menor id).
- `termo-ruim`: vale de `desde_dia` (dia do armar) em diante, só do cliente; sofre negativas como os demais; peso 0,60 entra na normalização dos termos da palavra. `sem-termos`: 500 `INTERNAL` em toda consulta `termos` do cliente enquanto armado (não consome n; `DELETE /__cenario` desarma).
- Negativa compara palavras (`\w+`, minúsculas, sem acento); `EXACT` = mesma sequência de palavras. Região: sem região de campanha ou com `2076` presente vale a divisão do Brasil; só estados: igual entre os estados já criados no dia (`criado_hora`).
- Visões novas usam as mesmas linhas/dias de `metricas_dia` (dados-velhos e gasto-diminuiu valem, esta sem consumir o cenário: só aplica se a leitura de campanhas já o ativou). Inteiros repartidos pelo maior resto (soma exata); conversões a 4 casas com o resto na última linha. `campaign`/`adGroup` trazem só `id`, como no texto do contrato.
- `update`: aceita `updateMask` `cpc_bid_micros` ou `cpcBidMicros`; critério de grupo inexistente (inclusive de campanha semeada) = `parametro-invalido`; token de um cliente na conta de outro = `sem-permissao` (403). `erro-recurso adGroupCriteria` vale no update, `sem-permissao-criacao` não (update não é criação). Lance não afeta gasto e `lance_centavos` = micros // 10000.
