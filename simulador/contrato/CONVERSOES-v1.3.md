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
