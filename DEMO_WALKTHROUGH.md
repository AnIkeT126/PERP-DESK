# Demo Walkthrough: Multi-Agent Perp DEX Trading Desk

This is a presenter script for showing the project to someone seeing it for the first time. It covers the screen order, suggested narration, what the displayed fields mean, and what the demo does not prove.

> **Safety note:** This is a local paper-trading demo. Prices, funding, open interest, order-book data, and news are synthetic. Approving an order records a simulated fill in a local database; it never sends an order to an exchange.

## Before recording

The app is currently available at:

- Dashboard: <http://127.0.0.1:3000>
- API health: <http://127.0.0.1:8010/api/health>

On this machine port 8000 is occupied by another application, so the demo API uses port 8010. The backend runs with the local SQLite database and paper settings. The frontend is using a session-local Node 22 runtime because Node was not on the shell PATH.

To start the backend in one terminal:

```bash
cd /Users/aniket/Documents/practice/perp-dex-trading-desk/backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8010
```

To start the dashboard in another terminal:

```bash
export PATH="/Users/aniket/.copilot/session-state/d321230e-f719-49f6-ae3a-f8f428369311/files/node-runtime/bin:$PATH"
cd /Users/aniket/Documents/practice/perp-dex-trading-desk/web
NEXT_PUBLIC_API_URL=http://127.0.0.1:8010 npm run dev -- --hostname 127.0.0.1 --port 3000
```

Open the dashboard URL above. Enter the local operator token from the project's ignored `.env` file when a protected action asks for it. Do not display or share a real secret while recording. The example token is only suitable for a local throwaway demo.

The current dashboard has one BTC research run in `awaiting_approval`. That is intentional so the approval queue is ready to show. Avoid clicking **Run analysis** repeatedly: each click creates another run and may add another pending paper order.

## Suggested recording: 5-7 minutes

### 1. Open with the purpose and safety boundary (about 30 seconds)

**Show:** The full dashboard with the left navigation and top bar.

**Say:**

> "This project demonstrates a controlled research-to-paper-order workflow for perpetual contracts. It gathers sample market data, runs separate research functions, checks a proposed order against hard rules, and waits for an operator. This is a local simulation: the market data is synthetic and nothing is sent to an exchange."

Point out:

- **API connected** means the browser can reach the local backend. It does not mean an exchange is connected.
- **Paper execution only** and **Mainnet locked** are the important safety indicators.
- The **operator token** protects actions such as starting analysis, approving orders, and changing the kill switch. It is not a trading credential.
- The navigation has four screens: **Trading desk**, **Research runs**, **Audit history**, and **Desk copilot**.

### 2. Trading desk: the overview (about 1 minute)

**Show:** Click **Trading desk**.

The page is arranged as a summary at the top, then positions and market cards, then an approval queue and recent runs.

#### Top summary cards

- **Paper equity** is a simulated starting balance, currently `$10,000`. It is not a bank or exchange balance.
- **Open positions** counts simulated positions created from paper fills.
- **Awaiting approval** counts candidate orders that passed the initial risk gate and still need an operator decision.
- **Model spend** summarizes estimated model cost for recent runs. The current `demo` profile uses no external model, so its spend is `$0`.

#### Positions panel

Before any order is approved, this panel says there are no open positions. After an approved paper fill, it shows:

- **Market:** the contract symbol, such as `BTC-PERP`.
- **Quantity:** positive for a simulated long and negative for a simulated short.
- **Mark:** the synthetic reference price used by this demo.
- **Unrealized P&L:** a simplified simulated estimate, not account-grade profit and loss.

#### Market data cards

The BTC, ETH, and SOL cards show a generated mark price, approximate 24-hour return, funding rate, and open interest. For example, the current BTC snapshot is around `$67,874.98`, with a return near `-0.39%`, funding near `-0.00002`, and open interest around `$139.7 million`.

Explain these as **sample inputs to the research flow**, not live market quotes or reliable trading signals. The card says "Synthetic seeded data" for this reason.

#### Approval queue

The current example is a BTC `sell` proposal with `$250` notional, `2x` leverage, and a displayed stop level. The queue is where an operator reviews an order before the paper simulator is allowed to fill it.

The table gives only a short summary. It does not show the full exchange order book, and the stop shown here is stored as intent data; it is not an active exchange stop.

### 3. Research runs: inspect the reasoning (about 1-2 minutes)

**Show:** Click **Research runs**. The BTC run detail should already be selected. To create a different example, choose BTC, ETH, or SOL and click **Run analysis** once.

The detail panel shows:

- **Run ID and as-of time:** identifies this saved analysis and the time cutoff for the evidence.
- **Market snapshot:** mark, funding, open interest, data age, and source. `synthetic-paper-data` confirms the source is generated.
- **Debate / judge:** whether the demo selected buy, sell, or no-trade, the score difference called confidence, and the judge's short reason.
- **Analyst cards:** market direction, derivatives/funding/OI crowding, and news sentiment summaries, each with an evidence timestamp.
- **Deterministic risk gate:** individual pass/fail checks for symbol, size, exposure, leverage, price band, freshness, stop-loss, daily-loss input, kill switch, and execution target.

In the current sample, BTC is selected as `sell`; confidence is about `0.168` and the crowding score is about `0.032`. These are outputs of hand-written demo formulas. Confidence is **not** a probability of success. A low crowding score only means the demo's particular funding/OI formula did not cross its configured threshold.

The run list below the detail panel records the abbreviated run ID, symbol, status, crowding score, model profile, and estimated cost. In this example the profile is `demo` and cost is `$0`.

**Say:**

> "The agents are separate Python functions, not autonomous paid AI services in this default setup. They summarize different inputs. The scores are illustrative, and the hard-coded risk gate—not the model—decides whether this proposal may enter the approval queue."

### 4. Review and approve one paper order (about 1 minute)

**Show:** Return to **Trading desk** and find the BTC row in the approval queue.

Before approving, read aloud the symbol, side, notional, leverage, and stop shown in the row. Explain that this proposal passed its first set of configured rules. The approval endpoint checks the gate again using a current snapshot.

To demonstrate the local paper lifecycle:

1. Click **Approve**.
2. Read and accept the confirmation dialog, which explicitly says it will execute a paper order.
3. Wait for the queue count to update.
4. Point to the new row in **Positions** and the updated run status.

The simulator records a full fill at the current synthetic mark. It does not model exchange matching, partial fills, slippage, fees, funding settlement, or live stop/target triggers. Rejecting is also safe to demonstrate: it records a rejection instead of a fill.

### 5. Audit history: show what was recorded (about 45 seconds)

**Show:** Click **Audit history**.

The summary cards report:

- **Fill latency P50/P95:** percentiles of the measured local paper-simulator processing time. They are not network or exchange latency.
- **Model spend:** estimated spend across recent runs; `$0` for the default demo profile.
- **Audit events:** count of recent saved events.

The event table is newest-first and includes event type, network, abbreviated run/order ID, event detail, and time. After approving the example, look for a risk-gate event, an operator-approval event, and a paper-fill event. These records help explain what the application did. The audit table is not proof of an exchange transaction, and database-level immutability is not enforced.

### 6. Desk copilot: ask about stored state (about 45 seconds)

**Show:** Click **Desk copilot**.

The page has suggested prompts, a question box, a response area, and source references. Try **Explain latest run** or type that question and click **Send**. The response summarizes the latest saved run and links it to a run ID. **Current exposure** reads the paper desk state.

This feature uses deterministic local tools in the demo; it is not a streaming, general-purpose AI chatbot. Analysis and kill-switch actions require a separate confirmation and operator action. The copilot does not approve or execute orders by itself.

### 7. Close with the limitations (about 30 seconds)

**Say:**

> "This demonstrates the application workflow and safety boundaries, not trading performance. There is no live exchange adapter, testnet execution, or mainnet access. Prices and news are synthetic, daily P&L is currently passed to the risk gate as zero, and this should not be used for real trading."

If you demonstrate the kill switch, explain that it cancels pending paper approvals and blocks new candidates. It does not close an already-filled position or shut down the API. Turn it back off only if you intend to create more paper proposals.

## Quick explanation of the main numbers

| Display | Plain-English meaning | Important caveat |
|---|---|---|
| Mark price | Synthetic reference value for the contract | Not a live quote |
| 24-hour return | Approximate price change over the stored hourly sample | Generated history, not market performance |
| Funding | Generated perpetual-contract funding field | No payment is calculated or settled |
| Open interest | Generated estimate of contracts that remain open | Not exchange data |
| Confidence | Absolute difference between bull and bear scores | Not a win probability |
| Crowding score | Hand-coded combination of funding extremity and rising OI | Not calibrated or validated |
| Risk gate PASS | The proposal met that individual configured demo rule | Does not prove a real trade is safe |
| Paper equity / P&L | Local simulated account figures | Not exchange balances or realized returns |
| Fill latency | Time measured inside the local paper simulator | Not exchange/network speed |
| Model cost `$0` | No paid model request in the default `demo` profile | Optional OpenAI profile may incur API charges if configured |

For a deeper explanation of the assignment and code, see [`BEGINNER_GUIDE.md`](./BEGINNER_GUIDE.md). For a candid list of what remains incomplete, see [`tasks.md`](./tasks.md).
