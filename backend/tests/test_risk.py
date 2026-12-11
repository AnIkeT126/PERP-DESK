from app.risk import evaluate_risk
from app.schemas import OrderIntent
from app.settings import Settings


def valid_intent(**overrides):
    values = {
        "client_order_id": "test-client-0001",
        "symbol": "BTC",
        "side": "buy",
        "notional_usd": 250,
        "order_type": "limit",
        "limit_price": 100,
        "leverage": 2,
        "stop_loss": 98,
        "take_profit": 103,
        "reduce_only": False,
        "time_in_force": "GTC",
        "thesis": "Unit-test signal",
        "invalidation": "Stop reached",
    }
    return OrderIntent(**{**values, **overrides})


def market(**overrides):
    return {
        "mark_price": 100,
        "stale_seconds": 1,
        **overrides,
    }


def failed_check(verdict, name):
    return next(check for check in verdict["checks"] if check["name"] == name)


def test_normal_order_passes_all_hard_checks():
    result = evaluate_risk(valid_intent(), market(), Settings(), kill_switch=False)
    assert result["passed"] is True
    assert all(check["passed"] for check in result["checks"])


def test_each_risk_limit_rejects():
    settings = Settings()
    cases = [
        (valid_intent(symbol="DOGE"), market(), {}, "symbol_allowlist"),
        (valid_intent(notional_usd=1001), market(), {}, "order_notional"),
        (valid_intent(), market(), {"symbol_exposure": 1800}, "symbol_exposure"),
        (valid_intent(), market(), {"total_exposure": 4900}, "total_exposure"),
        (valid_intent(leverage=4), market(), {}, "leverage"),
        (valid_intent(limit_price=110), market(), {}, "price_band"),
        (valid_intent(), market(stale_seconds=7201), {}, "market_freshness"),
        (valid_intent(stop_loss=None), market(), {}, "mandatory_stop"),
        (valid_intent(), market(), {"kill_switch": True}, "kill_switch"),
        (valid_intent(), market(), {"daily_pnl": -501}, "daily_loss"),
    ]
    for intent, snapshot, kwargs, check_name in cases:
        kwargs.setdefault("kill_switch", False)
        verdict = evaluate_risk(intent, snapshot, settings, **kwargs)
        assert verdict["passed"] is False, check_name
        assert failed_check(verdict, check_name)["passed"] is False


def test_live_targets_are_blocked_and_mainnet_is_locked():
    testnet = evaluate_risk(
        valid_intent(), market(), Settings(network="testnet"), kill_switch=False
    )
    mainnet = evaluate_risk(
        valid_intent(),
        market(),
        Settings(network="mainnet", mainnet_unlocked=True),
        kill_switch=False,
    )
    assert failed_check(testnet, "execution_target")["passed"] is False
    assert failed_check(mainnet, "mainnet_lock")["passed"] is False


def test_hyperliquid_testnet_requires_live_market_data_and_enforces_cap():
    settings = Settings(venue="hyperliquid", network="testnet")
    live_market = market(source="hyperliquid-testnet")
    result = evaluate_risk(valid_intent(notional_usd=15), live_market, settings, kill_switch=False)
    missing_live_data = evaluate_risk(
        valid_intent(notional_usd=15),
        market(),
        settings,
        kill_switch=False,
    )
    oversized = evaluate_risk(
        valid_intent(notional_usd=15.01),
        live_market,
        settings,
        kill_switch=False,
    )

    assert result["passed"] is True
    assert failed_check(missing_live_data, "execution_target")["passed"] is False
    assert failed_check(oversized, "testnet_order_cap")["passed"] is False
