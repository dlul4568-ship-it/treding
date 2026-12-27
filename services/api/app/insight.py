"""Plain-English explanation of what the rule engine calculated.

The text is written by fixed rules. If you add an Anthropic key and switch AI on, Claude may word it instead, but it only
receives these facts, has no tools, and its text is thrown away if it contains a number that is not in the facts.
"""
import json
import re

from .config import key
from .engine import SETUP_NAMES, WORD

MODEL = "claude-opus-5-6"
FIELDS = ("trend", "key_levels", "bullish_case", "bearish_case", "risks")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def price(x):
    digits = 2 if abs(x) >= 10 else 4 if abs(x) >= 0.1 else 8
    return f"{x:,.{digits}f}"


def facts_from(a: dict) -> dict:
    """The only things an explanation may mention."""
    d, now = a["decision"], a["price"]
    above = sorted((z for z in a["zones"] if z["lo"] > now), key=lambda z: z["lo"])[:2]
    below = sorted((z for z in a["zones"] if z["hi"] < now), key=lambda z: -z["hi"])[:2]
    e = a["events"][-1] if a["events"] else None
    f = {
        "symbol": a["symbol"], "timeframe": a["tf"], "data_label": a["label"], "price": price(now),
        "trend": [f"{tf}: {WORD[t]}" for tf, t in a["trends"]],
        "resistance_above": [f"{price(z['lo'])} to {price(z['hi'])} (strength {z['strength']:.0f} of 100)" for z in above],
        "support_below": [f"{price(z['lo'])} to {price(z['hi'])} (strength {z['strength']:.0f} of 100)" for z in below],
        "last_break": f"{'upward' if e['side'] == 1 else 'downward'} {'change of character' if e['kind'] == 'CHoCH' else 'break of structure'} at {price(e['price'])}" if e else "none",
        "result": d["decision"], "buy_score": f"{d['scores']['buy']:.0f}", "sell_score": f"{d['scores']['sell']:.0f}",
        "failed_checks": [f"{t}: {x}" for t, x in d["fails"]],
        "rsi": f"{a['rsi']:.0f}", "candle_size": f"larger than {a['atr_pct']:.0f}% of recent candles",
    }
    if d["decision"] != "NO TRADE":
        p = d["plan"]
        f |= {"setup": SETUP_NAMES[d["setup"]], "entry": price(p["entry"]), "stop": price(p["stop"]), "target_1": price(p["t1"]), "target_2": price(p["t2"])}
    if a.get("funding") is not None:
        f["funding"] = f"{a['funding'] * 100:.4f}%"
    if a.get("oi"):
        f["open_interest"] = a["oi"]["text"]
    lean = d.get("lean") or {}
    if lean.get("side"):
        f["lean"] = f"The scores lean to {'buy' if lean['side'] == 1 else 'sell'} ({lean['kind']})." + (f" On past prices such a lean was right {lean['past']['right']}% of the time." if lean.get("past") else "")
    return f


def by_rules(f: dict) -> dict:
    up, down = f["resistance_above"], f["support_below"]
    ups = sum(": up" in t for t in f["trend"])
    downs = sum(": down" in t for t in f["trend"])
    mood = "mostly up" if ups > downs else "mostly down" if downs > ups else "mixed"
    out = {
        "trend": f"The trend is {mood} ({'; '.join(f['trend'])}). The last structure event was: {f['last_break']}.",
        "key_levels": (f"Resistance above: {up[0]}. " if up else "No strong resistance zone above. ") + (f"Support below: {down[0]}." if down else "No strong support zone below."),
        "bullish_case": f"The buy score is {f['buy_score']} of 100. Buyers want to see " + (f"a close above {up[0].split(' (')[0].split(' to ')[1]}." if up else "price keep closing higher."),
        "bearish_case": f"The sell score is {f['sell_score']} of 100. Sellers want to see " + (f"a close below {down[0].split(' to ')[0]}." if down else "price keep closing lower."),
        "risks": [f"RSI is {f['rsi']} and candles are {f['candle_size']}."],
    }
    if "lean" in f:
        out["risks"].insert(0, f"{f['lean']}")
    if f["result"] == "NO TRADE":
        out["risks"].insert(0, "The rules say NO TRADE. " + " ".join(f["failed_checks"][:3]))
    else:
        out["risks"].insert(0, f"The {f['result']} idea is wrong if price reaches {f['stop']}. A score is not a chance of winning.")
    if "funding" in f:
        out["risks"].append(f"Funding is {f['funding']} per period, which holders of the crowded side pay.")
    if f["data_label"] != "LIVE":
        out["risks"].append(f"The data is marked {f['data_label']}.")
    return out


def numbers_ok(text: dict, facts: dict) -> bool:
    known = {n.replace(",", "") for n in NUMBER.findall(json.dumps(facts))}
    return all(n.replace(",", "").rstrip(".") in known for n in NUMBER.findall(json.dumps(text)))


async def by_claude(f: dict) -> dict | None:
    from anthropic import AsyncAnthropic
    text = {"type": "string"}
    schema = {"type": "object", "properties": {**{k: text for k in FIELDS[:4]}, "risks": {"type": "array", "items": text}}, "required": list(FIELDS), "additionalProperties": False}
    async with AsyncAnthropic(api_key=key("ANTHROPIC_API_KEY"), timeout=60, max_retries=1) as client:
        r = await client.beta.messages.create(
            model=MODEL, max_tokens=4000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            system="You explain chart facts to a beginner in short, simple English. Use only the facts given. Copy numbers exactly as written and never add, round or calculate one. "
                   "Never mention news, predict a price, promise profit, or give a signal of your own. Say what each side wants to see. Two sentences at most per field, up to three risks.",
            messages=[{"role": "user", "content": json.dumps(f)}])
    if r.stop_reason != "end_turn":
        return None
    got = json.loads(next(b.text for b in r.content if b.type == "text"))
    return got if set(got) == set(FIELDS) and numbers_ok(got, f) else None


async def write(a: dict, ai_on: bool) -> dict:
    f = facts_from(a)
    note, words, author = "", None, "Written by the rule engine"
    if ai_on and key("ANTHROPIC_API_KEY"):
        if a["source"].startswith("Binance"):
            note = "AI wording is off for Binance prices, because Binance's data terms do not let an AI provider keep the data."
        else:
            try:
                words = await by_claude(f)
                note = "" if words else "The AI text did not pass the number check, so it was not used."
            except Exception as e:                          # any AI problem falls back to the rule text, never to an error page
                note = f"The AI service did not answer ({type(e).__name__})."
            if words:
                author = "Worded by Claude from the calculated facts"
    return {"text": words or by_rules(f), "author": author, "note": note, "data_time": a["decision"]["time"], "label": a["label"], "facts": f}
