# INEMA Traffic AI — agência de tráfego pago com freio

[![INEMA Traffic AI](guia/assets/banner.jpg)](https://inematds.github.io/agencia-japa/guia/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

## O que é

**Você instala, no seu computador ou num servidor alugado, uma agência que cuida dos seus anúncios no Meta e no Google, e nenhum real a mais sai sem o seu sim.** O kit traz três coisas:

- o motor: coleta os números a cada 5 minutos, julga cada anúncio com regras fixas e propõe a mudança;
- o painel: você vê os clientes, aprova ou recusa cada proposta e para tudo com um botão;
- o simulador: um Meta e um Google de mentira, para testar tudo sem gastar nada.

Hoje ele roda só em simulação. Ligar nas contas reais é um passo seu, com as suas chaves, e começa só lendo.

## 📖 Guia de uso

Guia completo (landing + passo a passo): **https://inematds.github.io/agencia-japa/guia/** · Construir do zero: [PLAYBOOK.md](PLAYBOOK.md)

Não programa? O guia basta: ele traz o pedido pronto para colar na sua IA. Daqui para baixo é a parte técnica.

---


Sistema que cuida de anúncios no **Meta Ads** e no **Google Ads** para vários clientes: coleta os números, julga
cada anúncio com regra fixa, propõe pausar ou mexer no orçamento, pede sua aprovação no painel e só então executa,
sempre dentro de limites que você aprovou. A IA sugere; **quem mexe no dinheiro é código determinístico**.

> **Estado atual (v0.6.0): em construção, só em SIMULAÇÃO.** Meta e Google são simuladores que imitam as APIs oficiais.
> Nenhuma conta real foi tocada. A prova de 48 h seguidas na VPS **reprovou** (14 a 16/12/2026): um erro no relógio da
> simulação impediu todas as leituras. Está corrigido no código e precisa ser refeita ([`VALIDACAO.md`](VALIDACAO.md)). O que falta provar com as chaves reais está em
> [`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md).

## Testar agora (simulação)

| Onde | Endereço | Usuário / senha |
|---|---|---|
| VPS de teste (versão anterior, números parados até a próxima atualização) | https://japa.inema.club | `admin` / `simulacao123` (tudo) · `cliente` / `simulacao123` (só o SIM-A) |
| Sua máquina | `operacao/demo-local.sh` → http://127.0.0.1:8710 | os mesmos |

Na sua máquina, antes: `git clone https://github.com/inematds/agencia-japa && cd agencia-japa` e
`pip install fastapi uvicorn jinja2 python-multipart`.

A senha `simulacao123` vale só na simulação: com o modo real ligado, o painel recusa o login com ela.

- **[`SIMULACAO.md`](SIMULACAO.md)**: guia completo da simulação, com o que é simulado, um roteiro de teste no
  painel, como rodar na sua máquina ou numa VPS, os cenários de falha e o que a simulação prova e o que não prova.
- **[`TORNAR-REAL.md`](TORNAR-REAL.md)**: como passar para as contas reais do Meta e do Google, passo a passo.
  Mostra as credenciais, o cliente real, a fase só de leitura em sombra, a escrita com aprovação e as lacunas que
  ainda faltam no código.

## O que ele faz

| Motor | O que faz | Onde |
|---|---|---|
| Inteligência | diagnóstico, estratégia e criativos como arquivos para aprovação; fato com fonte, hipótese marcada | `trafego/ia.py`, `clientes/<id>/conteudo/` |
| Execução | adaptadores Meta (Graph API) e Google (REST) — o mesmo código fala com o simulador e com o real | `trafego/adaptadores/` |
| Otimização | juiz com as regras do kit `meta-ads-com-freio` (72 h sem tocar, corte por custo, fadiga, vencedor) | `trafego/juiz.py`, `trafego/freio.py` |
| Controle financeiro | limites aprovados por hash, exposição no pior caso, nunca enviar a mesma operação duas vezes, reconciliação lendo a plataforma, parada geral | `trafego/limites.py`, `trafego/executor.py`, `trafego/controle.py` |
| Criação de campanha | a IA escreve a campanha num arquivo; o código confere; você aprova; ela nasce **pausada** no Meta ou no Google | `trafego/criacao.py`, `clientes/<id>/criar/` |
| Vendas e receita | pedidos da loja, receita atribuída × confirmada × lucro estimado, página de venda vigiada, venda enviada uma vez só | `trafego/conversoes.py` |
| Pesquisa no Google | o que as pessoas digitaram, palavras, regiões; sugere cortar a busca que gasta e não vende | `trafego/pesquisa.py` |
| Criativos | imagens com versão, aprovação e resultado; só a aprovada entra em anúncio | `trafego/criativos.py` |
| Painel | ver, aprovar, criar, pedir para ativar, parar, retomar, mudar autonomia; papéis admin e cliente | `painel/` |

Os 4 verbos de escrita: **pausar, reduzir orçamento, aumentar até 20%, ativar**. Desde a v0.3.0 há um quinto
caminho, separado: **criar campanha**, sempre com o seu clique e sempre pausada (seção abaixo).

## Criar campanha (pausada), só no simulador

Até aqui o sistema só cuidava de campanhas que já existiam. Agora ele também **cria**, com duas aprovações suas.
Funciona na simulação do seu computador (`operacao/demo-local.sh`); o painel de teste online ainda está numa versão anterior.


1. **A IA escreve a campanha num arquivo** (`clientes/<id>/criar/<nome>.json`): orçamento por dia, público ou
   palavras-chave, região, anúncios e o link. Ela usa a estratégia e os criativos do cliente. Você também pode
   escrever o arquivo à mão.
2. **O código confere, sem IA**: orçamento dentro do teto por campanha, link só no domínio do cliente, nenhuma frase
   proibida pela política de anúncios ("cura", "garantido", "antes e depois"…), tamanhos de título e texto.
   Se algo estiver errado, o painel mostra o que corrigir e não deixa seguir.
3. **Você aprova no painel** (bloco "Campanhas para criar"). Antes de aprovar, você vê os anúncios, o público e a
   conta: "se ativar, o pior caso do dia fica em R$ X de R$ Y".
4. **Ela é criada PAUSADA**: campanha, conjunto (Meta) ou grupo e palavras-chave (Google) e anúncios. A campanha é
   o interruptor geral; desligada, nada gasta. Se a plataforma devolver a campanha ligada, o sistema desliga na
   hora e manda um alerta crítico.
5. **Para ligar, segundo clique**: na tabela de campanhas, "pedir para ativar". O pedido passa pelo teto do dia e
   da plataforma e espera o seu "Aprovar", como qualquer aumento de gasto.

O que protege a criação:

- **Nunca duplica.** Cada peça leva uma referência no nome (`[ij:3f9a1c20]`). Se a plataforma não responder, o
  sistema lê a conta antes de tentar de novo e reaproveita o que já existe.
- **Falha no meio não liga nada.** O pedido fica "parcial", tudo pausado, e o botão "Continuar criação" termina
  sem repetir peças.
- **O botão Parar vale também aqui**: ele é conferido antes de cada peça.
- **No máximo 2 criações por dia por cliente** (`criacoes_por_dia` no `limites.json`), e cada uma conta como uma
  escrita do dia.
- **Credencial sem permissão** de criação: o pedido para e a autonomia do cliente cai para AL3.

Provado no simulador (10 cenários, `python3 -m trafego e2e --cenarios criacao`): criação completa nas duas
plataformas, resposta perdida sem duplicar, falha no meio e retomada, campanha que nasce ligada, anúncio
reprovado na revisão, Parar antes e no meio, dois executores ao mesmo tempo, teto, falta de permissão e 20 quedas
do processo no meio da criação, com 0 duplicadas e 0 campanhas ligadas sem aprovação.

**O que o simulador não prova:** a revisão real dos anúncios pela Meta e pelo Google, o envio real de imagem e
vídeo, a Página do Facebook e o Instagram ligados, o Pixel real, as categorias especiais (crédito, emprego, moradia)
e o orçamento mínimo de cada plataforma. No real, a criação só entra depois do Passo 4 do `TORNAR-REAL.md`.

## Vendas, buscas e imagens (v0.4.0 a v0.6.0), só no simulador

Também na simulação do seu computador, na página de cada cliente.

**Vendas e receita.** A plataforma conta as vendas do jeito dela, e o número nem sempre bate com o caixa. O painel e o
relatório mostram três números dos últimos 7 dias fechados, no total e por campanha:

| Número | O que é |
|---|---|
| Receita atribuída | o que o Meta ou o Google diz que vendeu |
| Receita confirmada | os pedidos pagos na loja, sem devolvidos nem cancelados |
| Lucro estimado | confirmada × a margem do cliente (`margem_pct` no `cliente.json`) − gasto com anúncio |

- O que não foi lido aparece como "—", nunca como zero.
- Cada venda é enviada uma vez só para a plataforma de origem. O e-mail vai embaralhado, e só se o comprador consentiu;
  o Google nunca recebe e-mail.
- Página de venda fora do ar: alerta crítico e proposta de pausar as campanhas ativas.

**Pesquisa no Google.** Nas campanhas de Pesquisa criadas pelo sistema, o painel mostra o que as pessoas digitaram antes
de clicar, o gasto por palavra e por região, e quanto foi para buscas sem venda. Regras fixas, sem IA, sugerem; você decide:

- busca com R$ 30 ou mais em 14 dias, 5 cliques ou mais e nenhuma venda → "Não aparecer mais para…";
- palavra com R$ 60 ou mais e nenhuma venda → pausar (nunca a última palavra ativa);
- busca que vendeu 2 vezes → vira palavra própria.

Nenhum ajuste muda o orçamento, e todos esperam o seu clique, até em AL5.

**Criativos.** Cada imagem tem versão, aprovação, gasto, vendas e custo por venda dos anúncios do Meta que a usaram. Só
entra em anúncio a imagem aprovada; trocar o arquivo depois derruba a aprovação. A imagem nova é pedida no painel e
gerada com `python3 -m trafego gerar-criativos --cliente <id>`, na máquina que tem a assinatura do Codex. Essa geração
ainda não foi testada de ponta a ponta. Se falhar, o item fica "falta gerar" e o resto segue.

Provado no simulador: 7 cenários de vendas, 7 de buscas e 3 de imagens
(`python3 -m trafego e2e --cenarios conversao`, `pesquisa` ou `criativo`).

**O que o simulador não prova:** que a Meta e o Google aceitam e casam as vendas enviadas; que cortar uma busca aumenta as
vendas; lucro de verdade (não desconta imposto, frete nem custo fixo). Vídeo em anúncio está fora. A loja real ainda
precisa de um adaptador (lacuna L4 do `TORNAR-REAL.md`).

## Níveis de autonomia

| Nível | O que acontece |
|---|---|
| AL3 | só observa; nada é executado (rebaixamento automático em credencial vencida ou permissão perdida) |
| SOMBRA | propõe e registra o que teria feito; avalia depois se teria acertado; nada é executado |
| AL4 | executa só o que um humano aprovou no painel (código da operação, validade de 30 min, uso único) |
| AL5 | executa sozinho os verbos que o `limites.json` marca como `al5` (ex.: pausar, reduzir); o resto continua AL4 |

Subir de nível: só um humano, no painel, digitando o nível e o cliente. Descer: automático.

## O processo, do início ao fim

🧠 sessão com o Nei · ⚙️ script/timer · 🤖 `claude -p`

| # | Passo | Comando | Quem |
|---|---|---|---|
| 1 | Testes locais (unidade, painel, freio) | `python3 -m unittest discover -s testes -t . -v` | ⚙️ |
| 2 | Carga: várias mãos disputando o mesmo envelope | `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | ⚙️ |
| 3 | Ponta a ponta acelerado (44 cenários + 30 dias, 2 clientes) | `python3 -m trafego e2e --dias 30 --cenarios todos --semente 42` | ⚙️ |
| 3b | Rodar a simulação na sua máquina (sem Docker) | `operacao/demo-local.sh` | ⚙️ |
| 4 | Implantar na VPS (primeira vez semeia clientes simulados e usuários) | `operacao/instalar.sh --primeira` | 🧠 |
| 5 | Atualizar a VPS | `operacao/instalar.sh` | 🧠 |
| 6 | Operação contínua: coleta, juiz, execução das aprovadas a cada 5 min | serviço `nucleo` do compose (`trafego daemon`) | ⚙️ |
| 7 | Aprovar ou recusar propostas, parar, retomar | painel `https://japa.inema.club` | 🧠 |
| 8 | Backup criptografado diário (14 dias) | timer `agencia-japa-backup.timer` → `operacao/backup.sh` | ⚙️ |
| 9 | Conferir saúde | `docker compose -p agencia-japa exec nucleo python3 -m trafego saude --janela 48h` | ⚙️ |
| 10 | Diagnóstico/estratégia/criativos de um cliente (pela assinatura, nunca API) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia --cliente <id>` | 🤖 |
| 10b | A IA escreve uma campanha para aprovar (nada é criado sem o seu clique) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia-campanha --cliente <id> --plataforma meta --slug <nome>` | 🤖 |
| 10c | Aprovar a criação e depois pedir para ativar | painel, blocos "Campanhas para criar" e "Campanhas" | 🧠 |
| 10d | Gerar as imagens pedidas no painel (máquina com a assinatura do Codex) | `python3 -m trafego gerar-criativos --cliente <id>` | 🤖 |
| 10e | Aprovar imagens e cortes de busca | painel, blocos "Criativos" e "Pesquisa no Google" | 🧠 |
| 11 | Trocar uma plataforma para real (depois das chaves e da autorização; roteiro em `TORNAR-REAL.md`) | `operacao/modo.sh real meta <cliente> --por <nome>` | 🧠 |

## Linha de comando

```
python3 -m trafego estado --cliente SIM-A           # modo, trava, campanhas ativas, operações por estado
python3 -m trafego juiz --cliente SIM-A             # vereditos do juiz
python3 -m trafego relatorio --cliente SIM-A        # relatório diário (marca SIMULADO)
python3 -m trafego parar --cliente SIM-A --por nei  # trava + pausa todas as campanhas
python3 -m trafego retomar --cliente SIM-A --por nei --confirmacao "RETOMAR SIM-A"
python3 -m trafego limites --cliente SIM-A --conferir
python3 -m trafego pendencias-reais > VALIDAR-COM-CHAVES.md
python3 -m trafego ia-campanha --cliente SIM-A --plataforma google --slug teste   # IA escreve criar/teste.json
python3 -m trafego criar --cliente SIM-A --spec serum-meta    # confere e prepara para aprovar
python3 -m trafego criacoes --cliente SIM-A                   # lista com estado e código (hash)
python3 -m trafego aprovar-criacao --cliente SIM-A --criacao 1 --hash <código> --usuario nei
python3 -m trafego continuar-criacao --cliente SIM-A --criacao 1 --usuario nei   # depois de um 'parcial'
python3 -m trafego pesquisa --cliente SIM-A --visao termo     # gasto por busca (ou: palavra, regiao)
python3 -m trafego ajustes --cliente SIM-A                    # cortes e mudanças sugeridos, com o código
python3 -m trafego aprovar-ajuste --cliente SIM-A --ajuste 1 --hash <código> --usuario nei
python3 -m trafego criativos --cliente SIM-A                  # imagens, versões e resultado
```

Códigos de saída: 0 ok · 2 entrada · 3 bloqueado por regra · 4 parada geral · 5 modo (sombra/AL3) · 6 aprovação recusada.

## Implantação

- Docker Compose com 3 serviços (`simulador`, `nucleo`, `painel`), limites de memória (160/256/192 MB),
  contêineres sem privilégio e só leitura. Só o painel publica porta, e só em `127.0.0.1`.
- Em simulação, núcleo e simulador ficam numa rede **sem saída para a internet**: chamar a API real por engano é
  impossível por construção.
- nginx do host com HTTPS (certbot), firewall com 22/80/443, backup diário criptografado.

## Próximas fases (tudo no simulador primeiro)

O Nei aprovou em 15/12/2026 construir o sistema completo, **sempre primeiro no simulador**, com contas falsas e dinheiro de mentira. O plano completo está em
[`PLANO-SIMULACAO-COMPLETA.md`](PLANO-SIMULACAO-COMPLETA.md).

| Fase | O que você ganha | Situação |
|---|---|---|
| F1 | A IA monta a campanha (orçamento, público, anúncios, palavras-chave); você aprova; ela é criada **pausada** no Meta e no Google; depois você pede "ativar" no painel | **feita (v0.3.0)** |
| F4 | Vendas e receita: pedidos da loja, página de venda vigiada, atribuída × confirmada × lucro | **feita (v0.4.0)** |
| F2 | Google completo: palavras-chave, negativas, buscas, região e lances | **feita (v0.5.0)** |
| F3 | Imagens dos anúncios: biblioteca com versões, aprovação e resultado (vídeo ficou de fora) | **feita (v0.6.0)**; falta testar a geração real |
| F5 | Otimização ampla: passar verba entre campanhas, teste A/B, desfazer o que piorou | planejada |
| F6 | Painel e portal completos: cadastro de cliente, onboarding por formulário, filtros, relatório semanal e mensal em PDF | planejada |
| F7 | Inteligência de mercado: concorrentes e biblioteca de anúncios, com fonte e data | planejada |
| F8 | Documentação completa, credenciais cifradas, teste com 50 clientes | planejada |

Regras que não mudam em nenhuma fase: criar é sempre com o seu clique e sempre pausado; ativar e aumentar passam
pelo teto e pelo seu clique; o botão Parar vale para tudo; os 17 cenários de teste de hoje continuam dando o mesmo
resultado. Cada fase entra neste README e no guia quando fechar, dizendo também o que a simulação não prova.

## Limites honestos

- O simulador foi escrito a partir da documentação pública, sem ver respostas reais. Prova a lógica deste lado,
  não a fidelidade à plataforma. Primeiro passo com chave real: gravar respostas e comparar com o contrato.
- Pausar não zera o gasto no mesmo segundo; o gasto reportado atrasa. O sistema mede o resto e avisa; não promete
  teto inviolável.
- Nenhum número do relatório é promessa de resultado. Receita atribuída ≠ confirmada ≠ lucro.

## Arquivos

`SIMULACAO.md` (guia da simulação), `TORNAR-REAL.md` (passagem para o real), `PLANO.md` (plano), `ANALISE.md` (análise do pedido original), `DECISOES.md`, `SEGURANCA.md`, `FALHAS.md`,
`CHANGELOG.md`, `VALIDAR-COM-CHAVES.md`, `CONTINUAR.md` (retomar o trabalho), `simulador/contrato/` (contrato das APIs).
