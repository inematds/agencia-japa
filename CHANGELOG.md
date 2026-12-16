# CHANGELOG

## v0.6.0 — 16/12/2026
- **Biblioteca de criativos (F3 da simulação completa)**: imagens com versão, aprovação e desempenho. Pedir uma imagem com
  o mesmo nome cria a próxima versão; cada uma mostra gasto, vendas e custo por venda dos anúncios que a usaram (Meta).
- **Só imagem aprovada entra em anúncio**, e a aprovação vale para aqueles bytes: se o arquivo for trocado depois, a
  criação da campanha é recusada antes de qualquer chamada. Imagens que já estavam na pasta entram como "espera aprovação".
- Geração pelo Codex (assinatura), com `trafego gerar-criativos`, na máquina que tem a assinatura. Se falhar, o item fica
  "falta gerar" com o motivo e o resto segue. O Codex roda isolado: só leitura, sem config, sem MCP e sem chaves.
  A geração real por esse comando ainda não foi testada de ponta a ponta.
- Vídeo fica de fora: o contrato do simulador não tem envio de vídeo. e2e com 44 cenários; mesmo hash.
- Correção: com o relógio simulado andando junto do tempo real, todo ciclo do laço falhava (`HTTP 400`), porque o
  simulador só aceita horas inteiras. O laço agora acumula e avança de hora em hora. Teste novo: `test_daemon.py`.

## v0.5.0 — 16/12/2026
- **Google Pesquisa completo (F2 da simulação completa)**, só no simulador. O painel mostra para onde foi o dinheiro: o
  que as pessoas digitaram, cada palavra-chave e cada região, e quanto foi gasto em buscas sem nenhuma venda.
- Sugestões por regra fixa (sem IA), sempre com o clique de uma pessoa, em qualquer nível de autonomia: não aparecer mais
  para uma busca que gastou R$ 30 ou mais em 14 dias sem vender, pausar palavra que gastou o dobro disso sem vender e
  transformar em palavra a busca que vendeu 2 vezes. Recusou: só volta depois de 14 dias. Venceu sem resposta (72 h):
  volta na leitura seguinte.
- Pausar palavra e mudar lance (até 20% por vez, máximo de R$ 5,00) por pedido humano. Nenhum ajuste muda o orçamento.
- Mesmas proteções das outras escritas: Parar, modo, limites aprovados, dado fresco, escritas do dia, leitura antes e
  depois. Sem resposta da plataforma, o sistema lê e nunca reenvia às cegas.
- Contrato do simulador v1.4 (`simulador/contrato/GOOGLE-v1.4.md`, tag `contrato-v1.4`), por autor separado; e2e com 41
  cenários; o hash dos 30 dias continua `9dbaf4ff305597ed`.

## v0.4.0 — 16/12/2026
- **Conversões e receita (F4 da simulação completa)**, só no simulador. O relatório e o painel mostram três números que
  nunca se misturam, nos últimos 7 dias fechados: receita **atribuída** (o que a plataforma diz), receita **confirmada**
  (pedidos pagos na loja, sem devolvidos nem cancelados) e **lucro estimado** (confirmada × margem − gasto). O que não
  foi medido aparece como "—", nunca como zero.
- Loja simulada com venda atrasada, cancelamento e devolução; vendas enviadas uma vez para a Meta (Conversions API) e
  para o Google (conversão offline), sem contar duas vezes mesmo se o envio se repetir.
- **LGPD:** o hash do e-mail só é guardado e enviado quando o comprador consentiu; consentimento retirado apaga o hash.
  O Google nunca recebe e-mail.
- Vigia da página de destino: fora do ar → alerta crítico e proposta de pausar as campanhas ativas, uma vez por queda.
  Avisos quando a plataforma atribui muito mais do que a loja vendeu, ou quando o Pixel parece ter parado.
- Contrato do simulador v1.3 (`simulador/contrato/CONVERSOES-v1.3.md`, tag `contrato-v1.3`), por autor separado; e2e com
  34 cenários; o hash dos 30 dias continua `9dbaf4ff305597ed`.
- Corrigido: valor negativo pequeno saía errado no relatório (−R$ 1,50 aparecia como R$ -2,50); tabelas do painel rolam
  no celular; conversões com vírgula e até 2 casas.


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
