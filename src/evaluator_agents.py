"""10種の評価AIエージェント。

AI (Claude) が有効なら1回のAPI呼び出しで10専門家分の採点を取得し、
無効時は編集メタデータ・シーン特徴量から決定論的ヒューリスティックで採点する。
どちらの場合も改善アクション候補 (suggestions) はヒューリスティックで補完する。
"""
from __future__ import annotations

import logging
import statistics

from utils import clamp, load_json

log = logging.getLogger("vtv")

EXPERTS = ["hook", "retention", "visual", "travel", "story",
           "platform", "subtitle", "sound", "marketing", "human"]

STRONG_CATS = {"sea", "scenery", "mountain", "night", "sky"}
EMOTIONAL_CATS = {"sea", "night", "scenery", "sky", "people"}
SAVE_WORDS = ["保存", "save", "また行きたい"]

EXPERT_ACTIONS = {
    "hook": ["strengthen_hook"],
    "retention": ["shorten_cuts", "remove_duplicates"],
    "visual": ["remove_weak_scenes", "boost_color"],
    "travel": ["reorder_scenery_first"],
    "story": ["rebuild_story"],
    "platform": ["platform_fit"],
    "subtitle": ["simplify_subtitles"],
    "sound": ["tighten_beat_sync", "change_music"],
    "marketing": ["add_cta"],
    "human": ["rebuild_story"],
}


def _features(plan, scenes_by_id: dict, intent: dict, cfg) -> dict:
    rules = load_json(cfg.agent_dir / "platform_rules.json", {})
    platform = (intent.get("platforms") or ["tiktok"])[0]
    ideal_cut = rules.get(platform, {}).get("ideal_cut_sec", 2.0)
    if any(s in ("fast-paced", "fast") for s in intent.get("style", [])):
        ideal_cut *= 0.8

    clips = plan.clips
    scenes = [scenes_by_id.get(c.scene_id) for c in clips]
    scenes = [s for s in scenes if s]
    cuts = [c.duration for c in clips]
    cats = [s.category for s in scenes]

    dup_adj = (sum(1 for a, b in zip(cats, cats[1:]) if a == b)
               / max(1, len(cats) - 1))
    cap_lens = [max((len(ln) for ln in c.text.replace("\\N", "\n").split("\n")),
                    default=0) for c in plan.captions]

    return {
        "first_appeal": scenes[0].appeal if scenes else 0,
        "first_quality": scenes[0].metrics.quality if scenes else 0,
        "first_cat": cats[0] if cats else "other",
        "hook_len": len(plan.hook_text),
        "avg_cut": statistics.mean(cuts) if cuts else 0,
        "ideal_cut": ideal_cut,
        "dup_adj": dup_adj,
        "avg_quality": statistics.mean(s.metrics.quality for s in scenes) if scenes else 0,
        "diversity": len(set(cats)) / max(1, len(cats)),
        "scenery_early": any(c in STRONG_CATS for c in cats[:2]),
        "has_food": "food" in cats,
        "has_hotel": "hotel" in cats,
        "emotional_end": bool(cats) and cats[-1] in EMOTIONAL_CATS,
        "has_cta": any(c.style == "cta" for c in plan.captions),
        "save_word": any(w in c.text for c in plan.captions for w in SAVE_WORDS),
        "avg_cap_len": statistics.mean(cap_lens) if cap_lens else 0,
        "max_cap_len": max(cap_lens, default=0),
        "caps_per_10s": len(plan.captions) / max(1e-6, plan.duration) * 10,
        "duration_err": abs(plan.duration - plan.target_duration)
                        / max(1e-6, plan.target_duration),
        "music_present": bool(plan.music.path),
        "mood_match": plan.music.mood_match,
        "sync_ratio": plan.beat_sync_ratio,
        "n_clips": len(clips),
        "boost": plan.color.boost_level,
    }


def _heuristic_scores(f: dict) -> dict:
    hook = clamp(8 + 0.45 * f["first_appeal"] + 0.25 * f["first_quality"]
                 + (18 if f["hook_len"] <= 12 else 8 if f["hook_len"] <= 16 else 0)
                 + (12 if f["first_cat"] in STRONG_CATS else 0))
    retention = clamp(96
                      - 55 * min(1.0, abs(f["avg_cut"] - f["ideal_cut"]) / f["ideal_cut"])
                      - 18 * f["dup_adj"] + 8 * f["sync_ratio"]
                      - 25 * min(1.0, f["duration_err"] * 5))
    visual = clamp(8 + 0.75 * f["avg_quality"] + 6 * f["boost"])
    travel = clamp(38 + 34 * f["diversity"] + 14 * f["scenery_early"]
                   + 8 * f["has_food"] + 6 * f["has_hotel"])
    story = clamp(30 + 25 * min(1.0, f["n_clips"] / 5)
                  + 20 * f["emotional_end"] + 15 * f["has_cta"]
                  + 10 * (1 - f["dup_adj"]))
    platform = clamp(88 - 40 * min(1.0, f["duration_err"] * 4)
                     - 6 * max(0, f["max_cap_len"] - 14)
                     + 8 * (f["duration_err"] < 0.02))
    subtitle = clamp(100 - 5 * max(0, f["avg_cap_len"] - 12)
                     - 6 * max(0, f["max_cap_len"] - 16)
                     - 8 * abs(f["caps_per_10s"] - 2.2))
    sound = clamp(5 + 30 * f["music_present"] + 25 * f["mood_match"]
                  + 40 * f["sync_ratio"])
    marketing = clamp(45 + 20 * f["has_cta"] + 15 * (f["hook_len"] <= 12)
                      + 10 * f["save_word"] + 10)
    human = clamp(0.25 * hook + 0.25 * retention + 0.20 * visual
                  + 0.15 * travel + 0.15 * story)
    return {"hook": hook, "retention": retention, "visual": visual,
            "travel": travel, "story": story, "platform": platform,
            "subtitle": subtitle, "sound": sound, "marketing": marketing,
            "human": human}


def _issues(f: dict, scores: dict) -> dict:
    issues: dict = {e: [] for e in EXPERTS}
    if f["hook_len"] > 12:
        issues["hook"].append("Hookテロップが12文字を超えている")
    if f["first_cat"] not in STRONG_CATS:
        issues["hook"].append("冒頭カットの映像インパクトが弱い")
    if abs(f["avg_cut"] - f["ideal_cut"]) / f["ideal_cut"] > 0.25:
        issues["retention"].append(
            f"平均カット長 {f['avg_cut']:.1f}s が理想 {f['ideal_cut']:.1f}s から乖離")
    if f["dup_adj"] > 0.2:
        issues["retention"].append("似たカテゴリの映像が連続している")
    if f["avg_quality"] < 65:
        issues["visual"].append("低品質シーン (暗い/ブレ/ピンボケ) が含まれる")
    if not f["scenery_early"]:
        issues["travel"].append("前半に「行きたくなる」ショットが無い")
    if not f["emotional_end"]:
        issues["story"].append("ラストに余韻が無い")
    if f["duration_err"] > 0.03:
        issues["platform"].append("尺が指定秒数からズレている")
    if f["max_cap_len"] > 14:
        issues["subtitle"].append("字幕1行が長すぎる")
    if f["sync_ratio"] < 0.5:
        issues["sound"].append("カットがビートに同期していない")
    if not f["has_cta"]:
        issues["marketing"].append("保存・行動を促すCTAが無い")
    return issues


def evaluate(plan, scenes_by_id: dict, intent: dict, cfg, ai) -> list:
    """[{name, score, issues, suggestions}, ...] を返す。"""
    f = _features(plan, scenes_by_id, intent, cfg)
    scores = _heuristic_scores(f)
    issues = _issues(f, scores)

    if ai and ai.enabled:
        first_frames = [scenes_by_id[c.scene_id].keyframe for c in plan.clips[:6]
                        if c.scene_id in scenes_by_id]
        summary = (f"テーマ:{intent['theme']} / 尺:{plan.duration:.1f}s "
                   f"(目標{plan.target_duration}s) / Hook:「{plan.hook_text}」 / "
                   f"カット数:{len(plan.clips)} / 平均カット:{f['avg_cut']:.1f}s / "
                   f"ビート同期率:{f['sync_ratio']:.0%} / "
                   f"カテゴリ:{[scenes_by_id[c.scene_id].category for c in plan.clips if c.scene_id in scenes_by_id]}")
        prompt = (
            "縦型ショート旅行動画の編集計画を10人の専門家として採点せよ。画像は使用カットのキーフレーム。\n"
            f"{summary}\n"
            'JSONのみで回答: {"hook": {"score": 0-100, "issue": "..."}, "retention": {...}, '
            '"visual": {...}, "travel": {...}, "story": {...}, "platform": {...}, '
            '"subtitle": {...}, "sound": {...}, "marketing": {...}, "human": {...}}')
        result = ai.ask_json(prompt, images=first_frames)
        if isinstance(result, dict):
            for name in EXPERTS:
                r = result.get(name)
                if isinstance(r, dict) and isinstance(r.get("score"), (int, float)):
                    # AI評価とヒューリスティックの平均で安定させる
                    scores[name] = clamp((float(r["score"]) + scores[name]) / 2)
                    if r.get("issue"):
                        issues[name].append(str(r["issue"]))

    return [{"name": name,
             "score": round(scores[name], 1),
             "issues": issues[name],
             "suggestions": EXPERT_ACTIONS[name]}
            for name in EXPERTS]
