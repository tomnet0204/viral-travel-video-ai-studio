"""HSVヒストグラム相関によるシーン分割。長尺シーンは最大長で分割して選択肢を増やす。"""
from __future__ import annotations

import logging
import math

import cv2

log = logging.getLogger("vtv")


def detect_scenes(path: str, sample_fps: float = 3.0, hist_threshold: float = 0.55,
                  min_scene: float = 0.8, max_scene: float = 6.0) -> list:
    """[(start_sec, end_sec), ...] を返す。"""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        log.warning("動画を開けません: %s", path)
        return []
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, round(fps / sample_fps))

    boundaries = [0.0]
    prev_hist = None
    frame_i = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if frame_i % step == 0:
            ok, frame = cap.retrieve()
            if ok:
                small = cv2.resize(frame, (160, 90))
                hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
                hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
                cv2.normalize(hist, hist)
                if prev_hist is not None:
                    corr = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)
                    t = frame_i / fps
                    if corr < hist_threshold and t - boundaries[-1] >= min_scene:
                        boundaries.append(round(t, 2))
                prev_hist = hist
        frame_i += 1
    cap.release()

    total = frame_i / fps if fps else 0.0
    if total <= 0:
        return []
    boundaries.append(round(total, 2))

    scenes = []
    for a, b in zip(boundaries, boundaries[1:]):
        if b - a < min_scene:
            continue
        n = math.ceil((b - a) / max_scene)
        chunk = (b - a) / n
        for k in range(n):
            s = a + k * chunk
            e = min(b, s + chunk)
            if e - s >= min_scene:
                scenes.append((round(s, 2), round(e, 2)))
    log.info("シーン検出: %s → %d scenes", path, len(scenes))
    return scenes
