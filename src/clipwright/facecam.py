"""Find the streamer's webcam in the frame, and propose a vertical layout.

Faces that stay in the same place across the whole video are a facecam;
characters in the game move around and are ignored. The webcam's border is
then refined from the edges that stay put while the game changes.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .config import OUT_H, OUT_W


def _clamp_rect(x, y, w, h):
    x, y = max(0.0, x), max(0.0, y)
    w, h = min(w, 1.0 - x), min(h, 1.0 - y)
    return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]


def sample_frames(video: Path, count: int = 36, ranges: list[tuple[float, float]] | None = None, width: int = 640):
    import cv2

    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / fps
    times: list[float] = []
    if ranges:
        per = max(4, count // max(len(ranges), 1))
        for s, e in ranges:
            times += list(np.linspace(s + 0.5, max(s + 0.6, e - 0.5), per))
    elif total > 0:
        times = list(np.linspace(total * 0.03, total * 0.97, count))
    frames = []
    later = int(round(fps * 0.5))
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        # A second picture half a second later tells a live camera from a still image.
        for _ in range(later - 1):
            cap.grab()
        ok2, frame2 = cap.read()
        h, w = frame.shape[:2]
        size = (width, int(h * width / w))
        small = cv2.resize(frame, size)
        frames.append(_Frame(small, cv2.resize(frame2, size) if ok2 else None))
    cap.release()
    return frames


class _Frame(np.ndarray):
    """A sampled frame (behaves like the image) that also carries the frame shown 0.5 s later."""

    def __new__(cls, img, nxt):
        obj = np.asarray(img).view(cls)
        obj.next = nxt
        return obj

    def __array_finalize__(self, obj):
        self.next = getattr(obj, "next", None)


YUNET = Path(__file__).parent / "models" / "face_detection_yunet_2023mar.onnx"


def _detect_faces(frames):
    """(frame_idx, x, y, w, h) of every face, normalised to 0–1. YuNet (OpenCV) with a Haar fallback."""
    import cv2

    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    except Exception:
        pass
    found = []
    if hasattr(cv2, "FaceDetectorYN") and YUNET.exists():
        H, W = frames[0].shape[:2]
        det = cv2.FaceDetectorYN.create(str(YUNET), "", (W, H), 0.82, 0.3, 5000)
        for i, frame in enumerate(frames):
            h, w = frame.shape[:2]
            det.setInputSize((w, h))
            _, faces = det.detect(frame)
            for f in faces if faces is not None else []:
                x, y, fw, fh = (float(v) for v in f[:4])
                # Tiny faces are thumbnails, crowds or game characters, never the streamer's camera.
                if fw / w >= 0.035:
                    found.append((i, max(x, 0) / w, max(y, 0) / h, fw / w, fh / h))
        return found

    base = cv2.data.haarcascades
    front = cv2.CascadeClassifier(base + "haarcascade_frontalface_default.xml")
    profile = cv2.CascadeClassifier(base + "haarcascade_profileface.xml")
    for i, frame in enumerate(frames):
        gray = cv2.equalizeHist(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        H, W = gray.shape
        boxes = list(front.detectMultiScale(gray, 1.1, 6, minSize=(20, 20)))
        if not boxes:
            boxes = list(profile.detectMultiScale(gray, 1.1, 6, minSize=(20, 20)))
        for (x, y, w, h) in boxes:
            found.append((i, x / W, y / H, w / W, h / H))
    return found


def _is_live(frames, members) -> bool:
    """A webcam face changes from frame to frame; a thumbnail or poster in a screen recording does not."""
    import cv2

    def crop(img, x, y, w, h):
        H, W = img.shape[:2]
        c = np.asarray(img)[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)]
        return cv2.resize(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY), (32, 32)).astype(np.float32) if c.size else None

    diffs = []
    for i, x, y, w, h in sorted(members)[:16]:
        nxt = getattr(frames[i], "next", None)
        if nxt is None:
            continue
        a, b = crop(frames[i], x, y, w, h), crop(nxt, x, y, w, h)
        if a is not None and b is not None:
            diffs.append(float(np.mean(np.abs(a - b))))
    if len(diffs) < 2:
        return True
    # Real faces move a little (blinks, talking); still images stay pixel-identical.
    return float(np.median(diffs)) > 1.2


def _cluster(dets, n_frames, frames=None):
    """Most frequent face position that is a live face. Returns (mean box, share of frames)."""
    seen: set[int] = set()
    clusters = []
    for k, (_, x, y, w, h) in enumerate(dets):
        cx, cy = x + w / 2, y + h / 2
        members = [d for d in dets
                   if abs(d[1] + d[3] / 2 - cx) < 0.06 and abs(d[2] + d[4] / 2 - cy) < 0.08
                   and 0.6 < (d[3] / w) < 1.6]
        key = frozenset(id(m) for m in members)
        if hash(key) in seen:
            continue
        seen.add(hash(key))
        clusters.append((len({d[0] for d in members}), members))
    clusters.sort(key=lambda c: -c[0])
    for frames_hit, members in clusters[:6]:
        if frames is not None and not _is_live(frames, members):
            continue
        arr = np.array([m[1:] for m in members])
        return arr.mean(axis=0), frames_hit / max(n_frames, 1)
    return None, 0.0


def _refine_with_edges(frames, rect, face):
    """Snap the guessed webcam box to edges that stay fixed while the game moves."""
    import cv2

    H, W = frames[0].shape[:2]
    acc_x = np.zeros((H, W), np.float32)
    acc_y = np.zeros((H, W), np.float32)
    for f in frames:
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
        acc_x += np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
        acc_y += np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))
    acc_x /= len(frames)
    acc_y /= len(frames)

    fx, fy, fw, fh = face
    x, y, w, h = rect

    def best_line(profile, lo, hi):
        lo, hi = max(0, int(lo)), min(len(profile), int(hi))
        if hi - lo < 3:
            return None
        seg = profile[lo:hi]
        k = int(np.argmax(seg))
        if seg[k] > 2.2 * (np.median(profile) + 1e-3):
            return lo + k
        return None

    rows = slice(int(max(0, fy - fh) * H), int(min(1, fy + 2 * fh) * H))
    cols = slice(int(max(0, fx - fw) * W), int(min(1, fx + 2 * fw) * W))
    col_profile = acc_x[rows].mean(axis=0)
    row_profile = acc_y[:, cols].mean(axis=1)

    left = best_line(col_profile, (fx - 3.0 * fw) * W, (fx - 0.15 * fw) * W)
    right = best_line(col_profile, (fx + 1.15 * fw) * W, (fx + 4.0 * fw) * W)
    top = best_line(row_profile, (fy - 2.5 * fh) * H, (fy - 0.1 * fh) * H)
    bottom = best_line(row_profile, (fy + 1.1 * fh) * H, (fy + 3.5 * fh) * H)

    nx = left / W if left is not None else x
    ny = top / H if top is not None else y
    nr = right / W if right is not None else x + w
    nb = bottom / H if bottom is not None else y + h
    snapped = sum(v is not None for v in (left, right, top, bottom))
    if nr - nx > fw * 1.3 and nb - ny > fh * 1.3:
        return [nx, ny, nr - nx, nb - ny], snapped
    return rect, 0


def detect(video: Path, ranges: list[tuple[float, float]] | None = None, count: int = 36) -> dict:
    frames = sample_frames(video, count=count, ranges=ranges)
    if len(frames) < 3:
        return {"kind": "none", "confidence": 0.0, "cam": None, "face": None}
    dets = _detect_faces(frames)
    face, ratio = _cluster(dets, len(frames), frames)
    if face is None or ratio < 0.25:
        return {"kind": "none", "confidence": round(ratio, 2), "cam": None, "face": None}
    fx, fy, fw, fh = (float(v) for v in face)
    area = fw * fh
    if area > 0.06:
        # Face is big in the frame: a talking head / podcast / IRL stream.
        return {"kind": "fullcam", "confidence": round(ratio, 2), "cam": None, "face": [fx, fy, fw, fh]}

    # Webcam guess: face is roughly a third of the cam's width, cam ~ 4:3 to 16:9.
    cw = fw * 3.2
    ch = cw * 0.68
    cx = fx + fw / 2 - cw / 2
    cy = fy + fh * 0.45 - ch * 0.42
    # Facecams hug the frame edges: snap when close.
    if cx < 0.05:
        cx = 0.0
    if cx + cw > 0.95:
        cx = 1.0 - cw
    if cy < 0.06:
        cy = 0.0
    if cy + ch > 0.94:
        cy = 1.0 - ch
    rect, snapped = _refine_with_edges(frames, [cx, cy, cw, ch], [fx, fy, fw, fh])
    conf = min(1.0, ratio * (0.8 + 0.05 * snapped))
    return {"kind": "facecam", "confidence": round(conf, 2), "cam": _clamp_rect(*rect), "face": [fx, fy, fw, fh]}


# --------------------------------------------------------------------------- layout

def _aspect_crop(aspect_out: float, src_w: int, src_h: int, center_x: float = 0.5, center_y: float = 0.5,
                 within=(0.0, 0.0, 1.0, 1.0)):
    """Largest crop with the given output aspect (w/h) inside `within`, centred where asked."""
    bx, by, bw, bh = within
    pw, ph = bw * src_w, bh * src_h
    if pw / ph > aspect_out:
        h = ph
        w = h * aspect_out
    else:
        w = pw
        h = w / aspect_out
    x = min(max(center_x * src_w - w / 2, bx * src_w), bx * src_w + pw - w)
    y = min(max(center_y * src_h - h / 2, by * src_h), by * src_h + ph - h)
    return _clamp_rect(x / src_w, y / src_h, w / src_w, h / src_h)


def default_layout(detection: dict, src_w: int, src_h: int, mode: str = "auto") -> dict:
    kind = detection.get("kind", "none")
    if mode == "auto":
        mode = {"facecam": "split", "fullcam": "fill"}.get(kind, "fit")
    split = 0.40
    layout: dict = {"mode": mode, "split": split, "cam": None, "game": None, "focus_x": 0.5}
    if mode == "split":
        cam = detection.get("cam") or [0.0, 0.0, 0.3, 0.3]
        top_aspect = OUT_W / (OUT_H * split)
        cx = cam[0] + cam[2] / 2
        cy = cam[1] + cam[3] / 2
        layout["cam"] = _aspect_crop(top_aspect, src_w, src_h, cx, cy, within=tuple(cam))
        bottom_aspect = OUT_W / (OUT_H * (1 - split))
        layout["game"] = _aspect_crop(bottom_aspect, src_w, src_h, 0.5, 0.5)
    elif mode == "fill":
        face = detection.get("face")
        if face:
            layout["focus_x"] = round(face[0] + face[2] / 2, 4)
        layout["game"] = _aspect_crop(OUT_W / OUT_H, src_w, src_h, layout["focus_x"], 0.5)
    else:
        layout["game"] = [0.0, 0.0, 1.0, 1.0]
    return layout
