import time
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from typing import Any

from eth_account import Account
from hyperliquid.exchange import Exchange
from hyperliquid.info import Info
from hyperliquid.utils.types import Cloid
from requests import RequestException
from sqlalchemy.orm import Session

from app.database import AuditEvent, TradeOrder, TradingRun
from app.market import db_time

TESTNET_API_URL = "https://api.hyperliquid-testnet.xyz"
TESTNET_ORDER_NOTIONAL_CAP = 15.0
MIN_ORDER_NOTIONAL = 10.0


ALLOWED_TRANSITIONS = {
    "intent": {"checked", "rejected"},
    "checked": {"awaiting_approval", "submitted", "rejected"},
    "awaiting_approval": {"submitted", "rejected", "cancelled", "expired"},
    "submitted": {"acknowledged", "rejected", "expired", "cancelled"},
    "acknowledged": {"partially_filled", "filled", "cancelled", "rejected"},
    "partially_filled": {"partially_filled", "filled", "cancelled"},
    "filled": set(),
    "cancelled": set(),
    "rejected": set(),
    "expired": set(),
}


def transition_order(order: TradeOrder, new_status: str):
    allowed = ALLOWED_TRANSITIONS.get(order.status, set())
    if new_status not in allowed:
        raise ValueError(f"Invalid order transition: {order.status} -> {new_status}")
    order.status = new_status
    order.updated_at = db_time(datetime.now(timezone.utc))


class PaperVenue:
    def execute(self, session: Session, order: TradeOrder, mark_price: float):
        if order.status == "filled":
            return order
        if order.status != "awaiting_approval":
            raise ValueError(f"Cannot execute order in state {order.status}")
        if order.network != "paper":
            raise ValueError("This build only executes against the paper venue")

        started = time.perf_counter()
        transition_order(order, "submitted")
        transition_order(order, "acknowledged")
        transition_order(order, "filled")
        order.fill_price = mark_price
        order.latency_ms = max(1.0, (time.perf_counter() - started) * 1000)
        session.add(AuditEvent(
            event_type="paper_fill",
            run_id=order.run_id,
            order_id=order.id,
            network=order.network,
            detail={
                "client_order_id": order.client_order_id,
                "fill_price": mark_price,
                "latency_ms": order.latency_ms,
                "stop_loss_attached": order.stop_loss is not None,
            },
            created_at=db_time(datetime.now(timezone.utc)),
        ))
        run = session.get(TradingRun, order.run_id)
        if run:
            run.status = "filled"
            run.result = {**run.result, "status": "filled"}
        session.commit()
        return order


class VenueExecutionError(RuntimeError):
    pass


def order_filled_notional(order: TradeOrder) -> float:
    if order.network == "testnet":
        if "filled_notional_usd" in order.intent:
            return float(order.intent["filled_notional_usd"])
        return float(order.notional_usd) if order.status == "filled" else 0.0
    return float(order.notional_usd) if order.status == "filled" else 0.0


class HyperliquidTestnetVenue:
    def __init__(
        self,
        private_key: str = "",
        account_address: str = "",
        *,
        info: Info | None = None,
        exchange: Exchange | None = None,
    ):
        self.info = info or Info(TESTNET_API_URL, skip_ws=True)
        self.exchange = exchange
        self.account_address = account_address.strip()
        self._wallet = None

        if private_key:
            try:
                self._wallet = Account.from_key(private_key.strip())
            except (TypeError, ValueError) as error:
                raise ValueError("Invalid Hyperliquid testnet private key") from error
            if not self.account_address:
                self.account_address = self._wallet.address

        if self.account_address and not re.fullmatch(r"0x[0-9a-fA-F]{40}", self.account_address):
            raise ValueError("Invalid Hyperliquid account address")
        if self.exchange is None and self._wallet is not None:
            self.exchange = Exchange(
                self._wallet,
                TESTNET_API_URL,
                account_address=self.account_address,
            )

    def market_snapshot(self, symbol: str) -> dict[str, Any]:
        try:
            meta, contexts = self.info.meta_and_asset_ctxs()
        except RequestException as error:
            raise VenueExecutionError("Hyperliquid testnet market request failed") from error
        for index, asset in enumerate(meta["universe"]):
            if asset["name"] != symbol:
                continue
            context = contexts[index]
            mark = float(context["markPx"])
            previous = float(context["prevDayPx"])
            return {
                "symbol": symbol,
                "mark_price": mark,
                "funding_rate": float(context["funding"]),
                "open_interest": float(context["openInterest"]),
                "open_interest_change_24h": 0.0,
                "return_24h": (mark - previous) / previous if previous else 0.0,
                "stale_seconds": 0.0,
                "data_timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "source": "hyperliquid-testnet",
                "size_decimals": int(asset["szDecimals"]),
            }
        raise VenueExecutionError(f"{symbol} is not available on Hyperliquid testnet")

    def account_equity(self) -> float | None:
        if not self.account_address:
            return None
        try:
            state = self.info.user_state(self.account_address)
        except RequestException as error:
            raise VenueExecutionError("Hyperliquid testnet account request failed") from error
        return float(state["marginSummary"]["accountValue"])

    def execute(self, session: Session, order: TradeOrder, market: dict[str, Any]):
        if order.network != "testnet":
            raise VenueExecutionError("Hyperliquid adapter only accepts testnet orders")
        if market.get("source") != "hyperliquid-testnet" or float(market.get("stale_seconds", float("inf"))) > 0:
            raise VenueExecutionError("A fresh Hyperliquid testnet market snapshot is required")
        if order.status != "awaiting_approval":
            raise VenueExecutionError(f"Cannot submit order in state {order.status}")
        if self.exchange is None:
            raise VenueExecutionError("Testnet signing key is not configured")
        if order.intent.get("time_in_force") != "IOC":
            raise VenueExecutionError("Testnet orders must use immediate-or-cancel time in force")
        if order.notional_usd > TESTNET_ORDER_NOTIONAL_CAP:
            raise VenueExecutionError(
                f"Testnet order notional exceeds the ${TESTNET_ORDER_NOTIONAL_CAP:.2f} hard cap"
            )

        try:
            cloid = Cloid.from_str(order.client_order_id)
        except (TypeError, ValueError) as error:
            raise VenueExecutionError("Order client ID is not a valid Hyperliquid cloid") from error

        market_details = self.market_snapshot(order.symbol)
        price = Decimal(str(order.limit_price))
        mark = Decimal(str(market_details["mark_price"]))
        if mark <= 0 or price <= 0:
            raise VenueExecutionError("Testnet market returned an invalid mark or order price")
        if abs(price - mark) / mark > Decimal("0.05"):
            raise VenueExecutionError("Testnet order price is outside the 5% market band")
        size_step = Decimal(1).scaleb(-market_details["size_decimals"])
        try:
            size = (Decimal(str(order.notional_usd)) / price).quantize(
                size_step,
                rounding=ROUND_DOWN,
            )
        except (InvalidOperation, ZeroDivisionError) as error:
            raise VenueExecutionError("Testnet order has an invalid price or size") from error
        actual_notional = size * price
        if size <= 0 or actual_notional < Decimal(str(MIN_ORDER_NOTIONAL)):
            raise VenueExecutionError(
                f"Testnet order must be at least ${MIN_ORDER_NOTIONAL:.2f} after venue precision"
            )
        if actual_notional > Decimal(str(TESTNET_ORDER_NOTIONAL_CAP)):
            raise VenueExecutionError(
                f"Testnet order notional exceeds the ${TESTNET_ORDER_NOTIONAL_CAP:.2f} hard cap"
            )

        started = time.perf_counter()
        transition_order(order, "submitted")
        order.intent = {
            **order.intent,
            "venue": "hyperliquid",
            "venue_network": "testnet",
            "submitted_size": str(size),
        }
        session.add(AuditEvent(
            event_type="testnet_order_submitting",
            run_id=order.run_id,
            order_id=order.id,
            network=order.network,
            detail={
                "client_order_id": order.client_order_id,
                "symbol": order.symbol,
                "notional_usd": float(actual_notional),
                "time_in_force": order.intent.get("time_in_force", "IOC"),
            },
            created_at=db_time(datetime.now(timezone.utc)),
        ))
        session.commit()

        try:
            response = self.exchange.order(
                order.symbol,
                order.side == "buy",
                float(size),
                float(price),
                {"limit": {"tif": order.intent.get("time_in_force", "IOC")}},
                reduce_only=order.reduce_only,
                cloid=cloid,
            )
        except RequestException as error:
            session.add(AuditEvent(
                event_type="testnet_order_outcome_unknown",
                run_id=order.run_id,
                order_id=order.id,
                network=order.network,
                detail={"error_type": type(error).__name__, "reconciliation_required": True},
                created_at=db_time(datetime.now(timezone.utc)),
            ))
            session.commit()
            raise VenueExecutionError(
                "Testnet submission outcome is unknown; order remains submitted for reconciliation"
            ) from error

        status, details = self._submission_result(response)
        order.latency_ms = max(1.0, (time.perf_counter() - started) * 1000)
        if status == "rejected":
            transition_order(order, "rejected")
            self._update_run(session, order, "rejected")
            session.add(AuditEvent(
                event_type="testnet_order_rejected",
                run_id=order.run_id,
                order_id=order.id,
                network=order.network,
                detail={"client_order_id": order.client_order_id, "reason": details["reason"]},
                created_at=db_time(datetime.now(timezone.utc)),
            ))
            session.commit()
            raise VenueExecutionError(f"Hyperliquid rejected the testnet order: {details['reason']}")

        if status == "unknown":
            session.add(AuditEvent(
                event_type="testnet_order_outcome_unknown",
                run_id=order.run_id,
                order_id=order.id,
                network=order.network,
                detail={"client_order_id": order.client_order_id, "reconciliation_required": True},
                created_at=db_time(datetime.now(timezone.utc)),
            ))
            session.commit()
            raise VenueExecutionError(
                "Hyperliquid returned an unrecognized order result; order remains submitted for reconciliation"
            )

        self._apply_order_status(session, order, status, details)
        return order

    def reconcile_order(self, session: Session, order: TradeOrder) -> str:
        if order.network != "testnet":
            raise VenueExecutionError("Reconciliation is restricted to testnet orders")
        if not self.account_address:
            raise VenueExecutionError(
                "HYPERLIQUID_TESTNET_ACCOUNT_ADDRESS is required to reconcile testnet orders"
            )
        try:
            cloid = Cloid.from_str(order.client_order_id)
        except (TypeError, ValueError) as error:
            raise VenueExecutionError("Tracked order has an invalid Hyperliquid cloid") from error

        try:
            response = self.info.query_order_by_cloid(self.account_address, cloid)
        except RequestException as error:
            raise VenueExecutionError("Hyperliquid testnet order lookup failed") from error
        status, details = self._reconciled_result(response)
        if status == "unknown":
            session.add(AuditEvent(
                event_type="testnet_reconciliation_unknown",
                run_id=order.run_id,
                order_id=order.id,
                network=order.network,
                detail={
                    "client_order_id": order.client_order_id,
                    "local_status": order.status,
                    "action": "No order was resubmitted",
                },
                created_at=db_time(datetime.now(timezone.utc)),
            ))
            session.commit()
            return status

        if status == "open":
            status = "acknowledged"
        elif status == "partially_filled":
            status = "partially_filled"
        elif status == "canceled":
            status = "cancelled"
        self._apply_order_status(session, order, status, details, reconciliation=True)
        return status

    def cancel_order(self, session: Session, order: TradeOrder) -> str:
        status = self.reconcile_order(session, order)
        if status not in {"acknowledged", "partially_filled"}:
            return status
        venue_order_id = order.intent.get("venue_order_id")
        if venue_order_id is None:
            raise VenueExecutionError("Open testnet order has no venue order ID; cancellation was not attempted")
        if self.exchange is None:
            raise VenueExecutionError("Testnet signing key is not configured")

        try:
            response = self.exchange.cancel(order.symbol, int(venue_order_id))
        except RequestException as error:
            raise VenueExecutionError("Hyperliquid testnet cancellation outcome is unknown") from error
        statuses = (
            response.get("response", {}).get("data", {}).get("statuses", [])
            if isinstance(response, dict)
            else []
        )
        if (
            not isinstance(response, dict)
            or response.get("status") != "ok"
            or not statuses
            or not isinstance(statuses[0], dict)
            or "error" in statuses[0]
        ):
            raise VenueExecutionError("Hyperliquid did not confirm testnet order cancellation")
        return self.reconcile_order(session, order)

    def _submission_result(self, response: Any) -> tuple[str, dict[str, Any]]:
        if not isinstance(response, dict) or response.get("status") != "ok":
            return "unknown", {}
        statuses = response.get("response", {}).get("data", {}).get("statuses", [])
        if len(statuses) != 1 or not isinstance(statuses[0], dict):
            return "unknown", {}
        result = statuses[0]
        if "error" in result:
            return "rejected", {"reason": str(result["error"])}
        if "filled" in result:
            return "filled", result["filled"]
        if "resting" in result:
            return "open", result["resting"]
        return "unknown", {}

    def _reconciled_result(self, response: Any) -> tuple[str, dict[str, Any]]:
        if not isinstance(response, dict):
            return "unknown", {}
        result = response.get("order", {})
        if not isinstance(result, dict):
            return "unknown", {}
        status = result.get("status", response.get("status"))
        order_data = result.get("order", {})
        details = {**result, **order_data}
        if status == "open":
            original = details.get("origSz")
            remaining = details.get("sz")
            if original is not None and remaining is not None:
                if Decimal(str(remaining)) < Decimal(str(original)):
                    return "partially_filled", details
            return "open", details
        if status in {"filled", "canceled", "rejected"}:
            return status, details
        return "unknown", details

    def _apply_order_status(
        self,
        session: Session,
        order: TradeOrder,
        status: str,
        details: dict[str, Any],
        *,
        reconciliation: bool = False,
    ):
        total_size = details.get("totalSz")
        requested_size = order.intent.get("submitted_size")
        if status == "filled" and total_size is not None and requested_size is not None:
            if Decimal(str(total_size)) < Decimal(str(requested_size)):
                status = "partially_filled"
        desired = {
            "open": "acknowledged",
            "acknowledged": "acknowledged",
            "partially_filled": "partially_filled",
            "filled": "filled",
            "canceled": "cancelled",
            "cancelled": "cancelled",
            "rejected": "rejected",
        }.get(status)
        if desired is None:
            raise VenueExecutionError(f"Unsupported Hyperliquid order status: {status}")
        if order.status != desired:
            if order.status == "submitted" and desired in {"acknowledged", "partially_filled", "filled", "cancelled"}:
                transition_order(order, "acknowledged")
            if order.status == "acknowledged" and desired in {"partially_filled", "filled"}:
                transition_order(order, desired)
            elif order.status == "partially_filled" and desired == "filled":
                transition_order(order, "filled")
            elif order.status in {"acknowledged", "partially_filled", "submitted"} and desired in {"cancelled", "rejected"}:
                transition_order(order, desired)
            elif order.status != desired:
                raise VenueExecutionError(
                    f"Cannot reconcile order transition {order.status} -> {desired}"
                )

        venue_order_id = details.get("oid")
        order.intent = {
            **order.intent,
            **({"venue_order_id": str(venue_order_id)} if venue_order_id is not None else {}),
        }
        average_price = details.get("avgPx")
        if average_price is not None:
            order.fill_price = float(average_price)
        if total_size is not None and order.fill_price is not None:
            order.intent["filled_notional_usd"] = float(total_size) * order.fill_price
        elif details.get("origSz") is not None and details.get("sz") is not None:
            partial_size = max(
                Decimal("0"),
                Decimal(str(details["origSz"])) - Decimal(str(details["sz"])),
            )
            order.intent["filled_notional_usd"] = float(partial_size) * (
                order.fill_price or order.limit_price
            )
        if desired == "filled" and order.intent.get("filled_notional_usd") is None:
            order.intent["filled_notional_usd"] = order.notional_usd

        order.updated_at = db_time(datetime.now(timezone.utc))
        self._update_run(session, order, desired)
        session.add(AuditEvent(
            event_type="testnet_order_reconciled" if reconciliation else "testnet_order_status",
            run_id=order.run_id,
            order_id=order.id,
            network=order.network,
            detail={
                "client_order_id": order.client_order_id,
                "status": desired,
                "venue_order_id": str(venue_order_id) if venue_order_id is not None else None,
            },
            created_at=db_time(datetime.now(timezone.utc)),
        ))
        session.commit()

    @staticmethod
    def _update_run(session: Session, order: TradeOrder, status: str):
        run = session.get(TradingRun, order.run_id)
        if run:
            run.status = status
            run.result = {**run.result, "status": status}
