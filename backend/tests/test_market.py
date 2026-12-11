from datetime import timedelta

from sqlalchemy import func, select

from app.database import Candle
from app.market import parse_as_of, read_market_snapshot, seed_demo_data, utc_now


def test_backfill_is_idempotent_and_covers_thirty_days(session):
    seed_demo_data(session)
    first_count = session.scalar(select(func.count()).select_from(Candle))
    seed_demo_data(session)
    second_count = session.scalar(select(func.count()).select_from(Candle))

    assert first_count == second_count
    assert first_count >= 3 * 30 * 24
    assert {row[0] for row in session.query(Candle.symbol).distinct()} == {"BTC", "ETH", "SOL"}


def test_as_of_query_does_not_read_future_rows(session):
    seed_demo_data(session)
    cutoff = utc_now() - timedelta(days=1)
    result = read_market_snapshot(session, "BTC", cutoff)
    assert result is not None
    assert parse_as_of(result["data_timestamp"]) <= cutoff
    assert all(parse_as_of(candle["timestamp"]) <= cutoff for candle in result["candles"])
