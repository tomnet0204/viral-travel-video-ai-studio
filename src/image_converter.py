"""input_images/ の静止画をFFmpegで短い動画クリップに変換する。

変換済みクリップは output/image_clips/ にキャッシュし、同名ファイルが
既にある場合は再変換しない。Ken Burnsエフェクト（ゆっくりズーム）は
config.yaml の image.ken_burns で切り替え可能。
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

log = logging.getLogger("vtv")

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif"}


def _clip_cache_key(src: Path, duration: float, ken_burns: bool) -> str:
    stat = src.stat()
    raw = f"{src}|{stat.st_size}|{stat.st_mtime}|{duration}|{ken_burns}"
    return hashlib.md5(raw.encode()).hexdigest()[:10]


def _build_vf(cfg_image: dict) -> str:
    """FFmpeg -vf フィルタ文字列を組み立てる。"""
    w = cfg_image.get("width", 1080)
    h = cfg_image.get("height", 1920)
    duration = float(cfg_image.get("clip_duration", 2.5))
    fps = cfg_image.get("fps", 30)
    ken_burns = cfg_image.get("ken_burns", True)

    # まず9:16にリサイズ・クロップ
    scale_crop = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h}"
    )

    if ken_burns:
        # ゆっくり1.0→1.05倍ズーム。d=総フレーム数で尺に合わせる
        total_frames = int(duration * fps)
        zoom_pan = (
            f"zoompan=z='min(zoom+0.0008,1.05)':"
            f"d={total_frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"s={w}x{h}:fps={fps}"
        )
        return f"{scale_crop},{zoom_pan}"

    return f"{scale_crop},fps={fps}"


def convert_images_to_clips(cfg, ff) -> list[Path]:
    """
    input_images/ の画像ファイルをすべて動画クリップに変換して返す。

    Args:
        cfg: Config インスタンス
        ff:  FFmpeg インスタンス

    Returns:
        生成されたクリップファイルのリスト（変換できた分のみ）
    """
    if not cfg.input_images.exists():
        return []

    images = sorted(
        p for p in cfg.input_images.iterdir()
        if p.suffix.lower() in IMAGE_EXTS
    )
    if not images:
        return []

    cfg_image = cfg.get("image", {})
    duration = float(cfg_image.get("clip_duration", 2.5))
    ken_burns = bool(cfg_image.get("ken_burns", True))
    vf = _build_vf(cfg_image)

    clips_dir = cfg.output / "image_clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    results: list[Path] = []
    for img in images:
        key = _clip_cache_key(img, duration, ken_burns)
        dest = clips_dir / f"{img.stem}_{key}.mp4"

        if dest.exists() and dest.stat().st_size > 0:
            log.info("画像クリップ キャッシュ使用: %s", dest.name)
            results.append(dest)
            continue

        log.info("画像→クリップ変換: %s (%.1fs, ken_burns=%s)", img.name, duration, ken_burns)
        try:
            ff.run([
                "-loop", "1",
                "-i", str(img),
                "-t", str(duration),
                "-vf", vf,
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-an",          # 音声なし（静止画なので）
                str(dest),
            ], desc=f"画像変換:{img.name}")
            results.append(dest)
        except Exception as e:
            log.warning("画像変換失敗 (%s): %s — スキップします", img.name, e)
            if dest.exists():
                dest.unlink()

    if results:
        log.info("画像クリップ生成完了: %d枚 → %d本", len(images), len(results))
    return results
