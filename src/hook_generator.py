"""Hook生成。テンプレート＋学習済みパターン＋AIで20個以上の候補を作り、採点して最良を選ぶ。"""
from __future__ import annotations

import logging
import re

from utils import load_json, save_json

log = logging.getLogger("vtv")

CURIOSITY_WORDS = ["反則", "信じられ", "想像以上", "保存", "損する", "本気", "一瞬", "人生"]
STOPWORDS = {"旅行", "旅", "家族", "カップル", "ひとり", "の", "で", "と", "動画", "vlog", "Vlog"}


def _extract_place(theme: str) -> str:
    tokens = re.split(r"[のとで、,\s]+", theme)
    for t in tokens:
        if t and t not in STOPWORDS and len(t) >= 2:
            return t
    return "ここ"


def _score(text: str, weight: float, place: str) -> float:
    n = len(text)
    score = weight * 40
    if n <= 12:
        score += 30
    elif n <= 16:
        score += 15
    if place != "ここ" and place in text:
        score += 10
    score += sum(6 for w in CURIOSITY_WORDS if w in text)
    if text.endswith("？") or text.endswith("?"):
        score += 4
    return round(score, 1)


def generate_hooks(intent: dict, ai, cfg) -> list:
    """[(text, score), ...] 降順。最良が plan.hook_text になる。"""
    patterns = load_json(cfg.agent_dir / "hook_patterns.json",
                         {"templates": [], "high_performers": []})
    place = _extract_place(intent["theme"])

    candidates: dict = {}
    for tpl in patterns.get("templates", []):
        text = tpl["text"].replace("{place}", place)
        candidates[text] = tpl.get("weight", 1.0)
    for hp in patterns.get("high_performers", [])[:10]:
        text = hp.replace("{place}", place) if "{place}" in hp else hp
        candidates[text] = max(candidates.get(text, 0), 1.3)  # 実績Hookを優遇
    for w in intent.get("must_include_words", []):
        candidates.setdefault(w, 1.0)

    if ai and ai.enabled:
        result = ai.ask_json(
            f'テーマ「{intent["theme"]}」目的「{intent["purpose"]}」の縦型旅行動画の冒頭Hookテロップ候補を10個、'
            '12文字以内の日本語で。JSON配列 ["候補1", ...] のみで回答。')
        if isinstance(result, list):
            for text in result:
                if isinstance(text, str) and text.strip():
                    candidates[text.strip()] = 1.15

    avoid = intent.get("avoid_words", [])
    scored = [(t, _score(t, w, place)) for t, w in candidates.items()
              if not any(a and a in t for a in avoid)]
    scored.sort(key=lambda x: x[1], reverse=True)
    if not scored:  # 全候補がavoid_wordsで除外された場合の安全弁
        scored = [("正直、想像以上だった", 50.0)]

    save_json(cfg.logs / "hook_candidates.json",
              [{"text": t, "score": s} for t, s in scored[:30]])
    log.info("Hook候補 %d 個生成。採用: 「%s」(%.1f点)",
             len(scored), scored[0][0], scored[0][1])
    return scored


def shorten_hook(text: str) -> str:
    """改善アクション用: Hookをより短く強い形へ。"""
    for sep in ["、", "。", "！", "…"]:
        if sep in text and len(text.split(sep)[0]) >= 5:
            return text.split(sep)[0]
    return text[:12] if len(text) > 12 else text
