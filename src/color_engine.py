"""スタイル別カラーグレーディング。eqフィルタ (+利用可能ならcolortemperature) を生成する。"""
from __future__ import annotations

import logging

from models import ColorParams

log = logging.getLogger("vtv")

STYLE_PRESETS = {
    "cinematic": ColorParams(saturation=1.12, contrast=1.10, brightness=0.01, temperature=5600),
    "emotional": ColorParams(saturation=1.08, contrast=1.05, brightness=0.02, temperature=5800),
    "luxury": ColorParams(saturation=1.05, contrast=1.12, brightness=0.00, temperature=6200),
    "fun": ColorParams(saturation=1.28, contrast=1.06, brightness=0.03, temperature=6500),
    "family": ColorParams(saturation=1.18, contrast=1.04, brightness=0.03, temperature=6300),
    "minimal": ColorParams(saturation=1.00, contrast=1.05, brightness=0.01, temperature=6500),
    "fast-paced": ColorParams(saturation=1.20, contrast=1.10, brightness=0.02, temperature=6500),
    "premium": ColorParams(saturation=1.06, contrast=1.12, brightness=0.00, temperature=6000),
}


def params_for_style(styles: list) -> ColorParams:
    for s in styles:
        key = s.lower().strip()
        if key in STYLE_PRESETS:
            p = STYLE_PRESETS[key]
            return ColorParams(saturation=p.saturation, contrast=p.contrast,
                               brightness=p.brightness, temperature=p.temperature)
    return ColorParams()


def apply_boost(params: ColorParams, steps: int = 1) -> None:
    """改善アクション用: 段階的に色を強める (上限あり)。"""
    params.boost_level = min(3, params.boost_level + steps)


def color_filter(params: ColorParams, ff) -> str:
    sat = min(1.6, params.saturation + 0.06 * params.boost_level)
    con = min(1.3, params.contrast + 0.02 * params.boost_level)
    bri = params.brightness
    parts = [f"eq=brightness={bri:.3f}:contrast={con:.3f}:saturation={sat:.3f}"]
    if params.temperature != 6500 and ff.has_filter("colortemperature"):
        parts.append(f"colortemperature=temperature={params.temperature}")
    return ",".join(parts)
