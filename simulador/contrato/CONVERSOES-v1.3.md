# Contrato v1.3 — conversões, receita e página de destino (adendo, 15/12/2026)

Parte do contrato do simulador desde a tag `contrato-v1.3` (linha no `DECISOES.md`). Escrito a partir da
documentação pública (Meta Conversions API, Google Ads `uploadClickConversions`, insights `action_values` e
`metrics.conversions_value`), sem ver resposta real. Tudo da v1, v1.1 e v1.2 continua valendo.

## 0. Regra de compatibilidade

- Nenhum comportamento anterior muda. Os campos novos são **acrescentados** às respostas; nenhum campo antigo muda
  de valor. O e2e antigo (17 cenários + 10 de criação, 30 dias) mantém o hash `9dbaf4ff305597ed`.
- Toda geração nova (valor de pedido, cancelamento, pedido orgânico) usa `random.Random` próprio, com semente
  derivada de (semente, cliente, "loja", dia) ou de (semente, cliente, id, dia). Nunca consome um gerador antigo.

## 1. A verdade: a loja do cliente

Cada cliente simulado tem uma loja. Cada conversão **verdadeira** gerada pelo modelo da v1 (antes do atraso de
atribuição) vira um pedido na loja, no mesmo dia e hora.

- Valor do pedido: um dos produtos `{11900, 14900, 23900}` centavos, sorteado com pesos `{0.3, 0.5, 0.2}`.
- Status: `pago` (90%), `cancelado` (6%), `devolvido` (4%, aparece como `pago` e muda para `devolvido` 3 dias depois).
- Rastreio: `utm_source` = `meta` ou `google`, `utm_campaign` = id da campanha de origem (Meta `SIM-MC-…`, Google o
  id numérico), `clique_id` = `fbclid-<hex8>` ou `gclid-<hex8>`; `consentimento` = `true` em 80% dos pedidos.
- Pedidos orgânicos (sem anúncio): 0 a 3 por dia, sem `utm_*`, sem `clique_id`.
- Id do pedido: `SIM-P-<X>-<n>` (n sequencial por cliente, pela ordem de criação).

| Método e caminho | Resposta |
|---|---|
| `GET /loja/{cliente}/pedidos?desde=AAAA-MM-DD&ate=AAAA-MM-DD` (cabeçalho `Authorization: Bearer SIMLOJA-<cliente>`) | `{"pedidos": [{"id", "criado_em": "<ISO com fuso>", "valor_centavos", "status", "utm_source", "utm_campaign", "clique_id", "consentimento", "email_sha256": "<64 hex ou null>"}]}` em ordem de `criado_em`; token de outro cliente → 403 `{"erro": "sem-permissao"}`; sem token → 401 |
| `GET /loja/{cliente}/pagina` | página de destino: 200 `text/html` com `<!-- SIMULADO pixel SIM-PIXEL-<X> -->` e cabeçalho `X-Tempo-Ms` (tempo simulado de carga, 300–900) |

## 2. Valor das conversões nas plataformas (o que a plataforma "acha")

- Meta insights: o campo `action_values` passa a existir em `fields` quando pedido; formato
  `[{"action_type": "purchase", "value": "<reais com 2 casas>"}]`. O valor é a soma dos pedidos (pagos ou não) das
  conversões **atribuídas** ao anúncio naquele dia, com o mesmo atraso 60/30/10 da v1. A Meta atribui também
  conversões "de visualização": o número reportado é ≈ 1,15 × as verdadeiras (arredondado para baixo, sorteio
  próprio), e o valor cresce na mesma proporção.
- Google: a consulta `metricas_dia` aceita também `metrics.conversions_value` (double, reais); sem
  visualização (≈ 1,0 × as verdadeiras), com o atraso da v1.
- As contagens de conversão da v1 **não mudam** (compatibilidade). O 1,15 × só vale para quem pede os campos novos
  pela consulta nova `metricas_valor` (Google) ou pelo campo `action_values` (Meta).

## 3. Envio de conversões (do anunciante para a plataforma)

| Plataforma | Endpoint | Corpo | Resposta |
|---|---|---|---|
| Meta (Conversions API) | `POST /meta/{v}/SIM-PIXEL-<X>/events` | form: `data` = JSON lista de `{"event_name": "Purchase", "event_time": <epoch s>, "event_id": "<id do pedido>", "action_source": "website", "user_data": {"em": ["<sha256>"]} opcional, "custom_data": {"value": <reais>, "currency": "BRL", "order_id": "<id>"}}` (até 1000); `access_token` | `{"events_received": n, "fbtrace_id": "SIM…"}` |
| Google (conversões offline) | `POST /google/{v}/customers/{cid}:uploadClickConversions` | JSON `{"conversions": [{"gclid": "<gclid-…>", "conversionAction": "customers/{cid}/conversionActions/9001", "conversionDateTime": "AAAA-MM-DD HH:MM:SS-03:00", "conversionValue": <reais>, "currencyCode": "BRL", "orderId": "<id>"}], "partialFailure": true}` | `{"results": [{"orderId", "gclid"} ou {}], "partialFailureError": {"message", "details": [...]} opcional}` |

- **Deduplicação**: a Meta conta uma vez cada `event_id` dentro de 48 h simuladas (repetido não soma). O Google conta
  uma vez cada `orderId` por ação de conversão (repetido entra em `partialFailureError` com
  `"DUPLICATE_ORDER_ID"`). Ambos aceitam `X-Idempotencia`.
- Validações → erro `parametro-invalido` da v1: `event_time` mais de 7 dias no passado; `value` negativo; `gclid` que
  não começa com `gclid-`; pixel de outro cliente → `sem-permissao`.
- `GET /__estado` ganha, por cliente: `loja` (`pedidos`, `pagos`, `receita_paga_centavos`) e `conversoes_recebidas`
  (`meta`: eventos únicos e repetidos; `google`: únicos e duplicados).

## 4. Cenários novos (`POST /__cenario`)

| Nome | Params | Comportamento |
|---|---|---|
| `pagina-fora` | `{"cliente"}` | `GET /loja/{cliente}/pagina` → 503 até desarmar |
| `pagina-lenta` | `{"cliente", "ms": 6000}` | `X-Tempo-Ms` passa a `ms` |
| `atribuicao-inflada` | `{"plataforma", "fator": 2.0}` | a plataforma reporta conversões e valor ≈ fator × as verdadeiras (só os campos novos) |
| `pixel-parado` | `{"cliente"}` | a Meta deixa de atribuir conversões novas aos anúncios do cliente (campos novos e da v1), como se o Pixel tivesse caído; a loja continua vendendo |
| `pedidos-fora` | `{"cliente"}` | `GET /loja/{cliente}/pedidos` → 503 |

## Notas do autor do simulador

Consultas nomeadas novas do Google (o simulador reconhece pelo texto, como as da v1):
- `metricas_valor`: `SELECT campaign.id, segments.date, metrics.cost_micros, metrics.conversions, metrics.conversions_value FROM campaign WHERE segments.date BETWEEN '{since}' AND '{until}'`
- `metricas_dia` com o campo novo (variante aceita, pedida na seção 2): `SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions, metrics.conversions_value FROM campaign WHERE segments.date BETWEEN '{since}' AND '{until}'`
- Linha de `metricas_valor`: `{"campaign": {"resourceName", "id"}, "segments": {"date"}, "metrics": {"costMicros", "conversions", "conversionsValue"}}` (`conversionsValue` em reais, double, 2 casas). A variante de `metricas_dia` devolve as chaves da v1 mais `conversionsValue`. O texto da `metricas_dia` da v1 continua sem o campo novo.

Notas:
- Os pedidos nascem a cada avanço de relógio: um por conversão verdadeira nova (mesmo "origem" inteiro usado nas conversões Meta da v1; no Google, que na v1 é fracionário, o número de pedidos é `int(gasto/cpa + sorteio próprio)`) e os orgânicos. Hora do pedido: sorteada dentro da janela de horas avançada; ids sequenciais por cliente em ordem de `criado_em` dentro da janela. A listagem sai ordenada por `criado_em` e nunca mostra pedido no futuro. Ids/horas dependem da sequência de avanços (mesma semente + mesma sequência de chamadas ⇒ mesmos dados).
- Atribuição: as conversões da v1 de um anúncio/dia (já com o atraso 60/30/10) tomam os k primeiros pedidos daquele anúncio/dia (todos os status). Meta `action_values` = soma desses k pedidos × `krep/k`, com `krep = floor(k × 1,15 × U(0,97; 1,03))` (sorteio por anúncio/dia; com k pequeno o piso faz `krep = k`, a razão só chega a ≈ 1,15 em amostra grande). Google `conversionsValue` = soma de todos os pedidos da campanha/dia × participação do atraso do dia (fracionária, como as conversões do Google).
- `action_values` só vem na resposta quando está em `fields` (sem `fields` a resposta da v1 não muda). Um item `purchase` sempre; `"0.00"` quando não há conversão. No nível `campaign` é a soma dos anúncios.
- `atribuicao-inflada`: na Meta o fator SUBSTITUI o 1,15 (`krep = floor(k × fator × U)`); no Google multiplica exatamente `conversionsValue` e, em `metricas_valor`, também `conversions`. `metricas_dia` da v1 e o `actions` da Meta nunca mudam. `plataforma` é obrigatória; `fator` padrão 2,0.
- `pixel-parado`: vale para dias ≥ o dia em que foi armado (guardado em `desde_dia` no cenário); zera `actions` (v1) e `action_values` desses dias para os anúncios do cliente na Meta; dias anteriores não mudam. Não afeta o Google nem a loja. O envio pela Conversions API continua aceito (o Pixel do navegador caiu, a CAPI não).
- `pagina-fora`/`pedidos-fora` valem antes da checagem de token (a loja inteira está fora). `pagina-lenta` sem `ms` usa 6000. Cenários com `cliente` exigem cliente existente (400 caso contrário); `cliente` aceita `SIM-A` ou `A`.
- Loja: sem `Authorization: Bearer SIMLOJA-…` (ou token que não começa com `SIMLOJA-`) → 401 `{"erro": "sem-token"}`; token de outro cliente → 403 `{"erro": "sem-permissao"}`; cliente inexistente → 404; `desde`/`ate` inválidos → 400 `{"erro": "data-invalida"}`; filtro por data do `criado_em` no fuso -03:00, inclusivo. `/loja/{cliente}/pagina` não exige token.
- `email_sha256`: presente em ~90% dos pedidos, independente de `consentimento` (a loja tem o e-mail mesmo sem consentimento; quem envia conversão deve respeitar o consentimento). É o SHA-256 de `cliente<n>@sim.example`. Pedidos orgânicos também têm consentimento e e-mail.
- Status: `devolvido` aparece como `pago` até 3 dias depois de `criado_em`. `/__estado.loja.pagos` e `receita_paga_centavos` usam o status exibido agora (devolução futura ainda conta como paga).
- Meta CAPI: `access_token` no formulário ou na query (como o resto da Meta). Resposta `events_received` = eventos da chamada (inclui repetidos; a deduplicação aparece em `/__estado`). Evento sem `event_id` conta como único (não há como deduplicar). Dedup por `event_id` dentro de 48 h simuladas desde o último evento ÚNICO com esse id; passadas 48 h o mesmo id volta a contar como único. Validação atômica da chamada: lista de 1 a 1000 eventos; `event_name` texto; `event_time` inteiro (segundos), não mais de 7 dias antes do relógio simulado; `custom_data.value` número ≥ 0; JSON inválido → `parametro-invalido` (code 100). Pixel inexistente → `parametro-invalido`; pixel de outro cliente → `sem-permissao`. Os eventos recebidos só são contados (`/__estado`); não alteram os insights.
- Google upload: caminho `POST /google/{v}/customers/{cid}:uploadClickConversions`. Exigidos: `gclid` começando com `gclid-`, `conversionAction` do mesmo cliente (`customers/{cid}/conversionActions/<id>`, qualquer id), `conversionDateTime` no formato `AAAA-MM-DD HH:MM:SS±HH:MM`, `conversionValue` ≥ 0 se presente. Erro em qualquer item derruba a chamada inteira (400 `INVALID_ARGUMENT`, atômico), não vira falha parcial; o simulador não limita a idade de `conversionDateTime` nem confere se o gclid existe numa loja. Deduplicação por (`conversionAction`, `orderId`) sem janela; sem `orderId` nunca deduplica. Com `partialFailure: true`, duplicado vira `{}` no lugar do resultado e `partialFailureError` (`code` 3, `message` e `errors[].message` com `DUPLICATE_ORDER_ID`, `errorCode.conversionUploadError`, `location.fieldPathElements[0].index` = posição); sem `partialFailure` (ou `false`) duplicado derruba a chamada com `parametro-invalido`. Lista de 1 a 2000.
- `X-Idempotencia` nas duas rotas é apenas contado em `/__chamadas?op=` (como nas escritas da v1); não repete a resposta.
- `/__estado` por cliente: `loja` e `conversoes_recebidas` ficam ao lado de `meta`/`google`. Persistem no `--estado` (pedidos, contadores de produção e ids vistos para deduplicação); `/__reset` zera tudo.
