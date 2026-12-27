"""Settings files, keys and the default choices. Keys come from the environment or .env and never leave this process."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT / ".env"
RULES = json.loads((ROOT / "config/rules.default.json").read_text(encoding="utf-8"))
DEFAULTS = {f"{g}.{k}": v["value"] for g, items in RULES["params"].items() for k, v in items.items()}
LIMITS = {f"{g}.{k}": (v["min"], v["max"], v["label"]) for g, items in RULES["params"].items() for k, v in items.items()}
HIGHER = RULES["higher_timeframes"]
TIMEFRAMES = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1D": 86400, "1W": 604800}

CHOICES = {
    "crypto_source": os.environ.get("CRYPTO_SOURCE") if os.environ.get("CRYPTO_SOURCE") in ("binance", "binance-spot", "bybit", "okx") else "binance",
    "watch": [["crypto", "BTCUSDT"], ["crypto", "ETHUSDT"], ["crypto", "SOLUSDT"]],
    "scan": ["15m", "1h", "4h", "1D"],
    "cost": {"crypto": 0.07},      # percent of value for each side: fees plus slippage
    "telegram": False,
    "brandt": {},                                            # settings of the Brandt-inspired strategy, checked in brandt.py
    "ai": False,
}


# Settings of removed parts. A device or an older database may still send them, and they are skipped.
RETIRED = {"account", "leverage", "mmr"}
RETIRED_PARAMS = ("risk.", "gate.open_skip_min", "gate.close_skip_min")

VERSION = "2.4"


def _files():
    """Places a key can be, the most recently saved first. Notepad likes to add .txt."""
    found = [f for f in (ENV_FILE, ENV_FILE.with_name(ENV_FILE.name + ".txt")) if f.is_file()]
    return sorted(found, key=lambda f: f.stat().st_mtime, reverse=True)


def _read(path) -> dict:
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")
    pairs = (line.partition("=") for line in text.splitlines() if not line.lstrip().startswith("#"))
    return {k.strip(): v.strip().strip("\"'").strip() for k, sep, v in pairs if sep}


def key(name: str) -> str:
    """The environment comes first, then the .env file."""
    if os.environ.get(name, "").strip():
        return os.environ[name].strip()
    for path in _files():
        try:
            value = _read(path).get(name)
        except OSError:
            continue
        if value:
            return value
    return ""
