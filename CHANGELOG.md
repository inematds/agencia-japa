# CHANGELOG

## v0.2.0 — 14/12/2026
- `SIMULACAO.md` (guia completo da simulação) e `TORNAR-REAL.md` (passo a passo para as contas reais, com as lacunas
  L1–L3 que faltam no código).
- Usuários de demonstração `admin` e `cliente` com a senha pública `simulacao123`; o painel recusa essa senha quando
  `TRAFEGO_PERMITE_REAL=1` (teste `test_senha_demo_so_na_simulacao`).
- `operacao/demo-local.sh`: a simulação inteira na sua máquina, sem Docker e sem VPS.

## v0.1.0 — 14/12/2026
- Núcleo financeiro determinístico (ledger, limites por hash, exposição no pior caso, idempotência, reconciliação,
  parada geral em camadas, autonomia AL3/sombra/AL4/AL5 com rebaixamento automático).
- Adaptadores Meta (Graph API) e Google Ads (REST), simulador HTTP com 12 cenários de erro e relógio acelerado.
- Juiz com as regras do `meta-ads-com-freio`; pista da IA com validador de propostas e teste de injeção.
- Painel web (admin e cliente), relatório diário, implantação Docker na VPS7 com HTTPS, firewall e backup.
