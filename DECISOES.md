# DECISÕES

| Data | Decisão | Por quê |
|---|---|---|
| 16/12/2026 | Codex de imagem roda isolado (só leitura, sem config, sem MCP, sem chaves), e não com o atalho sem sandbox do script de banner | o texto do pedido pode vir do cliente pelo painel; sem isolamento, um texto malicioso teria a máquina inteira |
| 16/12/2026 | Aprovação de imagem vale para os bytes (sha256) | trocar o arquivo depois do clique não pode colocar outra imagem no ar |
| 16/12/2026 | Contrato v1.4 (F2, Google Pesquisa completo: `simulador/contrato/GOOGLE-v1.4.md`, tag `contrato-v1.4`): termos de pesquisa, métricas por palavra e região, pausar palavra e mudar lance; as visões novas só repartem o total da campanha; simulador por agente novo | o operador precisa ver onde o dinheiro vai e cortar termo que não vende; repartir mantém o hash; mesma regra de autores separados |
| 15/12/2026 | Contrato v1.3 (F4, conversões: `simulador/contrato/CONVERSOES-v1.3.md`, tag `contrato-v1.3`): a loja simulada é a verdade da receita; a plataforma reporta com atribuição própria (Meta ≈ 1,15×); simulador por agente Sonnet novo | relatório precisa separar receita atribuída × confirmada × lucro (PROMPT §19); mesma regra de autores separados e de compatibilidade do hash |
| 15/12/2026 | Contrato v1.2 (criação de campanhas, `simulador/contrato/CRIACAO-v1.2.md`, tag `contrato-v1.2`): simulador escrito por agente Sonnet novo, adaptadores e executor pelo Opus | mantém a regra de 14/12 (quem escreve o simulador não escreve o adaptador); regra de compatibilidade: e2e antigo com o mesmo hash |
| 15/12/2026 | Criação de campanha por código sai do "fora" e vira a fase F1 (sempre pausada, sempre humano, só simulador), dentro do plano de simulação completa `PLANO-SIMULACAO-COMPLETA.md` | Nei: "planeje a criação de campanha pausada, no simulador" e "se for fazer tudo o que precisaríamos na simulação completa". Exige contrato v1.2 do simulador (linha própria ao implementar) |
| 14/12/2026 | VPS7 (1 vCPU, 1,9 GB + 2 GB swap) no lugar da VPS6 | Nei: "vc pode usar a vps7 para testar". Orçamento de memória do compose cortado para ~610 MB; pista da IA fica na máquina local |
| 14/12/2026 | Domínio japa.inema.club, registro A direto (sem proxy da Cloudflare), HTTPS por certbot | Nei pediu o subdomínio; certificado no próprio host |
| 14/12/2026 | Aprovações só no painel por ora | Nei: "aprovacoes pro hora no painel"; Telegram fica validado só no simulador |
| 13/12/2026 | Meta e Google 100% simulados até as chaves | Nei: "simule tudo depois de operacional eu atualizo as chaves" |
| 13/12/2026 | SQLite por cliente (WAL), sem Postgres/Redis/React | isolamento por arquivo, backup trivial, cabe na VPS; gatilho de troca: >10 clientes ou contenção medida |
| 13/12/2026 | HTTP direto (Graph API e REST do Google Ads) em vez dos SDKs | o mesmo código do adaptador fala com o simulador e com o real |
| 14/12/2026 | Simulador escrito por agente Claude Sonnet novo (Codex sem resposta, ver LIMITES); adaptadores pelo Claude Opus, a partir do mesmo contrato | quem escreve o adaptador não escreve o simulador (senão os dois erram igual) |
| 13/12/2026 | Juiz = `freio.py` do kit meta-ads-com-freio sem alteração (29 testes) | único ativo já testado do ecossistema |
| 14/12/2026 | Painel não guarda token: grava a trava na hora e deixa pedido; o núcleo pausa em ≤ 2 s | separação de credenciais; a trava sozinha já bloqueia toda escrita |
| 14/12/2026 | Exposição no pior caso conta operações pendentes pelo alvo; aumento pendente reserva o envelope | duas mãos não reservam acima do teto (provado em `testes/carga/duas_maos.py`) |
| 14/12/2026 | Contrato v1.1: adendo com formato de IDs, forma do /__estado e semântica do estouro (tag contrato-v1.1) | expectativas passadas ao autor do simulador viraram contrato escrito |
