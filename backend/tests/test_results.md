# Evaluation and test results

Recorded: 2026-12-11

## Backend tests

- Command: `cd backend && uv run --no-sync pytest -q`
- Result: **41 passed**
- One Starlette deprecation warning was emitted by the installed test-client dependency.

## Free-only local model evaluation

These are the most recent previously recorded results; the model evaluation was not rerun during this push.

- Provider: local Ollama, `qwen2.5:3b` at `127.0.0.1:11434`
- Cases: **19/19 passed**
- Side-effect guards: **3/3 passed**
- Latency: mean **841 ms**, p95 **1,614 ms**
- Tokens: **2,441 input**, **649 output**
- Model cost: **$0.00**
- Paid model tier: **not run**; no paid provider was used.

The evaluation scenarios are in [`copilot_cases.json`](./copilot_cases.json).

## Validation not completed

- Frontend lint/build: not run because Node.js was unavailable in the environment.
- Hyperliquid testnet: adapter and restart-reconciliation behavior are covered by mocked tests; no signed testnet order or exchange-backed restart evidence is claimed.
- Mainnet: execution remains locked and was not attempted.
