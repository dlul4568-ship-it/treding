"""Market hours, holidays and time zones, from the dated table in config/markets.json."""
import json
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from .config import ROOT

TABLE = json.loads((ROOT / "config/markets.json").read_text(encoding="utf-8"))
NAMES = {"crypto": "CRYPTO", "india": "NSE_BSE", "us": "US"}
ZONES = {m: ZoneInfo(TABLE[n]["timezone"]) for m, n in NAMES.items()}


@lru_cache(maxsize=20000)
def session(market: str, day: date):
    """(open, close) of a trading day in seconds, or None when the market is shut."""
    zone = ZONES[market]
    if market == "crypto":
        start = datetime.combine(day, time(), timezone.utc).timestamp()
        return start, start + 86400
    row = TABLE[NAMES[market]]
    text = day.isoformat()
    if day.weekday() > 4 or text in row["holidays"].get(str(day.year), []):
        return None
    hours = [s for s in row["sessions"] if s["from"] <= text][-1]
    close = row.get("early_close", {}).get(text) or hours["close"] or "15:30"
    return tuple(datetime.combine(day, time.fromisoformat(x), zone).timestamp() for x in (hours["open"], close))


def day_of(market: str, t: float) -> date:
    return datetime.fromtimestamp(t, ZONES[market]).date()


def week_of(market: str, t: float):
    return day_of(market, t).isocalendar()[:2]


def state(market: str, now: float) -> dict:
    """Is it open, and when does it next open or close?"""
    if market == "crypto":
        return {"open": True, "text": "Open all day, every day"}
    day = day_of(market, now)
    today = session(market, day)
    zone = str(ZONES[market])
    if today and today[0] <= now < today[1]:
        return {"open": True, "session": today, "text": f"Open until {datetime.fromtimestamp(today[1], ZONES[market]):%H:%M} ({zone})"}
    for n in range(12):
        s = session(market, day + timedelta(days=n))
        if s and s[0] > now:
            return {"open": False, "session": None, "text": f"Closed. Opens {datetime.fromtimestamp(s[0], ZONES[market]):%a %d %b, %H:%M} ({zone})"}
    return {"open": False, "session": None, "text": "Closed"}


def known_year(market: str, now: float) -> bool:
    """The holiday table must cover this year, or the app says so."""
    return market == "crypto" or str(day_of(market, now).year) in TABLE[NAMES[market]]["holidays"]
