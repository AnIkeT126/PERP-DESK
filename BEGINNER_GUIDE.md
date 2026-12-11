# Beginner's Guide to the Perp DEX Trading Desk

This guide is for someone opening this project for the first time. You do not need to know trading or programming to follow the overview. Run the app only in its paper/demo mode.

> **Important:** This project does not connect to a real exchange. The prices and news are made-up demo data. Approving an order creates a simulated paper fill, not a real trade. This is for learning and demonstration, not financial advice.

## 1. What problem does the project address?

### The problem statement in plain English

The assignment is asking for a small software desk that can help an operator examine perpetual-contract markets and manage a proposed trade through a controlled workflow. It is not simply asking for a chart, a chatbot, or a program that guesses whether a price will rise. It asks for several connected parts:

1. **Get the evidence.** Gather price history and market context such as funding, open interest, order-book data, and news. Keep the timestamps so a research run can be tied to the information that was available at that time.
2. **Analyze the evidence in different ways.** Separate research jobs should examine price movement, derivatives conditions, and news rather than mixing every input into one unexplained answer.
3. **Make a decision that can be inspected.** Compare a possible buy idea with a possible sell idea. Show the evidence and reasoning, and allow “no trade” when the evidence is weak or a risk rule says not to proceed.
4. **Turn an idea into a precise proposal.** Describe the symbol, direction, size, price, leverage, and protective levels in a structured order intent. A paragraph saying “buy BTC” is not precise enough to send safely to a venue.
5. **Apply independent safety rules.** Check the proposal against hard limits. These checks must be code rules, not just advice from the research agent or language model.
6. **Keep a person in control.** The operator should see a proposed order and explicitly approve or reject it. A research result should not silently become a trade.
7. **Execute and record the result.** A complete desk needs an execution connection, order-state tracking, and a reliable history of what the system decided and what the venue did.
8. **Make the workflow understandable.** A dashboard should let an operator see the market snapshot, research, risk checks, pending approvals, orders, and history.

The assignment is therefore both a **research problem** and a **systems-safety problem**. A plausible market opinion is not enough. The software also needs to avoid using future information by mistake, reject invalid orders, handle failures, prevent duplicates, and make its actions reviewable.

### Why is this problem difficult?

- **Market data arrives from different places and at different times.** Prices, funding, open interest, and news need timestamps and consistent symbols. If a historical run accidentally sees information published later, its result is misleading; this is called *look-ahead* or *future-data leakage*.
- **Signals can disagree.** Price momentum may look positive while funding is unusually high or news is negative. The system needs to preserve those differences rather than pretending that one number proves what will happen.
- **A language model can produce convincing but incorrect text.** It should not be trusted to enforce account limits or invent facts. For that reason, a robust design uses the model only as one constrained research component, validates its output, and keeps deterministic risk checks separate.
- **An order is a real operational action, not just a sentence.** Venues impose their own quantity increments, minimum sizes, price rules, and state transitions. A submitted order may be rejected, partially filled, cancelled, or left open.
- **Risk needs current account and position data.** A maximum size check is only meaningful if the system has accurate current exposure, realized losses, and venue state. Missing or stale data can make a seemingly safe order unsafe.
- **The desk must remain explainable.** After a decision, an operator needs to answer: What data was used? What did each analyst report? Which risk checks passed or failed? Who approved the action? What actually filled?

### What solution does this project implement?

This repository implements a **local paper-trading slice** of that workflow. Its path is:

**synthetic market history → point-in-time snapshot → three research functions → buy/sell/no-trade decision → typed order proposal → deterministic risk gate → human approval → simulated paper fill → saved history and dashboard**

Here is what happens at each step.

#### Step 1: Start the desk and prepare its data

When the backend starts, it creates the database tables and seeds 30 days of hourly sample rows for BTC, ETH, and SOL if those rows are missing. Each row contains generated candle values, funding, open interest, and a mark price. It also creates two generated news items. The data is deterministic and labelled synthetic so the app can be explored without an exchange account.

The dashboard asks the backend for market snapshots and history. If an operator starts a run with an `as_of` time, the backend selects market rows and news no later than that cutoff. This is a useful demonstration of point-in-time queries: a past analysis should not use records that were published afterward. The freshness check separately measures the age of the latest available market row.

**Important distinction:** this demonstrates the shape of an ingestion and historical-data workflow; it does not ingest a real exchange feed, verify real source timestamps, detect missing live updates, or reconnect to a venue.

#### Step 2: Run separate research jobs

For each requested symbol, the backend builds one snapshot and runs three small Python functions in parallel:

- The **market analyst** looks at the approximate 24-hour price return and labels it uptrend, downtrend, or range-bound.
- The **derivatives analyst** reports the funding rate and 24-hour open-interest change, then calculates a demo crowding score. Funding is normalized against `0.0005`, OI growth against `2%`, and the normalized values are combined with weights of 65% and 35%. The result is clipped to the range 0–1.
- The **news analyst** averages the sentiment values of the timestamped news items available at the run cutoff.

These are called “agents” in the user interface and assignment because they have different analysis roles. In this default implementation they are ordinary deterministic Python functions, not autonomous AI systems. Their output is saved as reports so the operator can inspect what each function contributed.

#### Step 3: Compare the two possible directions

The program calculates a bull score and a bear score from the price return, average news sentiment, and funding. In simplified code terms:

- `bull = clamp(0.50 + return_24h × 25 + sentiment × 0.25 - funding × 80)`
- `bear = clamp(0.50 - return_24h × 25 - sentiment × 0.25 + funding × 80)`

`clamp` means the result is kept between 0 and 1. The program compares the scores. If their difference is less than `0.035`, it selects `no_trade`; otherwise, the higher score supplies the baseline direction. The optional judge profile can select `buy`, `sell`, or `no_trade` from the saved reports, but it cannot make a trade by itself. In the default `demo` profile the judge simply uses the rule-based baseline.

These scores are hand-written demonstration formulas. They are **not** trained probabilities, measured win rates, or proof that a trade is profitable. The displayed confidence is the absolute distance between the scores, not the chance of winning.

#### Step 4: Build a structured order proposal

If the run has a direction and the crowding score is below `0.92`, the code proposes an order with these demo defaults:

- `$250` notional value;
- `2x` leverage;
- a limit price equal to the current synthetic mark;
- a stop-loss 1.5% away from the mark (below for a buy, above for a sell);
- a take-profit 3% away from the mark (above for a buy, below for a sell);
- `GTC` time-in-force and `reduce_only=false`.

The proposal also includes a unique client order ID, a short thesis, and an invalidation description. These fields make the proposal structured and inspectable. They do not mean the stop or target has been placed at an exchange.

If the research says `no_trade`, or crowding is at least `0.92`, no order proposal is created. If a proposal fails a risk check, its status becomes rejected rather than awaiting approval.

#### Step 5: Enforce the deterministic risk gate

Before a proposal can enter the approval queue, backend code checks it against the configured rules. The default limits include a `$1,000` maximum order, `$2,000` maximum exposure per symbol, `$5,000` maximum total exposure, and `3x` maximum leverage. It also checks:

- the symbol is BTC, ETH, or SOL;
- the limit price is within 5% of the mark;
- market data is no more than 7,200 seconds old;
- an opening order has a stop-loss;
- the daily-loss input has not crossed the configured `$500` limit;
- the kill switch is clear; and
- the execution target is the paper venue on the paper network.

Every check returns a pass/fail result and a reason, which is shown in the run details. This is valuable because a reviewer can see *why* an order was allowed or blocked instead of seeing only a final green or red label.

There are important limitations: the run pipeline currently supplies daily P&L as zero, so the daily-loss check is not monitoring actual account performance. Exposure is based on the demo's recorded filled paper orders and is not a full live portfolio or margin calculation. Passing the gate means only that this proposal passed these configured demo rules; it does not mean a real trade is safe.

#### Step 6: Ask for an operator decision, then simulate execution

A proposal that passes the gate gets the status `awaiting_approval`. The dashboard lets the operator approve or reject it. Approval requires the operator token and **runs the risk gate again** against a current snapshot, so a change such as an enabled kill switch can prevent approval.

If approved, the paper venue moves the order through `submitted`, `acknowledged`, and `filled`, then records the current synthetic mark as the fill price. This happens inside the local application; no request is sent to Hyperliquid, Lighter, or any other exchange. The paper venue does not model a queue, partial fills, slippage, trading fees, funding settlement, or automatic stop-loss/take-profit triggers.

The kill switch cancels orders still waiting for approval and blocks new candidates. It does not stop the backend process, cancel a real exchange order, or close a filled position.

#### Step 7: Save the run and show it on the dashboard

The backend saves runs, order records, and audit events in the configured database. The run result contains the market snapshot, analyst reports, decision, proposed intent, risk checks, model usage, and status. Approval, rejection, risk-gate, kill-switch, and simulated-fill actions are recorded as events. The dashboard reads this information through the API and shows current demo market values, analysis details, pending approvals, orders, and history.

For local development the database is SQLite. The project also has Docker Compose configuration for PostgreSQL, but that deployment path has not been verified end to end. The UI polls the API for updates; the presence of a WebSocket endpoint does not mean the research agents stream their reasoning.

### Example: what one run means

Suppose you choose BTC and click **Run analysis**. The app does not ask “What will Bitcoin do tomorrow?” It reads the stored synthetic BTC rows up to the selected time, calculates the sample return/funding/OI values, and gives those same inputs to the three analysts. The bull and bear formulas produce comparison scores. If one side is sufficiently ahead and crowding is not too high, the app creates a `$250` paper proposal and shows each risk check.

If every check passes, you see an approval request. You can reject it, or approve it and watch the local simulator mark it filled. The fill is evidence that the **local workflow** ran—not that an exchange accepted an order, that a stop-loss is active, or that the idea would make money.

### What has been implemented versus what the full assignment calls for

| Area | Implemented in this project | Not implemented in this build |
|---|---|---|
| Market data | Repeatable synthetic hourly history, generated order-book snapshots and news, and as-of filtering | Real Hyperliquid/Lighter history or live feed, gap detection, reconnect/resubscribe, rate-limit handling, or verified stale-feed alerts |
| Research | Three parallel deterministic analysts, bull/bear comparison, crowding rule, and a demo judge; optional Ollama/OpenAI judge profiles | Production-calibrated signals, full debate, historical strategy evaluation, or a full free/paid model-quality evaluation |
| Order safety | Typed proposal, configurable hard checks, approval/rejection endpoints, second gate check at approval, and a paper kill switch | Verified account-wide live exposure, real daily P&L, exchange-specific order rules, or automatic position management |
| Execution | Local paper order states and simulated fill | Hyperliquid/Lighter adapter, testnet execution, real stops, partial fills, restart reconciliation, or mainnet execution |
| User experience | Dashboard for market data, run analysis, approval queue, order/history details, and API status | Streaming agent reasoning, real account equity/liquidation, and a fully venue-connected operator desk |
| Operations | SQLite local database, tests, and Compose configuration | Verified Docker/PostgreSQL runtime, production monitoring/alerts, and the remaining submission evidence described in [`tasks.md`](./tasks.md) |

So the accurate description is: **the project implements an end-to-end local paper/demo workflow and documents the boundaries; it is not a completed live trading system.** The market values and news are generated, the default model profile makes no external model call, and no exchange orders are sent.

### Finance and trading background, from the beginning

You do not need to know these terms before opening the app. This section explains the ideas behind the assignment and the labels you will see.

#### 1. What is a market?

A **market** is a place where people offer to buy and sell something. In this project, that “something” is a contract whose value follows Bitcoin (BTC), Ether (ETH), or Solana (SOL).

- A **price** is the amount buyers and sellers currently agree to exchange at. In a real market, different venues can show slightly different prices.
- A **buyer** wants to buy. A **seller** wants to sell.
- **Supply and demand** means how much people are willing to sell and buy. If buyers are more eager than sellers, the price may rise; if sellers are more eager, it may fall. This is a general explanation, not a guarantee.
- **Liquidity** means how easy it is to buy or sell without moving the price much. A market with more available buyers and sellers is usually more liquid.
- **Volume** is how much traded during a time period. Volume is not the same thing as open interest: volume counts completed trades; open interest counts contracts that remain open.
- **Volatility** means how much and how quickly the price moves. A volatile market can move sharply in either direction.
- A **spread** is the difference between the best available sell price and best available buy price. A wider spread can make a trade more expensive.
- **Slippage** is the difference between the price you expected and the price you actually get. It can happen when prices move or there is not enough liquidity.

The project does not connect to a real market, so its displayed market conditions are generated examples. They do not measure real liquidity, volume, or volatility.

#### 2. What is a contract? What is a perpetual contract?

A **contract** in trading is an agreement whose value is connected to an asset or price. It is not necessarily the same as owning the asset itself.

- **Spot trading** means buying or selling the asset itself. For example, buying spot BTC means acquiring BTC in the account or wallet used by that exchange.
- A **derivative** is a contract whose value depends on something else, such as the price of BTC. A trader may gain or lose money as the contract price changes without buying the underlying BTC.
- A **perpetual contract**, often shortened to **perp**, is a derivative contract with no scheduled expiry date. It can remain open until it is closed or liquidated, subject to the venue's rules.
- **BTC-PERP** in the dashboard means a perpetual contract related to BTC. It does not mean this app owns Bitcoin.
- A **DEX** is a decentralized exchange. In a real DEX, software and blockchain wallets are used to interact with markets. This project has no DEX connection: “DEX” describes the assignment, not a live feature here.
- A **venue** is the exchange or trading platform where an order would be sent. The assignment asks the developer to choose Hyperliquid or Lighter. Neither is connected in this build.

#### 3. Long, short, leverage, and a small example

- **Long** means a position that generally benefits if the contract price rises. In the app, `buy` represents this direction.
- **Short** means a position that generally benefits if the contract price falls. In the app, `sell` represents this direction. A short position can lose money if the price rises.
- A **position** is the amount of a contract currently held in one direction. It can be long or short.
- **Notional value** is the approximate market value of the position, before leverage. This app proposes a fixed notional of `$250` for a normal candidate.
- **Leverage** compares the position's notional value with the collateral set aside for it. It can make gains and losses larger relative to the collateral. It does not make the market safer.
- **Margin** is collateral required by a venue to keep a leveraged position open. Real venues have detailed initial-margin and maintenance-margin rules. This demo does not calculate or reserve real margin.
- **Liquidation** is when a venue forcibly closes a position because the account no longer meets its margin rules. This demo has no liquidation engine or real liquidation price.

**Fictional arithmetic example:** If a contract costs `$100`, a `$250` notional position represents 2.5 contract units. At 2x leverage, a very simplified collateral estimate would be `$125`. If the price then rises 1%, a long position's gross price change would be about `+$2.50`; if it falls 1%, it would be about `-$2.50`. This ignores fees, funding, margin rules, and price execution. It explains the vocabulary only; it is not a forecast or a calculation performed by the demo.

#### 4. The market information used by the agents

- A **candle** summarizes prices over a time interval. This seed uses hourly candles:
  - **Open:** price at the beginning of the hour.
  - **High:** highest generated price in the hour.
  - **Low:** lowest generated price in the hour.
  - **Close:** price at the end of the hour.
  - **Volume:** generated amount traded in the hour.
- **Mark price** is a reference price a venue calculates. Real venues often use it for risk checks and liquidation rules; it can differ from the most recent trade price. This project uses a synthetic mark and does not implement a real venue's mark-price formula.
- An **order book** is a list of buy and sell offers:
  - **Bids** are prices buyers offer.
  - **Asks** are prices sellers ask for.
  - The closest bid and ask show the current spread.
  The order book in this project is generated around the synthetic mark; it is not a live list of orders.
- **Funding rate** is a periodic payment mechanism used by many perpetual contracts to help keep the contract price near its reference market. Depending on the venue and the sign convention, one side pays the other. The exact rules differ by venue. This demo generates a rate for display; it does not calculate or pay real funding.
- **Open interest (OI)** is the total amount of contracts that are still open. If OI rises, it means open contracts increased; by itself it does not tell us whether price will rise or fall.
- **News sentiment** is a rough label for whether a piece of text sounds positive or negative. The project uses two synthetic news items with made-up sentiment values. It does not read real news or social media.
- A **timestamp** says when a data record belongs. **UTC** is a standard time reference used to compare times around the world.
- **As-of time / point-in-time data** means “answer using only information available by this time.” For a run set to yesterday at noon, data from after yesterday at noon must not affect that run. This demo filters stored timestamps for that purpose.
- **Stale data** is data that is too old to trust for a current decision. A real feed needs gap detection and reconnect handling; this demo only displays the age of its most recent synthetic row and checks it against a configured limit.

#### 5. Orders and the safety fields

An **order** is a request to buy or sell. The project first creates a typed **OrderIntent**: a structured description of a proposed order. It is a proposal, not proof that an exchange accepted it.

- **Limit order:** asks to buy or sell at a chosen price or a better price. The demo only proposes limit orders.
- **Market order:** asks to trade as soon as possible at the prices currently available. The demo does not send market orders.
- **GTC** means “good till cancelled”: keep an order open until it fills or is cancelled. **IOC** means “immediate or cancel”: fill what can be filled immediately and cancel the rest. The intent schema knows these labels, but the paper simulator does not model a real venue's matching rules.
- **Stop-loss:** a price intended to trigger an exit if the market moves against the position. It is a safety plan, not a guarantee that losses stop at that exact amount.
- **Take-profit:** a price intended to trigger an exit after a favorable move.
- In this demo, stop-loss and take-profit are stored on the proposed intent. The paper venue does **not** monitor prices and trigger these exits; they are not resting orders at an exchange.
- **Reduce-only** means an order is allowed only to reduce an existing position, not to open or increase one. The field exists in the schema, but position-closing workflows are not implemented.
- **Thesis** is the reason the agent suggests an order. **Invalidation** is the condition that would make that reason no longer hold.
- **Client order ID** is a unique label attached by a client to an order request. It helps identify retries. This demo stores unique IDs locally but does not prove retry safety against a real exchange.
- **Fill** means an order was executed. A **partial fill** means only part of it was executed. The demo changes an approved paper order to a full fill at the current synthetic mark; it does not model partial fills or slippage.
- **Order lifecycle/status** describes what stage an order is in: `awaiting_approval`, `submitted`, `acknowledged`, `filled`, `cancelled`, `rejected`, or `expired`. The code defines transitions, but only the paper path is currently exercised end to end.

#### 6. Risk, account value, and performance

- **Equity** is the account's total value, including available funds and positions, according to a venue's rules. The dashboard's `$10,000` is only a simulated starting number.
- **Exposure** is how much market value the account is affected by. This project's limit checks add up gross paper order notionals; they do not yet calculate a complete net portfolio or real margin.
- **P&L** means profit and loss:
  - **Unrealized P&L** is the estimated gain or loss on a position that is still open.
  - **Realized P&L** is the gain or loss after a position is closed.
  - This project displays a simplified simulated P&L. It is not connected to account balances.
- **Trading fee** is what a venue may charge for a trade. This demo does not model venue fees.
- **Funding paid** is funding a position has paid or received. The dashboard currently reports it as simulated zero; no funding settlement is implemented.
- A **risk gate** is a set of ordinary program rules that must pass before an order can be approved. The gate is not an AI opinion.
- The gate checks the allowed symbol, maximum order notional, symbol and total exposure, leverage, distance from mark price, data age, required stop-loss, daily-loss input, kill switch, and whether the target is paper mode.
- A **price band** is the allowed distance between an order's limit price and the reference mark. The default example permits up to 5%.
- A **daily-loss limit** should stop new risk after too much loss in one day. The gate has this check, but the current run pipeline supplies daily P&L as zero. It is therefore not a functioning real daily-loss monitor yet.
- A **kill switch** is a control to stop new orders. In this build it cancels pending paper approvals and blocks new candidates; it does not shut down the API or close filled positions.
- **Audit log** is the saved history of runs, risk decisions, approvals, and paper fills, used to explain what happened later.

#### 7. The scores shown in a research run

The default analysis uses simple demonstration formulas, not a trained or backtested trading strategy:

- It computes a **bull score** from recent generated price movement, generated news sentiment, and funding.
- It computes a **bear score** from the same fields with the opposite directional signs.
- Both scores are limited to a range from 0 to 1. Those numbers are comparison scores, not calibrated probabilities.
- **Confidence** in the dashboard is the absolute difference between the bull and bear scores. For example, `0.168` means the scores differed by 0.168; it does **not** mean there is a 16.8% or 83.2% chance of winning.
- If the difference is below `0.035`, the demo chooses `no_trade`. A judge then selects buy, sell, or no-trade from the reports. In the default `demo` profile the judge uses the rule-based baseline.
- **Crowding score:** the code measures how unusual the absolute funding rate is and whether OI is rising. In simplified terms, it normalizes funding against `0.0005` and OI growth against `2%`, then combines them as `65% funding + 35% rising OI`. The score is clipped to a 0–1 range. At `0.92` or higher this demo chooses no trade.

This crowding calculation is an example of turning the assignment's “extreme funding while OI is climbing” hunch into code. Its thresholds and weights are not validated against real markets. A higher score means “the demo rule sees more of these two conditions,” not “the market will go down.”

#### 8. Paper, testnet, mainnet, and models

- **Paper mode** means simulated orders and fills. No real money is sent.
- **Testnet** is a separate practice environment provided by some exchanges. It usually uses test funds, but still requires venue integration and credentials. This build has no testnet adapter.
- **Mainnet** is the real venue/environment where real assets and orders may be involved. This build blocks mainnet execution.
- **Model / LLM:** an optional language model can read the analyst reports and select a side. The default `demo` profile does not call an LLM. Ollama can run a model locally; OpenAI is an optional paid API profile and requires a user-provided API key.
- **Token** can mean a piece of text counted by an LLM provider. The `OPERATOR_TOKEN` in `.env` is different: it is a local password-like value that protects write actions in this demo.

None of these terms turns the demo into a live exchange connection. The real-world rules vary by venue and country; this guide is only a plain-English introduction to the fields in this project.

## 2. How to navigate the code

Start at the project folder. Its main parts are:

```text
perp-dex-trading-desk/
  .env
  .env.example
  README.md
  BEGINNER_GUIDE.md
  DECISIONS.md
  docker-compose.yml
  backend/
    app/
    tests/
  web/
    src/app/
```

### Files in the project folder

| File | What it does and why it matters |
|---|---|
| `.env` | Your local settings, including the operator token. It is hidden on macOS and ignored by Git so it should not be uploaded. In this local demo, the token is `local-demo-change-me`. |
| `.env.example` | A template showing settings a new copy of the project needs. If `.env` is missing, copy this file to `.env`, then edit the copy. |
| `.gitignore` | Tells Git not to include private settings, local databases, installed packages, and generated files. |
| `README.md` | A shorter technical overview and the original setup instructions. |
| `BEGINNER_GUIDE.md` | This step-by-step explanation for a first-time user. |
| `DECISIONS.md` | Design choices, safety decisions, and known limitations. |
| `docker-compose.yml` | Instructions for starting the API, web app, and PostgreSQL database together with Docker. |

### Backend files

The backend is the Python program. It reads the saved data, runs analysis, applies risk rules, and serves the web page.

| File | What it does and why it matters |
|---|---|
| `backend/pyproject.toml` | Lists the Python packages and development tools the backend needs. |
| `backend/uv.lock` | Records exact package versions so installs are more repeatable. |
| `backend/Dockerfile` | Instructions for packaging the backend as a Docker container. |
| `backend/app/main.py` | Starts the API and defines the web addresses (routes) used by the dashboard, such as health, market data, runs, approvals, and the kill switch. |
| `backend/app/settings.py` | Reads settings from `.env`, such as the database, operator token, safety limits, and optional model profile. |
| `backend/app/database.py` | Defines the database tables and connections. SQLite is used for local runs; PostgreSQL is available through Docker Compose. |
| `backend/app/market.py` | Creates the synthetic 30-day market history and returns data as it would have looked at a chosen time. |
| `backend/app/schemas.py` | Defines the shape and basic validation rules for API requests and proposed orders. |
| `backend/app/agents.py` | Runs the three research functions, compares bull/bear scores, creates a proposed order, calls the risk gate, and saves the run. |
| `backend/app/risk.py` | Checks hard limits such as allowed symbols, order size, leverage, data freshness, stop-loss, kill switch, and paper-only execution. |
| `backend/app/model_gateway.py` | Selects the demo, Ollama, or optional OpenAI judge. The default `demo` profile does not make an external model call. |
| `backend/app/venue.py` | Simulates order-state changes and paper fills. It does not connect to an exchange. |
| `backend/app/__init__.py` | Marks the `app` folder as a Python package so Python can import its files. |

### Backend tests

Tests are small automatic checks. They use a temporary in-memory database; running them does not place trades.

| File | What it checks |
|---|---|
| `backend/tests/conftest.py` | Creates a clean temporary database for tests. |
| `backend/tests/test_api.py` | Checks API access, analysis creation, and the paper approval flow. |
| `backend/tests/test_risk.py` | Checks that unsafe order examples fail the hard risk rules. |
| `backend/tests/test_market.py` | Checks repeatable data seeding and that “as of” queries do not read future rows. |
| `backend/tests/test_execution.py` | Checks allowed and disallowed paper order status changes. |
| `backend/tests/test_pipeline.py` | Checks that an analysis run is saved with its agent outputs. |
| `backend/tests/test_copilot_evals.py` | Checks 16 expected copilot behaviours, including source references and confirmation before actions. These are software contract checks, not a human-rated test of AI quality. |

### Web app files

The web app is the page you see in your browser.

| File or folder | What it does and why it matters |
|---|---|
| `web/src/app/page.tsx` | Builds the dashboard, research run details, approval queue, history, and desk copilot. |
| `web/src/app/globals.css` | Controls the dashboard's colors, spacing, tables, and mobile layout. |
| `web/src/app/layout.tsx` | Provides the shared HTML page layout and browser tab title. |
| `web/src/app/favicon.ico` | The small icon shown in a browser tab. |
| `web/package.json` | Lists web packages and commands such as `npm run dev`, `npm run lint`, and `npm run build`. |
| `web/package-lock.json` | Locks exact JavaScript package versions for repeatable installs. |
| `web/next.config.ts` | Next.js build and development settings. |
| `web/tsconfig.json` | TypeScript compiler settings. |
| `web/eslint.config.mjs` | Rules used by the web code linter. |
| `web/.gitignore` | Tells Git to leave installed packages and generated web build files out of the project history. |
| `web/Dockerfile` | Instructions for packaging the web app as a Docker container. |
| `web/.dockerignore` | Keeps installed packages, build output, and environment files out of the web container build context. |
| `web/README.md` | Short web-only notes; the main setup guide is this file and the root README. |
| `web/next-env.d.ts` | Generated TypeScript declarations used by Next.js. Do not edit it by hand. |
| `web/AGENTS.md` | Next.js-generated notes for coding assistants; it does not run as part of the app. |
| `web/public/` | Static images and icons. Some are starter assets and are not used by the dashboard. |

### Folders you normally do not edit

These are created by install or build commands:

- `backend/.venv/` — installed Python packages for this project.
- `web/node_modules/` — installed JavaScript packages.
- `web/.next/` — generated Next.js build/development files.
- `backend/data/desk.db` — local SQLite database. It is created when the API starts.
- `backend/.pytest_cache/` — test-run cache.

Do not edit these generated folders by hand. The project can recreate them.

## 3. Basic commands: start the project step by step

These instructions are for macOS and run the app locally. You need Python 3.12 or newer, `uv`, Node.js 20.9 or newer, and npm. You do **not** need Docker for this method.

### A. Open Terminal and check the tools

Open Terminal (press **Command + Space**, type **Terminal**, and press Enter). Run:

```bash
python3 --version
uv --version
node --version
npm --version
```

If a command says “command not found,” that tool is not available in the current Terminal. Install Python/`uv` or Node.js using their official installation instructions before continuing.

On the Mac used to prepare this folder, Node.js is installed in a local directory. If `node` or `npm` is not found, run this in the same Terminal:

```bash
export PATH="$HOME/.local/node-v26.15.0-darwin-arm64/bin:$PATH"
```

Then check `node --version` and `npm --version` again. If you use another computer, install Node.js instead; that local path is specific to the prepared Mac.

### B. Confirm the local settings file

The project already has a `.env` file. It is hidden because its name starts with a dot. Its local operator token is:

```text
local-demo-change-me
```

If you are working from a fresh copy and `.env` is missing, first go to the project folder, then run:

```bash
cp .env.example .env
```

Do not overwrite a `.env` file that already has settings you need. The demo uses `MODEL_PROFILE=demo`, so it does not call OpenAI. Leave `OPENAI_API_KEY` blank and do not switch to `MODEL_PROFILE=openai` if you want to avoid paid model APIs. The operator token only protects local write actions; it is not an exchange key.

### C. Start the Python API

Keep the first Terminal window open. Copy and run these commands:

```bash
cd "/Users/aniket/Documents/practice/perp-dex-trading-desk/backend"
uv sync --extra dev
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The first command changes into the backend folder. `uv sync` installs the Python dependencies; it may need an internet connection to download them, but it does not require a paid subscription. The last command starts the API. Leave this Terminal running.

You should see a message saying Uvicorn is running on `127.0.0.1:8000`. To stop it later, click this Terminal and press **Control + C**.

### D. Start the dashboard

Open a **second** Terminal window. Run:

```bash
export PATH="$HOME/.local/node-v26.15.0-darwin-arm64/bin:$PATH"
cd "/Users/aniket/Documents/practice/perp-dex-trading-desk/web"
npm ci
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev -- --hostname 127.0.0.1 --port 3000
```

`npm ci` installs the web packages. The last command starts the dashboard. Leave this second Terminal running too. Open this address in your browser:

<http://localhost:3000>

If you move the project to a different folder, change the two `cd` paths to match the new location. To stop the dashboard, click its Terminal and press **Control + C**.

### E. Common messages

- **“Address already in use”** — something is already using that port, often a previous copy of the app. Check your other Terminal windows first; use **Control + C** there to stop the old copy. Do not kill an unfamiliar process.
- **“Operator token required” / HTTP 401** — enter `local-demo-change-me` in the dashboard's Operator Token box.
- **“Failed to fetch” / API disconnected** — check that the first Terminal still has the Python API running at port 8000.
- **`npm` or `node` not found** — use the PATH command above on this Mac, or install Node.js on the computer you are using.
- **Dependencies download slowly** — the first install uses the internet. Later starts normally reuse what was installed.

## 4. When the app opens: what to do and what results mean

### First look at the Trading desk

1. Enter `local-demo-change-me` in the **Operator Token** field.
2. Check that the page says **API connected** and **PAPER MODE**.
3. Choose a symbol such as BTC, ETH, or SOL and press **Run analysis**.
4. Open **Research runs** to read the report.
5. If an order appears in **Approval queue**, inspect it before choosing **Approve** or **Reject**.

Approving only creates a simulated paper fill. The browser asks for confirmation, and the API checks the risk limits again. It does not place a real trade.

### Understand the numbers and statuses

- **Market price, funding, open interest, and news:** generated demo values. They are not live prices or actual news.
- **Data timestamp / data age:** when the saved demo row was created and how old it is. This helps demonstrate a freshness check; it does not prove a real feed is current.
- **Market analyst:** describes the demo price movement over its lookback period.
- **Derivatives analyst / crowding score:** a code-calculated indicator based on synthetic funding and open-interest changes. It is not a probability of loss or a proven trading signal.
- **News analyst:** summarizes the included synthetic news items.
- **Bull / bear scores:** code-generated comparisons of two possible views. **Confidence is the difference between those scores; it is not the chance that a trade will win.**
- **Risk gate PASS/FAIL:** whether each hard rule passed for the proposed paper order. A failed rule means the system should not execute that candidate.
- **`awaiting_approval`:** a candidate passed the gate and is waiting for you. It has not been filled yet.
- **`filled`:** the paper simulator recorded a pretend fill after approval.
- **`rejected`:** a rule blocked the proposed candidate or an operator rejected it.
- **`no_trade`:** the system did not produce an order worth reviewing.
- **Paper equity / P&L:** demo figures only. The account starts with a simulated balance; the current P&L calculation is simplified.
- **Model spend:** zero in the default `demo` profile. The optional OpenAI profile may incur charges only if deliberately configured with an API key and selected.

### Other screens and controls

- **Approval queue:** review proposed paper orders and their notional, side, leverage, and stop.
- **Positions:** shows simulated positions after a paper fill.
- **Audit history:** shows saved analysis, risk, approval, kill-switch, and fill events.
- **Desk copilot:** can answer a few basic questions from saved demo data. It is not a general AI assistant. A suggested analysis or kill-switch action requires an explicit confirmation.
- **Kill switch:** turning it on cancels pending approvals and blocks new candidates. It does **not** stop the API server or close already-filled simulated positions.

### Is every assignment requirement covered?

No. The local demo covers the main research-to-paper-approval walkthrough, but it is not a complete live trading system.

| Area | This project currently does |
|---|---|
| Market history and point-in-time reads | Generates repeatable 30-day synthetic history. It does not download real exchange history or stream live prices. |
| Multiple analysts and debate | Runs three deterministic Python analysts in parallel and compares bull/bear scores. |
| Risk controls | Applies code-based limits, requires a stop for opening orders, logs decisions, asks for approval, and provides a kill switch. Daily-loss input is currently zero, not real profit/loss tracking. |
| Order execution | Simulates order status and fills locally. There is no exchange, testnet, or mainnet adapter. |
| User interface and saved history | Provides a local Next.js dashboard, API, database records, audit events, and copilot contract tests. |
| AI model | Uses a rule-based demo judge by default. Ollama and OpenAI are optional, not needed to run the demo. |
| External submission | A public repository, demo video, testnet proof, and Google Form submission have not been completed. |

See the technical [README](./README.md) and [design decisions](./DECISIONS.md) for the full limitations.

## 5. What Docker does in this project

Docker can run the app's parts in separate packaged environments called **containers**. Docker Compose is a helper that starts those containers together:

- **db** — PostgreSQL database.
- **api** — Python/FastAPI backend.
- **web** — Next.js dashboard.

For normal local learning, use the two-Terminal SQLite steps above. Docker is optional.

### Start with Docker

1. Install and open Docker Desktop. Wait until it says Docker is running.
2. Confirm that the project root contains `.env`. This prepared project already has one with local demo settings and the operator token. In a fresh copy, run `cp .env.example .env` from the project root.
3. In Terminal, go to the project root:

   ```bash
   cd "/Users/aniket/Documents/practice/perp-dex-trading-desk"
   ```

4. Build and start all containers:

   ```bash
   docker compose up --build
   ```

5. Open <http://localhost:3000>. Enter the operator token from `.env`. API documentation is at <http://localhost:8000/docs>.
6. To stop, click the Terminal running Compose and press **Control + C**.

The Compose setup uses PostgreSQL instead of the local SQLite file. PostgreSQL data is kept in a Docker volume named `desk-postgres`, so stopping containers does not normally delete that data. Avoid `docker compose down -v` unless you intentionally want to delete that Docker database.

Docker Desktop and the Compose runtime were not available for verification when this guide was written; the Compose configuration file itself parses, but the Docker instructions have not been tested end-to-end on this machine. Hosting on Render or another service is a later task and is not included here. Free hosting plans and their limits can change.

## Quick glossary for software and system words

- **API:** the backend's set of web addresses that the dashboard uses to ask for data or request an action.
- **Agent:** a program assigned one research task. In this project, default agents are Python functions, not separate people or paid services.
- **Append-only:** a history designed to add new events rather than silently rewrite old ones. The project records audit events, but does not enforce immutability at the database level.
- **Backfill:** loading older market records into a database. This project seeds old synthetic records; it does not backfill a real exchange.
- **Database:** an organized place to save and retrieve records. SQLite is the local option; PostgreSQL is configured for Docker Compose.
- **Idempotent:** safe to repeat without creating duplicate records. The synthetic candle seed uses a symbol/timestamp uniqueness rule.
- **Latency:** how long an operation takes. The dashboard records simple paper-fill latency; it is not real exchange latency.
- **Provider:** a service or program that supplies a model. Demo, Ollama, and OpenAI are the configured judge profiles.
- **Reconciliation:** comparing the app's saved orders/positions with the exchange's records after a restart. This is not implemented against a real venue.
- **Streaming:** delivering updates as they happen, rather than waiting for a full response. This dashboard polls the API; the backend also has a WebSocket snapshot endpoint.
- **Synthetic:** generated sample data, not collected from a real market.
