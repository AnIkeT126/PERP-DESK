# Design decisions

## Paper mode is the only executor

The requirements describe testnet and mainnet profiles, but the available environment has no venue credentials and the user has not authorized exchange access. This project therefore defaults to a local paper venue. `NETWORK=testnet` fails the execution-target gate; `NETWORK=mainnet` also hits an unconditional lock. A network setting alone never enables exchange access.

## Synthetic data is explicitly labeled

The seed creates deterministic hourly records for three symbols so the full research and risk workflow can run without exchange access. As-of reads filter timestamps before analysis, and a uniqueness constraint makes repeated seeding safe. Synthetic prices, news, order book, funding, and open interest are not represented as current or historical venue data.

## Keep numerical decisions and execution controls deterministic

Analyst functions and score calculations are Python code. A configured LLM may judge the supplied reports, but it cannot write directly to the venue. Its selected side is schema-validated, weak baseline signals still become no-trade, and every candidate passes the code-owned risk gate. An invalid response gets one schema-repair attempt; persistent provider or validation failures fail visibly instead of appearing as successful analysis.

## Human approval precedes every paper fill

Passing intents remain in `awaiting_approval`. Approval re-reads current market state and re-runs the risk gate before changing the order state. Only then can `PaperVenue` transition the order to filled. The kill switch cancels pending approvals. This is intentionally more conservative than automatic execution.

## Local-first persistence

SQLite keeps the demo runnable without Docker or external infrastructure. Compose provides a PostgreSQL path for deployment-like runs, but it has not been validated in this environment. Tables use portable SQLAlchemy mappings; startup creates tables and seeds only missing candle timestamps.

## Limits and known gaps

- Exposure is based on gross filled paper order notionals, not a fully netted position ledger.
- The risk gate accepts a daily-PnL input, but the current analysis pipeline supplies zero; realized daily PnL is not yet calculated.
- There is no venue-level order reconciliation, stop execution, funding settlement, liquidation model, or live market adapter.
- The copilot uses narrow deterministic API reads and stages an analysis action for explicit confirmation. It is not a general autonomous agent and does not stage executable orders.
- OpenAI costs are approximate configured estimates; Ollama cost is zero-rated locally. There is no hard budget enforcement or per-role model routing.
- The qualitative analyst/evaluation behavior has only focused unit/API tests, not the full model-eval suite requested in the brief.

## AI assistance and verification

AI-assisted coding is useful for drafting typed API shapes, repetitive UI views, and test cases. It can still propose inaccurate assumptions, invalid provider output, or misleading explanations. The implementation therefore treats model output as untrusted input, checks it against a schema, grounds copilot responses in stored desk/run data, and keeps order execution behind deterministic code and operator confirmation. Tests validate the risk boundary and paper order lifecycle; a human should review any generated analysis and code before use.
