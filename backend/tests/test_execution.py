import pytest

from app.database import TradeOrder
from app.venue import transition_order


def order(status="awaiting_approval"):
    return TradeOrder(
        id="order-1",
        client_order_id="client-order-1",
        run_id="run-1",
        network="paper",
        symbol="BTC",
        side="buy",
        status=status,
        notional_usd=100,
        leverage=1,
        limit_price=100,
        stop_loss=98,
        take_profit=103,
        reduce_only=False,
        intent={},
    )


def test_order_lifecycle_transitions():
    candidate = order()
    transition_order(candidate, "submitted")
    transition_order(candidate, "acknowledged")
    transition_order(candidate, "filled")
    assert candidate.status == "filled"


def test_terminal_order_cannot_be_reopened():
    with pytest.raises(ValueError, match="Invalid order transition"):
        transition_order(order("filled"), "submitted")
