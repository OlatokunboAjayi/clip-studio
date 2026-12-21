"""16:9 -> 9:16 that follows the speaker's face, with clean hard cuts instead of jittery panning."""
from __future__ import annotations

import statistics


def _detector():
    import cv2
    try:  # MediaPipe when present (more robust), Haar cascade otherwise (ships with OpenCV)
        import mediapipe as mp
        det = mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.5)

        def find(frame):
            res = det.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            if not res.detections:
                return None
            bb = max(res.detections, key=lambda d: d.location_data.relative_bounding_box.width
                     ).location_data.relative_bounding_box
            return (bb.xmin + bb.width / 2) * frame.shape[1]
        return find
    except Exception:
        from .facemodel import cascade
        casc = cascade()
        if casc is None:
            raise RuntimeError("no face model available")

        def find(frame):
            g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = casc.detectMultiScale(g, 1.1, 5, minSize=(frame.shape[0] // 10,) * 2)
            if len(faces) == 0:
                return None
            x, _, w, _ = max(faces, key=lambda f: f[2] * f[3])
            return x + w / 2
        return find


def track(src, start: float, end: float, fps: float = 2.0) -> list[tuple[float, float | None]]:
    try:
        import cv2
        find = _detector()
    except Exception:
        return []
    cap = cv2.VideoCapture(str(src))
    out, t = [], start
    while t < end:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        out.append((t - start, find(frame)))
        t += 1 / fps
    cap.release()
    return out


def plan(samples, src_w: int, crop_w: int, max_keys: int = 24) -> list[tuple[float, int]]:
    """Face samples -> [(t, crop_left)] piecewise-constant keyframes."""
    center = src_w / 2
    xs, last = [], center
    for _, x in samples:
        last = x if x is not None else last
        xs.append(last)
    if not xs:
        return [(0.0, int((src_w - crop_w) / 2))]
    smooth = [statistics.median(xs[max(0, i - 2): i + 3]) for i in range(len(xs))]
    clamp = lambda c: int(min(max(0, c - crop_w / 2), src_w - crop_w)) // 2 * 2  # noqa: E731
    keys = [(0.0, clamp(smooth[0]))]
    thresh = crop_w * 0.18
    for (t, _), x in zip(samples, smooth):
        if abs((keys[-1][1] + crop_w / 2) - x) > thresh and t - keys[-1][0] >= 1.0:
            keys.append((t, clamp(x)))
    return keys[:max_keys]


def crop_expr(keys: list[tuple[float, int]]) -> str:
    expr = str(keys[-1][1])
    for i in range(len(keys) - 2, -1, -1):
        expr = f"if(lt(t,{keys[i + 1][0]:.2f}),{keys[i][1]},{expr})"
    return expr
