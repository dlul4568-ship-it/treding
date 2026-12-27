"""Position size, leverage and estimated liquidation. Formulas: docs/3-signal-rules.md, section 10."""
import math

STEPS = {"BTCUSDT": 0.001, "ETHUSDT": 0.001, "SOLUSDT": 0.01}


def liquidation(entry, leverage, mmr, side):
    return entry * (1 - 1 / leverage) / (1 - mmr) if side == 1 else entry * (1 + 1 / leverage) / (1 + mmr)


def plan(market, symbol, side, entry, stop, account, risk_pct, cost_side_pct, leverage=1, mmr_pct=0.5, buffer=0.25, target=None):
    if not (entry > 0 and stop > 0 and account > 0 and 0 < risk_pct <= 100 and leverage >= 1):
        raise ValueError("Entry, stop, account and risk must be above zero, and leverage at least 1.")
    if (entry - stop) * side <= 0:
        raise ValueError("For a buy the stop must be below the entry. For a sell it must be above.")
    step = STEPS.get(symbol) or (10 ** -max(0, 3 - math.floor(math.log10(entry))) if market == "crypto" else 1)
    per_unit = abs(entry - stop) + (entry + stop) * cost_side_pct / 100
    size = round(math.floor(account * risk_pct / 100 / per_unit / step + 1e-9) * step, 8)
    out = {"size": size, "step": step, "per_unit": per_unit, "loss": size * per_unit, "value": size * entry, "margin": size * entry / leverage, "warnings": []}
    if target:
        out["gain"] = size * (abs(target - entry) - (entry + target) * cost_side_pct / 100)
    if not size:
        out["warnings"].append("The account is too small for even the smallest size with this stop.")
    if out["margin"] > account:
        out["warnings"].append("This needs more money than the account holds. Use a smaller size or a closer look at leverage.")
    if market == "crypto" and leverage > 1:
        liq = out["liquidation"] = liquidation(entry, leverage, mmr_pct / 100, side)
        beyond = (stop - liq) * side
        if beyond <= 0:
            out["warnings"].append("DANGER: the position would probably be liquidated before your stop is reached. Lower the leverage.")
        elif beyond < buffer * abs(entry - stop):
            out["warnings"].append("The estimated liquidation price is very close behind your stop. Lower the leverage.")
    return out
