"""The hosted version: nothing private without signing in."""
import os
import re
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app import login, main
from app.config import ROOT
from app.service import Service
from app.store import Store

USER, PASSWORD = "Test.User", "correct horse battery"
APP = {"X-App": "1"}


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setattr(login, "DOMAIN", "127.0.0.1")
    monkeypatch.setattr(login, "ONLINE", True)
    monkeypatch.setattr(login, "FILE", tmp_path / "data" / "login.txt")
    monkeypatch.setattr(main, "WATCH", False)
    monkeypatch.setattr(main, "Service", lambda: Service(Store(tmp_path / "data" / "app.db")))
    login.set_login(USER, PASSWORD)
    with TestClient(main.app, base_url="https://127.0.0.1") as c:
        yield c


def sign_in(site, password=PASSWORD, user=USER):
    return site.post("/api/login", json={"user": user, "password": password}, headers=APP)


def test_every_private_address_is_shut_without_signing_in(site):
    checked = 0
    for route in main.app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path == "/api/login":
            continue
        for method in route.methods - {"HEAD"}:
            r = site.request(method, path.replace("{number}", "1"), headers=APP, json={} if method == "POST" else None)
            assert r.status_code == 401 and r.json()["code"] == "sign_in", (method, path)
            checked += 1
    assert checked >= 20
    assert "Sign in" in site.get("/").text


def test_signing_in_and_out(site):
    r = sign_in(site)
    cookie = r.headers["set-cookie"]
    assert r.status_code == 200 and cookie.startswith("__Host-session=") and all(x in cookie for x in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"))
    assert site.get("/api/status").json()["hosted"] is True and "Sign in ·" not in site.get("/").text
    assert site.get("/api/status").headers["strict-transport-security"]
    token = site.cookies[login.COOKIE]
    assert token not in str(site.app.state.service.store.rows("SELECT * FROM sessions"))        # only a fingerprint is stored
    site.post("/api/logout", headers=APP)
    site.cookies.set(login.COOKIE, token)
    assert site.get("/api/status").status_code == 401                                          # the old cookie is dead, not just forgotten


def test_the_id_must_be_right_too(site):
    wrong_id, wrong_password = sign_in(site, user="someone"), sign_in(site, "not the password")
    assert wrong_id.status_code == wrong_password.status_code == 403 and wrong_id.text == wrong_password.text       # it does not say which one was wrong
    assert site.post("/api/login", json={"password": PASSWORD}, headers=APP).status_code == 403
    assert sign_in(site, user=" test.user ").status_code == 200                                                     # phones like to add capitals and spaces


def test_guessing_is_stopped_even_with_the_right_password_last(site):
    assert [sign_in(site, f"wrong number {k}").status_code for k in range(5)] == [403] * 5
    assert sign_in(site).status_code == 429
    site.app.state.door.wrong.clear()
    assert sign_in(site).status_code == 200


def test_another_website_cannot_sign_you_in_or_use_your_session(site):
    assert site.post("/api/login", json={"user": USER, "password": PASSWORD}).status_code == 403
    sign_in(site)
    assert site.post("/api/settings", json={"ai": False}).status_code == 403
    assert site.get("/api/status", headers={"Host": "evil.example"}).status_code == 400
    site.cookies.clear()
    assert site.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_changing_the_password_signs_out_other_devices(site):
    sign_in(site)
    other = site.cookies[login.COOKIE]
    def change(**x):
        return site.post("/api/password", json={"user": USER, "old": PASSWORD, "new": "another long password", **x}, headers=APP).status_code
    assert change(old="nope") == change(new="short") == change(user="a b") == 400
    assert change() == 200
    assert site.get("/api/status").status_code == 200 and not site.app.state.door.knows(other)
    assert not login.is_right(USER, PASSWORD) and login.is_right(USER, "another long password")
    assert change(user="new.id", old="another long password", new="") == 200 and login.is_right("new.id", "another long password")


def test_password_file_is_private_and_not_readable_as_text(site):
    assert login.FILE.stat().st_mode & 0o077 == 0 and PASSWORD not in login.FILE.read_text()


def test_no_password_file_means_nobody_gets_in(site):
    login.FILE.unlink()
    assert sign_in(site).status_code == 403 and sign_in(site, "").status_code == 403


def run_online(**settings):
    """Start the real program the way a platform does, and return what it says if it refuses."""
    env = {"PATH": os.environ["PATH"], "RENDER": "true", "PORT": "18080", "PYTHONDONTWRITEBYTECODE": "1", **settings}
    return subprocess.run([sys.executable, "-m", "app"], cwd=ROOT / "services/api", env=env, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("settings", [{}, {"APP_USER": "someone"}, {"APP_USER": "someone", "APP_PASSWORD": "short"}, {"APP_PASSWORD": "long enough password"}])
def test_a_platform_cannot_start_it_without_a_full_login(settings):
    r = run_online(RENDER_EXTERNAL_HOSTNAME="x.onrender.com", **settings)
    assert r.returncode == 1 and "APP_USER and APP_PASSWORD" in r.stderr


def test_platform_login_comes_from_its_settings(site, monkeypatch):
    monkeypatch.setattr(login, "PLATFORM", True)
    monkeypatch.setattr(login, "TRIES", 20)
    monkeypatch.setenv("APP_USER", "render.user")
    monkeypatch.setenv("APP_PASSWORD", "a platform password")
    assert sign_in(site).status_code == 403 and sign_in(site, "a platform password", "render.user").status_code == 200
    assert site.get("/api/status").json()["user"] == "render.user"
    assert site.post("/api/password", json={"user": "x.y", "old": "a platform password", "new": "z" * 20}, headers=APP).status_code == 400
    assert [sign_in(site, "guess").status_code for _ in range(21)][-1] == 429


def test_every_web_address_from_the_settings_is_accepted():
    code = "from app import login, main; from fastapi.testclient import TestClient as T; c = T(main.app); print([c.get('/static/app.css', headers={'Host': h}).status_code for h in ('a.example', 'www.a.example', 'x.onrender.com', 'evil.example')], main.Service.__name__ and __import__('app.config').config.CHOICES['crypto_source'])"
    env = {"PATH": os.environ["PATH"], "RENDER": "true", "APP_DOMAIN": "https://A.example/, www.a.example", "RENDER_EXTERNAL_HOSTNAME": "x.onrender.com", "CRYPTO_SOURCE": "binance-spot", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=ROOT / "services/api", env=env, capture_output=True, text=True, timeout=30)
    assert r.stdout.split("\n")[0] == "[200, 200, 200, 400] binance-spot", r.stderr[-300:]


def test_no_login_is_written_in_the_project():
    """An ID or password must come from outside the code."""
    for f in ("render.yaml", ".env.example", "server/install.sh", "services/api/app/login.py"):
        text = (ROOT / f).read_text()
        assert not re.search(r"APP_(USER|PASSWORD)\s*[=:]\s*[\"']?[A-Za-z0-9]", text.replace("APP_USER and", "")), f
    assert (ROOT / "render.yaml").read_text().count("sync: false") == 3


def test_your_own_computer_needs_no_login(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "WATCH", False)
    monkeypatch.setattr(main, "Service", lambda: Service(Store(tmp_path / "data" / "app.db")))
    with TestClient(main.app, base_url="http://127.0.0.1") as c:
        assert c.get("/api/status").json()["hosted"] is False
