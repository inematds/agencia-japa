# INEMA Traffic AI — a paid traffic agency with a brake

[![INEMA Traffic AI](guia/assets/banner-en.jpg)](https://inematds.github.io/agencia-japa/guia/en/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

## What it is

**You install, in a Docker, an agency that manages your ads on Meta and Google, and not one extra cent goes out without your yes.** The kit comes with three things:

- the engine: it collects the numbers every 5 minutes, judges each ad with fixed rules and proposes the change;
- the dashboard: you see your clients, approve or reject each proposal and stop everything with one button;
- the simulator: a pretend Meta and Google, so you can test everything without spending anything.

Today it runs only in simulation. Connecting it to real accounts is your move, with your own keys, and it starts out read-only.

## 📖 User guide

Full guide (landing + step by step): **https://inematds.github.io/agencia-japa/guia/en/** · Build from scratch: [PLAYBOOK.md (in Portuguese)](PLAYBOOK.md)

---


A system that manages ads on **Meta Ads** and **Google Ads** for several clients: it collects the numbers, judges
each ad with a fixed rule, proposes pausing or changing the budget, asks for your approval on the dashboard and only then executes,
always within limits you have approved. The AI suggests; **what touches the money is deterministic code**.

> **Current status (v0.2.0): under construction, SIMULATION only.** Meta and Google are simulators that mimic the official APIs.
> No real account has been touched. What still needs to be proven with the real keys is in
> [`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md).

## Test it now (simulation)

| Where | Address | Username / password |
|---|---|---|
| Test VPS | https://japa.inema.club | `admin` / `simulacao123` (everything) · `cliente` / `simulacao123` (SIM-A only) |
| Your machine | `operacao/demo-local.sh` → http://127.0.0.1:8710 | the same |

The password `simulacao123` only works in the simulation: with real mode turned on, the panel refuses login with it.

- **[`SIMULACAO.md`](SIMULACAO.md)**: complete guide to the simulation, covering what is simulated, a test script for the
  panel, how to run it on your machine or on a VPS, the failure scenarios, and what the simulation does and does not prove.
- **[`TORNAR-REAL.md`](TORNAR-REAL.md)**: how to move to real Meta and Google accounts, step by step.
  It shows the credentials, the real client, the read-only shadow phase, writing with approval, and the gaps that
  are still missing in the code.

## What it does

| Engine | What it does | Where |
|---|---|---|
| Intelligence | diagnosis, strategy and creatives as files for approval; facts with a source, hypotheses flagged | `trafego/ia.py`, `clientes/<id>/conteudo/` |
| Execution | Meta (Graph API) and Google (REST) adapters — the same code talks to the simulator and to the real thing | `trafego/adaptadores/` |
| Optimization | judge with the rules from the `meta-ads-com-freio` kit (72 h without touching, cost-based cut, fatigue, winner) | `trafego/juiz.py`, `trafego/freio.py` |
| Financial control | limits approved by hash, worst-case exposure, never send the same operation twice, reconciliation by reading the platform, global stop | `trafego/limites.py`, `trafego/executor.py`, `trafego/controle.py` |
| Dashboard | view, approve, stop, resume, change autonomy; admin and client roles | `painel/` |

The 4 write verbs: **pause, reduce budget, increase by up to 20%, activate**. Creating campaigns through code is left out
until the real phase has been proven.

## Autonomy levels

| Level | What happens |
|---|---|
| AL3 | observes only; nothing is executed (automatic downgrade on expired credential or lost permission) |
| SOMBRA | proposes and records what it would have done; later evaluates whether it would have been right; nothing is executed |
| AL4 | executes only what a human has approved on the dashboard (operation code, valid for 30 min, single use) |
| AL5 | executes on its own the verbs that `limites.json` marks as `al5` (e.g. pause, reduce); the rest stays AL4 |

Moving up a level: only a human, on the dashboard, by typing the level and the client. Moving down: automatic.

## The process, from start to finish

🧠 session with Nei · ⚙️ script/timer · 🤖 `claude -p`

| # | Step | Command | Who |
|---|---|---|---|
| 1 | Local tests (unit, dashboard, brake) | `python3 -m unittest discover -s testes -t . -v` | ⚙️ |
| 2 | Load: several hands competing for the same envelope | `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | ⚙️ |
| 3 | Accelerated end-to-end (17 scenarios + 30 days, 2 clients) | `python3 -m trafego e2e --dias 30 --cenarios todos --semente 42` | ⚙️ |
| 3b | Run the simulation on your machine (no Docker) | `operacao/demo-local.sh` | ⚙️ |
| 4 | Deploy to the VPS (first time seeds simulated clients and users) | `operacao/instalar.sh --primeira` | 🧠 |
| 5 | Update the VPS | `operacao/instalar.sh` | 🧠 |
| 6 | Continuous operation: collection, judge, execution of approved items every 5 min | compose `nucleo` service (`trafego daemon`) | ⚙️ |
| 7 | Approve or reject proposals, stop, resume | dashboard `https://japa.inema.club` | 🧠 |
| 8 | Daily encrypted backup (14 days) | timer `agencia-japa-backup.timer` → `operacao/backup.sh` | ⚙️ |
| 9 | Check health | `docker compose -p agencia-japa exec nucleo python3 -m trafego saude --janela 48h` | ⚙️ |
| 10 | Diagnosis/strategy/creatives for a client (via subscription, never API) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia --cliente <id>` | 🤖 |
| 11 | Switch a platform to real (after the keys and the authorization) | `operacao/modo.sh real meta <cliente> --por <nome>` | 🧠 |

## Command line

```
python3 -m trafego estado --cliente SIM-A           # modo, trava, campanhas ativas, operações por estado
python3 -m trafego juiz --cliente SIM-A             # vereditos do juiz
python3 -m trafego relatorio --cliente SIM-A        # relatório diário (marca SIMULADO)
python3 -m trafego parar --cliente SIM-A --por nei  # trava + pausa todas as campanhas
python3 -m trafego retomar --cliente SIM-A --por nei --confirmacao "RETOMAR SIM-A"
python3 -m trafego limites --cliente SIM-A --conferir
python3 -m trafego pendencias-reais > VALIDAR-COM-CHAVES.md
```

Exit codes: 0 ok · 2 input · 3 blocked by rule · 4 global stop · 5 mode (shadow/AL3) · 6 approval rejected.

## Deployment

- Docker Compose with 3 services (`simulador`, `nucleo`, `painel`), memory limits (160/256/192 MB),
  unprivileged and read-only containers. Only the dashboard publishes a port, and only on `127.0.0.1`.
- In simulation, the core and the simulator sit on a network **with no outbound internet access**: calling the real API by mistake is
  impossible by construction.
- Host nginx with HTTPS (certbot), firewall with 22/80/443, daily encrypted backup.

## Next phases (everything in the simulator first)

Today the system **looks after** campaigns that already exist: it reads them, pauses what spends badly, reduces,
and asks for your click to increase. It does **not create** campaigns yet. On 12/15/2026 Nei approved building the
rest, **always in the simulator first**, with fake accounts and pretend money. Full plan (in Portuguese):
[`PLANO-SIMULACAO-COMPLETA.md`](PLANO-SIMULACAO-COMPLETA.md).

| Phase | What you get | Status |
|---|---|---|
| F1 | The AI builds the campaign (budget, audience, ads, keywords); you approve; it is created **paused** on Meta and Google; then you ask to "activate" it in the panel | in progress |
| F4 | Conversions: landing page, UTM, simulated Pixel/CAPI, delayed conversions; report with ROAS and revenue | planned |
| F2 | Full Google: keywords, negatives, search terms, location and bids | planned |
| F3 | Image and video creatives, a library with versions and the results of each | planned |
| F5 | Broader optimization: moving budget between campaigns, A/B tests, undoing what got worse | planned |
| F6 | Full panel and portal: client sign-up, onboarding form, filters, weekly and monthly PDF reports | planned |
| F7 | Market intelligence: competitors and ad library, with source and date | planned |
| F8 | Complete documentation, encrypted credentials, test with 50 clients | planned |

Rules that never change in any phase: creating always needs your click and always starts paused; activating and
increasing go through the cap and your click; the Stop button covers everything; today's 17 test scenarios keep
giving the same result. Each phase goes into this README and the guide when it is done, including what the
simulation does not prove.

## Honest limitations

- The simulator was written from the public documentation, without seeing real responses. It proves the logic on this side,
  not fidelity to the platform. First step with a real key: record responses and compare them with the contract.
- Pausing does not stop spend within the same second; reported spend lags. The system measures the remainder and warns; it does not promise
  an inviolable ceiling.
- No number in the report is a promise of results. Attributed revenue ≠ confirmed ≠ profit.

## Files

`SIMULACAO.md` (simulation guide), `TORNAR-REAL.md` (going live), `PLANO.md` (plan), `ANALISE.md` (analysis of the original request), `DECISOES.md`, `SEGURANCA.md`, `FALHAS.md`,
`CHANGELOG.md`, `VALIDAR-COM-CHAVES.md`, `CONTINUAR.md` (resuming the work), `simulador/contrato/` (API contract).
