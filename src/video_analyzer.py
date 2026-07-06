"""input_videos と input_images の素材を読み込み、シーン分割と品質特徴量を算出する。"""
from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np

from image_converter import convert_images_to_clips
from models import Scene, SceneMetrics
from scene_detector import detect_scenes
from utils import clamp, save_json

log = logging.getLogger("vtv")

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mts", ".mkv", ".webm", ".3gp"}

_face_cascade = None


def _faces(gray) -> float:
    global _face_cascade
    if _face_cascade is None:
        # OpenCV 5.x では CascadeClassifier が本体から削除されたため、
        # 使えない環境では顔検出をスキップして face_ratio=0 で続行する
        try:
            _face_cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        except AttributeError:
            log.warning("OpenCV %s に CascadeClassifier が無いため顔検出を無効化します",
                        cv2.__version__)
            _face_cascade = False
    if _face_cascade is False:
        return 0.0
    found = _face_cascade.detectMultiScale(gray, 1.15, 4, minSize=(24, 24))
    area = gray.shape[0] * gray.shape[1]
    return float(sum(w * h for (_, _, w, h) in found)) / area if len(found) else 0.0


def _analyze_range(cap, start: float, end: float, n_frames: int):
    """(metrics, mid_frame_bgr, face_ratio) を返す。読めなければ None。"""
    pad = (end - start) / 10
    times = np.linspace(start + pad, end - pad, num=n_frames)
    grays, frames = [], []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
        ok, f = cap.read()
        if not ok:
            continue
        small = cv2.resize(f, (320, 180))
        frames.append(small)
        grays.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    if not grays:
        return None

    brightness = float(np.mean([g.mean() for g in grays]))
    blur = float(np.mean([cv2.Laplacian(g, cv2.CV_64F).var() for g in grays]))
    shake = 0.0
    if len(grays) > 1:
        diffs = [np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()
                 for a, b in zip(grays, grays[1:])]
        shake = float(np.mean(diffs)) / 255.0

    b_score = max(0.0, 100 - abs(brightness - 128) / 128 * 90)
    s_score = min(100.0, blur / 300 * 100)
    st_score = max(0.0, 100 - shake * 600)
    quality = clamp(0.30 * b_score + 0.45 * s_score + 0.25 * st_score)

    mid = frames[len(frames) // 2]
    face_ratio = _faces(cv2.cvtColor(mid, cv2.COLOR_BGR2GRAY))
    metrics = SceneMetrics(brightness=round(brightness, 1), blur=round(blur, 1),
                           shake=round(shake, 4), quality=round(quality, 1))
    return metrics, mid, face_ratio


def analyze_inputs(cfg, ff=None) -> list:
    sc = cfg["scene"]

    # input_images/ の静止画を動画クリップに変換してから処理対象に加える
    image_clips: list[Path] = []
    if ff is not None and hasattr(cfg, "input_images"):
        try:
            result = convert_images_to_clips(cfg, ff)
            image_clips = [p for p in (result or []) if isinstance(p, Path) and p.exists()]
        except Exception as e:
            log.warning("画像変換でエラーが発生しました: %s — 画像はスキップします", e)

    video_files = sorted(p for p in cfg.input_videos.iterdir()
                         if p.suffix.lower() in VIDEO_EXTS)
    files = video_files + image_clips

    if not files:
        images_dir = getattr(cfg, "input_images", cfg.input_videos.parent / "input_images")
        raise SystemExit(
            f"素材がありません: {cfg.input_videos} / {images_dir}\n"
            "旅行動画 (.mp4/.mov 等) または画像 (.jpg/.png 等) を入れてから再実行してください。"
        )

    kf_dir = cfg.thumbnails / "scenes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    scenes: list = []
    file_summaries = []

    for fi, path in enumerate(files):
        ranges = detect_scenes(str(path), sc["sample_fps"], sc["hist_threshold"],
                               sc["min_scene_sec"], sc["max_scene_sec"])
        cap = cv2.VideoCapture(str(path))
        kept = 0
        for si, (s, e) in enumerate(ranges):
            result = _analyze_range(cap, s, e, sc["frames_per_scene"])
            if result is None:
                continue
            metrics, mid_frame, face_ratio = result
            scene_id = f"f{fi}s{si}"
            kf_path = kf_dir / f"{scene_id}.jpg"
            cv2.imwrite(str(kf_path), mid_frame,
                        [cv2.IMWRITE_JPEG_QUALITY, 85])
            scenes.append(Scene(scene_id=scene_id, source=str(path), start=s, end=e,
                                metrics=metrics, keyframe=str(kf_path),
                                face_ratio=round(face_ratio, 4)))
            kept += 1
        cap.release()
        file_summaries.append({"file": path.name, "scenes": kept})
        log.info("解析完了: %s (%d scenes)", path.name, kept)

    save_json(cfg.logs / "analysis_log.json",
              {"files": file_summaries, "total_scenes": len(scenes)})
    if not scenes:
        raise SystemExit("有効なシーンを抽出できませんでした。動画ファイルを確認してください。")
    return scenes
