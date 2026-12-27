"""Which side scores higher right now, and what followed the same lean on past prices. It is not a signal."""
import json

from .config import ROOT

PAST = json.loads((ROOT / "config/lean.json").read_text(encoding="utf-8"))          # made by tools/lean_history.py


def strength(lead):
    return None if lead < 3 else "slight" if lead < 10 else "clear" if lead < 25 else "strong"


def lean(scores, market, tf):
    lead = scores["buy"] - scores["sell"]
    kind, side = strength(abs(lead)), "buy" if lead > 0 else "sell"
    if abs(lead) < 0.5:
        return {"side": 0, "kind": None, "past": None}
    if not kind:                                            # shown, but too close to have been measured
        return {"side": 1 if lead > 0 else -1, "kind": "very slight", "past": None}
    row = PAST["tf"].get(tf) if market == "crypto" else None
    past = None
    if row:
        case = row["leans"][f"{side} {kind}"]
        past = {**case, "usual": round(row["usual_up"] if side == "buy" else 100 - row["usual_up"], 1), "after": PAST["after"], "cost": PAST["cost"], "symbols": PAST["symbols"], "source": PAST["source"], "from": row["from"], "to": row["to"],
                "helped": case["move"] - case["give"] > PAST["cost"] and case["right"] > 50}          # even the low end of the range must beat the costs
    return {"side": 1 if lead > 0 else -1, "kind": kind, "past": past}


def looser():
    """What signals from looser rules would have earned: {timeframe: {rules: {trades, average_r, won}}}."""
    return {tf: row["looser"] for tf, row in PAST["tf"].items()}


def signs():
    """How often price went the expected way after each sign on the chart."""
    return {**PAST["signs"], "cost": PAST["cost"]}
