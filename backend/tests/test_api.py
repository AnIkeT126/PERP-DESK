from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def test_paper_run_requires_token_and_supports_approval_lifecycle():
    settings = Settings(database_url="sqlite://", operator_token="test-operator-token")
    app = create_app(settings)

    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/market/BTC?as_of=not-a-timestamp").status_code == 422
        assert client.post("/api/runs", json={"symbol": "BTC"}).status_code == 401

        headers = {"Authorization": "Bearer test-operator-token"}
        response = client.post("/api/runs", json={"symbol": "BTC"}, headers=headers)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["status"] in {"awaiting_approval", "rejected", "no_trade"}

        if result.get("order_id") and result["status"] == "awaiting_approval":
            filled = client.post(
                f"/api/orders/{result['order_id']}/approve",
                json={"reason": "Confirmed by API test"},
                headers=headers,
            )
            assert filled.status_code == 200, filled.text
            assert filled.json()["status"] == "filled"

            repeated = client.post(
                f"/api/orders/{result['order_id']}/approve",
                json={"reason": "Idempotent retry"},
                headers=headers,
            )
            assert repeated.status_code == 200
            assert repeated.json()["status"] == "filled"


def test_chat_stages_analysis_for_explicit_confirmation():
    app = create_app(Settings(database_url="sqlite://", operator_token="test-token"))
    with TestClient(app) as client:
        response = client.post(
            "/api/chat",
            json={"message": "Run analysis for BTC"},
            headers={"Authorization": "Bearer test-token"},
        )
    assert response.status_code == 200
    assert response.json()["action"] == {
        "type": "analysis_run",
        "symbol": "BTC",
        "requires_confirmation": True,
    }
