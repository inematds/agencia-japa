# Relatório do dia 02/12/2026

- Gasto no período: **1810.00** · compras (Meta): **39** · custo por compra: **46.41** (alvo 39.60)
- Teto por cliente: 99.00 · custo objetivo: 39.60

## 1. O juiz (regra fixa, sem achismo)

| Veredito | Anúncio | Campanha | Gasto | Result. | Motivo |
|---|---|---|---:|---:|---|
| **PAUSAR** | LAB_depoimento_video5 | LAB_cosmeticos | 420.00 | 4 | converte, mas caro: 105.00 por conversão, acima de 99.00 |
| **PAUSAR** | LAB_dor-pele-seca_img2 | LAB_cosmeticos | 95.00 | 0 | gastou 95.00 sem nenhuma conversão (limite 79.20) |
| **FADIGA** | ESC_pele-seca_video1 | ESC_cosmeticos | 600.00 | 17 | frequência 3.6 > 3 (7 dias): o público já viu demais; faça variações do mesmo ângulo (outro gancho, outro enquadramento), não suba verba |
| **VIGIAR** | LAB_presente_video3 | LAB_cosmeticos | 220.00 | 2 | 110.00 por conversão, mais de 2x o alvo, mas ainda sem dados para pausar (2 de 4 conversões): fica em vigilância |
| **VENCEDOR** | LAB_dor-pele-seca_video1 | LAB_cosmeticos | 210.00 | 7 | 7 conversões a 30.00 (alvo 39.60), CTR 1.62%: vencedor provisório; faça 3-4 variações e, quando o conjunto somar 15+ conversões, leve para a campanha de escala (+20% a cada 3 dias) |
| **CANDIDATO** | RET_carrinho_video | RET_cosmeticos | 120.00 | 6 | 6 conversões a 20.00, mas CTR 0.80% (precisa passar de 1%) |
| **CANDIDATO** | LAB_rotina-noite_carrossel | LAB_cosmeticos | 70.00 | 2 | bom custo (35.00), mas só 2 conversão(ões) de 5: candidato não ganha mais verba |
| **MANTER** | LAB_ingredientes_img | LAB_cosmeticos | 40.00 | 0 | gastou 40.00 sem conversão, ainda abaixo do limite 79.20 |
| **CEDO** | LAB_antes-depois_video4 | LAB_cosmeticos | 35.00 | 1 | rodando há 48 h (< 72 h): não mexe, está aprendendo |

## 2. Meta × caixa

| Campanha | Gasto | Meta diz | Caixa diz | Receita | Custo real/cliente | Retorno | Cobertura |
|---|---:|---:|---:|---:|---:|---:|---:|
| LAB_cosmeticos | 1090.00 | 16 | 18 | 3320.00 | 60.56 | 3.05x | 89% |
| ESC_cosmeticos | 600.00 | 17 | 15 | 2919.00 | 40.00 | 4.87x | 113% |
| RET_cosmeticos | 120.00 | 6 | 8 | 1646.00 | 15.00 | 13.72x | 75% |
| (vendas sem campanha conhecida) | 0.00 | 0 | 3 | 609.00 | — | — | — |

Fonte de verdade = o seu caixa. Cobertura = quanto das vendas reais o Meta enxergou; use como piso, não como teto: Meta mostrar menos não quer dizer que vendeu menos. Acima de 100% = o Meta contou venda que o caixa não viu (atribuição dupla ou janela longa).

## 3. Para você decidir (nada foi mudado)

- [ ] pausar **LAB_depoimento_video5** — converte, mas caro: 105.00 por conversão, acima de 99.00
- [ ] pausar **LAB_dor-pele-seca_img2** — gastou 95.00 sem nenhuma conversão (limite 79.20)
- [ ] fazer variações de **ESC_pele-seca_video1** — frequência 3.6 > 3 (7 dias): o público já viu demais; faça variações do mesmo ângulo (outro gancho, outro enquadramento), não suba verba
- [ ] fazer variações e preparar a escala de **LAB_dor-pele-seca_video1** — 7 conversões a 30.00 (alvo 39.60), CTR 1.62%: vencedor provisório; faça 3-4 variações e, quando o conjunto somar 15+ conversões, leve para a campanha de escala (+20% a cada 3 dias)

Cada mudança aprovada vai para o diário (`freio.py diario`) e só é olhada de novo depois de 72 h.
