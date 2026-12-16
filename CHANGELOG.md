# CHANGELOG

## Não lançado
- Correção: com o relógio simulado andando junto do tempo real, todo ciclo do laço falhava (`HTTP 400`), porque o
  simulador só aceita horas inteiras. O laço agora acumula e avança de hora em hora. Teste novo: `test_daemon.py`.

## v0.3.0 — 15/12/2026
- **Criação de campanha pausada (F1 da simulação completa, `PLANO-SIMULACAO-COMPLETA.md`)**, só no simulador:
  a IA escreve `clientes/<id>/criar/<slug>.json` (`trafego ia-campanha`); o código valida (teto por campanha,
  domínio, frases proibidas); aprovação humana por hash; peças criadas com a campanha PAUSADA e referência
  `[ij:ref]` no nome (timeout nunca duplica); falha no meio fica `parcial` e um humano continua; Parar conferido
  antes de cada peça; `criacoes_por_dia` (2); campanha que nasce ativa é pausada na hora com alerta crítico.
- Painel: "Campanhas para criar" (prévia + conta "se ativar"), aprovar, continuar e **pedir para ativar** uma
  campanha pausada (antes não havia como pedir "ativar" pelo painel).
- Contrato do simulador v1.2 (`simulador/contrato/CRIACAO-v1.2.md`, tag `contrato-v1.2`), simulador por autor
  separado; e2e com 27 cenários (C18–C27 de criação); o hash dos 30 dias continua `9dbaf4ff305597ed`.
- Parar agora pausa também campanha ativa que o banco não conhece. Escritas do dia contam os pacotes de criação.
- README PT/EN/ES: seções "Criar campanha (pausada)" e "Próximas fases"; título duplicado EN/ES corrigido.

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
