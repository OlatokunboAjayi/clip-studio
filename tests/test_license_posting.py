"""Gumroad and Upload-Post edge cases, with the network mocked."""
import pytest
import requests
from clipbot import license as lic, posting
from conftest import HOME


class R:
    def __init__(self, code, body=None, text=""):
        self.status_code, self._b, self.text = code, body, text
        self.ok = code < 400

    def json(self):
        if self._b is None:
            raise ValueError
        return self._b


@pytest.fixture
def gum(monkeypatch):
    monkeypatch.setattr(lic, "PRODUCTS", {"lifetime": "PL", "starter": "", "unlimited": ""})
    calls = []
    state = {"uses": 0, "resp": None}

    def fake_post(url, data=None, timeout=None):
        calls.append(dict(data))
        if state["resp"]:
            return state["resp"]
        if data["license_key"] != "GOOD":
            return R(404, {"success": False, "message": "That license does not exist for the provided product."})
        if data["increment_uses_count"] == "true":
            state["uses"] += 1
        return R(200, {"success": True, "uses": state["uses"], "purchase": {"product_id": "PL", "email": "a@b.c", "quantity": 1}})
    monkeypatch.setattr(lic.requests, "post", fake_post)
    (HOME / "license.json").unlink(missing_ok=True)
    yield calls, state
    (HOME / "license.json").unlink(missing_ok=True)


def test_bad_key_is_rejected_not_graced(gum):
    calls, _ = gum
    r = lic.activate("NOPE")
    assert not r["ok"] and "wasn't found" in r["why"]


def test_seats_checked_before_a_use_is_burned(gum):
    calls, state = gum
    state["uses"] = 3
    r = lic.activate("GOOD")
    assert not r["ok"] and "3 computers" in r["why"]
    assert state["uses"] == 3 and all(c["increment_uses_count"] == "false" for c in calls)


def test_same_computer_reactivation_does_not_use_a_seat(gum):
    calls, state = gum
    assert lic.activate("GOOD")["ok"] and state["uses"] == 1
    assert lic.activate("GOOD")["ok"] and state["uses"] == 1


def test_gumroad_outage_keeps_grace(gum, monkeypatch):
    calls, state = gum
    assert lic.activate("GOOD")["ok"]
    c = lic._load()
    for k in c["keys"].values():
        k["t"] -= 5 * 86400  # past the 3-day recheck, inside the 10-day grace
    lic._save(c)
    state["resp"] = R(503, None, "<html>down</html>")
    assert lic.tier() == "lifetime"           # not revoked
    state["resp"] = R(404, {"success": False, "message": "This license key has been disabled."})
    assert lic.tier() is None                 # a real "no" revokes


def test_disabled_and_refunded_messages(gum, monkeypatch):
    calls, state = gum
    state["resp"] = R(404, {"success": False, "message": "This license key has been disabled."})
    assert "turned off" in lic.activate("GOOD")["why"]
    state["resp"] = R(200, {"success": True, "uses": 0, "purchase": {"product_id": "PL", "refunded": True}})
    assert "refunded" in lic.activate("GOOD")["why"]


def test_posting_summary_and_errors(monkeypatch, tmp_path):
    body = {"success": True, "results": {"tiktok": {"success": True, "fallback_to_inbox": True},
                                          "youtube": {"success": True}, "x": {"success": False, "error": "too long"}}}
    s = posting.summarize(body)
    assert "Posted to youtube" in s and "drafts" in s and "x (too long)" in s
    v = tmp_path / "v.mp4"; v.write_bytes(b"0")
    sent = {}

    def fake_post(url, headers=None, data=None, files=None, timeout=None):
        sent["h"], sent["d"] = headers, data
        return R(429, {"success": False, "message": "This upload would exceed your monthly limit"})
    monkeypatch.setattr(posting.requests, "post", fake_post)
    with pytest.raises(posting.PostError, match="plan's limit"):
        posting.post("k", "me", v, "Title here", ["tiktok", "youtube"])
    assert sent["h"]["Idempotency-Key"] and ("tiktok_title", "Title here") in sent["d"]
    calls = []

    def flaky(url, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ConnectionError("reset")
        return R(200, {"success": True, "request_id": kw["headers"]["X-Request-Id"]})
    monkeypatch.setattr(posting.requests, "post", flaky)
    r = posting.post("k", "me", v, "Title", ["youtube"])
    assert len(calls) == 2 and r["request_id"]


def test_update_check_offline_is_quiet(monkeypatch):
    from clipbot import updates
    monkeypatch.setattr(updates, "_latest_tag", lambda: "")
    r = updates.check(force=True)
    assert r["available"] is False and r["current"]
    monkeypatch.setattr(updates, "_latest_tag", lambda: "v9.0.0")
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("rate limited")))
    r = updates.check(force=True)
    assert r["available"] is True and r["latest"] == "9.0.0"  # works even when the API is rate-limited
    assert updates._ver("v1.10.0") > updates._ver("1.9.9")
