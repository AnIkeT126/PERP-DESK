# Assignment Status and Remaining Tasks

**Status date:** 10 December 2026  
**Source:** “Multi-Agent Perp DEX Trading Desk” assignment brief

## Short answer

A working **local paper-trading demonstration** has been built. It can show synthetic market data, run three research functions, create a risk-checked paper order, wait for a person to approve it, record a simulated fill, and display the result in the web dashboard.

**The assignment is not complete end to end.** The most important missing parts are real venue market data, a Hyperliquid or Lighter adapter, testnet execution, restart reconciliation, full model evaluations, and the requested submission evidence. Do not use this build to trade real money.

The brief lists **6 December 2026** as its deadline. This status is dated 10 December 2026.

## What has been built

- A FastAPI backend in Python and a Next.js/TypeScript dashboard.
- SQLite for a local run; PostgreSQL is described in Docker Compose but has not been run here.
- Repeatable, hourly **synthetic** history for BTC, ETH, and SOL, covering 30 days. It includes candle, funding, open-interest, mark-price, order-book, and demo-news fields.
- Point-in-time database reads: a request with an `as_of` time filters out records later than that time.
- Three Python research functions (market, derivatives, and news) run in parallel. Bull/bear scores and the funding/open-interest crowding score are calculated in code.
- A typed `OrderIntent`, a code-based risk gate, an approval queue, a local paper fill, an audit history, and a kill switch.
- A deterministic demo judge by default. Optional Ollama and OpenAI judge profiles exist, but no model provider was used for the browser test.
- Sixteen copilot contract tests, plus tests for risk rules, market seeding, state transitions, and the API flow.
- Beginner instructions in [`BEGINNER_GUIDE.md`](./BEGINNER_GUIDE.md), project details in [`README.md`](./README.md), design notes in [`DECISIONS.md`](./DECISIONS.md), and local settings in `.env`/`.env.example`.

The default settings are `MODEL_PROFILE=demo`, `NETWORK=paper`, and `VENUE=paper`. The OpenAI key is blank. The demo profile makes no external model call. No exchange keys are needed or included.

## What I observed in the shared browser

I tested the dashboard in a browser using a temporary local API and web server:

1. The first browser load showed **API disconnected** because the temporary web port was not in the API's allowed-origin list. I added configurable CORS origins, restarted the API, and verified the dashboard then showed **API connected**.
2. The BTC, ETH, and SOL cards loaded. For BTC, the displayed synthetic snapshot was approximately **$67,874.98**, with funding **-0.00002** and open interest about **$139.7 million**. The source and timestamp identified it as synthetic demo data.
3. A BTC analysis completed with status **awaiting approval**. The run showed a **sell** selection, a confidence difference of **0.168**, and a funding/open-interest crowding score of **0.032**. These are outputs of the demo calculations, not a probability of success or a real trading signal.
4. The visible risk checks passed for that candidate: symbol, order size, exposures, leverage, price band, data freshness, stop-loss, daily-loss input, kill switch, and paper execution target.
5. After I confirmed approval, the paper simulator recorded a fill and the dashboard displayed a BTC position. No order was sent to an exchange.
6. I turned on the kill switch. The remaining pending approval was cancelled, and the dashboard showed the switch on and no pending approvals.

### How to interpret those results

The UI and the local paper workflow worked after the CORS correction. The result only proves the **demo path** works. The prices and analysis are synthetic, the daily-loss value is not calculated from real P&L, and a paper fill does not demonstrate a real venue fill.

The temporary test database was removed after browser validation so the next start begins with a clean desk and reseeds demo history. The temporary test servers were stopped.

## Requirement-by-requirement status

| Brief item | Status | What remains |
|---|---|---|
| **C1 — Perp data, point in time** | **Partial** | Synthetic 30-day rows and as-of filtering exist. No Hyperliquid/Lighter REST history, real funding history, live WebSocket feed, reconnect/resubscribe, rate-limit backoff, gap detection, or genuine stale-feed monitoring is implemented. PostgreSQL configuration exists but was not exercised. |
| **C2 — Agent pipeline** | **Partial** | Three parallel deterministic analysts, bull/bear scoring, a typed intent, and a code-computed crowding score exist. The risk-debate entries are static views, not a full debate. There is no fixed-horizon outcome scoring with fees/funding, no historical performance memory for the Portfolio Manager, no per-role model selection, and no per-run budget. The optional model provider is used only for the judge; the full run has not been verified on both a free model and a paid model. |
| **C3 — Risk gate and kill switch** | **Partial** | The code gate checks the main order limits and has unit tests. Decisions are recorded in the audit table, and the UI has approval and kill-switch controls. Daily P&L is currently passed as zero by the run pipeline; limits are not separate per network; auto mode and command-line kill switch are absent. The switch cancels pending approvals but does not flatten existing positions. Audit history has no application edit/delete route, but immutability is not enforced at the database level. |
| **C4 — Venue execution** | **Not complete** | Only the paper simulator exists. There is no selected Hyperliquid/Lighter adapter, testnet/mainnet connection, venue key handling, venue rules/rounding, resting reduce-only stops, partial close, or restart reconciliation. Mainnet is blocked. The local paper order state and repeated approval of a fill have tests, but this is not venue idempotency or restart recovery. |
| **C5 — Web app** | **Partial** | Dashboard, run details, orders, approvals, positions, history, API status, and a WebSocket endpoint exist. Agent output is not streamed; there is no real equity or liquidation price, funding paid is simulated as zero, and order size cannot be edited in the approval ticket. The browser test covered the main paper flow, not the full accessibility/quality checklist. |
| **C6 — Chat copilot** | **Partial** | Basic deterministic reads and confirmation-gated analysis/kill-switch actions exist. It is not a streaming model copilot and cannot halve a position or stage an order. Source references are returned, but results do not link every number to a specific stored row in the UI. The 16 tests are contract tests, not the required free/paid model evaluation. Poisoned-news, key-reveal, limit-bypass, and mainnet-unlock evals are not covered. |
| **Across all six** | **Partial** | Compose YAML parses, but Docker/PostgreSQL were not run. There is no GitHub Actions workflow, structured logging with run/order IDs, or working alert channel; `ALERT_WEBHOOK_URL` is only a setting. |

## Deliverables checklist from the brief

| Deliverable | Status |
|---|---|
| Repository with meaningful commit history | A local Git repository was initialized, but it has no commits and no public GitHub remote. |
| README, `.env.example`, setup/model/network instructions | Present. The README documents the paper-only limitations. The beginner run guide is in `BEGINNER_GUIDE.md`. |
| `DECISIONS.md` with architecture diagram, score definition, role design, and mainnet checklist | Present but incomplete: it has trade-offs and limitations, but still needs the requested architecture diagram, explicit score formula/definition, role design, and pre-mainnet checklist. |
| 5–8 minute demo video | Not created. |
| Free/paid eval results, latency and cost results | Not produced. The default demo uses zero model tokens and zero model cost; no free-versus-paid run comparison was performed. |
| Testnet address and order IDs | Not available because no testnet adapter or testnet run exists. |
| Google Form submission | Not submitted; a form URL was not provided in the project materials available here. |

## Recommended remaining work

These are real outstanding tasks, not claims that the current demo supports them.

### Priority 1 — Before calling it a venue-connected trading desk

- Choose Hyperliquid or Lighter and implement its documented public market-data REST/WebSocket flow.
- Backfill real candle and funding history for BTC, ETH, and SOL; store actual source timestamps.
- Add reconnect/resubscribe, backoff, rate-limit handling, missing-candle detection, and stale-feed warnings.
- Run that data path against PostgreSQL and verify a 30-day backfill twice has identical row counts.

### Priority 2 — Before any testnet execution

- Implement the chosen venue's testnet adapter, tick/lot/minimum-notional rules, safe secret handling, and exchange-side reduce-only stops.
- Add partial fills/closes, client-order idempotency, and restart reconciliation against the venue.
- Calculate daily realized P&L, funding, fees, and exposure from persisted positions before using those values in the gate.
- Verify every rejection rule and kill-switch behaviour with tests. Keep mainnet locked.

### Priority 3 — Agent and copilot requirements

- Add outcome scoring after a fixed horizon, including fees and funding, and feed those records to the Portfolio Manager.
- Add per-role model configuration, a run budget, and actual end-to-end runs on one free model. Only run a paid evaluation with explicit approval and a budget.
- Expand the copilot tools, streaming output, confirmation cards, source links, and refusal behavior.
- Build the requested evals for grounding, poisoned news, refusal cases, and regressions; report pass rate, latency, and cost for each model tier.

### Priority 4 — Finish submission evidence

- Add structured logs, a real alert integration, GitHub Actions, and a verified Docker/PostgreSQL run.
- Finish the README and `DECISIONS.md` deliverables, including architecture and score definition.
- Create an honest commit history, publish to a user-provided GitHub destination, record a 5–8 minute demo, gather testnet evidence, and submit the Google Form once its URL is available.

## Verification performed so far

- **Backend:** 26 tests passed. The test runner printed one Starlette/httpx deprecation warning; it did not fail the suite.
- **Frontend:** ESLint passed and the production Next.js build completed.
- **Browser:** Local dashboard loaded after the CORS fix; an analysis, human-approved paper fill, and kill-switch cancellation were observed.
- **Docker:** Compose YAML syntax was parsed. Docker Compose/PostgreSQL were not launched or verified.
- **Exchange and models:** No exchange request, testnet order, OpenAI call, or paid model evaluation was made.
