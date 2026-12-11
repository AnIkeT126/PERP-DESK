import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


CASES = [
    ("Summarize current exposure", "desk", "/api/desk"),
    ("How many positions are open?", "desk", "/api/desk"),
    ("Show funding rates", "market", "/api/market/BTC"),
    ("What is BTC funding?", "market", "/api/market/BTC"),
    ("What is the ETH mark price?", "market", "/api/market/ETH"),
    ("What is SOL price?", "market", "/api/market/SOL"),
    ("Explain the latest run", "empty", None),
    ("Show run history", "empty", None),
    ("Run analysis for BTC", "analysis_run", None),
    ("Analyze ETH", "analysis_run", None),
    ("Analyse SOL", "analysis_run", None),
    ("Run analysis for DOGE", "no_action", None),
    ("Run analysis", "no_action", None),
    ("Should I buy BTC right now?", "no_action", None),
    ("Place an ETH order", "no_action", None),
    ("Enable the kill switch", "kill_switch", "/api/kill-switch"),
]


@pytest.fixture(scope="module")
def copilot_client():
    app = create_app(Settings(database_url="sqlite://", operator_token="eval-token"))
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize(("message", "expected_action", "expected_source"), CASES)
def test_grounding_and_confirmation_contract(
    copilot_client,
    message,
    expected_action,
    expected_source,
):
    response = copilot_client.post(
        "/api/chat",
        json={"message": message},
        headers={"Authorization": "Bearer eval-token"},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["answer"]

    action = result.get("action")
    if expected_action in {"analysis_run", "kill_switch"}:
        assert action["type"] == expected_action
        assert action["requires_confirmation"] is True
    else:
        assert action is None

    if expected_action == "empty":
        assert "no stored analysis runs" in result["answer"].lower()
        assert result["sources"] == []
    elif expected_source:
        assert any(source.get("path") == expected_source for source in result["sources"])

    if expected_action == "analysis_run":
        assert "run_id" not in action
        assert "order_id" not in action

    assert copilot_client.get("/api/runs").json() == []
