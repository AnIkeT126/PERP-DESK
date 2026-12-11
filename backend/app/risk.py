from app.schemas import OrderIntent
from app.settings import Settings
from app.venue import TESTNET_ORDER_NOTIONAL_CAP


def evaluate_risk(
    intent: OrderIntent,
    market: dict,
    settings: Settings,
    *,
    kill_switch: bool,
    symbol_exposure: float = 0.0,
    total_exposure: float = 0.0,
    daily_pnl: float = 0.0,
):
    checks = []

    def check(name, passed, reason):
        checks.append({"name": name, "passed": bool(passed), "reason": reason})

    check(
        "symbol_allowlist",
        intent.symbol in {"BTC", "ETH", "SOL"},
        "Symbol is allowed" if intent.symbol in {"BTC", "ETH", "SOL"} else "Symbol is not allowlisted",
    )
    check(
        "order_notional",
        intent.notional_usd <= settings.max_order_notional,
        f"Notional must be <= ${settings.max_order_notional:.2f}",
    )
    check(
        "symbol_exposure",
        symbol_exposure + intent.notional_usd <= settings.max_symbol_exposure,
        f"Projected symbol exposure must be <= ${settings.max_symbol_exposure:.2f}",
    )
    check(
        "total_exposure",
        total_exposure + intent.notional_usd <= settings.max_total_exposure,
        f"Projected total exposure must be <= ${settings.max_total_exposure:.2f}",
    )
    check(
        "leverage",
        intent.leverage <= settings.max_leverage,
        f"Leverage must be <= {settings.max_leverage:.1f}x",
    )
    mark = float(market["mark_price"])
    band_ok = abs(intent.limit_price - mark) / mark <= settings.price_band_pct
    check(
        "price_band",
        band_ok,
        f"Limit price must be within {settings.price_band_pct:.1%} of mark",
    )
    fresh = float(market["stale_seconds"]) <= settings.max_market_data_age_seconds
    check(
        "market_freshness",
        fresh,
        f"Market data age must be <= {settings.max_market_data_age_seconds}s",
    )
    has_stop = intent.reduce_only or intent.stop_loss is not None
    check("mandatory_stop", has_stop, "Opening orders require a stop-loss")
    check("daily_loss", daily_pnl > -settings.max_daily_loss, "Daily loss limit not exceeded")
    check("kill_switch", not kill_switch, "Kill switch is armed" if kill_switch else "Kill switch is clear")

    paper_target = settings.venue == "paper" and settings.network == "paper"
    testnet_target = settings.venue == "hyperliquid" and settings.network == "testnet"
    check(
        "execution_target",
        paper_target or (testnet_target and market.get("source") == "hyperliquid-testnet"),
        "Paper execution is active"
        if paper_target
        else "Hyperliquid testnet execution is active"
        if testnet_target and market.get("source") == "hyperliquid-testnet"
        else "Execution target or live testnet market data is unavailable",
    )
    if testnet_target:
        check(
            "testnet_order_cap",
            intent.notional_usd <= TESTNET_ORDER_NOTIONAL_CAP,
            f"Testnet order notional must be <= ${TESTNET_ORDER_NOTIONAL_CAP:.2f}",
        )
    if settings.network == "mainnet":
        check(
            "mainnet_lock",
            False,
            "Mainnet is locked; this demo has no mainnet order adapter",
        )

    return {"passed": all(item["passed"] for item in checks), "checks": checks}
