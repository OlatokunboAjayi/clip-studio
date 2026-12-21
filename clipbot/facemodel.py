"""Haar face cascade loader. opencv-contrib-python 5.x wheels ship NO cascade files, so a copy is vendored
in clipbot/data. Returns None when no usable model exists (callers must degrade, never crash)."""
from __future__ import annotations

from pathlib import Path

_C = False


def cascade():
    global _C
    if _C is False:
        import cv2
        _C = None
        for p in (Path(__file__).parent / "data" / "haarcascade_frontalface_default.xml",
                  Path(getattr(cv2.data, "haarcascades", "")) / "haarcascade_frontalface_default.xml"):
            if p.exists():
                c = cv2.CascadeClassifier(str(p))
                if not c.empty():
                    _C = c
                    break
    return _C
