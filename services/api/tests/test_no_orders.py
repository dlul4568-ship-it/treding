"""The app cannot trade, and nothing of the removed account connection is left."""
import re
import shutil
import subprocess

import pytest

from app import main
from app.config import ROOT

SEND = """if (!path.startsWith("/api/")) throw new Error("Not allowed");
  return answer(await fetch(path, { method: "POST", """
ORDER_PATH = r"""/(order|orders|cancel_all|leverage|add_margin|transfer|batch)\b|["'](POST|PUT|PATCH|DELETE)["']"""
PY_WRITES = re.compile(ORDER_PATH + r"|\.(post|put|patch|delete|request|send|stream)\(")
JS_WRITES = re.compile(ORDER_PATH + r"|\bmethod\s*:|XMLHttpRequest|WebSocket|sendBeacon|<form", re.I)      # fetch() without a method is always a GET


def files():
    return [f for d in ("services/api/app", "tools") for f in (ROOT / d).rglob("*") if f.suffix in {".py", ".js", ".html"}] + [ROOT / "start.py"]


def order_code(name: str, text: str) -> list[str]:
    """Allowed: this app's own web routes, and the one helper that sends to them."""
    text = text.replace("@app.post(", "").replace(SEND, "")
    if name == "login.html":                    # the sign-in form has no address of its own: login.js sends it through the helper
        assert text.count("<form") == 1
        text = text.replace('<form id="form">', "")
    return [m.group() for m in (PY_WRITES if name.endswith(".py") else JS_WRITES).finditer(text)]


def test_no_order_code_exists_in_the_project():
    assert len(files()) >= 18 and sum(SEND in f.read_text() for f in files()) == 1
    assert {f.name: found for f in files() if (found := order_code(f.name, f.read_text()))} == {}


@pytest.mark.parametrize("name,text", [
    ("x.py", 'await http.post(url)'), ("x.py", 'http.request("GET", u)'), ("x.py", 'P = "/trade/api/v2/order"'), ("x.py", 'P = "/trade/api/v2/futures/orders/open"'),
    ("x.js", 'fetch(u, { method: "POST" })'), ("x.js", "fetch('/trade/api/v2/order')"), ("x.js", "new XMLHttpRequest()"), ("x.html", '<form action="/x">')])
def test_the_order_check_catches_real_order_code(name, text):
    assert order_code(name, text)


def test_no_account_connection_or_paper_trading_is_left():
    left = re.compile(r"coinswitch|portfolio|paper.?trad|upstox|alpaca|nifty", re.I)
    assert [f.name for f in files() + [ROOT / "render.yaml", ROOT / ".env.example"] if left.search(f.read_text())] == []
    assert not [r.path for r in main.app.routes if re.search("coinswitch|portfolio|overall|paper|size", getattr(r, "path", ""))]


def test_every_lesson_uses_rules_and_drawings_that_exist():
    text = (ROOT / "services/api/app/static/learn.js").read_text()
    from app.config import DEFAULTS
    named = set(re.findall(r'v\("([a-z_.0-9]+)"\)', text))
    assert len(named) > 25 and named <= set(DEFAULTS)
    drawn = {x for group in re.findall(r"pics: \[([^\]]*)\]", text) for x in re.findall(r'"(\w+)"', group)}
    kept = set(re.findall(r"^  (\w+): \{", text[text.index("export const DRAWINGS"):text.index("let made")], re.M))
    drawn |= set(re.findall(r'\["(\w+)", (?:true|false), "', text))
    assert drawn == kept
    ids = re.findall(r'\{ id: "([\w-]+)"', text)
    assert len(ids) == len(set(ids)) >= 30
    for f in ("chart.js", "pages.js"):
        assert set(re.findall(r"#/learn/([\w-]+)", (ROOT / "services/api/app/static" / f).read_text())) <= set(ids)


def test_every_name_a_page_imports_exists():
    """A missing name stops the whole app from starting in the browser."""
    static = ROOT / "services/api/app/static"
    for f in static.glob("*.js"):
        for names, source in re.findall(r'import \{([^}]*)\} from "/static/([\w-]+\.js)"', f.read_text()):
            made = set(re.findall(r"export (?:const|let|class|function|async function) (\$|\w+)", (static / source).read_text()))
            asked = [n.strip() for n in names.split(",")]
            assert set(asked) <= made and len(asked) == len(set(asked)), (f.name, set(asked) - made)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed here")
def test_every_page_file_can_be_read_by_a_browser(tmp_path):
    """One misplaced bracket stops the whole app."""
    for f in (ROOT / "services/api/app/static").glob("*.js"):
        copy = tmp_path / (f.stem + ".mjs")
        copy.write_text(f.read_text())
        r = subprocess.run(["node", "--check", str(copy)], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, (f.name, r.stderr[:400])
