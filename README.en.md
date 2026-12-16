# INEMA Traffic AI — paid advertising agency with spending controls

[![INEMA Traffic AI](guia/assets/banner-en.jpg)](https://inematds.github.io/agencia-japa/guia/en/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

## What it is

**You install an agency on your computer or a rented server that manages your Meta and Google ads. Not one extra cent goes out without your yes.** The kit includes three things:

- the engine: collects metrics every 5 minutes, evaluates each ad against fixed rules, and proposes a change;
- the dashboard: lets you see your clients, approve or reject each proposal, and stop everything with one button;
- the simulator: mock versions of Meta and Google, so you can test everything without spending anything.

It currently runs in simulation only. You connect your own live accounts with your own keys, starting with read-only access.

## 📖 User guide

Full guide (landing page + step-by-step instructions): **https://inematds.github.io/agencia-japa/guia/en/** · Build from scratch: [PLAYBOOK.md](PLAYBOOK.md)

Don't code? The guide gives you a ready-to-paste prompt for your AI. The rest of this README covers the technical details.

---


The system manages **Meta Ads** and **Google Ads** for multiple clients. It collects metrics, evaluates each ad against fixed rules, proposes pausing ads or changing their budgets, asks for your approval in the dashboard, and only then carries out the change within the limits you approved. AI makes suggestions. **Deterministic code handles changes that affect spending.**

> **Current status (v0.6.0): under development, SIMULATION only.** The Meta and Google simulators mimic the official APIs.
> No live accounts were accessed. The 48 h continuous test on the VPS **failed** (December 14 to 16, 2026): an error in the
> simulation clock prevented all reads. The code has been fixed, and the test needs to be rerun ([`VALIDACAO.md`](VALIDACAO.md)). See
> [`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md) for what still needs to be verified with live keys.

## Try it now (simulation)

| Where | Address | Username / password |
|---|---|---|
| Test VPS (earlier version, metrics frozen until the next update) | https://japa.inema.club | `admin` / `simulacao123` (everything) · `cliente` / `simulacao123` (SIM-A only) |
| Your computer | `operacao/demo-local.sh` → http://127.0.0.1:8710 | same credentials |

On your computer, first run `git clone https://github.com/inematds/agencia-japa && cd agencia-japa` and
`pip install fastapi uvicorn jinja2 python-multipart`.

The `simulacao123` password works only in simulation. With live mode enabled, the dashboard rejects logins using it.

- **[`SIMULACAO.md`](SIMULACAO.md)**: the full simulation guide covers what the simulator models, a dashboard test
  walkthrough, how to run it on your computer or a VPS, failure scenarios, and what the simulation can and cannot verify.
- **[`TORNAR-REAL.md`](TORNAR-REAL.md)**: step-by-step instructions for switching to live Meta and Google accounts.
  It covers credentials, the live client, the read-only shadow phase, writes with approval, and the remaining gaps
  in the code.

## What it does

| Component | What it does | Where |
|---|---|---|
| Intelligence | produces diagnostics, strategy, and creatives as files for approval, cites sources for facts, and labels hypotheses | `trafego/ia.py`, `clientes/<id>/conteudo/` |
| Execution | Meta (Graph API) and Google (REST) adapters — the same code talks to the simulators and the live platforms | `trafego/adaptadores/` |
| Optimization | evaluates ads using the rules from the `meta-ads-com-freio` kit (72 h without changes, cost-based cuts, ad fatigue, winners) | `trafego/juiz.py`, `trafego/freio.py` |
| Financial controls | approved limits tied to a hash, worst-case exposure, duplicate operation prevention, reconciliation against platform data, and a system-wide stop | `trafego/limites.py`, `trafego/executor.py`, `trafego/controle.py` |
| Campaign creation | AI writes the campaign to a file, the code validates it, and you approve it. The campaign is created **paused** on Meta or Google | `trafego/criacao.py`, `clientes/<id>/criar/` |
| Sales and revenue | store orders, attributed revenue × confirmed revenue × estimated profit, sales page monitoring, and one submission per sale | `trafego/conversoes.py` |
| Google Search | shows what people typed, keywords, and regions, and suggests cutting search terms that incur costs without generating sales | `trafego/pesquisa.py` |
| Creatives | tracks image versions, approvals, and results. Only approved images go into ads | `trafego/criativos.py` |
| Dashboard | view, approve, create, request activation, stop, resume, and change autonomy settings. Supports admin and client roles | `painel/` |

The 4 write actions are **pause, reduce the budget, increase it by up to 20%, and activate**. Since v0.3.0, there
has been a fifth, separate action: **create a campaign**. It always requires your click and creates the campaign paused (see below).

## Create a campaign (paused), in the simulator only

Until now, the system only managed existing campaigns. It can now **create** them as well, with two approvals from you.
This works in the simulation on your computer (`operacao/demo-local.sh`). The online test dashboard is still running an earlier version.


1. **AI writes the campaign to a file** (`clientes/<id>/criar/<nome>.json`): daily budget, audience or keywords,
   region, ads, and the link. It uses the client's strategy and creatives. You can also write the file by hand.
2. **The code validates the campaign without AI**: the budget is within the per-campaign cap, the link points to the
   client's domain, the ads contain no phrases prohibited by the ad policy ("cure", "guaranteed", "before and after"…),
   and headlines and ad copy meet length limits. If anything is wrong, the dashboard shows what to fix and blocks the next step.
3. **You approve it in the dashboard** (the "Campanhas para criar" (Campaigns to create) section). Before approving,
   you see the ads, the audience, and the spending calculation: "If you activate it, worst-case spending for the day is R$ X out of R$ Y."
4. **The campaign is created PAUSED**, along with the ad set (Meta) or ad group and keywords (Google), and the ads.
   The campaign controls everything under it. While it is paused, nothing spends. If the platform returns an active
   campaign, the system pauses it immediately and sends a critical alert.
5. **Activation takes a second click**: in the campaigns table, choose "pedir para ativar" (request activation).
   The system checks the request against the daily and platform limits, then waits for you to click "Aprovar" (Approve),
   as it does for any spending increase.

Campaign creation safeguards:

- **It never creates duplicates.** Each item has a reference in its name (`[ij:3f9a1c20]`). If the platform does
  not respond, the system reads the account before retrying and reuses anything that already exists.
- **A failure midway leaves everything paused.** The request shows as "parcial" (partial), and the "Continuar criação"
  (Continue creation) button finishes the job without recreating any items.
- **The Parar (Stop) button applies here too.** The system checks whether it has been pressed before creating each item.
- **A maximum of 2 campaign creations per client per day** (`criacoes_por_dia` in `limites.json`), each counting as
  one write for the day.
- **If the credentials lack creation permission**, the request stops and the client's autonomy level drops to AL3.

Verified in the simulator (10 scenarios, `python3 -m trafego e2e --cenarios criacao`): complete creation on both
platforms, a lost response without duplicates, failure and recovery midway, a campaign created active, an ad rejected
during review, Parar before and during creation, two executors running at the same time, reaching the cap, missing
permission, and 20 process crashes during creation, with 0 duplicates and 0 campaigns activated without approval.

**What the simulator cannot verify:** live ad reviews by Meta and Google, actual image and video uploads, Facebook
Page and Instagram connections, the live Pixel, special categories (credit, employment, housing), and each
platform's minimum budget. In live mode, campaign creation is enabled only after Step 4 in `TORNAR-REAL.md`.

## Sales, searches, and images (v0.4.0 to v0.6.0), simulator only

Also available in the simulation on your computer, on each client's page.

**Sales and revenue.** Each platform counts sales its own way, and its numbers do not always match what the store actually took in. The dashboard and the report show three figures for the last 7 completed days, both overall and by campaign:

| Metric | What it means |
|---|---|
| Attributed revenue | sales that Meta or Google reports |
| Confirmed revenue | paid store orders, excluding returns and cancellations |
| Estimated profit | confirmed revenue × the client's margin (`margem_pct` in `cliente.json`) − ad spend |

- Missing data appears as "—", never as zero.
- Each sale is sent to its originating platform only once. The email address is hashed and sent only if the buyer consented.
  Google never receives email addresses.
- If a sales page goes down, the dashboard raises a critical alert and proposes pausing the active campaigns.

**Pesquisa no Google (Google Search).** For Search campaigns created by the system, the dashboard shows what people typed
before clicking, spending by keyword and by region, and how much was spent on searches that generated no sales. Fixed rules
generate the suggestions, and you decide:

- a search with R$ 30 or more in spend over 14 days, 5 or more clicks, and no sales → "Não aparecer mais para…" (Stop showing ads for…).
- a keyword with R$ 60 or more in spend and no sales → pause it (never pause the last active keyword).
- a search that generated 2 sales → add it as its own keyword.

All adjustments leave the budget unchanged and require your click, even at AL5.

**Criativos (Ad creatives).** Each image has a version and an approval status, plus spend, sales, and cost per sale for the
Meta ads that used it. Only approved images can run in ads. Replacing the file revokes its approval. Request a new image in
the dashboard and generate it with `python3 -m trafego gerar-criativos --cliente <id>` on the machine with the Codex subscription.
End-to-end image generation testing is still pending. If generation fails, the item stays marked "falta gerar" (generation pending)
and the rest of the process continues.

Verified in the simulator across 7 sales scenarios, 7 search scenarios, and 3 image scenarios
(`python3 -m trafego e2e --cenarios conversao`, `pesquisa`, or `criativo`).

**What the simulator cannot verify.** Whether Meta and Google accept and match the submitted sales, whether excluding a search
increases sales, or how much profit the business actually makes. The estimate excludes taxes, shipping, and fixed costs.
Video ads are outside the scope. The live store still needs an adapter (gap L4 in `TORNAR-REAL.md`).

## Autonomy levels

| Level | What happens |
|---|---|
| AL3 | Observes only, with no actions taken (automatic downgrade when credentials expire or permissions are lost) |
| SOMBRA | Proposes and logs what it would have done, then evaluates whether those actions would have been correct. It takes no action. |
| AL4 | Executes only actions a human approved in the dashboard (single-use operation code valid for 30 min) |
| AL5 | Automatically executes the actions marked `al5` in `limites.json` (e.g., pause, reduce). All other actions follow AL4. |

Only a human can raise the level by entering the level and client in the dashboard. Downgrades happen automatically.

## The process, from start to finish

🧠 session with Nei · ⚙️ script/timer · 🤖 `claude -p`

| # | Step | Command | Who |
|---|---|---|---|
| 1 | Run local tests (unit tests, dashboard, safety controls) | `python3 -m unittest discover -s testes -t . -v` | ⚙️ |
| 2 | Load-test concurrent operations competing for the same budget envelope | `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | ⚙️ |
| 3 | Run accelerated end-to-end tests (44 scenarios + 30 days, 2 clients) | `python3 -m trafego e2e --dias 30 --cenarios todos --semente 42` | ⚙️ |
| 3b | Run the simulation on your machine (without Docker) | `operacao/demo-local.sh` | ⚙️ |
| 4 | Deploy to the VPS (the first deployment seeds simulated clients and users) | `operacao/instalar.sh --primeira` | 🧠 |
| 5 | Update the VPS | `operacao/instalar.sh` | 🧠 |
| 6 | Collect data, evaluate it, and execute approved actions every 5 min | Compose service `nucleo` (`trafego daemon`) | ⚙️ |
| 7 | Approve or reject proposals, stop, or resume | dashboard `https://japa.inema.club` | 🧠 |
| 8 | Run daily encrypted backups (14 days) | timer `agencia-japa-backup.timer` → `operacao/backup.sh` | ⚙️ |
| 9 | Check system health | `docker compose -p agencia-japa exec nucleo python3 -m trafego saude --janela 48h` | ⚙️ |
| 10 | Generate a client's diagnosis, strategy, and ad creatives (subscription only) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia --cliente <id>` | 🤖 |
| 10b | Have the AI draft a campaign for approval (creation requires your click) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia-campanha --cliente <id> --plataforma meta --slug <nome>` | 🤖 |
| 10c | Approve campaign creation, then request activation | dashboard sections "Campanhas para criar" (Campaigns to create) and "Campanhas" (Campaigns) | 🧠 |
| 10d | Generate the images requested in the dashboard (on the machine with the Codex subscription) | `python3 -m trafego gerar-criativos --cliente <id>` | 🤖 |
| 10e | Approve images and search exclusions | dashboard sections "Criativos" and "Pesquisa no Google" | 🧠 |
| 11 | Switch a platform to live mode (once you have the keys and authorization; see `TORNAR-REAL.md` for steps) | `operacao/modo.sh real meta <cliente> --por <nome>` | 🧠 |

## Command line

```
python3 -m trafego estado --cliente SIM-A           # mode, lock, active campaigns, operations by status
python3 -m trafego juiz --cliente SIM-A             # judge's verdicts
python3 -m trafego relatorio --cliente SIM-A        # daily report (labeled SIMULADO)
python3 -m trafego parar --cliente SIM-A --por nei  # locks the system and pauses all campaigns
python3 -m trafego retomar --cliente SIM-A --por nei --confirmacao "RETOMAR SIM-A"
python3 -m trafego limites --cliente SIM-A --conferir
python3 -m trafego pendencias-reais > VALIDAR-COM-CHAVES.md
python3 -m trafego ia-campanha --cliente SIM-A --plataforma google --slug teste   # AI writes criar/teste.json
python3 -m trafego criar --cliente SIM-A --spec serum-meta    # validates the spec and prepares it for approval
python3 -m trafego criacoes --cliente SIM-A                   # lists creation requests with their status and code (hash)
python3 -m trafego aprovar-criacao --cliente SIM-A --criacao 1 --hash <código> --usuario nei
python3 -m trafego continuar-criacao --cliente SIM-A --criacao 1 --usuario nei   # after a 'parcial' (partial) status
python3 -m trafego pesquisa --cliente SIM-A --visao termo     # spend by search query (or use palavra for keyword or regiao for region)
python3 -m trafego ajustes --cliente SIM-A                    # suggested cuts and changes, with their code
python3 -m trafego aprovar-ajuste --cliente SIM-A --ajuste 1 --hash <código> --usuario nei
python3 -m trafego criativos --cliente SIM-A                  # images, versions, and performance
```

Exit codes — 0 OK · 2 input error · 3 blocked by a rule · 4 global stop · 5 mode (shadow/AL3) · 6 approval denied.

## Deployment

- Docker Compose with 3 services (`simulador`, `nucleo`, `painel`), memory limits (160/256/192 MB),
  and unprivileged, read-only containers. Only the dashboard exposes a port, bound to `127.0.0.1`.
- In simulation mode, the core and simulator run on a network **with no outbound internet access**, which makes
  accidental calls to the real API impossible by design.
- Host nginx with HTTPS (certbot), a firewall allowing 22/80/443, and daily encrypted backups.

## Next phases (everything runs in the simulator first)

On December 15, 2026, Nei approved building the complete system, **always in the simulator first**, using fake accounts and pretend money. The full plan is in
[`PLANO-SIMULACAO-COMPLETA.md`](PLANO-SIMULACAO-COMPLETA.md).

| Phase | What you get | Status |
|---|---|---|
| F1 | AI builds the campaign (budget, audience, ads, keywords). You approve it, and the system creates it in a **paused** state on Meta and Google. You can then request activation with "ativar" (Activate) in the dashboard | **done (v0.3.0)** |
| F4 | Sales and revenue tracking for store orders and a monitored sales page, with attributed revenue, confirmed revenue, and profit shown separately | **done (v0.4.0)** |
| F2 | Full Google support for keywords, negative keywords, search queries, regions, and bids | **done (v0.5.0)** |
| F3 | Ad image library with version history, approval, and performance tracking (video is outside this phase's scope) | **done (v0.6.0)**. Live image generation still needs testing |
| F5 | Broader optimization with budget transfers between campaigns, A/B testing, and rollback for changes that hurt performance | planned |
| F6 | Full dashboard and portal with client registration, form-based onboarding, filters, and weekly and monthly PDF reports | planned |
| F7 | Market intelligence covering competitors and an ad library, with sources and dates | planned |
| F8 | Full documentation, encrypted credentials, and testing with 50 clients | planned |

The same rules apply in every phase. Creating a campaign always requires your click, and every campaign starts paused. Activating a campaign or raising its budget requires a cap check and your click. The Parar (Stop) button applies to everything. The 17 existing test scenarios must keep producing the same results. When a phase is complete, this README and the guide document it, including what remains unverified in simulation.

## Known limitations

- The simulator was built from public documentation without access to real responses. It validates the system's own logic. Platform fidelity still needs verification. The first step with a real API key is to record responses and compare them with the contract.
- Spend can continue after you pause a campaign, and reported spend lags. The system measures any remaining spend and alerts you. Actual spend can exceed the cap.
- The report figures do not guarantee results. Attributed revenue ≠ confirmed revenue ≠ profit.

## Files

`SIMULACAO.md` (simulation guide), `TORNAR-REAL.md` (switching to live operation), `PLANO.md` (plan), `ANALISE.md` (analysis of the original request), `DECISOES.md`, `SEGURANCA.md`, `FALHAS.md`,
`CHANGELOG.md`, `VALIDAR-COM-CHAVES.md`, `CONTINUAR.md` (resuming work), `simulador/contrato/` (API contract).
