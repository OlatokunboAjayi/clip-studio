"""`clip` launches Clip Studio. `clip make VIDEO` clips one file from the terminal."""
from __future__ import annotations

import argparse


def app() -> None:
    ap = argparse.ArgumentParser(prog="clip", description="Clip Studio: long videos in, viral clips out.")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("studio", help="open the Studio in your browser (default)")
    mk = sub.add_parser("make", help="clip one video file or link, no browser")
    mk.add_argument("source")
    sub.add_parser("doctor", help="check that everything is installed")
    a = ap.parse_args()
    if a.cmd == "make":
        from . import product, studio
        product.ensure_ffmpeg()
        jid = studio.new_job(a.source, a.source)
        studio.Q.get()
        studio.run_job(jid)
        j = studio.jobs()[jid]
        print(j["stage"])
        for cid in j.get("clips", []):
            print("  ", studio.clips()[cid]["final"])
    elif a.cmd == "doctor":
        doctor()
    else:
        from . import studio
        studio.main()


def doctor() -> None:
    import shutil
    from . import product
    ok = True
    import subprocess
    try:
        product.ensure_ffmpeg()
        ff = shutil.which("ffmpeg")
        v = subprocess.run([ff, "-version"], capture_output=True, text=True, timeout=20).stdout.split("\n")[0] if ff else ""
        if not v:
            raise RuntimeError("ffmpeg is there but won't run. Your antivirus may have blocked it: open Windows "
                               "Security > Protection history, restore ffmpeg, then run the installer again")
        print("ffmpeg   ", v[:60])
    except Exception as e:  # noqa: BLE001
        ok = False
        print("ffmpeg    MISSING:", e)
    for mod in ("ctranslate2", "faster_whisper", "cv2", "numpy", "scipy", "yt_dlp", "requests"):
        try:
            __import__(mod)
            print(f"{mod:<9} ok")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"{mod:<9} MISSING: {e}")
    print("data     ", product.data_dir())
    print("READY" if ok else "NOT READY: run the installer again")


if __name__ == "__main__":
    app()
