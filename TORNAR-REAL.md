# Tornar real — do simulador às contas de verdade

Este é o caminho para trocar o simulador pelas APIs reais do Meta Ads e do Google Ads, **um cliente e uma plataforma
por vez**. Nada aqui foi feito ainda: o sistema só foi provado contra o simulador (`SIMULACAO.md`). Cada passo com
chave real exige a autorização do Nei para aquele serviço e aquela finalidade.

A regra que não muda: **a passagem para real começa só lendo.** O cliente entra em SOMBRA, propõe e registra durante
14 dias e só depois recebe permissão de escrita, com limites assinados e aprovação humana em cada operação.

```
 0 preparar ─► 1 credenciais ─► 2 cliente real ─► 3 LEITURA (sombra 14 dias) ─► 4 ESCRITA (AL4, cada operação aprovada) ─► 5 AL5 (só pausar/reduzir)
```

## Antes de tudo: o que ainda falta no código

São quatro lacunas conhecidas, que precisam ser fechadas **antes** do passo 3.

| # | Lacuna | Por que importa | O que fazer |
|---|---|---|---|
| L1 | **Google: a chave de acesso (OAuth) vence em ~1 h** e o sistema não renova sozinho | sem renovar, a coleta do Google cai para AL3 uma hora depois | implementar a troca do `refresh_token` por `access_token` no `adaptadores/google.py` (com teste) e guardar `google_refresh_token`, `google_client_id` e `google_client_secret` no segredo do cliente |
| L2 | **Não há comando para criar cliente real.** O `semear` só aceita clientes `SIM-*` | criar à mão funciona, mas é fácil errar o JSON | seguir o passo 2 com os modelos abaixo, ou criar `trafego novo-cliente` |
| L3 | **Alertas só no painel.** O bot do Telegram não está ligado (V14) | um estouro de madrugada só aparece quando alguém abre o painel | ligar o bot (o simulador já tem o Telegram falso para testar) ou combinar quem olha o painel e quando |
| L4 | **A loja real não está ligada.** O sistema lê pedidos só da loja simulada | sem os pedidos reais, receita confirmada e lucro ficam em "—" e nenhuma venda é enviada para a Meta ou o Google | escrever o adaptador da loja do cliente (`trafego/adaptadores/loja.py`) com o consentimento de cada comprador, e cadastrar `loja`, `pixel`, `acao_conversao` e `margem_pct` no `cliente.json` |

## Passo 0 — Preparar a instalação

1. **Atualizar a VPS** com o código mais novo: `operacao/instalar.sh`. Isso traz a trava que recusa a senha
   `simulacao123` no modo real.
2. **Trocar as senhas do painel** e apagar os usuários de demonstração:
   ```bash
   cd /opt/agencia-japa; DC="docker compose -p agencia-japa --env-file .env -f operacao/compose.yml"
   $DC run --rm --no-deps -T painel python3 -m painel.usuarios del admin
   $DC run --rm --no-deps -T painel python3 -m painel.usuarios del cliente
   openssl rand -base64 18 | tee segredos/painel-nei.txt | $DC run --rm --no-deps -T painel python3 -m painel.usuarios add nei --papel admin
   ```
3. **Backup antes de mudar:** `operacao/backup.sh`. Confira se o arquivo foi gerado em `backups/`.

## Passo 1 — Conseguir as credenciais

### Meta Ads (Marketing API)
1. Business Manager do cliente, com a conta de anúncios (`act_<número>`) dentro dele.
2. Criar um app do tipo **Business** em developers.facebook.com, ligado a esse Business Manager.
3. Criar um **usuário do sistema** (Configurações do negócio › Usuários do sistema) e dar a ele acesso à conta de
   anúncios.
4. Gerar o token do usuário do sistema:
   - **fase de leitura:** só `ads_read`;
   - **fase de escrita (passo 4):** gerar outro token com `ads_management`.
5. Para passar de poucas chamadas por hora, o app precisa do **nível de acesso completo** da Marketing API
   (500 chamadas em 15 dias com menos de 15% de erro + análise do app). Sem isso não sai do AL4 (V7b).

### Google Ads (API REST)
1. Uma **conta gerente (MCC)** com a conta do cliente vinculada.
2. **Developer token** na Central de API da conta gerente. O nível *Explorer* basta para começar; o *Basic* exige
   formulário.
3. Projeto no **Google Cloud** com a *Google Ads API* ativada e um cliente **OAuth** (tipo "Aplicativo para computador").
4. Gerar o **refresh token** do usuário que tem acesso à conta, com o escopo `https://www.googleapis.com/auth/adwords`.
5. Anotar:
   - o **customer id** da conta do cliente, sem traços;
   - o **login-customer-id**, que é o id da conta gerente.

## Passo 2 — Criar o cliente real

Escolha um id curto (letras, números, `-` e `_`), por exemplo `LOJA-X`. Os arquivos ficam na VPS, fora do git.

**`clientes/LOJA-X/cliente.json`**: comece com as duas plataformas em `simulado`. O `modo.sh` faz a troca.
```json
{
  "id": "LOJA-X", "nome": "Loja X", "segmento": "varejo",
  "plataformas": {"meta":   {"conta": "act_1234567890", "modo": "simulado"},
                  "google": {"conta": "1234567890",     "modo": "simulado"}},
  "numero": {"versao": "1.0.0", "ticket": 180.0, "valor_de_vida": 180.0, "custo_max_cliente": 99.0, "fatia_pct": 40.0,
             "custo_objetivo_cliente": 39.6, "evento": "compra", "alvo_por_resultado": 39.6,
             "pausar_se_gastar_sem_resultado": 79.2, "pausar_se_custo_passar_de": 99.0,
             "regras": {"horas_sem_tocar": 72, "pausar_gasto_sem_resultado": 2.0, "pausar_custo_acima": 2.5,
                        "pausar_custo_min_resultados": 4, "vigiar_custo_acima": 2.0, "vencedor_min_resultados": 5,
                        "vencedor_custo_ate": 1.0, "vencedor_ctr_min": 1.0, "fadiga_frequencia": 3.0,
                        "subida_max_orcamento_pct": 20, "subida_intervalo_dias": 3, "escala_min_conversoes_conjunto": 15}},
  "usuarios_aprovadores": ["nei"]
}
```
O bloco `numero` é o "número de corte" do kit `meta-ads-com-freio`: ticket, custo máximo e regras do juiz. Os
valores acima são os do simulado (`NUMERO_PADRAO` em `trafego/semear.py`): troque ticket, custo máximo e alvo pelos
números reais do cliente.

**`clientes/LOJA-X/limites.json`**: use valores **pequenos** no começo. O formato é o mesmo dos clientes simulados
(veja `trafego/semear.py`):
```json
{
  "cliente": "LOJA-X", "moeda": "BRL",
  "teto_diario_centavos": 20000, "teto_mensal_centavos": 500000,
  "por_plataforma": {"meta": {"teto_diario_centavos": 10000}, "google": {"teto_diario_centavos": 10000}},
  "teto_campanha_diario_centavos": 5000,
  "variacao_max_pct": 20, "intervalo_min_horas": 72, "escritas_por_dia": 3,
  "fator_estouro": {"meta": 1.75, "google": 2.0}, "dado_max_idade_horas": 3,
  "autonomia": {"pausar": "al4", "ativar": "al4", "reduzir": "al4", "aumentar": "al4"},
  "validade_aprovacao_min": 30
}
```

**`segredos/LOJA-X.json`**, com permissão 600 e dono root:
```json
{
  "meta_token": "<token do usuário do sistema>",
  "google_token": "<access token OAuth>",
  "google_developer_token": "<developer token>",
  "google_login_customer_id": "<id da conta gerente, sem traços>"
}
```
Depois da lacuna L1, acrescente `google_refresh_token`, `google_client_id` e `google_client_secret`.

Aprovar os limites (grava o hash; qualquer mudança no arquivo depois disso bloqueia a escrita até nova aprovação):
```bash
$DC exec nucleo python3 -m trafego limites --cliente LOJA-X --aprovar --por nei
$DC exec nucleo python3 -m trafego limites --cliente LOJA-X --conferir      # aprovado=sim
$DC exec nucleo python3 -m trafego modo --cliente LOJA-X shadow --por nei --motivo "entrada"
```

## Passo 3 — Ligar o real, só leitura (portões R1 e R2)

1. **Liberar o modo real nesta instalação:**
   - acrescente `TRAFEGO_PERMITE_REAL=1` no `/opt/agencia-japa/.env`;
   - suba com a sobreposição que dá internet ao núcleo:
   ```bash
   docker compose -p agencia-japa --env-file .env -f operacao/compose.yml -f operacao/compose.real.yml up -d
   ```
   O simulador continua no ar para os clientes SIM-* e para os testes.
2. **Trocar a plataforma do cliente**, uma de cada vez. O script recusa se faltar token, se o token for simulado ou
   se faltar a liberação:
   ```bash
   operacao/modo.sh real meta LOJA-X --por nei        # o cliente fica em SOMBRA
   ```
3. **Provar a leitura** (V1, V2 e V5):
   ```bash
   $DC exec nucleo python3 -m trafego sonda    --cliente LOJA-X --plataforma meta
   $DC exec nucleo python3 -m trafego contrato --gravar --comparar --cliente LOJA-X --plataforma meta   # divergencias=0
   $DC exec nucleo python3 -m trafego conferir --cliente LOJA-X --plataforma meta --csv <export do Gerenciador>
   ```
   Se `contrato --comparar` acusar divergência, o simulador está errado num ponto que importa: corrija o adaptador
   e o contrato (com linha no `DECISOES.md`) antes de seguir.
4. Repita os itens 2 e 3 com `google` (V3 e V4), depois de fechar a lacuna L1.
5. **14 dias em SOMBRA** (V6 e V7): o sistema propõe e registra o que teria feito. No painel, seção "Modo sombra" do cliente, confira
   cada proposta. A meta é o juiz concordar com a sua decisão em pelo menos 8 de 10 casos.

## Passo 4 — Escrita com aprovação (portão R3)

1. **Limites assinados** pelo Nei com os valores reais (V8).
2. **Teto nativo na plataforma**: *spend cap* da conta no Meta e orçamento da conta no Google (V9). É a segunda
   trava, fora do nosso código.
3. **Token de escrita**: troque o `meta_token` pelo token com `ads_management`. Mudou o segredo, refaça a sonda.
4. **Canário** (V10): numa campanha de teste ativa com orçamento mínimo, reduza 1 centavo:
   ```bash
   $DC exec nucleo python3 -m trafego propor --cliente LOJA-X --plataforma meta --entidade <id> --verbo reduzir --alvo <orçamento-1> --justificativa canario
   # aprovar no painel → o núcleo executa e lê de volta → estado "confirmada"
   ```
5. **Parar na conta real** (V11): aperte Parar no painel e confira no registro de atividades da plataforma que as
   pausas aparecem.
6. **Promover para AL4** no painel. É sempre um humano que promove, digitando o nível e o cliente. Daqui em diante
   cada operação real passa pela sua aprovação (V12).
7. **Medir o estouro real** por 7 dias (V13), com o gasto do dia comparado ao orçamento. Se passar do fator
   configurado, ajuste `fator_estouro` e aprove os limites de novo.

8. **Criar campanha no real (v0.3.0), só depois dos itens acima.** Precisa de `ads_management` no Meta (e a
   Página do Facebook do cliente em `plataformas.meta.pagina` no `cliente.json`) e de acesso padrão no developer
   token do Google. Comece com uma campanha de orçamento mínimo: ela nasce pausada; confira no Gerenciador que
   campanha, conjunto e anúncios existem e que a revisão aprovou os anúncios; só então peça "ativar". O simulador
   não prova a revisão real, o envio de imagem e vídeo, o Pixel nem as categorias especiais.

## Passo 5 — AL5 (opcional)

Só depois de semanas em AL4 sem surpresa. No `limites.json`, marque `"pausar": "al5"` e `"reduzir": "al5"`, aprove
os limites de novo e promova no painel. **Aumentar e ativar nunca são automáticos**, em nenhum nível: o código
recusa (`SEMPRE_HUMANO`).

## Voltar para o simulado

```bash
operacao/modo.sh simulado meta LOJA-X --por nei      # o cliente volta para SOMBRA e para de falar com a API real
```
Em emergência, use o **Parar** do painel, ou o `Parar tudo`. Eles valem nos dois modos. Para desligar o real da
instalação inteira:
- tire `TRAFEGO_PERMITE_REAL=1` do `.env`;
- suba só com `operacao/compose.yml`, e o núcleo perde a internet.

## Lista de conferência

A tabela completa do que provar com chave real, com o comando e o portão de cada item, está em
[`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md) (V1 a V16). Gere de novo com
`python3 -m trafego pendencias-reais > VALIDAR-COM-CHAVES.md`.
