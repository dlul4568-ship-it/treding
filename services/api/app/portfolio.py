"""Profit and loss from CoinSwitch's figures. Pure functions, exact decimals, no guesses.

When something needed is missing, the answer is None ("not available"), never zero.
"""
from decimal import Decimal, InvalidOperation

from .coinswitch import CoinSwitchError

ZERO = Decimal(0)


def number(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        d = Decimal("NaN")
    if not d.is_finite():
        raise CoinSwitchError("unexpected", "CoinSwitch sent a number in an unexpected format.")
    return d


def pick(row: dict, *names):
    """The first of several names a field can have."""
    return next((row[n] for n in names if row.get(n) not in (None, "")), None)


def percent(part: Decimal, whole: Decimal) -> Decimal | None:
    return part / whole * 100 if whole else None


def spot_report(rows: list[dict]) -> dict:
    holdings, cash = [], ZERO
    for r in rows:
        locked = number(r.get("blocked_balance_order")) or ZERO
        quantity = (number(r.get("main_balance")) or ZERO) + locked
        if r["currency"] == "INR":
            cash = quantity                     # money, not an investment: no profit or loss
            continue
        if not quantity:
            continue
        value, invested = number(r.get("current_value")), number(r.get("invested_value"))
        before_fee = number(r.get("invested_value_excluding_fee"))
        value = value or None                   # coins held but worth exactly 0 means no price was sent
        reason = None
        if value is None:
            reason = "CoinSwitch sent no price"
        elif r.get("is_average_price_available") is not True or not invested:
            reason = "CoinSwitch has no reliable buy price for this coin"
        pnl = None if reason else value - invested
        holdings.append({
            "currency": r["currency"], "name": r.get("name") or r["currency"], "quantity": quantity, "locked": locked,
            "average_buy": None if reason else number(r.get("buy_average_price")), "price": number(r.get("sell_rate")) or None,
            "invested": None if reason else invested, "buy_fees": None if reason or before_fee is None else invested - before_fee,
            "value": value, "pnl": pnl, "pnl_pct": None if reason else percent(pnl, invested),
            "reason": reason, "delisted": bool(r.get("is_delisted_coin")),
        })
    holdings.sort(key=lambda h: h["value"] or ZERO, reverse=True)
    counted = [h for h in holdings if h["pnl"] is not None]
    invested, pnl = sum((h["invested"] for h in counted), ZERO), sum((h["pnl"] for h in counted), ZERO)
    return {"holdings": holdings, "cash": cash, "invested": invested,
            "value": sum((h["value"] or ZERO for h in holdings), ZERO),
            "pnl": pnl if counted else None, "pnl_pct": percent(pnl, invested) if counted else None,
            "left_out": [h["currency"] for h in holdings if h["pnl"] is None]}


def futures_report(wallet: dict, positions: list[dict]) -> dict:
    usdt = next((b.get("balances") or {} for b in wallet.get("base_asset_balances") or [] if str(b.get("base_asset")).upper() == "USDT"), {})
    out, unread = [], []
    for p in positions:
        try:
            signed = number(pick(p, "position_size", "size", "quantity"))
            side = {"LONG": "LONG", "BUY": "LONG", "SHORT": "SHORT", "SELL": "SHORT"}.get(str(pick(p, "position_side", "side")).upper()) or ("SHORT" if signed and signed < 0 else None)
            entry = number(pick(p, "avg_entry_price", "entry_price", "average_price", "avg_price"))
            mark = number(p.get("mark_price")) or None
            reported, margin = number(pick(p, "unrealised_pnl", "unrealized_pnl")), number(pick(p, "position_margin", "margin"))
        except CoinSwitchError:
            side = signed = entry = None
        if signed == 0:
            continue
        if side is None or signed is None or not entry:
            unread.append(str(p.get("symbol") or "one position"))       # named on screen, never dropped in silence
            continue
        size = abs(signed)
        liquidation = number(p.get("liquidation_price")) or None
        pnl = differs = None
        if mark is not None:                    # a zero mark price means CoinSwitch is mid-update
            pnl = (mark - entry) * size * (1 if side == "LONG" else -1)
            if reported is not None:
                opposite = pnl * reported < 0 and min(abs(pnl), abs(reported)) > Decimal("0.01")
                differs = opposite or abs(pnl - reported) > mark * size * Decimal("0.005")
        out.append({
            "symbol": str(p["symbol"]).upper(), "side": side, "leverage": number(p.get("leverage")), "size": size, "entry": entry, "mark": mark,
            "margin": margin, "pnl": pnl, "pnl_pct": percent(pnl, margin) if pnl is not None and margin else None,
            "reported_pnl": reported if differs else None, "liquidation": liquidation,
            "liquidation_distance_pct": abs(mark - liquidation) / mark * 100 if mark and liquidation else None,
        })
    out.sort(key=lambda p: (p["mark"] or p["entry"]) * p["size"], reverse=True)
    known = [p["pnl"] for p in out if p["pnl"] is not None]
    missing = not out and not unread and bool(number(usdt.get("total_position_margin")))      # money is in use, but no position was listed
    return {"positions": out, "pnl": sum(known, ZERO) if known or not (out or missing) else None, "missing": missing, "updating": [p["symbol"] for p in out if p["pnl"] is None], "unread": unread,
            "wallet_total": number(usdt.get("total_balance")), "wallet_available": number(usdt.get("total_available_balance"))}


def orders_report(spot: list[dict], futures: list[dict]) -> list[dict]:
    """Orders still waiting to be filled, newest first."""
    out = []
    for o in spot:
        out.append({"kind": "coins", "id": o["order_id"], "symbol": o["symbol"], "side": o["side"].upper(), "type": "LIMIT", "price": number(o.get("price")), "quantity": number(o.get("orig_qty")) or ZERO,
                    "filled": number(o.get("executed_qty")) or ZERO, "status": o["status"], "currency": o["symbol"].split("/")[-1], "placed": int(o.get("created_time") or 0)})
    for o in futures:
        out.append({"kind": "futures", "id": o["order_id"], "symbol": o["symbol"], "side": o["side"].upper(), "type": o.get("order_type") or "", "price": number(o.get("price")) or number(o.get("trigger_price")),
                    "quantity": number(o.get("quantity")) or ZERO, "filled": number(o.get("exec_quantity")) or ZERO, "status": o["status"], "currency": "USDT", "placed": int(o.get("created_at") or 0),
                    "reduce_only": bool(o.get("reduce_only"))})
    for o in out:
        o["value"] = o["price"] * o["quantity"] if o["price"] else None
    return sorted(out, key=lambda o: o["placed"], reverse=True)


def closed_futures(fills: list[dict], complete: bool, positions: list[dict]) -> dict:
    """Result of closed futures trades after fees, worked out from your own fills.

    Money received minus money paid is exact when the fills add up to the position you hold now. If a trade began
    before the first fill, CoinSwitch's own result is used instead and the symbol is named as approximate.
    """
    held = {p["symbol"]: (p["size"] * (1 if p["side"] == "LONG" else -1), p["entry"]) for p in positions}
    rows: dict[str, dict] = {}
    for f in fills:
        if f.get("fee_asset", "USDT") != "USDT":
            raise CoinSwitchError("unexpected", "CoinSwitch sent a fee in an unexpected currency.")
        r = rows.setdefault(f["symbol"], {"symbol": f["symbol"], "net": ZERO, "cash": ZERO, "fees": ZERO, "reported": ZERO, "fills": 0})
        way, q = 1 if f["side"].upper() == "BUY" else -1, number(f["quantity"])
        r["net"] += way * q
        r["cash"] -= way * (number(f.get("quote_quantity")) or q * number(f["price"]))
        r["fees"] += number(f.get("fee")) or ZERO
        r["reported"] += number(f.get("realised_pnl")) or ZERO
        r["fills"] += 1
    out = []
    for r in rows.values():
        size, entry = held.get(r["symbol"], (ZERO, ZERO))
        exact = complete and abs(r["net"] - size) <= abs(size) * Decimal("0.000001")
        out.append({"symbol": r["symbol"], "pnl": (r["cash"] + size * entry if exact else r["reported"]) - r["fees"], "fees": r["fees"], "fills": r["fills"], "exact": exact})
    out.sort(key=lambda r: abs(r["pnl"]), reverse=True)
    return {"symbols": out, "pnl": sum((r["pnl"] for r in out), ZERO), "fees": sum((r["fees"] for r in out), ZERO), "approximate": [r["symbol"] for r in out if not r["exact"]]}


def sold_coins(orders: list[dict], rows: list[dict]) -> dict:
    """Profit on coins already sold for rupees, before fees. CoinSwitch gives no such figure.

    A coin counts only when everything bought minus everything sold matches what is held now (within 1%, because fees and
    TDS can be taken in coins). Otherwise part of its history is missing and it is named instead of guessed.
    """
    now = {r["currency"]: ((number(r.get("main_balance")) or ZERO) + (number(r.get("blocked_balance_order")) or ZERO), number(r.get("invested_value_excluding_fee")) or number(r.get("invested_value")) or ZERO) for r in rows}
    coins: dict[str, dict] = {}
    for o in orders:
        q, price = number(o.get("executed_qty")) or ZERO, number(o.get("average_price")) or ZERO
        coin, _, quote = o["symbol"].upper().partition("/")
        if not q:
            continue
        c = coins.setdefault(coin, {"bought": ZERO, "sold": ZERO, "paid": ZERO, "got": ZERO, "rupees_only": True})
        c["rupees_only"] &= quote == "INR" and price > 0
        if o["side"].upper() == "BUY":
            c["bought"], c["paid"] = c["bought"] + q, c["paid"] + q * price
        else:
            c["sold"], c["got"] = c["sold"] + q, c["got"] + q * price
    out, left_out = [], []
    for coin, c in sorted(coins.items()):
        if not c["sold"] or coin == "USDT":
            continue
        held, cost = now.get(coin, (ZERO, ZERO))
        if c["rupees_only"] and abs(c["bought"] - c["sold"] - held) <= c["bought"] * Decimal("0.01") and (cost or held <= c["bought"] * Decimal("0.01")):
            out.append({"currency": coin, "sold": c["sold"], "pnl": c["got"] - (c["paid"] - cost)})
        else:
            left_out.append(coin)
    return {"coins": out, "pnl": sum((x["pnl"] for x in out), ZERO), "left_out": left_out}


def overall(spot: dict, sold: dict, futures: dict, closed: dict, rate) -> dict:
    """One figure in rupees. Each part is None when it could not be read, and the total then says what is missing."""
    rate = number(rate)

    def rupees(x):
        return None if x is None else ZERO if not x else x * rate if rate else None
    parts = {"held": (spot.get("pnl") or ZERO) if spot["ok"] else None, "sold": sold["pnl"] if sold["ok"] else None,
             "open": rupees(futures["pnl"]) if futures["ok"] else None, "closed": rupees(closed["pnl"]) if closed["ok"] else None}
    known = [v for v in parts.values() if v is not None]
    return {"total": sum(known, ZERO) if known else None, "parts": parts, "missing": [k for k, v in parts.items() if v is None], "rate": rate}
