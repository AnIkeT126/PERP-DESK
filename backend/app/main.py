import asyncio
import json
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents import run_analysis
from app.database import (
    AuditEvent,
    Base,
    Candle,
    DeskSetting,
    TradeOrder,
    TradingRun,
    build_engine,
    build_session_factory,
)
from app.market import db_time, parse_as_of, read_market_snapshot, seed_demo_data, utc_now
from app.model_gateway import generate_copilot_answer
from app.risk import evaluate_risk
from app.schemas import ChatRequest, DecisionRequest, KillSwitchRequest, RunRequest
from app.settings import Settings
from app.venue import (
    HyperliquidTestnetVenue,
    PaperVenue,
    TESTNET_ORDER_NOTIONAL_CAP,
    VenueExecutionError,
    order_filled_notional,
    transition_order,
)


def create_app(
    settings: Settings | None = None,
    database_url: str | None = None,
    testnet_venue: HyperliquidTestnetVenue | None = None,
):
    active_settings = settings or Settings.from_env()
    engine = build_engine(database_url or active_settings.database_url)
    session_factory = build_session_factory(engine)
    if testnet_venue is None and active_settings.venue == "hyperliquid" and active_settings.network == "testnet":
        testnet_venue = HyperliquidTestnetVenue(
            active_settings.hyperliquid_testnet_private_key,
            active_settings.hyperliquid_testnet_account_address,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(engine)
        with session_factory() as session:
            seed_demo_data(session)
            if session.get(DeskSetting, "kill_switch") is None:
                session.add(DeskSetting(key="kill_switch", value="false"))
                session.commit()
            if app.state.testnet_venue is not None:
                pending_reconciliation = list(session.scalars(
                    select(TradeOrder).where(
                        TradeOrder.network == "testnet",
                        TradeOrder.status.in_(("submitted", "acknowledged", "partially_filled")),
                    )
                ))
                for order in pending_reconciliation:
                    app.state.testnet_venue.reconcile_order(session, order)
        yield
        engine.dispose()

    app = FastAPI(title="Perp DEX Trading Desk", version="0.1.0", lifespan=lifespan)
    app.state.settings = active_settings
    app.state.session_factory = session_factory
    app.state.paper_venue = PaperVenue()
    app.state.testnet_venue = testnet_venue
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def get_session(request: Request):
        session = request.app.state.session_factory()
        try:
            yield session
        finally:
            session.close()

    def require_operator(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        expected = request.app.state.settings.operator_token
        provided = authorization.removeprefix("Bearer ").strip() if authorization else ""
        if not expected or not secrets.compare_digest(provided, expected):
            raise HTTPException(status_code=401, detail="Operator token required")

    def append_audit(session, event_type, detail, run_id=None, order_id=None):
        session.add(AuditEvent(
            event_type=event_type,
            run_id=run_id,
            order_id=order_id,
            network=active_settings.network,
            detail=detail,
            created_at=db_time(utc_now()),
        ))

    def current_market_snapshot(session, symbol):
        snapshot = read_market_snapshot(session, symbol, utc_now())
        if snapshot is None:
            return None
        if active_settings.venue == "hyperliquid" and active_settings.network == "testnet":
            venue = app.state.testnet_venue
            if venue is None:
                raise HTTPException(status_code=503, detail="Testnet market adapter is unavailable")
            historical = snapshot
            snapshot = {
                **historical,
                **venue.market_snapshot(symbol),
                "as_of": historical["as_of"],
                "candles": historical["candles"],
                "funding_history": historical["funding_history"],
                "news": historical["news"],
            }
        return snapshot

    def order_to_dict(order: TradeOrder):
        return {
            "id": order.id,
            "client_order_id": order.client_order_id,
            "run_id": order.run_id,
            "network": order.network,
            "symbol": order.symbol,
            "side": order.side,
            "status": order.status,
            "notional_usd": order.notional_usd,
            "leverage": order.leverage,
            "limit_price": order.limit_price,
            "stop_loss": order.stop_loss,
            "take_profit": order.take_profit,
            "reduce_only": order.reduce_only,
            "fill_price": order.fill_price,
            "filled_notional_usd": order_filled_notional(order),
            "venue_order_id": order.intent.get("venue_order_id"),
            "latency_ms": order.latency_ms,
            "intent": order.intent,
            "created_at": order.created_at.isoformat() + "Z",
        }

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "service": "perp-dex-trading-desk",
            "venue": active_settings.venue,
            "network": active_settings.network,
            "model_profile": active_settings.model_profile,
        }

    @app.get("/api/config")
    def get_config():
        return {
            "venue": active_settings.venue,
            "network": active_settings.network,
            "model_profile": active_settings.model_profile,
            "trading_mode": "approval",
            "mainnet_locked": True,
            "testnet_order_cap_usd": (
                TESTNET_ORDER_NOTIONAL_CAP if active_settings.network == "testnet" else None
            ),
            "symbols": ["BTC", "ETH", "SOL"],
        }

    @app.get("/api/market/{symbol}")
    def market_data(
        symbol: str,
        as_of: str | None = None,
        session: Session = Depends(get_session),
    ):
        symbol = symbol.upper()
        if symbol not in {"BTC", "ETH", "SOL"}:
            raise HTTPException(status_code=422, detail="Symbol must be BTC, ETH, or SOL")
        if (
            as_of is None
            and active_settings.venue == "hyperliquid"
            and active_settings.network == "testnet"
        ):
            try:
                snapshot = current_market_snapshot(session, symbol)
            except VenueExecutionError as error:
                raise HTTPException(status_code=503, detail=str(error)) from error
        else:
            snapshot = read_market_snapshot(session, symbol, _parse_as_of_or_422(as_of))
        if snapshot is None:
            raise HTTPException(status_code=404, detail="No market data available")
        return snapshot

    @app.get("/api/market/{symbol}/candles")
    def candle_history(
        symbol: str,
        as_of: str | None = None,
        limit: int = 720,
        session: Session = Depends(get_session),
    ):
        symbol = symbol.upper()
        if symbol not in {"BTC", "ETH", "SOL"}:
            raise HTTPException(status_code=422, detail="Symbol must be BTC, ETH, or SOL")
        cutoff = db_time(_parse_as_of_or_422(as_of))
        rows = list(session.scalars(
            select(Candle)
            .where(Candle.symbol == symbol, Candle.timestamp <= cutoff)
            .order_by(desc(Candle.timestamp))
            .limit(min(max(limit, 1), 2000))
        ))
        return {
            "symbol": symbol,
            "as_of": cutoff.isoformat() + "Z",
            "candles": [
                {
                    "timestamp": row.timestamp.isoformat() + "Z",
                    "open": row.open,
                    "high": row.high,
                    "low": row.low,
                    "close": row.close,
                    "volume": row.volume,
                    "funding_rate": row.funding_rate,
                    "open_interest": row.open_interest,
                    "mark_price": row.mark_price,
                    "source": row.source,
                }
                for row in reversed(rows)
            ],
        }

    @app.post("/api/runs", dependencies=[Depends(require_operator)])
    def create_run(body: RunRequest, session: Session = Depends(get_session)):
        try:
            return run_analysis(
                session,
                body.symbol,
                body.as_of,
                active_settings,
                venue=app.state.testnet_venue,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except RuntimeError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error

    @app.get("/api/runs")
    def list_runs(limit: int = 30, session: Session = Depends(get_session)):
        runs = list(session.scalars(
            select(TradingRun).order_by(desc(TradingRun.created_at)).limit(min(max(limit, 1), 100))
        ))
        return [{
            "id": row.id,
            "symbol": row.symbol,
            "as_of": row.as_of.isoformat() + "Z",
            "status": row.status,
            "score": row.score,
            "model_profile": row.model_profile,
            "cost_usd": row.cost_usd,
            "latency_ms": row.latency_ms,
            "result": row.result,
        } for row in runs]

    @app.get("/api/orders")
    def list_orders(session: Session = Depends(get_session)):
        orders = list(session.scalars(select(TradeOrder).order_by(desc(TradeOrder.created_at)).limit(100)))
        return [order_to_dict(order) for order in orders]

    @app.post("/api/orders/{order_id}/approve", dependencies=[Depends(require_operator)])
    def approve_order(order_id: str, body: DecisionRequest, session: Session = Depends(get_session)):
        order = session.get(TradeOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order.status == "filled":
            return order_to_dict(order)
        if (
            active_settings.network == "testnet"
            and order.network == "testnet"
            and order.status in {"submitted", "acknowledged", "partially_filled"}
        ):
            try:
                app.state.testnet_venue.reconcile_order(session, order)
            except VenueExecutionError as error:
                raise HTTPException(status_code=502, detail=str(error)) from error
            return order_to_dict(order)
        if order.status != "awaiting_approval":
            raise HTTPException(status_code=409, detail=f"Order is {order.status}, not awaiting approval")
        if active_settings.network == "testnet":
            try:
                snapshot = current_market_snapshot(session, order.symbol)
            except VenueExecutionError as error:
                raise HTTPException(status_code=503, detail=str(error)) from error
        else:
            snapshot = read_market_snapshot(session, order.symbol, utc_now())
        if snapshot is None:
            raise HTTPException(status_code=503, detail="Market data unavailable")
        intent = order.intent
        current_intent = {
            **intent,
            "client_order_id": order.client_order_id,
        }
        from app.schemas import OrderIntent

        symbol_exposure, total_exposure = _current_exposure(
            session,
            order.symbol,
            active_settings.network,
        )
        kill_switch = _kill_switch_enabled(session)
        verdict = evaluate_risk(
            OrderIntent.model_validate(current_intent),
            snapshot,
            active_settings,
            kill_switch=kill_switch,
            symbol_exposure=symbol_exposure,
            total_exposure=total_exposure,
        )
        if not verdict["passed"]:
            transition_order(order, "rejected")
            append_audit(session, "approval_rejected_by_gate", verdict, order.run_id, order.id)
            session.commit()
            raise HTTPException(status_code=409, detail={"message": "Risk gate rejected approval", "gate": verdict})
        if body.reason:
            append_audit(session, "operator_approved", {"reason": body.reason}, order.run_id, order.id)
        if active_settings.venue == "paper" and active_settings.network == "paper":
            try:
                result = app.state.paper_venue.execute(session, order, snapshot["mark_price"])
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        elif active_settings.venue == "hyperliquid" and active_settings.network == "testnet":
            try:
                result = app.state.testnet_venue.execute(session, order, snapshot)
            except VenueExecutionError as error:
                raise HTTPException(status_code=502, detail=str(error)) from error
        else:
            raise HTTPException(status_code=423, detail="This execution target is locked")
        return order_to_dict(result)

    @app.post("/api/orders/{order_id}/reject", dependencies=[Depends(require_operator)])
    def reject_order(order_id: str, body: DecisionRequest, session: Session = Depends(get_session)):
        order = session.get(TradeOrder, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order.status != "awaiting_approval":
            raise HTTPException(status_code=409, detail=f"Order is {order.status}, not awaiting approval")
        transition_order(order, "rejected")
        append_audit(
            session,
            "operator_rejected",
            {"reason": body.reason or "Rejected by operator"},
            order.run_id,
            order.id,
        )
        session.commit()
        return order_to_dict(order)

    @app.get("/api/kill-switch")
    def get_kill_switch(session: Session = Depends(get_session)):
        return {"enabled": _kill_switch_enabled(session)}

    @app.post("/api/kill-switch", dependencies=[Depends(require_operator)])
    def set_kill_switch(body: KillSwitchRequest, session: Session = Depends(get_session)):
        setting = session.get(DeskSetting, "kill_switch")
        if setting is None:
            setting = DeskSetting(key="kill_switch", value=str(body.enabled).lower())
            session.add(setting)
        else:
            setting.value = str(body.enabled).lower()
        cancelled_count = 0
        cancellation_failures = []
        if body.enabled:
            pending = list(session.scalars(
                select(TradeOrder).where(TradeOrder.status == "awaiting_approval")
            ))
            for order in pending:
                transition_order(order, "cancelled")
                append_audit(session, "kill_switch_cancelled_order", {}, order.run_id, order.id)
            cancelled_count = len(pending)
            if active_settings.network == "testnet" and app.state.testnet_venue is not None:
                live_orders = list(session.scalars(
                    select(TradeOrder).where(
                        TradeOrder.network == "testnet",
                        TradeOrder.status.in_(("submitted", "acknowledged", "partially_filled")),
                    )
                ))
                for order in live_orders:
                    try:
                        status = app.state.testnet_venue.cancel_order(session, order)
                        if status not in {"cancelled", "filled", "rejected"}:
                            raise VenueExecutionError(
                                f"Order cancellation is unconfirmed ({status})"
                            )
                    except VenueExecutionError as error:
                        cancellation_failures.append(order.id)
                        append_audit(
                            session,
                            "testnet_kill_switch_cancel_failed",
                            {"message": str(error)},
                            order.run_id,
                            order.id,
                        )
        append_audit(session, "kill_switch_changed", {"enabled": body.enabled})
        session.commit()
        if cancellation_failures:
            raise HTTPException(
                status_code=502,
                detail={
                    "message": "Kill switch is enabled, but some testnet orders could not be confirmed cancelled",
                    "order_ids": cancellation_failures,
                },
            )
        return {"enabled": body.enabled, "cancelled_pending_orders": cancelled_count}

    @app.get("/api/desk")
    def desk_state(session: Session = Depends(get_session)):
        orders = list(session.scalars(select(TradeOrder).where(
            TradeOrder.network == active_settings.network,
            TradeOrder.status.in_(("filled", "partially_filled", "cancelled")),
        )))
        positions = {}
        for order in orders:
            filled_notional = order_filled_notional(order)
            if filled_notional <= 0:
                continue
            position = positions.setdefault(order.symbol, {"symbol": order.symbol, "quantity": 0.0, "entry_notional": 0.0})
            sign = 1 if order.side == "buy" else -1
            quantity = filled_notional / (order.fill_price or order.limit_price)
            position["quantity"] += sign * quantity
            position["entry_notional"] += filled_notional
        for symbol, position in positions.items():
            snapshot = current_market_snapshot(session, symbol)
            mark = snapshot["mark_price"] if snapshot else 0
            position["mark_price"] = mark
            position["unrealized_pnl"] = (
                position["quantity"] * mark
                - position["entry_notional"] * (1 if position["quantity"] >= 0 else -1)
            )
            position["funding_paid"] = 0.0
        if active_settings.network == "paper":
            equity = 10_000.0
        elif active_settings.network == "testnet" and app.state.testnet_venue is not None:
            try:
                equity = app.state.testnet_venue.account_equity()
            except VenueExecutionError as error:
                raise HTTPException(status_code=503, detail=str(error)) from error
        else:
            equity = None
        return {
            "network": active_settings.network,
            "venue": active_settings.venue,
            "model_profile": active_settings.model_profile,
            "kill_switch": _kill_switch_enabled(session),
            "equity_usd": equity,
            "positions": [p for p in positions.values() if abs(p["quantity"]) > 1e-10],
            "open_orders": [order_to_dict(order) for order in session.scalars(
                select(TradeOrder).where(
                    TradeOrder.network == active_settings.network,
                    TradeOrder.status.in_(("awaiting_approval", "submitted", "acknowledged", "partially_filled")),
                )
            )],
            "recent_fills": [order_to_dict(order) for order in session.scalars(
                select(TradeOrder).where(
                    TradeOrder.network == active_settings.network,
                    TradeOrder.status.in_(("filled", "partially_filled", "cancelled")),
                ).order_by(desc(TradeOrder.updated_at)).limit(20)
            )],
        }

    @app.get("/api/history")
    def history(session: Session = Depends(get_session)):
        runs = list(session.scalars(select(TradingRun).order_by(desc(TradingRun.created_at)).limit(50)))
        audit = list(session.scalars(select(AuditEvent).order_by(desc(AuditEvent.created_at)).limit(100)))
        orders = list(session.scalars(select(TradeOrder).where(
            TradeOrder.status.in_(("filled", "partially_filled", "cancelled")),
        )))
        latencies = sorted(order.latency_ms for order in orders if order.latency_ms is not None)
        return {
            "runs": [{"id": run.id, "symbol": run.symbol, "status": run.status, "created_at": run.created_at.isoformat() + "Z"} for run in runs],
            "audit": [{"event_type": row.event_type, "run_id": row.run_id, "order_id": row.order_id, "network": row.network, "detail": row.detail, "created_at": row.created_at.isoformat() + "Z"} for row in audit],
            "order_latency_ms": {
                "p50": _percentile(latencies, 0.50),
                "p95": _percentile(latencies, 0.95),
                "samples": len(latencies),
            },
            "total_model_cost_usd": sum(run.cost_usd for run in runs),
        }

    @app.post("/api/chat", dependencies=[Depends(require_operator)])
    def chat(body: ChatRequest, session: Session = Depends(get_session)):
        model_question = body.message.strip()
        question = model_question.lower()

        def respond(payload):
            if active_settings.model_profile == "ollama" and "action" not in payload:
                try:
                    outcome = generate_copilot_answer(
                        active_settings,
                        model_question,
                        payload["answer"],
                    )
                except RuntimeError as error:
                    raise HTTPException(
                        status_code=503,
                        detail=f"Local Ollama copilot unavailable: {error}",
                    ) from error
                payload["answer"] = outcome.answer
                payload["model_usage"] = {
                    "profile": "ollama",
                    "input_tokens": outcome.input_tokens,
                    "output_tokens": outcome.output_tokens,
                    "cost_usd": 0.0,
                }
            return payload

        if "kill switch" in question:
            return respond({
                "answer": "I can prepare a kill-switch action, but it is not executed from chat. Use the operator kill-switch control to confirm it.",
                "action": {"type": "kill_switch", "requires_confirmation": True},
                "sources": [{"type": "api", "path": "/api/kill-switch"}],
            })
        if "run analysis" in question or "analyze " in question or "analyse " in question:
            symbol = next((name for name in ("BTC", "ETH", "SOL") if name.lower() in question), None)
            if not symbol:
                return respond({"answer": "Specify BTC, ETH, or SOL for an analysis run.", "sources": []})
            return respond({
                "answer": f"I can start a {symbol} analysis. Confirm to create a run for operator review.",
                "action": {"type": "analysis_run", "symbol": symbol, "requires_confirmation": True},
                "sources": [{"type": "api", "path": "/api/runs"}],
            })
        if "funding" in question:
            requested_symbols = [
                symbol for symbol in ("BTC", "ETH", "SOL") if symbol.lower() in question
            ] or ["BTC", "ETH", "SOL"]
            snapshots = [
                current_market_snapshot(session, symbol)
                for symbol in requested_symbols
            ]
            available = [snapshot for snapshot in snapshots if snapshot is not None]
            answer = "; ".join(
                f"{item['symbol']} funding is {item['funding_rate']:.6f} "
                f"at {item['data_timestamp']} ({item['source']})"
                for item in available
            ) or "No timestamped funding data is available."
            return respond({
                "answer": answer,
                "sources": [
                    {"type": "market", "path": f"/api/market/{item['symbol']}"}
                    for item in available
                ],
            })
        if "price" in question or "mark" in question:
            symbol = next(
                (name for name in ("BTC", "ETH", "SOL") if name.lower() in question),
                None,
            )
            if symbol:
                snapshot = current_market_snapshot(session, symbol)
                if snapshot:
                    return respond({
                        "answer": (
                            f"{symbol} mark is {snapshot['mark_price']:.2f} at "
                            f"{snapshot['data_timestamp']} ({snapshot['source']})."
                        ),
                        "sources": [{"type": "market", "path": f"/api/market/{symbol}"}],
                    })
        if "exposure" in question or "position" in question:
            desk = desk_state(session)
            return respond({
                "answer": (
                    f"{active_settings.network.title()} desk currently has "
                    f"{len(desk['positions'])} open positions. Funding paid is not settled by this build."
                ),
                "sources": [{"type": "desk", "path": "/api/desk"}],
            })
        if "history" in question or "latest run" in question or "explain" in question:
            run = session.scalar(select(TradingRun).order_by(desc(TradingRun.created_at)).limit(1))
            if run is None:
                return respond({"answer": "There are no stored analysis runs yet.", "sources": []})
            return respond({
                "answer": (
                    f"Latest stored run {run.id[:8]} analyzed {run.symbol} with status "
                    f"{run.status} and computed crowding score {run.score:.3f}. "
                    "The stored result contains the timestamped analyst evidence and risk gate."
                ),
                "sources": [{"type": "run", "id": run.id}],
            })
        return respond({
            "answer": "I can read current desk exposure, explain a stored run, or run analysis for BTC, ETH, or SOL. Unsupported claims are not inferred.",
            "sources": [{"type": "api", "path": "/api/desk"}],
        })

    @app.websocket("/api/stream")
    async def stream_market(websocket: WebSocket):
        await websocket.accept()
        try:
            while True:
                with session_factory() as session:
                    snapshots = {
                        symbol: current_market_snapshot(session, symbol)
                        for symbol in ("BTC", "ETH", "SOL")
                    }
                await websocket.send_text(json.dumps({
                    "type": "market_snapshot",
                    "network": active_settings.network,
                    "data": snapshots,
                }))
                await asyncio.sleep(5)
        except WebSocketDisconnect:
            return

    return app


def _kill_switch_enabled(session):
    row = session.get(DeskSetting, "kill_switch")
    return row is not None and row.value == "true"


def _parse_as_of_or_422(value):
    try:
        return parse_as_of(value)
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail="as_of must be a valid ISO-8601 timestamp",
        ) from error


def _current_exposure(session, symbol, network="paper"):
    orders = list(session.scalars(select(TradeOrder).where(
        TradeOrder.network == network,
        TradeOrder.status.in_(("filled", "partially_filled", "cancelled")),
    )))
    symbol_exposure = sum(order_filled_notional(order) for order in orders if order.symbol == symbol)
    total_exposure = sum(order_filled_notional(order) for order in orders)
    return symbol_exposure, total_exposure


def _percentile(values, q):
    if not values:
        return 0.0
    return values[min(int((len(values) - 1) * q), len(values) - 1)]


app = create_app()
