"""9:16縦型クロップ。顔優先度が高い場合は顔位置中心、それ以外は構図中心でクロップする。"""
from __future__ import annotations

import logging

import cv2

log = logging.getLogger("vtv")

TARGET_AR = 9 / 16


def _face_center_x(keyframe: str) -> float | None:
    """キーフレーム上の顔中心のx位置 (0-1)。顔が無ければ None。"""
    img = cv2.imread(keyframe)
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    faces = cascade.detectMultiScale(gray, 1.15, 4, minSize=(24, 24))
    if len(faces) == 0:
        return None
    x, _, w, _ = max(faces, key=lambda f: f[2] * f[3])
    return (x + w / 2) / img.shape[1]


def crop_filter(src_w: int, src_h: int, out_w: int, out_h: int,
                keyframe: str = "", face_priority: str = "low") -> str:
    """crop+scale のフィルタ文字列を返す。"""
    src_ar = src_w / src_h
    if src_ar > TARGET_AR:  # 横長 → 幅をクロップ
        cw = int(src_h * TARGET_AR) // 2 * 2
        ch = src_h
        cx = (src_w - cw) // 2
        if face_priority in ("high", "medium") and keyframe:
            fx = _face_center_x(keyframe)
            if fx is not None:
                cx = int(max(0, min(src_w - cw, fx * src_w - cw / 2)))
        cy = 0
    else:  # 縦長すぎ → 高さをクロップ
        cw = src_w
        ch = int(src_w / TARGET_AR) // 2 * 2
        ch = min(ch, src_h)
        cx = 0
        cy = (src_h - ch) // 3  # 上1/3基準 (被写体は上寄りが多い)
    return (f"crop={cw}:{ch}:{cx}:{cy},"
            f"scale={out_w}:{out_h}:flags=lanczos,setsar=1")
