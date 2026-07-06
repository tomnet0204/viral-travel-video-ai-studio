"""ユーザー意図とプラットフォーム別ルールに基づく投稿文・ハッシュタグ生成。"""
from __future__ import annotations

import logging

from hook_generator import _extract_place
from utils import load_json

log = logging.getLogger("vtv")

PURPOSE_TEMPLATES = {
    "バズ": "{hook}\n{place}、正直ここまでとは思わなかった。\n",
    "保存": "{hook}\n次の旅行の候補に、保存しておいて損はないはず。\n",
    "紹介": "{hook}\n{place}の魅力、少しでも伝わったら嬉しい。\n",
    "思い出": "{hook}\n何度でも見返したくなる旅になった。\n",
    "素材": "{hook}\n{place}の旅行プランはプロフィールのリンクから。\n",
}


def generate_post(intent: dict, hook_text: str, ai, cfg) -> dict:
    """{'post': str, 'hashtags': {platform: [...]}} を返す。"""
    place = _extract_place(intent["theme"])
    purpose = intent.get("purpose", "")

    template = PURPOSE_TEMPLATES["バズ"]
    for key, tpl in PURPOSE_TEMPLATES.items():
        if key in purpose:
            template = tpl
            break
    post = template.format(hook=hook_text, place=place)

    if ai and ai.enabled:
        result = ai.ask_json(
            f'旅行動画のSNS投稿文を1つ。テーマ「{intent["theme"]}」目的「{purpose}」'
            f'Hook「{hook_text}」。3行以内、絵文字なし、自然な日本語。'
            'JSON: {"post": "..."}')
        if isinstance(result, dict) and result.get("post"):
            post = str(result["post"])

    for w in intent.get("must_include_words", []):
        if w and w not in post:
            post += f"\n{w}。"
    for w in intent.get("avoid_words", []):
        if w:
            post = post.replace(w, "")

    rules = load_json(cfg.agent_dir / "platform_rules.json", {})
    base_tags = ["#旅行vlog", "#旅行好きな人と繋がりたい", f"#{place}"]
    hashtags = {}
    for platform in intent["platforms"]:
        tags = base_tags + rules.get(platform, {}).get("hashtags", [])
        seen, uniq = set(), []
        for t in tags:
            if t not in seen:
                seen.add(t)
                uniq.append(t)
        hashtags[platform] = uniq[:10]

    return {"post": post.strip(), "hashtags": hashtags}
