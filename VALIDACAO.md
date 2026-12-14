# Validação — marco S (simulação na VPS7), 14/12/2026

Tudo abaixo foi provado **contra o simulador**, não contra Meta/Google reais. O que só a plataforma real prova está em
[`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md). Saídas copiadas dos comandos.

## Local (máquina de desenvolvimento)

| Prova | Comando | Saída |
|---|---|---|
| Unidade + painel + freio + simulador | `python3 -m unittest discover -s testes -t .` | `OK` (24 núcleo + 2 recuperação + 29 freio + 8 painel + 42 simulador) |
| Carga: 8 processos, 200 operações, envelope disputado | `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | `confirmada=122 falhou=78 duplicadas=0 violacoes=0 reservado=4088000 envelope=4100000` |
| Caos: SIGKILL no meio do ciclo, 50 rodadas | `python3 testes/caos/mata_no_meio.py --rodadas 50` | `mortos_no_meio=12 duplicadas=0 em_voo=0` |
| 17 cenários | `python3 -m trafego e2e --dias 0 --cenarios todos` | `cenarios=17/17 OK` |
| 30 dias, 2 clientes, duas execuções | `python3 -m trafego e2e --dias 30 --cenarios nenhum --semente 42` | `operacoes=11 confirmada=11 violacoes_de_limite=0 duplicadas=0 hash=9dbaf4ff305597ed` (igual nas duas) |
| Conteúdo com fonte | `python3 -m trafego onboarding --cliente SIM-A` | `fatos_sem_fonte=0` (31 fatos, 34 hipóteses marcadas) |

## Na VPS7 (`https://japa.inema.club`)

| # | Prova | Saída |
|---|---|---|
| S1 | serviços | `nucleo healthy · painel healthy · simulador healthy` |
| S2 | e2e completo dentro do contêiner `nucleo` | `cenarios=17/17 OK` · `dias=30 operacoes=11 violacoes_de_limite=0 duplicadas=0 hash=9dbaf4ff305597ed` (mesmo hash do local) |
| S3 | 48 h em tempo real | **em andamento** desde 2026-12-14T16:21:00Z (recomeçou com a versão aprovada pela auditoria); o vigia `continua` mede e grava aqui |
| S4 | botão PARAR do painel, por HTTPS | `ativas_antes=4 ativas_depois=0 segundos=0.6 painel_mostra_parado=True`; executar sob trava → `BLOQUEADO kill_switch` (cenário `kill-switch`) |
| S5 | isolamento | `token_A_na_conta_B=negado ops_de_outro_cliente=0 banco_trocado=recusado`; painel 403 entre clientes (testes) |
| S6 | backup e restauração | `hash_ledger` idêntico antes e depois (SIM-A `2cd542d8…`, SIM-B `b18735cb…`), `cadeia_auditoria=OK`; sem a chave o arquivo não abre |
| S7 | `kill` do núcleo e do painel, `up -d` | 3 healthy de novo · `duplicadas=0 em_voo_sem_desfecho=0` |
| S8 | reinício da máquina | **não validado**: aguarda autorização do Nei |
| S9 | núcleo sem saída para a internet | rede `interna` com `Internal=true`; `urlopen(example.com)` → `URLError` |
| S10 | vizinhos intactos | `faltando=0 reinicios_terceiros=0`; `nginx -t` ok; painel só em `127.0.0.1:8710` |
| S11 | nada real chamado | núcleo sem rota de saída (S9); adaptadores só com URL do simulador e `TRAFEGO_PERMITE_REAL` desligado |
| S12 | segredos | `auditar-segredos` → `ocorrencias=0`; histórico git sem endereço de servidor |
| — | memória | núcleo 16 MB, painel 39 MB, simulador 14 MB (limites 256/192/160) |

## Falhas achadas durante a validação (corrigidas)
Ver `FALHAS.md`: exposição ignorava a própria operação; cópia de banco sem WAL; portão de dados velhos com relógio no
primeiro dia e com anúncio ativo em campanha pausada; integridade abrindo banco restaurado para escrita.

## Auditoria independente (S14)
- Revisão completa (revisor novo, lista fixa do PLANO §9): **reprovada, 6/10**, 6 defeitos (escrita depois da parada;
  pedido de parar apagado sem confirmar; 5xx na escrita sem reconciliar; tetos mensal/plataforma não freavam gasto em
  curso; aumento automático possível; IA no mesmo contexto dos segredos).
- Conferência 1: 5 de 6 corrigidos, **7/10** (IA ainda carregava MCP/plugins).
- Conferência 2: **aprovada, 9/10**, isolamento da IA provado por execução (`tools=[]`, `mcp_servers=[]`).
- Registro: `~/projetos/wifi/revisor-falhas.md`. `/claudex:review` (Codex) não rodou: Codex sem resposta neste dia.
