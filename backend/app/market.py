import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Candle, NewsItem

SYMBOL_BASES = {"BTC": 68_000.0, "ETH": 3_500.0, "SOL": 180.0}
HISTORY_HOURS = 30 * 24


def utc_now():
    return datetime.now(timezone.utc)


def db_time(value):
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def iso_time(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_as_of(value):
    if not value:
        return utc_now()
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def seed_demo_data(session: Session):
    end = utc_now().replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(hours=HISTORY_HOURS)
    for symbol, base in SYMBOL_BASES.items():
        existing = set(session.scalars(select(Candle.timestamp).where(Candle.symbol == symbol)))
        for index in range(HISTORY_HOURS + 1):
            stamp = db_time(start + timedelta(hours=index))
            if stamp in existing:
                continue
            cycle = math.sin(index / 15.0) * 0.004 + math.sin(index / 61.0) * 0.007
            drift = (index / HISTORY_HOURS) * 0.006
            close = base * (1 + cycle + drift)
            open_price = close * (1 + math.sin(index / 5.0) * 0.001)
            funding = math.sin(index / 23.0) * 0.00022
            oi = base * 2_000 * (1 + index / HISTORY_HOURS * 0.025 + math.sin(index / 34.0) * 0.003)
            session.add(Candle(
                symbol=symbol,
                timestamp=stamp,
                open=open_price,
                high=max(open_price, close) * 1.001,
                low=min(open_price, close) * 0.999,
                close=close,
                volume=base * (0.03 + abs(math.sin(index / 17.0)) * 0.02),
                funding_rate=funding,
                open_interest=oi,
                mark_price=close * (1 + math.sin(index / 7.0) * 0.0001),
                source="synthetic-paper-data",
            ))
    if session.scalar(select(NewsItem.id).limit(1)) is None:
        session.add_all([
            NewsItem(
                source="demo-news",
                title="Synthetic market update: liquidity remains orderly across majors",
                sentiment=0.15,
                published_at=db_time(utc_now() - timedelta(hours=2)),
            ),
            NewsItem(
                source="demo-news",
                title="Synthetic derivatives note: traders monitor funding and open interest",
                sentiment=-0.05,
                published_at=db_time(utc_now() - timedelta(hours=8)),
            ),
        ])
    session.commit()


def read_market_snapshot(session: Session, symbol: str, as_of: datetime):
    cutoff = db_time(as_of)
    candles = list(session.scalars(
        select(Candle)
        .where(Candle.symbol == symbol, Candle.timestamp <= cutoff)
        .order_by(Candle.timestamp.desc())
        .limit(49)
    ))
    if not candles:
        return None

    latest = candles[0]
    prior = candles[min(24, len(candles) - 1)]
    news = list(session.scalars(
        select(NewsItem)
        .where(NewsItem.published_at <= cutoff)
        .order_by(NewsItem.published_at.desc())
        .limit(20)
    ))
    age_seconds = max(0.0, (utc_now().replace(tzinfo=None) - latest.timestamp).total_seconds())
    return {
        "symbol": symbol,
        "as_of": iso_time(as_of),
        "data_timestamp": iso_time(latest.timestamp),
        "source": latest.source,
        "stale_seconds": age_seconds,
        "mark_price": latest.mark_price,
        "funding_rate": latest.funding_rate,
        "funding_history": [bar.funding_rate for bar in reversed(candles[:24])],
        "open_interest": latest.open_interest,
        "open_interest_change_24h": (
            (latest.open_interest - prior.open_interest) / prior.open_interest
            if prior.open_interest else 0.0
        ),
        "return_24h": (latest.close - prior.close) / prior.close if prior.close else 0.0,
        "candles": [
            {
                "timestamp": iso_time(bar.timestamp),
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
                "funding_rate": bar.funding_rate,
                "open_interest": bar.open_interest,
                "mark_price": bar.mark_price,
            }
            for bar in reversed(candles)
        ],
        "book": {
            "bids": [[latest.mark_price * (1 - 0.0001 * level), 1.0 + level] for level in range(1, 6)],
            "asks": [[latest.mark_price * (1 + 0.0001 * level), 1.0 + level] for level in range(1, 6)],
        },
        "news": [
            {
                "source": item.source,
                "title": item.title,
                "sentiment": item.sentiment,
                "published_at": iso_time(item.published_at),
            }
            for item in news
        ],
    }
