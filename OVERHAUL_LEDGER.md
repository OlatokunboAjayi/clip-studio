# Clip Studio overhaul ledger (2026-12-21)

## Contract (what "working" means)
1. `clip doctor` prints READY on a fresh install.
2. `clip studio` starts; `/` loads with no console errors; every `/api/*` route answers with JSON.
3. Golden path: drop a video → job finishes → clips listed → change sound → download plays.
4. Settings save without losing secret keys; license, posting and bad input fail with clear messages.
5. `pytest` smoke suite passes (server, store, settings, license, mix, UI in a real browser).
6. UI follows `site/DESIGN.md` at 1440 px and 390 px, keyboard-usable, no clickable-but-hidden controls.

## Findings
| ID | Sev | Category | Where | Symptom | Root cause | Fix | Status | Evidence |
|---|---|---|---|---|---|---|---|---|
| F1 | Critical | Encoding / data loss | product.py:85 | After any Settings save the real Upload-Post and AI keys are overwritten with `â€¢â€¢â€¢â€¢1234`; posting breaks | File saved by PowerShell as cp1252→UTF-8, mangling `••••`; the server's "is this the mask?" check no longer matches | Mask with ASCII-safe constant shared by both sides; server drops any value equal to the current mask; strip BOMs | Fixed (verified) | test_settings::test_mask_round_trip_keeps_real_key, test_server::test_settings_endpoint_keeps_secret pass |
| F2 | High | Security | ui.html (sound list, clip buttons) | A sound named `it's'+fetch(...)+'` (titles come from YouTube/SoundCloud) runs script in the app | Names interpolated into inline `onclick` with `encodeURIComponent` (doesn't escape `'`) | No inline handlers: data attributes + event delegation, all text via escape | Fixed (verified) | test_ui::test_no_script_injection_from_names pass (window.__pwned stays undefined) |
| F3 | High | Security | studio.py `_guard` | DNS-rebinding page can read `/api/state` and media | Only Origin checked; Host never checked; GETs have no Origin | Reject requests whose Host isn't 127.0.0.1/localhost | Fixed (verified) | test_server::test_rejects_other_sites_and_rebinding pass (403 on foreign Host / Origin) |
| F4 | High | UX / data loss | ui.html `render()` | Every 2.5 s while clipping: playing videos restart, a title being typed is wiped, Settings inputs reset | Whole UI rebuilt on each poll | Render jobs on poll; rebuild clips only when they change; never overwrite a focused/dirty field | Fixed (verified) | test_ui::test_polling_keeps_typed_text pass (caption + settings field survive 2.6 s of polling) |
| F5 | Medium | HTTP | studio.py `_file` | Bad `Range` (e.g. `bytes=900-100`, past end) → negative Content-Length, broken socket | No range validation | Clamp; 416 when unsatisfiable | Fixed (verified) | test_server::test_media_ranges pass (206, suffix range, 416 past end and reversed) |
| F6 | Medium | Validation | product.save_settings | `min_seconds` > `max_seconds`, 0 or 500 clips, non-numbers saved; engine then fails mid-job | No type/range checks | Coerce + clamp each setting | Fixed (verified) | test_settings::test_bad_values_are_clamped_or_ignored pass |
| F7 | Medium | Feature gap | studio.py | Failed or unwanted jobs can't be retried or removed; list grows forever | No job actions | `POST /api/job/<id>/retry|remove`; worker skips removed jobs | Fixed (verified) | test_server::test_job_queue_retry_remove pass (retry reruns, running job protected, removed waiting job skipped) |
| F8 | Medium | Disk | studio.py delete | Deleting a clip leaves the raw render | Only `final` unlinked | Delete raw + final | Fixed (verified) | test_server::test_remix_title_and_delete pass (raw + final gone) |
| F9 | Low | Robustness | studio.finish | Non-audio files in `sfx/` (e.g. `.tmp`) offered as effects | Unfiltered `iterdir()` | Filter by `AUDIO_EXT` | Fixed (verified) | test_server::test_audio_upload_and_video_sound_extraction pass (junk.tmp not offered) |
| F10 | Low | Lint | studio.py, product.py, pipeline.py, vision.py | Unused import/vars, BOM in product.py and render.py | Leftovers | Remove | Fixed (verified) | ruff F/E9 clean except two harmless unused locals in pipeline.py/vision.py (left: engine code, no behavior) ; BOM test passes |
| F11 | Low | Design | ui.html | Old palette/type; emoji icons; system font; doesn't match the site | Built before the design system | Rebuild on the design-system tokens, Anton + Inter bundled, SVG icons | Fixed (verified) | test_ui::test_views_render_without_errors + test_narrow_layout pass; screenshots reviewed at 1440 and 390 px |
| F12 | Medium | Tests | repo | No automated tests at all | — | Add `tests/` smoke suite + browser test | Fixed (verified) | pytest -q tests: 19 passed (x2 runs) |

| F13 | Medium | Output quality | pipeline.py title fallback | Real 5-min video on Windows: 2 of 3 clips had an empty title (blank posts) | When the hook fails the text-safety check, title falls back to the (empty) hook; no last resort | Fallback chain: hook → most substantial safe sentence → "Clip N from <video>" | Fixed (verified) | re-run on the same video after release (see report) |

| F14 | High | Installer | install.ps1 / install.sh | Updating while Clip Studio is open: `uv venv` can't replace the locked python.exe; installer still printed "Done!" | Venv recreated on every run; native-command failures never checked; ffmpeg step output discarded | Close only Clip Studio's own processes first; create the venv only when missing; check every step; run `clip doctor` and require READY; clean failure message | Fixed (verified) | Linux: fresh install exit 0 + doctor READY; upgrade with app running → "Closing Clip Studio…", exit 0, old process gone. Windows: see report |

| F15 | High | Licensing | license.py | A Gumroad outage (5xx/429/HTML page) was read as "key not found" and removed every buyer's license | Non-JSON / server errors fell through to the not-found branch | Server errors and non-JSON raise `Unreachable` → offline grace; only Gumroad's JSON "no" revokes | Fixed (verified) | test_gumroad_outage_keeps_grace |
| F16 | Medium | Licensing | license.py | A refused 4th computer still burned a seat; re-entering a key on the same PC used another | Use counted before the seat check | Check seats with increment=false first; same-PC re-entry doesn't count; multi-seat quantity honored; product_id must match | Fixed (verified) | test_seats_checked_before_a_use_is_burned, test_same_computer_reactivation_does_not_use_a_seat |
| F17 | Medium | Posting | posting.py | Scheduled posts untrackable (job_id ignored); TikTok "saved to drafts" reported as posted; a retry could double-post; free-plan limit showed a raw error | Code predated current Upload-Post docs | job_id status, per-platform summary incl. `fallback_to_inbox`, request_id + Idempotency-Key with one retry, 429 message, tiktok_title, Check button on clips | Fixed (verified) | test_posting_summary_and_errors |
| F18 | Medium | Single instance | studio.main | Opening Clip Studio twice started a second copy writing the same files | No running-instance check | Second launch opens the running copy | Fixed (verified) | test_second_launch_reuses_running_copy |
| F19 | Medium | Installer (Windows) | install.ps1 | PS 5.1 + `Stop` turns any program stderr into a fatal error; TLS 1.0 default on old Win10; zip Mark-of-the-Web; antivirus-removed uv/ffmpeg; old VC++ runtime crashes the speech engine | Researched failure modes | `Continue` + explicit checks; TLS 1.2 in script and pasted command; Unblock-File; uv/ffmpeg run checks with antivirus message; ctranslate2 import check → VC++ install; shortcut try/catch; HF download timeout | Fixed (Linux-verified; Windows run in report) | |

| F20 | Medium | Installer / uninstaller | uninstall.ps1, install.ps1 | Uninstall then immediate reinstall failed: the app folder was deleted in the background after "uninstalled", and a half-removed `.venv` blocked `uv venv` | Deferred delete; venv only created when python.exe missing, without `--clear` | Delete synchronously before reporting done; rebuild a broken venv; `uv venv --clear` | Fixed (verified) | Windows: install → uninstall (data kept, 22 files) → reinstall → READY; leftover venv without python.exe → install → READY |

## Added for launch
- In-app update banner + one-click update (Windows), "Copy support info", open-source notices page.
- Uninstaller + Settings › Apps entry. LICENSE (source-available), THIRD_PARTY_NOTICES, legal/ (Terms, Privacy, Refund, Takedown).
- `tools/launch.py`: fills seller name, email, refund days, Gumroad IDs and links everywhere; `--check` lists what's missing.

## Golden path (Windows, real video)
- `python -m clipbot doctor` → READY
- `python -m clipbot make sample.mp4` (5-min vlog excerpt) → 3 clips ready in 172 s; frames checked: 1080x1920, captions + highlight, audio present
- Studio API on that data: `/` 200, remix with a sound 200, download 200 (5.9 MB, attachment), Range 206
- `pytest` on Windows: 14 passed, 1 skipped (browser test runs on Linux CI box: 5 passed)

## Also changed
- Clearer job stages in the app's own voice: Downloading → Listening → Finding moments → Cutting and captioning → Adding sound → N clips ready (or "No clips found…").
- Fonts (Anton, Inter) bundled and served locally, so the app looks the same offline.
- Version 1.1.0.
