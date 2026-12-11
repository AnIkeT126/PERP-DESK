from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import AuditEvent, Candle, DeskSetting, TradeOrder, TradingRun
from app.market import db_time, parse_as_of, read_market_snapshot, utc_now
from app.model_gateway import choose_research_side
from app.risk import evaluate_risk
from app.schemas import OrderIntent
from app.settings import Settings
from app.venue import (
    TESTNET_ORDER_NOTIONAL_CAP,
    HyperliquidTestnetVenue,
    order_filled_notional,
)


def _market_analyst(snapshot):
    value = snapshot["return_24h"]
    label = "uptrend" if value > 0.001 else "downtrend" if value < -0.001 else "range-bound"
    return {
        "agent": "market_analyst",
        "summary": f"{snapshot['symbol']} is {label} over the lookback window.",
        "return_24h": value,
        "mark_price": snapshot["mark_price"],
        "evidence_timestamp": snapshot["data_timestamp"],
    }


def _derivatives_analyst(snapshot):
    funding = snapshot["funding_rate"]
    oi_change = snapshot["open_interest_change_24h"]
    funding_extreme = min(abs(funding) / 0.0005, 1.0)
    oi_rising = max(0.0, min(oi_change / 0.02, 1.0))
    chop_score = round(0.65 * funding_extreme + 0.35 * oi_rising, 4)
    return {
        "agent": "derivatives_analyst",
        "summary": "Funding and open-interest crowding risk computed from stored market rows.",
        "funding_rate": funding,
        "open_interest_change_24h": oi_change,
        "extreme_funding_rising_oi_score": chop_score,
        "evidence_timestamp": snapshot["data_timestamp"],
    }


def _news_analyst(snapshot):
    articles = snapshot["news"]
    sentiment = (
        sum(float(item["sentiment"]) for item in articles) / len(articles)
        if articles else 0.0
    )
    return {
        "agent": "news_sentiment_analyst",
        "summary": "News sentiment is based only on timestamped items stored before the run cutoff.",
        "sentiment": sentiment,
        "items": articles,
        "evidence_timestamp": snapshot["as_of"],
    }


def _setting(session, key, default="false"):
    row = session.get(DeskSetting, key)
    return row.value if row else default


def _exposure(session, symbol=None, network="paper"):
    orders = list(session.scalars(select(TradeOrder).where(TradeOrder.network == network)))
    symbol_value = 0.0
    total = 0.0
    for order in orders:
        amount = order_filled_notional(order)
        total += amount
        if order.symbol == symbol:
            symbol_value += amount
    return symbol_value, total


def run_analysis(
    session: Session,
    symbol: str,
    as_of_input: str | None,
    settings: Settings,
    venue: HyperliquidTestnetVenue | None = None,
):
    started = perf_counter()
    as_of = parse_as_of(as_of_input)
    snapshot = read_market_snapshot(session, symbol, as_of)
    if snapshot is None:
        raise ValueError(f"No {symbol} market data exists at or before {as_of.isoformat()}")
    if settings.venue == "hyperliquid" and settings.network == "testnet":
        if venue is None:
            raise RuntimeError("Hyperliquid testnet market adapter is unavailable")
        historical = snapshot
        snapshot = {
            **historical,
            **venue.market_snapshot(symbol),
            "as_of": historical["as_of"],
            "candles": historical["candles"],
            "funding_history": historical["funding_history"],
            "news": historical["news"],
        }

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [
            executor.submit(_market_analyst, snapshot),
            executor.submit(_derivatives_analyst, snapshot),
            executor.submit(_news_analyst, snapshot),
        ]
        market_report, derivatives_report, news_report = [future.result() for future in futures]

    reports = [market_report, derivatives_report, news_report]
    momentum = float(market_report["return_24h"])
    sentiment = float(news_report["sentiment"])
    funding = float(derivatives_report["funding_rate"])

    bull_score = max(0.0, min(1.0, 0.50 + momentum * 25 + sentiment * 0.25 - funding * 80))
    bear_score = max(0.0, min(1.0, 0.50 - momentum * 25 - sentiment * 0.25 + funding * 80))
    bull_argument = {
        "side": "buy",
        "score": round(bull_score, 4),
        "argument": "Momentum and timestamped sentiment support an upside thesis.",
        "evidence": [market_report["evidence_timestamp"], news_report["evidence_timestamp"]],
    }
    bear_argument = {
        "side": "sell",
        "score": round(bear_score, 4),
        "argument": "Momentum, funding, and crowding may support a downside thesis.",
        "evidence": [market_report["evidence_timestamp"], derivatives_report["evidence_timestamp"]],
    }
    winner = max((bull_argument, bear_argument), key=lambda item: item["score"])
    confidence = abs(bull_score - bear_score)
    baseline_side = winner["side"] if confidence >= 0.035 else "no_trade"
    model_outcome = choose_research_side(settings, reports, baseline_side)
    side = model_outcome.decision.selected_side if confidence >= 0.035 else "no_trade"
    decision = {
        "selected_side": side,
        "confidence": round(confidence, 4),
        "judge_reason": model_outcome.decision.reason,
        "bull": bull_argument,
        "bear": bear_argument,
    }

    risk_debate = [
        {"agent": "aggressive_risk", "view": "Accept the signal if the hard gate passes."},
        {"agent": "neutral_risk", "view": "Use capped size and require current market data."},
        {"agent": "conservative_risk", "view": "Prefer no trade when crowding or uncertainty is elevated."},
    ]

    score = float(derivatives_report["extreme_funding_rising_oi_score"])
    if side == "no_trade" or score >= 0.92:
        intent_data = None
        gate = {"passed": False, "checks": [], "reason": "Research pipeline chose no trade or crowding score is too high."}
        run_status = "no_trade"
        portfolio_decision = {
            "action": "reject",
            "reason": "Portfolio manager preserves capital when the signal is weak or crowding risk is extreme.",
            "recent_runs_considered": min(20, session.query(TradingRun).count()),
        }
    else:
        mark = float(snapshot["mark_price"])
        testnet_target = settings.venue == "hyperliquid" and settings.network == "testnet"
        notional = TESTNET_ORDER_NOTIONAL_CAP if testnet_target else 250.0
        is_buy = side == "buy"
        selected_argument = bull_argument if is_buy else bear_argument
        stop = mark * (0.985 if is_buy else 1.015)
        target = mark * (1.03 if is_buy else 0.97)
        limit_price = mark * (1.001 if is_buy else 0.999) if testnet_target else mark
        intent = OrderIntent(
            client_order_id=f"0x{uuid4().hex}" if testnet_target else f"desk-{uuid4().hex}",
            symbol=symbol,
            side=side,
            notional_usd=notional,
            order_type="limit",
            limit_price=limit_price,
            leverage=2.0,
            stop_loss=stop,
            take_profit=target,
            reduce_only=False,
            time_in_force="IOC" if testnet_target else "GTC",
            thesis=selected_argument["argument"],
            invalidation="The mark crosses the attached stop-loss level.",
        )
        symbol_exposure, total_exposure = _exposure(session, symbol, settings.network)
        kill_switch = _setting(session, "kill_switch") == "true"
        gate = evaluate_risk(
            intent,
            snapshot,
            settings,
            kill_switch=kill_switch,
            symbol_exposure=symbol_exposure,
            total_exposure=total_exposure,
        )
        portfolio_decision = {
            "action": "approve_for_human_review" if gate["passed"] else "reject",
            "reason": "Approval mode requires an operator click after the hard risk gate passes."
            if gate["passed"] else "Hard risk gate rejected the proposed intent.",
            "recent_runs_considered": min(20, session.query(TradingRun).count()),
        }
        order_status = "awaiting_approval" if gate["passed"] else "rejected"
        order = TradeOrder(
            id=str(uuid4()),
            client_order_id=intent.client_order_id,
            run_id="pending-run",
            network=settings.network,
            symbol=symbol,
            side=side,
            status=order_status,
            notional_usd=notional,
            leverage=intent.leverage,
            limit_price=intent.limit_price,
            stop_loss=stop,
            take_profit=target,
            reduce_only=False,
            intent=intent.model_dump(),
            created_at=db_time(utc_now()),
            updated_at=db_time(utc_now()),
        )
        session.add(order)
        intent_data = intent.model_dump()
        run_status = "awaiting_approval" if gate["passed"] else "rejected"

    run_id = str(uuid4())
    if intent_data is not None:
        order.run_id = run_id
    result = {
        "run_id": run_id,
        "symbol": symbol,
        "as_of": snapshot["as_of"],
        "market": {
            "mark_price": snapshot["mark_price"],
            "funding_rate": snapshot["funding_rate"],
            "open_interest": snapshot["open_interest"],
            "open_interest_change_24h": snapshot["open_interest_change_24h"],
            "stale_seconds": snapshot["stale_seconds"],
            "source": snapshot["source"],
        },
        "analysts": reports,
        "debate": decision,
        "risk_debate": risk_debate,
        "computed_score": score,
        "intent": intent_data,
        "gate": gate,
        "portfolio_manager": portfolio_decision,
        "model_usage": {
            "profile": model_outcome.profile,
            "input_tokens": model_outcome.input_tokens,
            "output_tokens": model_outcome.output_tokens,
            "cost_usd": model_outcome.cost_usd,
        },
        "status": run_status,
    }
    order_id = order.id if intent_data is not None else None
    if intent_data is not None:
        result["order_id"] = order_id
    run = TradingRun(
        id=run_id,
        symbol=symbol,
        as_of=db_time(as_of),
        status=run_status,
        model_profile=settings.model_profile,
        score=score,
        result=result,
        tokens=model_outcome.input_tokens + model_outcome.output_tokens,
        cost_usd=model_outcome.cost_usd,
        latency_ms=(perf_counter() - started) * 1000,
        created_at=db_time(utc_now()),
    )
    session.add(run)
    session.add(AuditEvent(
        event_type="risk_gate",
        run_id=run_id,
        order_id=order_id,
        network=settings.network,
        detail=gate,
        created_at=db_time(utc_now()),
    ))
    session.commit()
    return result
