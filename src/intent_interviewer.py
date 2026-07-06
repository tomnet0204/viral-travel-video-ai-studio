"""ユーザー意図のヒアリング。対話モードと非対話 (CLI引数) モードの両対応。"""
from __future__ import annotations

import logging
import sys

from utils import save_json

log = logging.getLogger("vtv")

PLATFORM_ALIASES = {
    "tiktok": "tiktok",
    "instagram": "instagram_reels", "reels": "instagram_reels",
    "instagram_reels": "instagram_reels", "insta": "instagram_reels",
    "youtube": "youtube_shorts", "shorts": "youtube_shorts",
    "youtube_shorts": "youtube_shorts",
    "全部": "all", "all": "all",
}

QUESTIONS = [
    ("theme", "1. どんな旅行動画にしたいですか？\n   例: 家族旅行、カップル旅行、ひとり旅、海、温泉、グルメ、ホテル紹介、絶景、街歩き\n> ", "旅行Vlog"),
    ("purpose", "2. 動画の目的は？\n   例: バズらせたい、保存されたい、旅行先を紹介したい、思い出を残したい、JapanFlowAI用素材にしたい\n> ", "バズらせたい"),
    ("duration", "3. 動画の長さは何秒にしますか？ (12/15/20/30/45/60/90)\n> ", "30"),
    ("platforms", "4. 投稿先は？ (TikTok / Instagram Reels / YouTube Shorts / 全部)\n> ", "全部"),
    ("style", "5. 雰囲気は？\n   例: cinematic, emotional, luxury, fun, family, minimal, fast-paced, premium travel ad\n> ", "cinematic emotional"),
    ("words", "6. 入れたい言葉や避けたい表現はありますか？ (入れたい言葉をカンマ区切り。避けたい言葉は「NG:」に続けて)\n> ", ""),
    ("face_priority", "7. 顔出しを目立たせますか？ (目立たせる / 少しだけ / なるべく風景中心)\n> ", "なるべく風景中心"),
    ("music_mood", "8. BGMの雰囲気は？ (爽やか / エモい / 疾走感 / チル / ラグジュアリー)\n> ", "エモい"),
    ("language", "9. テロップの言語は？ (日本語 / 英語 / 日本語＋英語)\n> ", "日本語"),
    ("loops", "10. 自動改善ループは何回まで実行しますか？ (例: 3回、5回、95点を超えるまで)\n> ", "5"),
]

FACE_MAP = {"目立たせる": "high", "少しだけ": "medium", "なるべく風景中心": "low"}
MOOD_MAP = {"爽やか": "fresh upbeat", "エモい": "emotional chill", "疾走感": "fast energetic",
            "チル": "chill lofi", "ラグジュアリー": "luxury elegant"}
LANG_MAP = {"日本語": "ja", "英語": "en", "日本語＋英語": "ja+en", "日本語+英語": "ja+en"}


def _parse_platforms(text: str) -> list:
    out = []
    for token in text.replace("、", " ").replace(",", " ").lower().split():
        p = PLATFORM_ALIASES.get(token.strip())
        if p == "all":
            return ["tiktok", "instagram_reels", "youtube_shorts"]
        if p and p not in out:
            out.append(p)
    return out or ["tiktok", "instagram_reels", "youtube_shorts"]


def _ask(prompt: str, default: str) -> str:
    try:
        ans = input(prompt).strip()
    except EOFError:
        ans = ""
    return ans or default


def collect_intent(args, cfg) -> dict:
    d = cfg["defaults"]
    if args.theme or args.no_interview or not sys.stdin.isatty():
        intent = {
            "theme": args.theme or "旅行Vlog",
            "purpose": args.purpose or "バズらせたい",
            "duration": args.duration or d["duration"],
            "platforms": _parse_platforms(" ".join(args.platforms)) if args.platforms else list(d["platforms"]),
            "style": args.style.split() if args.style else list(d["style"]),
            "language": args.language or d["language"],
            "face_priority": args.face_priority or d["face_priority"],
            "music_mood": args.music_mood or d["music_mood"],
            "must_include_words": [w for w in (args.must_include or "").split(",") if w.strip()],
            "avoid_words": [w for w in (args.avoid or "").split(",") if w.strip()],
            "auto_improve": args.auto_improve,
            "max_loops": args.max_loops or d["max_loops"],
            "target_score": args.target_score or d["target_score"],
        }
        log.info("非対話モード: theme=%s duration=%ss", intent["theme"], intent["duration"])
    else:
        print("\n=== Viral Travel Video AI Studio ===")
        print("最高の縦型旅行動画を作るため、10個の質問に答えてください。(Enterでデフォルト)\n")
        raw = {k: _ask(q, dflt) for k, q, dflt in QUESTIONS}

        must, avoid = [], []
        for part in raw["words"].replace("、", ",").split(","):
            part = part.strip()
            if not part:
                continue
            if part.upper().startswith("NG:"):
                avoid.append(part[3:].strip())
            else:
                must.append(part)

        loops_text = raw["loops"]
        digits = "".join(ch for ch in loops_text if ch.isdigit())
        max_loops = int(digits) if digits else 5
        target = 95
        if "点" in loops_text and digits:
            target, max_loops = int(digits), 10

        intent = {
            "theme": raw["theme"],
            "purpose": raw["purpose"],
            "duration": int("".join(ch for ch in raw["duration"] if ch.isdigit()) or 30),
            "platforms": _parse_platforms(raw["platforms"]),
            "style": raw["style"].replace(",", " ").split(),
            "language": LANG_MAP.get(raw["language"], raw["language"] if raw["language"] in ("ja", "en", "ja+en") else "ja"),
            "face_priority": FACE_MAP.get(raw["face_priority"], "low"),
            "music_mood": MOOD_MAP.get(raw["music_mood"], raw["music_mood"]),
            "must_include_words": must,
            "avoid_words": avoid,
            "auto_improve": True,
            "max_loops": max_loops,
            "target_score": target,
        }

    intent["duration"] = max(6, min(180, int(intent["duration"])))
    save_json(cfg.logs / "user_intent.json", intent)
    log.info("ユーザー意図を保存: %s", cfg.logs / "user_intent.json")
    return intent
