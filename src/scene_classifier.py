"""シーン分類。AI (Claude vision) があれば使用し、無ければHSVヒューリスティックで分類する。

カテゴリ: sea / sky / mountain / nature / city / street / night / food /
          people / hotel / transport / scenery / other
"""
from __future__ import annotations

import logging

import cv2
import numpy as np

from utils import save_json

log = logging.getLogger("vtv")

CATEGORIES = ["sea", "sky", "mountain", "nature", "city", "street", "night",
              "food", "people", "hotel", "transport", "scenery", "other"]


def _heuristic(scene) -> tuple:
    img = cv2.imread(scene.keyframe)
    if img is None:
        return "other", []
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    total = h.size
    colored = s > 60  # 無彩色を除いた色比率で判定する

    blue = float(np.count_nonzero((h >= 95) & (h <= 130) & colored)) / total
    green = float(np.count_nonzero((h >= 35) & (h <= 85) & colored)) / total
    warm = float(np.count_nonzero(((h <= 25) | (h >= 160)) & colored)) / total
    brightness = float(v.mean())
    highlights = float(np.count_nonzero(v > 230)) / total
    top_blue = float(np.count_nonzero(
        (h[: h.shape[0] // 3] >= 95) & (h[: h.shape[0] // 3] <= 130))) / (total / 3)

    tags = []
    if scene.face_ratio > 0.02:
        return "people", ["face"]
    if brightness < 60 and highlights > 0.01:
        return "night", ["lights"]
    if blue > 0.30:
        if top_blue > 0.5 and blue < 0.45:
            return "sky", ["blue_sky"]
        return "sea", ["water"]
    if green > 0.28:
        return "nature", ["green"]
    if warm > 0.30 and float(s[colored].mean() if colored.any() else 0) > 90:
        return "food", ["warm_colors"]
    if brightness > 120 and float(s.mean()) > 55:
        return "scenery", tags
    if brightness > 90:
        return "street", tags
    return "other", tags


def classify_scenes(scenes: list, ai, cfg) -> None:
    ai_result = None
    if ai and ai.enabled:
        batch = scenes[:40]  # キーフレーム枚数を抑える
        prompt = (
            "Classify each travel video keyframe. Return JSON array, one object per image in order: "
            '{"category": one of ' + str(CATEGORIES) + ', "tags": [strings], "appeal": 0-100 '
            "(how visually attractive for a travel video)}. "
            f"Number of images: {len(batch)}")
        ai_result = ai.ask_json(prompt, images=[s.keyframe for s in batch])
        if not isinstance(ai_result, list) or len(ai_result) != len(batch):
            ai_result = None
            log.warning("AI分類の結果が不正: ヒューリスティックへフォールバック")

    for i, scene in enumerate(scenes):
        if ai_result and i < len(ai_result) and isinstance(ai_result[i], dict):
            r = ai_result[i]
            scene.category = r.get("category", "other")
            scene.tags = list(r.get("tags", []))
            if scene.category not in CATEGORIES:
                scene.category = "other"
        else:
            scene.category, scene.tags = _heuristic(scene)

    save_json(cfg.logs / "scene_scores.json",
              [s.to_dict() for s in scenes])
    dist: dict = {}
    for s in scenes:
        dist[s.category] = dist.get(s.category, 0) + 1
    log.info("分類結果: %s", dist)
