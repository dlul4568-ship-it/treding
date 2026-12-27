"""The crypto calendar: open all day, every day. Days and weeks are counted in UTC, as the exchanges do."""
from datetime import date, datetime, timezone

NAMES = {"crypto": "Crypto"}


def day_of(market: str, t: float) -> date:
    return datetime.fromtimestamp(t, timezone.utc).date()


def week_of(market: str, t: float):
    return day_of(market, t).isocalendar()[:2]


def state(market: str, now: float) -> dict:
    return {"open": True, "text": "Open all day, every day"}
