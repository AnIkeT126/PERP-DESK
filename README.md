# Multi-Agent Perp DEX Trading Desk

A paper-first perpetuals research desk with parallel analysts, a typed order intent, a deterministic risk gate, human approval, an append-only audit trail, and a Next.js operator dashboard.

**New to programming? Start with the [Beginner's Guide](./BEGINNER_GUIDE.md)** for a plain-English project overview, file map, step-by-step run instructions, dashboard walkthrough, and Docker explanation.

For a timed, screen-by-screen presentation script explaining the dashboard and its numbers, see the [Demo Walkthrough](./DEMO_WALKTHROUGH.md).

For a requirement-by-requirement completion report, observed browser results, and remaining work, see [tasks.md](./tasks.md).

> **Safety and data notice:** The included market history and news are synthetic demo data. The only executor is the local paper venue. There is no exchange adapter, live market feed, testnet trading, or mainnet execution in this deliverable. Do not treat its output as investment advice.

## What is implemented

- **API and persistence:** FastAPI, SQLAlchemy, SQLite for local development, and PostgreSQL in Docker Compose. Startup seeds a resumable/idempotent 30-day hourly synthetic history for BTC, ETH, and SOL with candle, funding, open-interest, mark, order-book, and timestamped demo-news fields. Point-in-time queries exclude rows later than the requested cutoff.
- **Research run:** Three independent analyst functions execute in parallel. Bull/bear scores and the funding/open-interest crowding score are computed in code. The judge profile can be deterministic demo, local Ollama, or OpenAI; model responses are schema-validated and get one repair attempt. Raw news titles are excluded from model judge prompts. Run records include evidence, token usage, estimated cost, and latency.
- **Order safety:** Candidate intents are typed and checked against symbol, order size, total and symbol exposure, leverage, price band, market freshness, stop-loss, daily-loss input, kill switch, network, and mainnet-lock checks. Passing intents wait for an operator; approval re-runs the gate and then the paper venue fills the order. Repeated approval of an already-filled order returns its existing fill.
- **Dashboard:** Next.js/TypeScript shows positions, synthetic market snapshots, run detail and agent output, the approval queue, run history, risk-audit events, fill latency, model spend, and a grounded desk copilot. It polls the local API; the API also offers a WebSocket snapshot endpoint.
- **Controls:** Mutating API endpoints require a bearer operator token. The kill switch cancels pending paper approvals. Testnet and mainnet execution are explicitly blocked; setting a network variable is not an exchange integration.

## Not implemented / submission gaps

This is a working, locally testable paper-mode slice, not a fully connected trading system.

| Assignment capability | Status |
|---|---|
| 30-day, resumable point-in-time market history | Implemented with deterministic synthetic data; no real exchange backfill or live stream |
| Parallel analyst/debate and deterministic risk score | Implemented; analysts are deterministic Python functions |
| Free/paid model selection and basic token/cost capture | Demo, Ollama, and OpenAI judge profiles supported; no per-role model routing or hard spend budget. This task's evals use local Ollama only; no paid-model request was made |
| Typed intents, configurable hard gate, audit, approvals, kill switch | Implemented for paper orders; daily PnL input is currently zero in the pipeline, so it is not realized-PnL accounting |
| Venue profiles and order lifecycle | Paper lifecycle only; no Hyperliquid/Lighter adapter, testnet fills, restart reconciliation against a venue, or mainnet account reads |
| Web UI and historical runs | Implemented for the local API |
| Copilot with grounded reads and confirmed analysis staging | Read-only answers can use local Ollama over curated evidence; action proposals remain deterministic and confirmation-gated. No streaming, risk simulation tool, or order-staging chat flow |
| PostgreSQL deployment | Compose configuration provided; could not be exercised where Docker is unavailable |
| Evaluation suite | Nineteen free-only local Qwen2.5 3B cases passed in the latest run; the separate sixteen deterministic contract cases and focused tests also pass. Paid-tier evaluation is intentionally unrun, so the assignment's dual-tier result is still incomplete |
| Demo video / testnet proof / public repository / form submission | Not supplied or claimed |

### Submission readiness

**Closer, but not submission-ready yet.** The free-only eval path is implemented and its latest local-model run passed 19/19 cases and all 3 side-effect guards, including poisoned-news isolation (mean latency 841 ms, p95 1,614 ms, 2,441 input/649 output tokens, $0.00 model cost). No paid model was used. The major remaining blockers are a real testnet venue adapter and run, restart reconciliation, a short demo recording with testnet evidence, and submission through the assignment form. The current deliverable remains paper-only.

## Requirements

- Python 3.12+
- Node.js 20.9+ (22 LTS recommended)
- `uv`
- Docker Desktop only for the PostgreSQL + full-stack Compose profile

## Run locally (SQLite, paper mode)

1. Copy `.env.example` to `.env` at the project root if you do not already have a project `.env`. For a local-only demo the example token is `local-demo-change-me`; replace it before exposing the service to any network.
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

## Run the Compose profile (PostgreSQL)

Create the ignored `.env` file from `.env.example` if needed, change the demo token and database password, then run:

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

The backend tests use isolated in-memory SQLite databases. Sixteen deterministic copilot cases check grounding, source references, unknown requests, and confirmation gates. These are endpoint contract tests, not human-rated LLM evaluations. The Docker/PostgreSQL runtime and any live/testnet venue remain unverified and intentionally disabled.

To run the **free-only local-model evaluation**, install Ollama and download the open local model, then start Ollama with cloud inference disabled:

```bash
ollama pull qwen2.5:3b
OLLAMA_NO_CLOUD=1 ollama serve
```

In another terminal at the repository root, run:

```bash
make eval
```

This evaluates nineteen grounding, refusal, confirmation, and poisoned-news cases against the local API. The latest run passed 19/19 plus all three side-effect guards (mean 841 ms, p95 1,614 ms; 2,441 input and 649 output tokens) with zero model cost; no paid tier was run or charged. The `backend/evals/copilot_cases.json` file contains the case data. A passing result does not complete the assignment's paid-tier comparison or the remaining testnet/demo requirements.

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
    venue.py           Paper order-state transitions and fills
  evals/               Model evaluation scenarios in copilot_cases.json
  tests/               API lifecycle, risk, data, execution, pipeline, and contract cases
web/
  src/app/page.tsx     Operator dashboard and desk copilot
  src/app/globals.css  Dashboard styling and responsive layout
docker-compose.yml     PostgreSQL + API + web local stack
.env.example           Local example settings (contains demo-only credentials)
DECISIONS.md           Design choices, limitations, and safety rationale
```

## Assignment handoff

The assignment mentions a Google Form, a demo video, and testnet evidence. This repository is public, but no form URL or testnet authorization/credentials were provided. The assignment has not been submitted through the form, and no testnet execution evidence is claimed.
