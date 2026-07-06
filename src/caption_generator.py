"""字幕・テロップ生成。Hook / カテゴリ別ボディ / CTA を役割ベースで配置する。"""
from __future__ import annotations

import logging

from models import Caption

log = logging.getLogger("vtv")

CATEGORY_CAPTIONS_JA = {
    "sea": "この透明度", "sky": "空が近い", "mountain": "この稜線",
    "nature": "緑に癒される", "city": "街も好きになる", "street": "歩くだけで楽しい",
    "night": "夜は別世界", "food": "これは食べて", "people": "最高の思い出",
    "hotel": "この宿、当たり", "transport": "旅の途中も好き", "scenery": "この景色に会いに",
    "other": "",
}
CATEGORY_CAPTIONS_EN = {
    "sea": "crystal clear", "sky": "endless sky", "mountain": "epic views",
    "nature": "pure nature", "city": "city vibes", "street": "wander here",
    "night": "night magic", "food": "must eat", "people": "core memory",
    "hotel": "stay here", "transport": "on the way", "scenery": "worth the trip",
    "other": "",
}
DEFAULT_CTA_JA = "ここ、保存しておいて"
DEFAULT_CTA_EN = "save this for later"


def _localize(ja: str, en: str, lang: str) -> str:
    if lang == "en":
        return en
    if lang == "ja+en" and ja and en:
        return f"{ja}\\N{en}"
    return ja


def generate_captions(plan, scenes_by_id: dict, intent: dict, cfg) -> None:
    lang = intent.get("language", "ja")
    avoid = intent.get("avoid_words", [])
    captions = []
    t = 0.0

    for i, clip in enumerate(plan.clips):
        dur = clip.duration
        scene = scenes_by_id.get(clip.scene_id)
        cat = scene.category if scene else "other"

        if i == 0 and plan.hook_text:
            captions.append(Caption(text=plan.hook_text, start=0.05,
                                    end=round(min(2.4, t + dur), 2), style="hook"))
        elif clip.role == "cta" or i == len(plan.clips) - 1:
            must = intent.get("must_include_words", [])
            ja = must[0] if must else DEFAULT_CTA_JA
            text = _localize(ja, DEFAULT_CTA_EN, lang)
            captions.append(Caption(text=text, start=round(t + 0.1, 2),
                                    end=round(t + dur - 0.05, 2), style="cta"))
        elif dur >= 1.2 and i % 2 == 1:  # 全カットに置かず、1つおきに情報を出す
            ja = CATEGORY_CAPTIONS_JA.get(cat, "")
            en = CATEGORY_CAPTIONS_EN.get(cat, "")
            text = _localize(ja, en, lang)
            if text and not any(a and a in text for a in avoid):
                captions.append(Caption(text=text, start=round(t + 0.15, 2),
                                        end=round(t + min(dur, 2.6), 2), style="body"))
        t += dur

    plan.captions = captions
    log.info("字幕生成: %d 本 (lang=%s)", len(captions), lang)
