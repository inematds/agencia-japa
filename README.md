# INEMA Traffic AI — agência de tráfego pago com freio

[![INEMA Traffic AI](guia/assets/banner.jpg)](https://inematds.github.io/agencia-japa/guia/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

## O que é

**Você instala, num Docker, uma agência que cuida dos seus anúncios no Meta e no Google, e nenhum real a mais sai sem o seu sim.** O kit traz três coisas:

- o motor: coleta os números a cada 5 minutos, julga cada anúncio com regras fixas e propõe a mudança;
- o painel: você vê os clientes, aprova ou recusa cada proposta e para tudo com um botão;
- o simulador: um Meta e um Google de mentira, para testar tudo sem gastar nada.

Hoje ele roda só em simulação. Ligar nas contas reais é um passo seu, com as suas chaves, e começa só lendo.

## 📖 Guia de uso

Guia completo (landing + passo a passo): **https://inematds.github.io/agencia-japa/guia/** · Construir do zero: [PLAYBOOK.md](PLAYBOOK.md)

---


Sistema que cuida de anúncios no **Meta Ads** e no **Google Ads** para vários clientes: coleta os números, julga
cada anúncio com regra fixa, propõe pausar ou mexer no orçamento, pede sua aprovação no painel e só então executa,
sempre dentro de limites que você aprovou. A IA sugere; **quem mexe no dinheiro é código determinístico**.

> **Estado atual (v0.2.0): em construção, só em SIMULAÇÃO.** Meta e Google são simuladores que imitam as APIs oficiais.
> Nenhuma conta real foi tocada. O que falta provar com as chaves reais está em
> [`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md).

## Testar agora (simulação)

| Onde | Endereço | Usuário / senha |
|---|---|---|
| VPS de teste | https://japa.inema.club | `admin` / `simulacao123` (tudo) · `cliente` / `simulacao123` (só o SIM-A) |
| Sua máquina | `operacao/demo-local.sh` → http://127.0.0.1:8710 | os mesmos |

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
| Painel | ver, aprovar, parar, retomar, mudar autonomia; papéis admin e cliente | `painel/` |

Os 4 verbos de escrita: **pausar, reduzir orçamento, aumentar até 20%, ativar**. Criar campanha por código fica fora
até a fase real estar provada.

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
| 3 | Ponta a ponta acelerado (17 cenários + 30 dias, 2 clientes) | `python3 -m trafego e2e --dias 30 --cenarios todos --semente 42` | ⚙️ |
| 3b | Rodar a simulação na sua máquina (sem Docker) | `operacao/demo-local.sh` | ⚙️ |
| 4 | Implantar na VPS (primeira vez semeia clientes simulados e usuários) | `operacao/instalar.sh --primeira` | 🧠 |
| 5 | Atualizar a VPS | `operacao/instalar.sh` | 🧠 |
| 6 | Operação contínua: coleta, juiz, execução das aprovadas a cada 5 min | serviço `nucleo` do compose (`trafego daemon`) | ⚙️ |
| 7 | Aprovar ou recusar propostas, parar, retomar | painel `https://japa.inema.club` | 🧠 |
| 8 | Backup criptografado diário (14 dias) | timer `agencia-japa-backup.timer` → `operacao/backup.sh` | ⚙️ |
| 9 | Conferir saúde | `docker compose -p agencia-japa exec nucleo python3 -m trafego saude --janela 48h` | ⚙️ |
| 10 | Diagnóstico/estratégia/criativos de um cliente (pela assinatura, nunca API) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia --cliente <id>` | 🤖 |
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
```

Códigos de saída: 0 ok · 2 entrada · 3 bloqueado por regra · 4 parada geral · 5 modo (sombra/AL3) · 6 aprovação recusada.

## Implantação

- Docker Compose com 3 serviços (`simulador`, `nucleo`, `painel`), limites de memória (160/256/192 MB),
  contêineres sem privilégio e só leitura. Só o painel publica porta, e só em `127.0.0.1`.
- Em simulação, núcleo e simulador ficam numa rede **sem saída para a internet**: chamar a API real por engano é
  impossível por construção.
- nginx do host com HTTPS (certbot), firewall com 22/80/443, backup diário criptografado.

## Próximas fases (tudo no simulador primeiro)

Hoje o sistema **cuida** de campanhas que já existem: lê, pausa o que gasta mal, reduz e pede o seu clique para
aumentar. Ele ainda **não cria** campanha. O Nei aprovou em 15/12/2026 construir o resto, **sempre primeiro no
simulador**, com contas falsas e dinheiro de mentira. O plano completo está em
[`PLANO-SIMULACAO-COMPLETA.md`](PLANO-SIMULACAO-COMPLETA.md).

| Fase | O que você ganha | Situação |
|---|---|---|
| F1 | A IA monta a campanha (orçamento, público, anúncios, palavras-chave); você aprova; ela é criada **pausada** no Meta e no Google; depois você pede "ativar" no painel | em construção |
| F4 | Conversões: página de destino, UTM, Pixel/CAPI simulados, conversão atrasada; relatório com ROAS e receita | planejada |
| F2 | Google completo: palavras-chave, negativas, termos de pesquisa, região e lances | planejada |
| F3 | Criativos com imagem e vídeo, biblioteca com versões e desempenho de cada uma | planejada |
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
