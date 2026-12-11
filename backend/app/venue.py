import time
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.database import AuditEvent, TradeOrder, TradingRun
from app.market import db_time


ALLOWED_TRANSITIONS = {
    "intent": {"checked", "rejected"},
    "checked": {"awaiting_approval", "submitted", "rejected"},
    "awaiting_approval": {"submitted", "rejected", "cancelled", "expired"},
    "submitted": {"acknowledged", "rejected", "expired"},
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
