"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
type Tab = "desk" | "runs" | "history" | "copilot";
type AnyRecord = Record<string, unknown>;

async function request<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = body.detail;
    throw new Error(typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : `Request failed (${response.status})`);
  }
  return response.json();
}

function money(value: unknown) {
  return `$${Number(value ?? 0).toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
}

function readable(value: unknown) {
  return String(value ?? "—").replaceAll("_", " ");
}

export default function Home() {
  const [tab, setTab] = useState<Tab>("desk");
  const [token, setToken] = useState("");
  const [symbol, setSymbol] = useState("BTC");
  const [health, setHealth] = useState<AnyRecord | null>(null);
  const [desk, setDesk] = useState<AnyRecord | null>(null);
  const [runs, setRuns] = useState<AnyRecord[]>([]);
  const [orders, setOrders] = useState<AnyRecord[]>([]);
  const [history, setHistory] = useState<AnyRecord | null>(null);
  const [selectedRun, setSelectedRun] = useState<AnyRecord | null>(null);
  const [chatText, setChatText] = useState("");
  const [chatReply, setChatReply] = useState<AnyRecord | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [service, deskState, runList, orderList, historyData] = await Promise.all([
        request<AnyRecord>("/api/health", token),
        request<AnyRecord>("/api/desk", token),
        request<AnyRecord[]>("/api/runs?limit=30", token),
        request<AnyRecord[]>("/api/orders", token),
        request<AnyRecord>("/api/history", token),
      ]);
      setHealth(service);
      setDesk(deskState);
      setRuns(runList);
      setOrders(orderList);
      setHistory(historyData);
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to connect to the API");
    }
  }, [token]);

  useEffect(() => {
    const initial = window.setTimeout(() => void refresh(), 0);
    const timer = window.setInterval(() => void refresh(), 10_000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [refresh]);

  async function runAnalysis(selectedSymbol = symbol) {
    setBusy(true);
    try {
      const result = await request<AnyRecord>("/api/runs", token, {
        method: "POST",
        body: JSON.stringify({ symbol: selectedSymbol }),
      });
      setSelectedRun(result);
      setTab("runs");
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Analysis request failed");
    } finally {
      setBusy(false);
    }
  }

  async function decideOrder(orderId: string, decision: "approve" | "reject") {
    const executionTarget = desk?.network === "testnet" ? "Hyperliquid testnet" : "paper";
    if (decision === "approve" && !window.confirm(`Approve and execute this ${executionTarget} order?`)) return;
    setBusy(true);
    try {
      const result = await request<AnyRecord>(`/api/orders/${orderId}/${decision}`, token, {
        method: "POST",
        body: JSON.stringify({ reason: "Confirmed in operator dashboard" }),
      });
      if (result.status === "filled") {
        setError("");
      }
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Order decision failed");
    } finally {
      setBusy(false);
    }
  }

  async function toggleKillSwitch() {
    const enabled = !Boolean(desk?.kill_switch);
    const confirmation = enabled
      ? "Enable the kill switch and cancel pending approvals and open testnet orders?"
      : "Disable the kill switch? New orders can then be proposed.";
    if (!window.confirm(confirmation)) return;
    setBusy(true);
    try {
      await request("/api/kill-switch", token, {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Kill-switch request failed");
    } finally {
      setBusy(false);
    }
  }

  async function sendChat(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!chatText.trim()) return;
    setBusy(true);
    try {
      const result = await request<AnyRecord>("/api/chat", token, {
        method: "POST",
        body: JSON.stringify({ message: chatText }),
      });
      setChatReply(result);
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Copilot request failed");
    } finally {
      setBusy(false);
    }
  }

  async function confirmChatAction() {
    const action = chatReply?.action as AnyRecord | undefined;
    if (action?.type === "analysis_run" && typeof action.symbol === "string") {
      setChatReply(null);
      await runAnalysis(action.symbol);
      return;
    }
    if (action?.type === "kill_switch") {
      setBusy(true);
      try {
        await request("/api/kill-switch", token, {
          method: "POST",
          body: JSON.stringify({ enabled: true }),
        });
        setChatReply(null);
        await refresh();
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Kill-switch request failed");
      } finally {
        setBusy(false);
      }
    }
  }

  const pendingOrders = orders.filter((order) => order.status === "awaiting_approval");
  const isTestnet = desk?.venue === "hyperliquid" && desk?.network === "testnet";
  const equityUnavailable = isTestnet && desk?.equity_usd == null;

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">P</span><span>PERP DESK<small>RESEARCH TERMINAL</small></span></div>
        <div className="nav-label">WORKSPACE</div>
        <nav>
          {(["desk", "runs", "history", "copilot"] as Tab[]).map((item) => (
            <button key={item} className={`nav-item ${tab === item ? "active" : ""}`} onClick={() => setTab(item)}>
              <span className="nav-dot" />{item === "desk" ? "Trading desk" : item === "runs" ? "Research runs" : item === "history" ? "Audit history" : "Desk copilot"}
              {item === "desk" && pendingOrders.length > 0 && <span className="nav-count">{pendingOrders.length}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="connection"><span className={`pulse ${health ? "" : "offline"}`} />API {health ? "connected" : "disconnected"}</div>
        <p>{isTestnet ? "Hyperliquid testnet" : "Paper execution"}<br />Mainnet locked</p>
        </div>
      </aside>

      <section className="main-area">
        <header className="topbar">
          <div className="breadcrumb">TRADING SYSTEMS <span>/</span> {tab.toUpperCase()}</div>
          <div className="topbar-right">
            <label className="token-field">OPERATOR TOKEN
              <input aria-label="Operator token" type="password" placeholder="Enter token" value={token} onChange={(event) => setToken(event.target.value)} />
            </label>
            <span className={`mode-badge ${desk?.kill_switch ? "danger" : ""}`}><i />{desk?.kill_switch ? "KILL SWITCH ON" : isTestnet ? "TESTNET MODE" : "PAPER MODE"}</span>
          </div>
        </header>

        {error && <div className="error-banner" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}

        {tab === "desk" && (
          <>
            <div className="page-heading">
              <div><p className="eyebrow">OVERVIEW / {isTestnet ? "HYPERLIQUID TESTNET" : "PAPER ENVIRONMENT"}</p><h1>Trading desk</h1><p className="subheading">Multi-agent perpetuals research, with a human in the execution loop.</p></div>
              <div className="heading-actions">
                <button className={`button ${desk?.kill_switch ? "button-success" : "button-danger"}`} disabled={busy} onClick={() => void toggleKillSwitch()}>{desk?.kill_switch ? "Disable kill switch" : "Enable kill switch"}</button>
                <button className="button button-primary" disabled={busy} onClick={() => void runAnalysis()}>{busy ? "Working..." : "Run analysis"}</button>
              </div>
            </div>
            <div className="metric-grid">
              <Metric label={isTestnet ? "TESTNET EQUITY" : "PAPER EQUITY"} value={equityUnavailable ? "Unavailable" : money(desk?.equity_usd)} detail={isTestnet ? "Hyperliquid testnet account value" : "Starting balance · simulated"} />
              <Metric label="OPEN POSITIONS" value={String((desk?.positions as unknown[] | undefined)?.length ?? 0)} detail={`Net ${isTestnet ? "testnet" : "paper"} positions`} />
              <Metric label="AWAITING APPROVAL" value={String(pendingOrders.length)} detail="Risk gate passed · review required" />
              <Metric label="MODEL SPEND" value={money(history?.total_model_cost_usd)} detail={`${(history?.runs as unknown[] | undefined)?.length ?? 0} recent runs`} />
            </div>
            <div className="content-grid">
              <section className="panel">
                <div className="panel-heading"><div><h2>Positions</h2><p>Mark-to-market snapshot</p></div><span className="live-tag"><i />{isTestnet ? "TESTNET" : "PAPER"}</span></div>
                <PositionTable positions={(desk?.positions as AnyRecord[] | undefined) ?? []} />
              </section>
              <section className="panel">
                <div className="panel-heading"><div><h2>Market data</h2><p>Synthetic seeded data · point-in-time</p></div></div>
                <div className="market-list">{["BTC", "ETH", "SOL"].map((item) => <MarketCard key={item} token={token} symbol={item} />)}</div>
              </section>
            </div>
            <section className="panel approval-panel">
              <div className="panel-heading"><div><h2>Approval queue</h2><p>Each order is re-checked against the hard risk gate before execution.</p></div><span className="count-pill">{pendingOrders.length} PENDING</span></div>
              {pendingOrders.length ? <div className="table-scroll"><table><thead><tr><th>SYMBOL</th><th>SIDE</th><th>NOTIONAL</th><th>LEVERAGE</th><th>RISK CONTROLS</th><th>ACTIONS</th></tr></thead><tbody>
                {pendingOrders.map((order) => <tr key={String(order.id)}><td className="strong">{String(order.symbol)}</td><td><span className={`side ${order.side === "buy" ? "positive" : "negative"}`}>{readable(order.side)}</span></td><td>{money(order.notional_usd)}</td><td>{String(order.leverage)}x</td><td>Stop {Number(order.stop_loss).toLocaleString()}</td><td className="actions"><button className="mini-button approve" disabled={busy} onClick={() => void decideOrder(String(order.id), "approve")}>Approve</button><button className="mini-button reject" disabled={busy} onClick={() => void decideOrder(String(order.id), "reject")}>Reject</button></td></tr>)}
              </tbody></table></div> : <EmptyState title="Nothing awaiting approval" text={`Run a research cycle to generate a risk-checked ${isTestnet ? "testnet" : "paper"} intent.`} />}
            </section>
            <RecentRuns runs={runs.slice(0, 5)} onSelect={(run) => { setSelectedRun(run); setTab("runs"); }} />
          </>
        )}

        {tab === "runs" && <section className="page-section">
          <div className="page-heading"><div><p className="eyebrow">PARALLEL ANALYSIS / DETERMINISTIC RISK</p><h1>Research runs</h1><p className="subheading">Bull/bear debate, timestamped evidence, crowding score, and gated order intent.</p></div><div className="heading-actions"><select className="select" value={symbol} onChange={(event) => setSymbol(event.target.value)}><option>BTC</option><option>ETH</option><option>SOL</option></select><button className="button button-primary" disabled={busy} onClick={() => void runAnalysis()}>{busy ? "Running..." : "Run analysis"}</button></div></div>
          {selectedRun && <RunDetail run={selectedRun} />}
          <RecentRuns runs={runs} onSelect={setSelectedRun} />
        </section>}

        {tab === "history" && <section className="page-section">
          <div className="page-heading"><div><p className="eyebrow">APPEND-ONLY EVENTS / ORDER METRICS</p><h1>Audit history</h1><p className="subheading">Run records, risk decisions, operator actions, and venue fills.</p></div></div>
          <div className="metric-grid compact"><Metric label="FILL LATENCY P50" value={`${Number((history?.order_latency_ms as AnyRecord | undefined)?.p50 ?? 0).toFixed(1)} ms`} detail="Paper fills" /><Metric label="FILL LATENCY P95" value={`${Number((history?.order_latency_ms as AnyRecord | undefined)?.p95 ?? 0).toFixed(1)} ms`} detail={`${(history?.order_latency_ms as AnyRecord | undefined)?.samples ?? 0} samples`} /><Metric label="MODEL SPEND" value={money(history?.total_model_cost_usd)} detail="Recent 50 analysis runs" /><Metric label="AUDIT EVENTS" value={String((history?.audit as unknown[] | undefined)?.length ?? 0)} detail="Latest 100 events" /></div>
          <section className="panel"><div className="panel-heading"><div><h2>Event log</h2><p>Newest events first</p></div></div><AuditTable audit={(history?.audit as AnyRecord[] | undefined) ?? []} /></section>
        </section>}

        {tab === "copilot" && <section className="page-section copilot-page">
          <div className="page-heading"><div><p className="eyebrow">GROUNDED DESK TOOLS / CONFIRMATION REQUIRED</p><h1>Desk copilot</h1><p className="subheading">Ask about saved runs or current desk exposure. Proposed actions never execute without confirmation.</p></div></div>
          <section className="panel copilot-panel">
            <div className="copilot-welcome"><span className="copilot-icon">AI</span><div><h2>Trading desk assistant</h2><p>Answers are grounded in local desk state and stored analysis runs.</p></div></div>
            <div className="suggestions"><button onClick={() => setChatText("Summarize current exposure and funding")}>Current exposure</button><button onClick={() => setChatText("Explain the latest run")}>Explain latest run</button><button onClick={() => setChatText(`Run analysis for ${symbol}`)}>Analyze {symbol}</button></div>
            {chatReply && <div className="chat-response"><div className="chat-label">DESK COPILOT</div><p>{String(chatReply.answer)}</p>{Array.isArray(chatReply.sources) && <div className="source-list">Sources: {(chatReply.sources as AnyRecord[]).map((source) => `${source.type}:${source.path ?? source.id}`).join(" · ")}</div>}{(chatReply.action as AnyRecord | undefined)?.requires_confirmation === true && <button className="button button-primary confirm-action" disabled={busy} onClick={() => void confirmChatAction()}>Confirm and run</button>}</div>}
            <form className="chat-form" onSubmit={(event) => void sendChat(event)}><input value={chatText} onChange={(event) => setChatText(event.target.value)} placeholder="Ask about exposure, funding, or a stored run..." /><button className="button button-primary" disabled={busy}>Send</button></form>
            <p className="disclaimer">Copilot output is informational. Order execution requires a separate explicit operator approval.</p>
          </section>
        </section>}
        <footer className="footer"><span>PERP DESK <b>0.1.0</b></span><span>{String(health?.venue ?? "—")} / {String(health?.network ?? "—")} / {String(health?.model_profile ?? "—")}</span><span>Research is not financial advice</span></footer>
      </section>
    </main>
  );
}

function Metric({ label, value, detail }: { label: string; value: string; detail: string }) {
  return <article className="metric-card"><div className="metric-label">{label}</div><div className="metric-value">{value}</div><div className="metric-detail">{detail}</div></article>;
}

function EmptyState({ title, text }: { title: string; text: string }) {
  return <div className="empty-state"><span className="empty-icon">—</span><strong>{title}</strong><p>{text}</p></div>;
}

function PositionTable({ positions }: { positions: AnyRecord[] }) {
  if (!positions.length) return <EmptyState title="No open positions" text="Approved fills will appear here." />;
  return <div className="table-scroll"><table><thead><tr><th>MARKET</th><th>QUANTITY</th><th>MARK</th><th>UNREALIZED P&L</th></tr></thead><tbody>{positions.map((position) => <tr key={String(position.symbol)}><td className="strong">{String(position.symbol)}-PERP</td><td>{Number(position.quantity).toFixed(5)}</td><td>{money(position.mark_price)}</td><td className={Number(position.unrealized_pnl) >= 0 ? "positive" : "negative"}>{money(position.unrealized_pnl)}</td></tr>)}</tbody></table></div>;
}

function RecentRuns({ runs, onSelect }: { runs: AnyRecord[]; onSelect: (run: AnyRecord) => void }) {
  return <section className="panel runs-panel"><div className="panel-heading"><div><h2>Recent research runs</h2><p>Agent outputs are stored with their point-in-time market evidence.</p></div></div>{runs.length ? <div className="table-scroll"><table><thead><tr><th>RUN</th><th>SYMBOL</th><th>STATUS</th><th>CROWDING</th><th>MODEL</th><th>COST</th><th></th></tr></thead><tbody>{runs.map((run) => <tr key={String(run.id)}><td className="mono">{String(run.id).slice(0, 8)}</td><td className="strong">{String(run.symbol)}</td><td><span className={`status status-${String(run.status)}`}>{readable(run.status)}</span></td><td>{Number(run.score).toFixed(3)}</td><td>{String(run.model_profile)}</td><td>{money(run.cost_usd)}</td><td><button className="text-button" onClick={() => onSelect(run)}>View details →</button></td></tr>)}</tbody></table></div> : <EmptyState title="No runs yet" text="Start an analysis to view agent findings and risk decisions." />}</section>;
}

function RunDetail({ run }: { run: AnyRecord }) {
  const result = (run.result as AnyRecord | undefined) ?? run;
  const debate = result.debate as AnyRecord | undefined;
  const gate = result.gate as AnyRecord | undefined;
  return <section className="panel run-detail"><div className="panel-heading"><div><h2>Run detail · {String(result.symbol ?? run.symbol)}</h2><p>{String(result.run_id ?? run.id)} · {String(result.as_of ?? run.as_of)}</p></div><span className={`status status-${String(result.status ?? run.status)}`}>{readable(result.status ?? run.status)}</span></div>
    <div className="detail-grid"><div className="detail-block"><span className="metric-label">MARKET SNAPSHOT</span><p>Mark {money((result.market as AnyRecord | undefined)?.mark_price)} · Funding {Number((result.market as AnyRecord | undefined)?.funding_rate ?? 0).toFixed(5)}</p><p>OI {money((result.market as AnyRecord | undefined)?.open_interest)} · Data age {Number((result.market as AnyRecord | undefined)?.stale_seconds ?? 0).toFixed(0)}s</p><small>Source: {String((result.market as AnyRecord | undefined)?.source ?? "—")}</small></div><div className="detail-block"><span className="metric-label">DEBATE / JUDGE</span><p>Decision: <b>{readable(debate?.selected_side)}</b> · Confidence {Number(debate?.confidence ?? 0).toFixed(3)}</p><p>{String(debate?.judge_reason ?? "No judge output")}</p></div></div>
    <div className="agent-grid">{((result.analysts as AnyRecord[] | undefined) ?? []).map((agent) => <article className="agent-card" key={String(agent.agent)}><span className="metric-label">{readable(agent.agent)}</span><p>{String(agent.summary)}</p><small>Evidence: {String(agent.evidence_timestamp)}</small></article>)}</div>
    <div className="gate-block"><span className="metric-label">DETERMINISTIC RISK GATE</span><div className="gate-checks">{((gate?.checks as AnyRecord[] | undefined) ?? []).map((check) => <span className={`gate-check ${check.passed ? "passed" : "failed"}`} key={String(check.name)}>{check.passed ? "PASS" : "FAIL"} · {readable(check.name)}</span>)}</div></div>
  </section>;
}

function AuditTable({ audit }: { audit: AnyRecord[] }) {
  if (!audit.length) return <EmptyState title="No events recorded" text="Risk checks and operator actions will appear here." />;
  return <div className="table-scroll"><table><thead><tr><th>EVENT</th><th>NETWORK</th><th>RUN / ORDER</th><th>DETAIL</th><th>TIME (UTC)</th></tr></thead><tbody>{audit.map((item, index) => <tr key={`${String(item.created_at)}-${index}`}><td className="strong">{readable(item.event_type)}</td><td>{String(item.network)}</td><td className="mono">{String(item.run_id ?? item.order_id ?? "—").slice(0, 8)}</td><td className="audit-detail">{JSON.stringify(item.detail)}</td><td>{new Date(String(item.created_at)).toLocaleString()}</td></tr>)}</tbody></table></div>;
}

function MarketCard({ token, symbol }: { token: string; symbol: string }) {
  const [market, setMarket] = useState<AnyRecord | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const data = await request<AnyRecord>(`/api/market/${symbol}`, token);
        if (active) {
          setMarket(data);
          setError("");
        }
      } catch (cause) {
        if (active) {
          setMarket(null);
          setError(cause instanceof Error ? cause.message : "Market request failed");
        }
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 15_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [symbol, token]);
  return <article className="market-card"><div className="market-symbol"><span className="coin">{symbol.slice(0, 1)}</span><div><b>{symbol}-PERP</b><small>Perpetual market</small></div></div><div className="market-price">{market ? money(market.mark_price) : "—"}</div><div className="market-change">{market ? `${(Number(market.return_24h) * 100).toFixed(2)}%` : error || "Unavailable"}</div><div className="market-meta"><span>Funding <b>{Number(market?.funding_rate ?? 0).toFixed(5)}</b></span><span>OI <b>{money(market?.open_interest)}</b></span></div></article>;
}
