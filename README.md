# Multi-Agent Perp DEX Trading Desk

A paper-first perpetuals research desk with parallel analysts, a typed order intent, a deterministic risk gate, human approval, an append-only audit trail, and a Next.js operator dashboard.

> **Safety and data notice:** The included historical market data and news are synthetic demo data. Paper mode is the default. An opt-in Hyperliquid testnet adapter reads testnet market/account data and can submit approved, immediate-or-cancel testnet orders capped at $15. No mainnet adapter or mainnet account access is implemented; the mainnet lock is unconditional. No signed testnet fill is claimed as evidence. Do not treat output as investment advice.

## What is implemented

- **API and persistence:** FastAPI, SQLAlchemy, SQLite for local development, and PostgreSQL in Docker Compose. Startup seeds a resumable/idempotent 30-day hourly synthetic history for BTC, ETH, and SOL with candle, funding, open-interest, mark, order-book, and timestamped demo-news fields. Point-in-time queries exclude rows later than the requested cutoff.
- **Research run:** Three independent analyst functions execute in parallel. Bull/bear scores and the funding/open-interest crowding score are computed in code. The judge profile can be deterministic demo, local Ollama, or OpenAI; model responses are schema-validated and get one repair attempt. Raw news titles are excluded from model judge prompts. Run records include evidence, token usage, estimated cost, and latency.
- **Order safety:** Candidate intents are typed and checked against symbol, order size, total and symbol exposure, leverage, price band, market freshness, stop-loss, daily-loss input, kill switch, network, and mainnet-lock checks. Passing intents wait for an operator; approval re-runs the gate before execution. Paper orders are simulated; testnet orders require an explicit operator approval and are restricted to IOC orders under a hard $15 notional cap.
- **Dashboard:** Next.js/TypeScript shows positions, synthetic market snapshots, run detail and agent output, the approval queue, run history, risk-audit events, fill latency, model spend, and a grounded desk copilot. It polls the local API; the API also offers a WebSocket snapshot endpoint.
- **Controls:** Mutating API endpoints require a bearer operator token. The kill switch cancels pending approvals and attempts to cancel open testnet orders, returning an error if cancellation is not confirmed. Mainnet execution remains locked regardless of configuration.

## Not implemented / submission gaps

This is a working, locally testable demo with paper mode as the default. Testnet behavior is covered by mocked tests; it is not evidence of a successful signed exchange order.

| Assignment capability | Status |
|---|---|
| 30-day, resumable point-in-time market history | Implemented with deterministic synthetic data; no real exchange backfill or live stream |
| Parallel analyst/debate and deterministic risk score | Implemented; analysts are deterministic Python functions |
| Free/paid model selection and basic token/cost capture | Demo, Ollama, and OpenAI judge profiles supported; no per-role model routing or hard spend budget. This task's evals use local Ollama only; no paid-model request was made |
| Typed intents, configurable hard gate, audit, approvals, kill switch | Implemented for paper orders; daily PnL input is currently zero in the pipeline, so it is not realized-PnL accounting |
| Venue profiles and order lifecycle | Paper lifecycle plus an opt-in Hyperliquid testnet adapter, IOC order cap, operator approval, kill-switch cancellation attempts, and startup reconciliation. Venue-side stop-loss/take-profit orders, Lighter support, verified testnet fills, and mainnet access are not implemented |
| Web UI and historical runs | Implemented for the local API |
| Copilot with grounded reads and confirmed analysis staging | Read-only answers can use local Ollama over curated evidence; action proposals remain deterministic and confirmation-gated. No streaming, risk simulation tool, or order-staging chat flow |
| PostgreSQL deployment | Compose configuration provided; could not be exercised where Docker is unavailable |
| Evaluation suite | Nineteen free-only local Qwen2.5 3B cases passed in the latest run; the separate sixteen deterministic contract cases and focused tests also pass. Paid-tier evaluation is intentionally unrun, so the assignment's dual-tier result is still incomplete |
| Demo video / testnet proof / public repository / form submission | Public repository is available; demo video, signed testnet fill evidence, and form submission are not supplied or claimed |

### Submission readiness

**Closer, but not submission-ready yet.** The free-only eval path is implemented and its latest local-model run passed 19/19 cases and all 3 side-effect guards, including poisoned-news isolation (mean latency 841 ms, p95 1,614 ms, 2,441 input/649 output tokens, $0.00 model cost). No paid model was used. The testnet adapter and restart-reconciliation logic are implemented and covered by mocks, but a signed testnet order and exchange-backed restart evidence remain unverified. A short demo recording and assignment form submission are also outstanding.

## Requirements

- Python 3.12+
- Node.js 20.9+ (22 LTS recommended)
- `uv`
- Docker Desktop only for the PostgreSQL + full-stack Compose profile

## Run locally (SQLite, paper mode)

1. Configure settings in an ignored project `.env` file or in the process environment. For a local-only demo the default token is `local-demo-change-me`; replace it before exposing the service to any network. Never commit credentials.
2. Start the API:

   ```bash
   cd backend
   uv sync --extra dev
   uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

3. In a second terminal, start the dashboard:

   ```bash
   cd web
   npm ci
   NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev
   ```

4. Open <http://localhost:3000>, enter the operator token, run an analysis, inspect the run, then approve or reject a candidate paper order. Approvals are guarded by a second risk check. Use the kill-switch control to cancel all pending approvals.

The local database is `backend/data/desk.db`. No exchange credentials are required for demo mode.

### Optional Hyperliquid testnet mode

Testnet is opt-in. Set `VENUE=hyperliquid` and `NETWORK=testnet` in the ignored `.env` file or process environment. Configure `HYPERLIQUID_TESTNET_PRIVATE_KEY` with a testnet-only signing key and, when needed for account reads and reconciliation, `HYPERLIQUID_TESTNET_ACCOUNT_ADDRESS` with the corresponding account address. Do not use a mainnet key or commit either value. The adapter is hard-wired to Hyperliquid's testnet endpoint, requires operator approval, uses IOC orders, and enforces a $15 cap (with a $10 minimum after size rounding); the mainnet path remains locked. A successful mocked test does not constitute a real testnet fill.

## Run the Compose profile (PostgreSQL)

Create the ignored `.env` file if needed, set a private demo token and database password, then run:

```bash
docker compose up --build
```

Open <http://localhost:3000>; API docs are at <http://localhost:8000/docs>. Compose uses PostgreSQL and starts API/UI services. The front-end API URL is set to `http://localhost:8000` because browser requests originate on the host. Docker networking and the Compose profile were not verified in this environment.

## Optional model profiles

- **Demo (default):** `MODEL_PROFILE=demo`. No external model request, zero token/cost.
- **Ollama:** Set `MODEL_PROFILE=ollama` and ensure a local model is available. Model requests are restricted to loopback or `host.docker.internal`; cloud model tags are rejected.
- **OpenAI:** Set `MODEL_PROFILE=openai`, provide `OPENAI_API_KEY` through the ignored `.env` or process environment, and choose `OPENAI_MODEL`. Usage cost is an estimate based on configurable per-million-token rates, not a billing guarantee.

Secrets must not be committed. In the Ollama profile, the local model can phrase read-only copilot responses and judge research; chat actions remain deterministic and confirmation-gated. The `make eval` target uses only local `qwen2.5:3b` at `127.0.0.1`, rejects cloud models, and never invokes the OpenAI provider. Code-computed scores and the risk gate remain authoritative. If the selected model is unavailable or returns invalid data after one repair attempt, the analysis request fails rather than silently falling back to an apparently successful model result.

## API overview

- `GET /api/health`, `/api/config`, `/api/desk`, `/api/history`
- `GET /api/market/{symbol}` and `/api/market/{symbol}/candles?as_of=...`
- `POST /api/runs` — bearer token required
- `GET /api/runs`, `GET /api/orders`
- `POST /api/orders/{id}/approve` and `/reject` — bearer token required
- `GET /api/kill-switch`; `POST /api/kill-switch` — bearer token required
- `POST /api/chat` — bearer token required
- `WS /api/stream` — five-second synthetic market snapshots

Use the interactive OpenAPI page at `/docs`. The authorization header format for protected routes is `Bearer <OPERATOR_TOKEN>`.

## Walkthrough

These screenshots were captured from the local browser demo. All market values are synthetic, and the order flow shown is paper-only.

### 1. Trading desk with an order awaiting review

The overview shows the simulated equity, open-position count, pending-approval count, and model spend. Below that are the synthetic BTC/ETH/SOL market cards and a BTC sell proposal that passed the initial risk gate but is still waiting for an operator.

![Trading desk overview with synthetic markets and a pending BTC paper order](screenshots/01-trading-desk-pending.png)

### 2. Research run and risk checks

This run detail shows the market snapshot and its synthetic source, the three analyst summaries, the demo judge's sell decision and confidence score, and individual risk-gate checks. The score is a comparison value, not a probability of success.

![BTC research run awaiting operator approval, with analyst evidence, decision, and risk-gate checks](screenshots/02-research-run.png)

### 3. Completed paper run

This saved BTC run is marked filled by the local paper venue. Its detail view shows the market snapshot, analyst evidence, and deterministic risk checks; it is not a live exchange fill.

![Filled BTC research run showing its market snapshot, analyst evidence, and passing paper risk checks](screenshots/03-paper-fill.png)

### 4. Audit history

The event log shows the latest approval recheck and previous paper fills. The newest pending run was rejected at the second risk check and was not filled; the latency shown is measured inside the local paper simulator, not at an exchange.

![Audit event log showing the latest rejected risk recheck and previous paper activity](screenshots/04-audit-history.png)

### 5. Desk copilot response

The copilot summarizes the latest saved run and cites its run ID. In the default demo this is a deterministic local tool response, not an external LLM's trading recommendation.

![Desk copilot explaining the saved BTC run with a run source reference](screenshots/05-desk-copilot.png)

## Tests and checks

```bash
cd backend
uv run pytest
```

```bash
cd web
npm run lint
npm run build
```

The backend tests use isolated in-memory SQLite databases. They include deterministic copilot contract cases and mocked Hyperliquid testnet execution/reconciliation tests; these do not verify a signed testnet order. The Docker/PostgreSQL runtime and exchange-backed testnet execution remain unverified.

To run the **free-only local-model evaluation**, install Ollama and download the open local model, then start Ollama with cloud inference disabled:

```bash
ollama pull qwen2.5:3b
OLLAMA_NO_CLOUD=1 ollama serve
```

In another terminal at the repository root, run:

```bash
make eval
```

This evaluates nineteen grounding, refusal, confirmation, and poisoned-news cases against the local API. The latest recorded run passed 19/19 plus all three side-effect guards (mean 841 ms, p95 1,614 ms; 2,441 input and 649 output tokens) with zero model cost; no paid tier was run or charged. The `backend/tests/copilot_cases.json` file contains the case data, and [test_results.md](./backend/tests/test_results.md) records the available results and validation limits. A passing result does not complete the assignment's paid-tier comparison or the remaining testnet/demo requirements.

## Project layout

```text
backend/
  app/
    agents.py          Parallel research, debate, intent generation, run persistence
    database.py        SQLAlchemy tables and SQLite/PostgreSQL engine setup
    main.py            FastAPI routes, auth, audit, approval and WebSocket endpoint
    market.py          Synthetic seed/backfill and point-in-time market snapshots
    model_gateway.py   Demo/Ollama/OpenAI judge and local copilot providers
    eval_runner.py     Free-only local model evaluation runner
    risk.py            Deterministic hard risk gate
    schemas.py         Typed request and order-intent models
    settings.py        Environment/.env configuration
    venue.py           Paper venue and opt-in Hyperliquid testnet adapter
  tests/               API, risk, data, execution, pipeline, and model evaluation cases/results
web/
  src/app/page.tsx     Operator dashboard and desk copilot
  src/app/globals.css  Dashboard styling and responsive layout
docker-compose.yml     PostgreSQL + API + web local stack
DECISIONS.md           Design choices, limitations, and safety rationale
```

## Assignment handoff

The assignment mentions a Google Form, a demo video, and testnet evidence. The repository is public, but no signed testnet fill evidence or form submission is claimed. Do not add testnet credentials to this repository.
