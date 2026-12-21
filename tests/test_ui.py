"""The app in a real browser: loads clean, every view renders, no injected script runs,
polling never wipes what the user is typing. Skipped when Playwright/Chrome aren't installed."""
import shutil, time
import pytest
from conftest import HOME, make_video
from clipbot import studio

pw = pytest.importorskip("playwright.sync_api")
CHROME = shutil.which("google-chrome") or shutil.which("chrome") or shutil.which("chromium")
pytestmark = pytest.mark.skipif(not CHROME, reason="no Chrome")
EVIL = "it's'+(window.__pwned=1)+'<img src=x onerror=window.__pwned=2>.wav"


@pytest.fixture
def page(server):
    with studio.LOCK:
        studio._save(studio.JOBS_F, {})
        studio._save(studio.CLIPS_F, {})
    (HOME / "music" / EVIL).write_bytes((studio.STARTER / "pop.wav").read_bytes())
    raw = make_video(HOME / "workspace" / "ui_raw.mp4")
    for i in range(3):
        cid = f"ui{i}"
        studio.update(studio.CLIPS_F, cid, id=cid, title=f"<b>caption {i}</b>", raw=str(raw), final=str(raw), dur=6.0,
                      status="posted" if i == 0 else "ready", posts=[{"t": "x"}] if i == 0 else [],
                      created=f"2026-12-21 20:0{i}", source="podcast_ep14.mp4", music=EVIL if i == 1 else "", sfx=True, v=1)
    studio.update(studio.JOBS_F, "jfail", id="jfail", name="stream_vod.mp4", status="failed", stage="Couldn't read that file",
                  created="2026-12-21 19:00", log=["source x", "error"], source=str(HOME / "uploads" / "nope.mp4"))
    studio.update(studio.JOBS_F, "jrun", id="jrun", name="podcast_ep14.mp4", status="running",
                  stage="Cutting and captioning 4 clips", created="2026-12-21 21:00")
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.goto(server + "/")
        pg.wait_for_selector(".job")
        yield pg, errors, server
        b.close()
    with studio.LOCK:
        studio._save(studio.JOBS_F, {})
        studio._save(studio.CLIPS_F, {})
    (HOME / "music" / EVIL).unlink(missing_ok=True)


def test_views_render_without_errors(page):
    pg, errors, _ = page
    assert pg.locator(".job").count() == 2 and pg.locator(".job.failed").count() == 1
    for v in ("clips", "sounds", "settings", "create"):
        pg.click(f".nav button[data-view={v}]")
        assert pg.locator(f"#v-{v}").is_visible()
        pg.screenshot(path=str(HOME / f"ui_{v}.png"))
    pg.click(".nav button[data-view=clips]")
    assert pg.locator(".clip").count() == 3
    pg.click(".seg button[data-filter=posted]")
    assert pg.locator(".clip").count() == 1
    assert not [e for e in errors if "favicon" not in e], errors


def test_no_script_injection_from_names(page):
    pg, _, _ = page
    pg.click(".nav button[data-view=clips]")
    pg.click(".nav button[data-view=sounds]")
    pg.locator(f"[data-act=play][data-name=\"{EVIL}\"]").first.click()
    pg.wait_for_timeout(300)
    assert pg.evaluate("window.__pwned") is None
    assert "<b>caption 1</b>" in pg.locator(".clip textarea").nth(1).input_value() if pg.locator(".clip").count() else True


def test_polling_keeps_typed_text(page):
    pg, _, _ = page
    pg.click(".nav button[data-view=clips]")
    ta = pg.locator(".clip textarea").first
    ta.click(); ta.fill("my new caption, still typing")
    studio.update(studio.CLIPS_F, "ui2", v=2)  # a change arrives while the user types
    pg.wait_for_timeout(2600)  # longer than the busy poll
    assert ta.input_value() == "my new caption, still typing"
    pg.click(".nav button[data-view=settings]")
    pg.fill("#upUser", "half-typed")
    pg.wait_for_timeout(2600)
    assert pg.input_value("#upUser") == "half-typed"


def test_actions(page):
    pg, _, server = page
    pg.click(".nav button[data-view=clips]")
    pg.locator("[data-act=post]").first.click()  # posting not connected -> settings
    assert pg.locator("#v-settings").is_visible()
    pg.click(".nav button[data-view=clips]")
    pg.locator("[data-act=mix]").first.click()
    assert pg.locator("#mixDlg").is_visible()
    pg.keyboard.press("Escape")
    pg.click(".nav button[data-view=create]")
    pg.click("[data-act=retry]")
    pg.wait_for_function("!document.querySelector('.job.failed')", timeout=5000)
    pg.locator("[data-act=remove]").first.click()
    pg.wait_for_function("document.querySelectorAll('.job').length===1", timeout=5000)


def test_narrow_layout(page):
    pg, _, _ = page
    pg.set_viewport_size({"width": 390, "height": 844})
    pg.reload(); pg.wait_for_selector(".job")
    assert pg.locator(".side").bounding_box()["y"] > 700  # bottom tab bar
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for v in ("create", "clips", "settings"):
        pg.click(f".nav button[data-view={v}]")
        assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), v
        pg.screenshot(path=str(HOME / f"ui_m_{v}.png"), full_page=False)
