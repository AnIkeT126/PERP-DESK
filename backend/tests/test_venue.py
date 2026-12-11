from datetime import datetime, timezone

import pytest

from app.database import Base, TradeOrder, build_engine, build_session_factory
from app.venue import HyperliquidTestnetVenue, VenueExecutionError


class FakeInfo:
    def __init__(self):
        self.order_status = {
            "status": "order",
            "order": {
                "status": "filled",
                "order": {"oid": 123, "origSz": "0.1498", "sz": "0.1498"},
                "avgPx": "100.1",
                "totalSz": "0.1498",
            },
        }

    def meta_and_asset_ctxs(self):
        return (
            {"universe": [{"name": "BTC", "szDecimals": 4}]},
            [{
                "markPx": "100",
                "prevDayPx": "99",
                "funding": "0.0001",
                "openInterest": "20",
            }],
        )

    def query_order_by_cloid(self, address, cloid):
        return self.order_status

    def user_state(self, address):
        return {"marginSummary": {"accountValue": "10000"}}


class FakeExchange:
    def __init__(self, response=None):
        self.response = response or {
            "status": "ok",
            "response": {
                "data": {
                    "statuses": [{
                        "filled": {"oid": 123, "avgPx": "100.1", "totalSz": "0.1498"},
                    }],
                },
            },
        }
        self.calls = []

    def order(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def cancel(self, symbol, order_id):
        return {"status": "ok", "response": {"data": {"statuses": ["success"]}}}


def make_order(*, status="awaiting_approval", notional=15.0):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return TradeOrder(
        id="local-order",
        client_order_id="0x0123456789abcdef0123456789abcdef",
        run_id="run",
        network="testnet",
        symbol="BTC",
        side="buy",
        status=status,
        notional_usd=notional,
        leverage=2,
        limit_price=100.1,
        stop_loss=98.5,
        take_profit=103,
        reduce_only=False,
        intent={
            "client_order_id": "0x0123456789abcdef0123456789abcdef",
            "time_in_force": "IOC",
        },
        created_at=now,
        updated_at=now,
    )


def make_session():
    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, build_session_factory(engine)()


def test_testnet_submission_is_capped_and_persists_fill_details():
    engine, session = make_session()
    exchange = FakeExchange()
    venue = HyperliquidTestnetVenue(
        account_address="0x0000000000000000000000000000000000000001",
        info=FakeInfo(),
        exchange=exchange,
    )
    order = make_order()
    session.add(order)
    session.commit()

    result = venue.execute(session, order, venue.market_snapshot("BTC"))

    assert result.status == "filled"
    assert result.fill_price == 100.1
    assert result.intent["venue_order_id"] == "123"
    assert result.intent["filled_notional_usd"] == pytest.approx(14.99498)
    assert exchange.calls[0][1]["cloid"].to_raw() == order.client_order_id
    session.close()
    engine.dispose()


def test_ambiguous_submission_is_left_for_reconciliation_without_resubmitting():
    engine, session = make_session()
    exchange = FakeExchange({"status": "unexpected"})
    info = FakeInfo()
    info.order_status = {"status": "unknownOid"}
    venue = HyperliquidTestnetVenue(
        account_address="0x0000000000000000000000000000000000000001",
        info=info,
        exchange=exchange,
    )
    order = make_order()
    session.add(order)
    session.commit()

    with pytest.raises(VenueExecutionError, match="unrecognized order result"):
        venue.execute(session, order, venue.market_snapshot("BTC"))
    assert order.status == "submitted"
    assert venue.reconcile_order(session, order) == "unknown"
    assert order.status == "submitted"
    assert len(exchange.calls) == 1
    session.close()
    engine.dispose()


def test_testnet_cap_is_checked_before_submission():
    engine, session = make_session()
    exchange = FakeExchange()
    venue = HyperliquidTestnetVenue(
        account_address="0x0000000000000000000000000000000000000001",
        info=FakeInfo(),
        exchange=exchange,
    )
    order = make_order(notional=15.01)
    session.add(order)
    session.commit()

    with pytest.raises(VenueExecutionError, match="hard cap"):
        venue.execute(session, order, venue.market_snapshot("BTC"))

    assert order.status == "awaiting_approval"
    assert exchange.calls == []
    session.close()
    engine.dispose()
