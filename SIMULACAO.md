# Simulação — guia completo

Tudo o que roda hoje é **simulação**. Meta Ads e Google Ads são dois simuladores que respondem como as APIs
oficiais, com campanhas, gasto e conversões de mentira. Nenhuma conta real é tocada e nenhum centavo é gasto.
O código que decide e executa, porém, é o mesmo que vai falar com as plataformas reais: só muda o endereço e a chave.

## 1. Acesso rápido

| O quê | Onde |
|---|---|
| Painel na VPS7 | https://japa.inema.club |
| Painel na sua máquina | http://127.0.0.1:8710 (depois do `operacao/demo-local.sh`, seção 4) |

| Usuário | Senha | Pode |
|---|---|---|
| `admin` | `simulacao123` | tudo: ver os dois clientes, aprovar, recusar, parar, retomar, mudar a autonomia |
| `cliente` | `simulacao123` | só o cliente SIM-A: ver, parar, ler o relatório |

A senha `simulacao123` é pública de propósito: vale **só na simulação**. Com o modo real ligado
(`TRAFEGO_PERMITE_REAL=1`), o painel recusa qualquer login com ela (teste `test_senha_demo_so_na_simulacao`).

## 2. O que está sendo simulado

```
                 ┌──────────────────────── rede interna, SEM internet ───────────────────────┐
  você ── HTTPS ─┼─► painel (FastAPI) ──pedidos──► núcleo (daemon, a cada 5 min) ──HTTP──► simulador
  (nginx)        │      ver/aprovar/parar          coleta · juiz · limites · execução       /meta  (Graph API)
                 │                                  ledger e auditoria em SQLite             /google (Ads REST)
                 └────────────────────────────────────────────────────────────────────────────┘
```

| Peça | O que faz na simulação |
|---|---|
| Simulador (`simulador/servidor.py`) | imita a Meta Graph API e a Google Ads REST, seguindo o contrato congelado em `simulador/contrato/`. Gera gasto, cliques e conversões por hora, com semente fixa (42): o mesmo começo dá sempre o mesmo resultado |
| Relógio simulado | na VPS anda junto com o relógio real. Nos testes, é adiantado dias em segundos |
| Clientes | **SIM-A** e **SIM-B**, lojas fictícias. Cada uma tem 2 campanhas no Meta (3 anúncios cada) e 2 no Google |
| Limites | já aprovados: teto de R$ 1.500/dia e R$ 40.000/mês por cliente; R$ 800/dia no Meta, R$ 900/dia no Google, R$ 300/dia por campanha; mudança de no máximo 20% por vez, com 72 h entre mudanças |
| Autonomia | os dois clientes começam em **AL4**: o sistema propõe e só executa o que você aprovar |
| Juiz | regras do kit `meta-ads-com-freio`: 72 h sem tocar em anúncio novo, corte por custo por conversão, fadiga, vencedor (+20%) |
| IA | modo `simulado`: lê respostas prontas em `ia/respostas_simuladas/`. Não chama modelo nenhum |
| Chaves | `SIMTOKEN-SIM-A` e `SIMTOKEN-SIM-B`. Chave real em cliente simulado é recusada (`token_real_em_modo_simulado`) |

## 3. Roteiro para testar no painel (10 minutos)

1. Entre como `admin`. A tela inicial mostra os dois clientes, o modo de cada um, as campanhas ativas e as
   operações por estado.
2. **Aprovações.** Abra o SIM-A. Se o juiz achou algo (pausar anúncio caro, aumentar o vencedor), a proposta aparece
   com o código da operação, o valor antes e depois e a validade de 30 min. Aprove ou recuse. Em até 5 minutos o
   núcleo executa, lê de volta no simulador e marca `confirmada`.
3. **Parar.** Aperte "Parar" no SIM-A. A trava entra na hora: nenhuma escrita sai. Em até 2 s o núcleo pausa todas
   as campanhas. Na VPS7 isso foi medido: de 4 ativas para 0 em 0,6 s.
4. **Retomar.** Digite exatamente `RETOMAR SIM-A`. As campanhas continuam pausadas: reativar vira proposta e passa
   por aprovação.
5. **Autonomia.** Troque para SOMBRA (registra o que faria, sem executar) ou AL5 (executa sozinho pausar e reduzir).
   Subir de nível exige digitar o nível e o cliente; descer acontece sozinho quando algo falha.
6. **Relatório.** "Relatório" mostra o dia em markdown, com a marca SIMULADO.
7. **Operação.** Em `/operacao`: pulso do núcleo, cadeia de auditoria (hash), alertas.
8. Saia e entre como `cliente`: só o SIM-A aparece. Tentar abrir `/clientes/SIM-B` dá 403.
9. **Criar uma campanha (v0.3.0; por enquanto só na simulação local).** No SIM-A, bloco "Campanhas para criar": há dois arquivos de exemplo
   (`serum-meta` e `pesquisa-google`). Clique em "Preparar para aprovar", abra "Ver o que será criado" (anúncios,
   público ou palavras-chave, link e a conta "se ativar, o pior caso do dia fica em R$ X de R$ Y") e aprove.
   No próximo ciclo a campanha aparece na tabela **pausada**. Para ligar, "pedir para ativar" e aprove o pedido em
   "Esperando sua decisão". Para a IA escrever uma campanha nova:
   `python3 -m trafego ia-campanha --cliente SIM-A --plataforma google --slug minha-campanha`.

10. **Receita e lucro (v0.4.0).** No SIM-A, o bloco "Receita e lucro: últimos 7 dias fechados" mostra a receita que a
   plataforma diz, a receita que a loja confirmou, o lucro estimado e se a página de venda está no ar. "Ver por
   campanha" abre a conta de cada uma. Os mesmos números estão no relatório. O que ainda
   não foi lido aparece como "—".

11. **Pesquisa no Google (v0.5.0).** Aparece depois que uma campanha de Pesquisa criada pelo sistema está ligada (passo 9,
   `pesquisa-google`) e já gastou. Abra "O que as pessoas digitaram": as buscas sem venda vêm marcadas. Quando uma passa
   de R$ 30 sem vender, surge o cartão "Não aparecer mais para…", com Aprovar e Recusar.

12. **Criativos (v0.6.0).** No SIM-A, "Criativos": a imagem de exemplo já vem aprovada. Em "Pedir uma imagem nova", descreva
   a cena; ela fica "falta gerar" até alguém rodar, na máquina com a assinatura do Codex e os mesmos dados,
   `python3 -m trafego gerar-criativos --cliente SIM-A`. Depois é só aprovar. O painel da VPS anota o pedido, mas não gera.

## 4. Rodar a simulação na sua máquina (sem Docker, sem VPS)

```bash
git clone https://github.com/inematds/agencia-japa && cd agencia-japa
pip install fastapi uvicorn jinja2 python-multipart
operacao/demo-local.sh            # sobe simulador + núcleo + painel; Ctrl+C para tudo
# painel: http://127.0.0.1:8710   admin / simulacao123
operacao/demo-local.sh --zerar    # começa do zero
```

Os dados ficam em `./demo/`, fora do git. O ciclo do núcleo roda a cada 60 s (`INTERVALO_S=10` acelera). Os logs
ficam em `demo/logs/`.

## 5. Rodar numa VPS (Docker, como a VPS7)

```bash
cp operacao/alvo.env.exemplo operacao/alvo.env    # VPS_ALVO=usuario@ip  VPS_CHAVE=~/.ssh/chave  DOMINIO=...
operacao/instalar.sh --primeira                   # envia o código, constrói, semeia SIM-A/SIM-B, cria os usuários
operacao/instalar.sh                              # atualizações seguintes
```

São 3 contêineres: simulador 160 MB, núcleo 256 MB e painel 192 MB. Todos rodam só leitura, sem privilégio, com
usuário 10001. Só o painel publica porta, e só em `127.0.0.1:8710`; o nginx do host faz o HTTPS
(`operacao/nginx/agencia-japa.conf` + certbot). O núcleo e o simulador ficam numa rede sem internet.
O backup diário vai criptografado (`agencia-japa-backup.timer`).

## 6. Comandos úteis

```bash
# dentro do contêiner na VPS: docker compose -p agencia-japa exec nucleo python3 -m trafego <comando>
# na sua máquina (com as variáveis do demo-local): python3 -m trafego <comando>
estado    --cliente SIM-A          # modo, trava, campanhas ativas, operações por estado
juiz      --cliente SIM-A          # vereditos do juiz agora
relatorio --cliente SIM-A          # relatório do dia
parar     --cliente SIM-A --por admin
retomar   --cliente SIM-A --por admin --confirmacao "RETOMAR SIM-A"
saude --janela 48h                 # ciclos válidos, reinícios
conferir-fila                      # duplicadas=0 em_voo_sem_desfecho=0
```

Criar usuário: `printf 'senha-com-12+\n' | python3 -m painel.usuarios add <nome> --papel admin` (ou `cliente:SIM-A`).

Pesquisa no Google (v0.5.0):

```bash
pesquisa --cliente SIM-A --visao termo --ler     # buscas, do maior gasto ao menor (também: palavra, regiao)
ajustes  --cliente SIM-A                         # sugestões e o estado de cada uma
aprovar-ajuste --cliente SIM-A --ajuste 1 --hash <código> --usuario admin
```

## 7. Provocar falhas (cenários do simulador)

O simulador aceita cenários armados por `POST /__cenario` (só pela rede interna). Os 44 cenários do e2e rodam
todos de uma vez, num mundo próprio, sem mexer na simulação que está no ar:

```bash
python3 -m trafego e2e --dias 30 --cenarios todos --semente 42
```

| Cenário | O que o sistema tem de fazer |
|---|---|
| token-expirado | descer para AL3 sozinho e avisar |
| anuncio-rejeitado | não insistir em ativar |
| conversao-atrasada | não pausar anúncio que converteu depois |
| estouro-diario | travar quando o gasto passa do fator (1,75 Meta, 2,0 Google) |
| limite-frequencia, erro-500, paginacao | repetir a leitura com espera; nunca repetir uma escrita |
| timeout-pos-escrita | marcar `incerta`, ler a plataforma e só então decidir |
| deriva | alguém mexeu por fora no Gerenciador: congelar a entidade |
| dados-velhos, gasto-diminuiu | não decidir com dado velho ou incoerente |
| pausa-lenta | medir o gasto residual depois da pausa |
| isolamento | o cliente A nunca lê nem escreve no B |
| injecao-ia | texto malicioso nos dados não vira ação |
| conversao-receita, conversao-dedup | separar atribuída, confirmada e lucro; enviar cada venda uma vez |
| conversao-pagina-fora | alerta crítico e uma proposta de pausar por queda |
| conversao-atribuicao-inflada, conversao-pixel-parado | avisar que a plataforma não bate com a loja |
| conversao-pedidos-fora, conversao-devolucao | seguir operando sem a loja; tirar a venda devolvida da receita |
| pesquisa-termos, pesquisa-gasto-pequeno | sugerir cortar a busca cara que não vende; calar quando há pouco dado |
| pesquisa-negativa, pesquisa-timeout | aplicar uma vez só, conferir, e a busca parar de gastar no dia seguinte |
| pesquisa-parar, pesquisa-sem-termos | Parar bloqueia o ajuste; relatório de buscas fora do ar não derruba a coleta |
| pesquisa-palavra-lance | pausar palavra e mudar lance dentro do limite |
| criativo-fluxo, criativo-trocado | só imagem aprovada e igual à que foi vista entra em anúncio |
| criativo-falta-gerar | gerador fora do ar não trava o resto |
| kill-switch, aprovacao-tipada, shadow, concorrencia | parar, aprovar e executar uma vez só, mesmo com várias mãos |

## 8. O que a simulação prova e o que ela não prova

Prova, medido na VPS7 (detalhes em `VALIDACAO.md`):
- 17/17 cenários de falha (e, na máquina local, os 10 de criação de campanha da v0.3.0: 27/27);
- 30 dias acelerados com 2 clientes: nenhum limite furado, nenhuma operação duplicada, mesmo hash da máquina local;
- parada pelo painel, backup e restauração, queda no meio, isolamento, núcleo sem internet;
- **ainda não provado:** 48 h de operação contínua. A medição de 14 a 16/12/2026 foi reprovada (nenhum ciclo válido, por um
  erro no relógio da simulação); a correção está feita e a medição precisa ser repetida.

Não prova:
- que as APIs reais respondem igual ao simulador. O simulador saiu da documentação pública. O primeiro passo com
  chave real é gravar respostas reais e comparar (`TORNAR-REAL.md`, passo 3);
- quanto as plataformas atrasam para mostrar o gasto, nem o estouro real do orçamento diário;
- que a Meta e o Google aceitam e casam as vendas enviadas (no simulador elas só são contadas);
- que cortar uma busca melhora as vendas: no simulador o corte só muda onde o gasto aparece;
- lucro de verdade: ele usa uma margem informada à mão, sem imposto, frete nem custo fixo;
- resultado de negócio: os números da simulação são inventados.

## 9. Zerar a simulação

- **Na sua máquina:** `operacao/demo-local.sh --zerar`.
- **Na VPS:** apague `/opt/agencia-japa/{dados,clientes}` e rode `operacao/instalar.sh --primeira` de novo.
  Antes, faça o backup (`operacao/backup.sh`).
