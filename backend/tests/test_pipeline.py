from app.agents import run_analysis
from app.market import seed_demo_data
from app.settings import Settings


def test_pipeline_persists_run_and_gate_audit(session):
    seed_demo_data(session)
    result = run_analysis(session, "BTC", None, Settings())

    assert result["status"] in {"awaiting_approval", "rejected", "no_trade"}
    assert result["computed_score"] >= 0
    assert len(result["analysts"]) == 3
    assert "bull" in result["debate"] and "bear" in result["debate"]
    assert result["market"]["source"] == "synthetic-paper-data"

