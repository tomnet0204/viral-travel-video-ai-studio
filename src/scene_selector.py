"""ユーザー意図に基づくシーン選定。appeal (意図適合度) を算出し、良いシーンの銀行を作る。"""
from __future__ import annotations

import logging
import math

from utils import clamp, save_json

log = logging.getLogger("vtv")

# 意図キーワード → 優先カテゴリ
THEME_CATEGORY_MAP = {
    "海": ["sea", "sky", "scenery"],
    "ビーチ": ["sea", "sky"],
    "沖縄": ["sea", "sky", "food", "scenery"],
    "温泉": ["hotel", "nature", "night"],
    "グルメ": ["food", "street"],
    "食": ["food"],
    "ホテル": ["hotel", "night", "food"],
    "宿": ["hotel", "night"],
    "絶景": ["scenery", "mountain", "sea", "sky"],
    "山": ["mountain", "nature"],
    "街歩き": ["street", "city", "food"],
    "都会": ["city", "night"],
    "夜": ["night", "city"],
    "家族": ["people", "scenery", "food"],
    "カップル": ["people", "scenery", "night"],
    "ひとり": ["scenery", "street", "nature"],
}

SCENIC = {"sea", "sky", "mountain", "nature", "scenery", "night"}


def preferred_categories(intent: dict) -> set:
    text = intent["theme"] + " " + " ".join(intent.get("style", []))
    prefs: set = set()
    for kw, cats in THEME_CATEGORY_MAP.items():
        if kw in text:
            prefs.update(cats)
    if not prefs:
        prefs = set(SCENIC) | {"food", "people"}
    return prefs


def score_and_select(scenes: list, intent: dict, cfg) -> list:
    prefs = preferred_categories(intent)
    face_priority = intent.get("face_priority", "low")

    for s in scenes:
        pref_w = 1.0 if s.category in prefs else (
            0.55 if s.category in SCENIC else 0.25)
        face_bonus = 0.0
        if face_priority == "high":
            face_bonus = min(15.0, s.face_ratio * 400)
        elif face_priority == "low" and s.category == "people":
            pref_w *= 0.6
        s.appeal = round(clamp(0.60 * s.metrics.quality + 40 * pref_w + face_bonus), 1)

    ranked = sorted(scenes, key=lambda s: s.appeal, reverse=True)

    target = intent["duration"]
    bank, total = [], 0.0
    min_count = math.ceil(target / 1.5) + 4  # 短カット再構成に耐える本数を確保
    for s in ranked:
        bank.append(s)
        total += s.duration
        if total >= target * 2.5 and len(bank) >= min_count:
            break

    save_json(cfg.logs / "scene_scores.json", [s.to_dict() for s in scenes])
    log.info("シーン選定: %d/%d 本 (合計 %.1fs, 目標 %ds)",
             len(bank), len(scenes), total, target)
    return bank
