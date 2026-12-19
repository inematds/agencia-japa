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
| S3 | 48 h em tempo real | **reprovado** em 16/12/2026: `ciclos_validos=0.0%` (o mínimo é 95%). Detalhe na seção "S3 — 48 h" |
| S4 | botão PARAR do painel, por HTTPS | `ativas_antes=4 ativas_depois=0 segundos=0.6 painel_mostra_parado=True`; executar sob trava → `BLOQUEADO kill_switch` (cenário `kill-switch`) |
| S5 | isolamento | `token_A_na_conta_B=negado ops_de_outro_cliente=0 banco_trocado=recusado`; painel 403 entre clientes (testes) |
| S6 | backup e restauração | `hash_ledger` idêntico antes e depois (SIM-A `2cd542d8…`, SIM-B `b18735cb…`), `cadeia_auditoria=OK`; sem a chave o arquivo não abre |
| S7 | `kill` do núcleo e do painel, `up -d` | 3 healthy de novo · `duplicadas=0 em_voo_sem_desfecho=0` |
| S8 | reinício da máquina | **não feito**: autorizado pelo Nei em 14/12; espera o S3 passar |
| S9 | núcleo sem saída para a internet | rede `interna` com `Internal=true`; `urlopen(example.com)` → `URLError` |
| S10 | vizinhos intactos | `faltando=0 reinicios_terceiros=0`; `nginx -t` ok; painel só em `127.0.0.1:8710` |
| S11 | nada real chamado | núcleo sem rota de saída (S9); adaptadores só com URL do simulador e `TRAFEGO_PERMITE_REAL` desligado |
| S12 | segredos | `auditar-segredos` → `ocorrencias=0`; histórico git sem endereço de servidor |
| — | memória | núcleo 16 MB, painel 39 MB, simulador 14 MB (limites 256/192/160) |

## S3 — 48 h (14/12 16:21Z a 16/12 16:21Z, v0.1.0 na VPS7): REPROVADO

```
janela=48h ciclos=576 esperados~576 ciclos_validos=0.0% reinicios=0
nucleo healthy · painel healthy · simulador healthy
nucleo 15.86MiB/256MiB · painel 30.87MiB/192MiB · simulador 13.89MiB/160MiB
duplicadas=0 em_voo_sem_desfecho=0
faltando=0 reinicios_terceiros=0
```

Os serviços ficaram de pé, mas nenhum ciclo das 48 h trabalhou: o laço pedia ao simulador para avançar 0,083 h por
ciclo, o simulador só aceita horas inteiras e respondia `HTTP 400`, e o ciclo parava antes de coletar. Por isso
`duplicadas=0` desta janela não prova nada sobre a operação contínua. O defeito é do relógio simulado.

Correção em `trafego/daemon.py` (acumula o tempo e avança de hora em hora), só no repositório: a VPS7 segue com a
versão antiga. Prova local: `testes/unidade/test_daemon.py` roda 576 ciclos do laço contra o simulador, com tempo
acelerado; reprova sem a correção e passa com ela (≥95% válidos). Isso não substitui as 48 h reais, que precisam ser refeitas.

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

## v0.3.0 — criação de campanha pausada (15/12/2026, máquina local)

Só na máquina local: a VPS7 continua na versão anterior.

| Comando | Saída |
|---|---|
| `python3 -m unittest discover -s testes -t .` | `Ran 159 tests … OK` |
| `python3 -m trafego e2e --cenarios criacao --dias 0` | `cenarios=10/10 OK` (completa, timeout, parcial, nasce ativa, reprovado, Parar, duas mãos, teto, sem permissão, caos com 20 quedas: `duplicadas=0 ativas_sem_aprovacao=0`) |
| `python3 -m trafego e2e` | `cenarios=27/27 OK` e `dias=30 … violacoes_de_limite=0 duplicadas=0 hash=9dbaf4ff305597ed` (o mesmo da v0.2.0) |
| `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | `duplicadas=0 violacoes=0 … reservado<=envelope` |
| `python3 testes/caos/mata_no_meio.py --rodadas 50` | `duplicadas=0 em_voo=0` |
| PLAYBOOK do zero numa pasta vazia (passos 1 a 8, com o 6b) | todos os passos com a saída esperada |

## v0.6.0 — vendas, buscas e imagens (16/12/2026, máquina local)

Inclui as versões 0.4.0 e 0.5.0. Na máquina local, contra o simulador.

| Comando | Saída |
|---|---|
| `python3 -m unittest discover -s testes -t .` | `Ran 265 tests … OK` |
| `python3 -m trafego e2e --cenarios conversao --dias 0` | `cenarios=7/7 OK` |
| `python3 -m trafego e2e --cenarios pesquisa --dias 0` | `cenarios=7/7 OK` (as três visões fecham com o gasto da campanha; resposta perdida: 1 negativa, 0 duplicada; gasto da busca cortada a partir do dia seguinte = 0) |
| `python3 -m trafego e2e --cenarios criativo --dias 0` | `cenarios=3/3 OK` |
| `python3 -m trafego e2e` | `cenarios=44/44 OK` e `dias=30 … violacoes_de_limite=0 duplicadas=0 hash=9dbaf4ff305597ed` (o mesmo da v0.2.0) |
| `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | `duplicadas=0 violacoes=0 … reservado<=envelope` |
| `python3 testes/caos/mata_no_meio.py --rodadas 50` | `duplicadas=0 em_voo=0` |

**Testado em 17/12/2026:** `trafego gerar-criativos` com o Codex real: 1 imagem JPEG de 1080×1080 em 33 s, estado `pronto`.

**Não testado:** o caos matando o processo no meio de um ajuste de busca
(a queda entre enviar e conferir é coberta por teste unitário).

### v0.6.0 na VPS7 (17/12/2026)

Backup feito, simulação recriada e versão antiga (v0.1.0) apagada do servidor.

| Conferência | Saída |
|---|---|
| 8 dias simulados adiantados, 2 clientes | `ciclos 64 validos 64` |
| serviços | `nucleo healthy · painel healthy · simulador healthy` |
| painel público | `agencia-japa v0.6.0`, com receita e lucro preenchidos |
| 48 h em tempo real, 2ª medição | **PASSOU** (ver seção abaixo) |

## S3 — 48 h, 2ª medição (17 a 19/12, v0.6.0): PASSOU

Janela 2026-12-17T03:33:42Z a 2026-12-19T03:33Z, medida pelo vigia em 19/12/2026 03:34 UTC.

```
janela=48h ciclos=575 esperados~576 ciclos_validos=99.8% reinicios=0
nucleo healthy · painel healthy · simulador healthy
agencia-japa-nucleo-1 14.01MiB / 256MiB · agencia-japa-painel-1 38.67MiB / 192MiB · agencia-japa-simulador-1 17.68MiB / 160MiB
duplicadas=0 em_voo_sem_desfecho=0
faltando=0 reinicios_terceiros=0
```

## S8 — reinício da máquina (19/12/2026 03:35 UTC): PASSOU, com uma ressalva

`sudo systemctl reboot` depois da medição do S3; o SSH voltou em ~70 s. Medido 1 min depois:

```
up 1 min
nucleo healthy · painel healthy · simulador healthy
duplicadas=0 em_voo_sem_desfecho=0
reiniciou: /inema-motores
faltando=0 reinicios_terceiros=1
https://japa.inema.club/login → 200
```

Ressalva: `reinicios_terceiros=1` é o próprio reboot da máquina (o `inema-motores` reiniciou junto e voltou sozinho,
`faltando=0`); o critério `reinicios_terceiros=0` só faz sentido sem reboot. Nada foi mexido no `inema-motores`.
