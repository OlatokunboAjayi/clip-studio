import time
from pathlib import Path
from conftest import HOME, call, make_video
from clipbot import studio, product


def test_ui_and_state(server):
    st, body, h = call(server, "/")
    assert st == 200 and b"Clip Studio" in body and h["Cache-Control"] == "no-store"
    st, s, _ = call(server, "/api/state")
    assert st == 200 and {"settings", "license", "jobs", "clips", "library"} <= set(s)
    assert len(s["library"]["sfx"]) >= 6


def test_fonts_served(server):
    for f in ("Anton-Regular.ttf", "Inter-800.woff2"):
        st, b, _ = call(server, "/fonts/" + f)
        assert st == 200 and len(b) > 10000
    assert call(server, "/fonts/../studio.py")[0] == 404


def test_rejects_other_sites_and_rebinding(server):  # F3
    assert call(server, "/api/state", headers={"Host": "evil.example:8787"})[0] == 403
    assert call(server, "/api/settings", "POST", {"sfx": False}, headers={"Origin": "https://evil.example"})[0] == 403


def test_settings_endpoint_keeps_secret(server):  # F1 through HTTP
    call(server, "/api/settings", "POST", {"uploadpost_key": "k_abcdefgh"})
    _, pub, _ = call(server, "/api/settings", "POST", {"uploadpost_key": "\u2022\u2022\u2022\u2022efgh", "sfx": True})
    assert product.load_settings()["uploadpost_key"] == "k_abcdefgh" and pub["uploadpost_key"].endswith("efgh")


def test_media_ranges(server, seeded_clip):  # F5
    st, b, h = call(server, f"/media/{seeded_clip}", headers={"Range": "bytes=0-99"})
    assert st == 206 and len(b) == 100
    size = int(h["Content-Range"].split("/")[1])
    assert call(server, f"/media/{seeded_clip}", headers={"Range": "bytes=-50"})[0] == 206
    assert call(server, f"/media/{seeded_clip}", headers={"Range": f"bytes={size + 5}-"})[0] == 416
    assert call(server, f"/media/{seeded_clip}", headers={"Range": "bytes=90-10"})[0] == 416
    st, b, h = call(server, f"/download/{seeded_clip}")
    assert st == 200 and "attachment" in h["Content-Disposition"] and len(b) == size


def test_remix_title_and_delete(server, seeded_clip):  # F8
    st, c, _ = call(server, f"/api/clip/{seeded_clip}/remix", "POST",
                    {"music": "", "music_volume": 18, "sfx": True, "sfx_hook": "whoosh.wav", "sfx_peak": "pop.wav"})
    assert st == 200 and c["sfx"] is True and Path(c["final"]).exists()
    assert call(server, f"/api/clip/{seeded_clip}/title", "POST", {"title": "new"})[1]["title"] == "new"
    raw, final = Path(c["raw"]), Path(c["final"])
    assert call(server, f"/api/clip/{seeded_clip}/delete", "POST", {})[0] == 200
    assert not raw.exists() and not final.exists()
    assert call(server, f"/api/clip/{seeded_clip}/remix", "POST", {})[0] == 404


def test_bad_input_gives_clean_errors(server):
    assert call(server, "/api/url", "POST", {"url": "not a link"})[0] == 400
    assert call(server, "/api/settings", "POST", raw=b"{nope")[0] == 400
    assert call(server, "/api/music?name=x.exe", "PUT", raw=b"MZ")[0] == 400
    assert call(server, "/api/job/nope/retry", "POST", {})[0] == 404
    assert call(server, "/api/nothing", "POST", {})[0] == 404


def test_audio_upload_and_video_sound_extraction(server):
    wav = (studio.STARTER / "boom.wav").read_bytes()
    st, r, _ = call(server, "/api/music?name=my%20beat.wav", "PUT", raw=wav)
    assert st == 200 and (HOME / "music" / r["name"]).exists()
    vid = make_video(HOME / "v.mp4").read_bytes()
    st, r, _ = call(server, "/api/music?name=edit.mp4", "PUT", raw=vid)
    assert st == 200 and r["name"].endswith(".m4a")
    (HOME / "sfx" / "junk.tmp").write_text("x")  # F9
    lib = call(server, "/api/state")[1]["library"]
    assert "junk.tmp" not in lib["sfx"] and r["name"] in lib["music"]
    assert call(server, "/api/music/delete", "POST", {"name": r["name"]})[0] == 200


def test_job_queue_retry_remove(server, monkeypatch):  # F7
    ran = []
    monkeypatch.setattr(studio, "run_job", lambda jid: (ran.append(jid), studio.update(
        studio.JOBS_F, jid, status="failed", stage="boom")))
    import threading
    threading.Thread(target=studio.worker, daemon=True).start()
    up = make_video(HOME / "uploads" / "talk.mp4")
    jid = studio.new_job(str(up), up.name)
    for _ in range(50):
        if studio.jobs()[jid]["status"] == "failed":
            break
        time.sleep(0.1)
    assert ran == [jid]
    st, j, _ = call(server, f"/api/job/{jid}/retry", "POST", {})
    assert st == 200 and j["status"] in ("queued", "failed")
    time.sleep(0.5)
    assert ran == [jid, jid]
    assert call(server, f"/api/job/{jid}/remove", "POST", {})[0] == 200
    assert jid not in studio.jobs() and not up.exists()
    # a job removed while it waits behind another one is skipped
    gate = threading.Event()
    monkeypatch.setattr(studio, "run_job", lambda jid: (ran.append(jid), studio.update(studio.JOBS_F, jid, status="running"), gate.wait(5),
                                                         studio.update(studio.JOBS_F, jid, status="done")))
    first = studio.new_job("https://example.com/a", "a")
    time.sleep(0.3)
    waiting = studio.new_job("https://example.com/b", "b")
    assert call(server, f"/api/job/{first}/remove", "POST", {})[1].get("error", "").startswith("This video is being")
    assert call(server, f"/api/job/{waiting}/remove", "POST", {})[0] == 200
    gate.set()
    time.sleep(0.4)
    assert first in ran and waiting not in ran


def test_license_gate(server, monkeypatch):
    from clipbot import license as lic
    monkeypatch.setattr(lic, "PRODUCTS", {"lifetime": "P1", "starter": "", "unlimited": ""})
    st, s, _ = call(server, "/api/state")
    assert st == 200 and s["license"]["ok"] is False
    assert call(server, "/api/settings", "POST", {"sfx": True})[0] == 402
    monkeypatch.setattr(lic, "_verify_one", lambda pid, key, count_use: {"ok": False, "why": "That license key wasn't found."})
    assert call(server, "/api/license", "POST", {"key": "bad"})[1]["ok"] is False
    monkeypatch.setattr(lic, "_verify_one", lambda pid, key, count_use: {"ok": True, "email": "a@b.c", "uses": 0, "seats": 3})
    assert call(server, "/api/license", "POST", {"key": "GOOD"})[1]["tier"] == "lifetime"
    assert call(server, "/api/settings", "POST", {"sfx": True})[0] == 200
    (HOME / "license.json").unlink()


def test_notices_update_support(server, monkeypatch):
    st, b, _ = call(server, "/notices")
    assert st == 200 and b"FFmpeg" in b and b"OFL" in b
    from clipbot import updates
    monkeypatch.setattr(updates, "check", lambda force=False: {"current": "1.2.0", "latest": "1.3.0", "available": True,
                                                                "notes": "x", "url": ""})
    st, u, _ = call(server, "/api/update")
    assert st == 200 and u["available"] and "install" in u["command"]
    st, s, _ = call(server, "/api/support")
    assert st == 200 and "Clip Studio" in s["text"] and "realkey" not in s["text"]


def test_second_launch_reuses_running_copy(server):
    assert studio.already_running(range(int(server.rsplit(":", 1)[1]), int(server.rsplit(":", 1)[1]) + 1)) == server + "/"
