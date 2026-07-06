"""自己成長: agent.skill.md・memory.json・evaluator_profiles.json・knowledge を実行結果から更新する。"""
from __future__ import annotations

import logging
from datetime import datetime

from utils import append_md, load_json, save_json, today

log = logging.getLogger("vtv")

ACTION_KNOWLEDGE_FILE = {
    "strengthen_hook": "hook_patterns.md",
    "shorten_cuts": "retention_patterns.md",
    "remove_duplicates": "retention_patterns.md",
    "remove_weak_scenes": "editing_patterns.md",
    "boost_color": "editing_patterns.md",
    "reorder_scenery_first": "travel_patterns.md",
    "rebuild_story": "travel_patterns.md",
    "platform_fit": "platform_patterns.md",
    "simplify_subtitles": "caption_patterns.md",
    "change_music": "music_patterns.md",
    "tighten_beat_sync": "music_patterns.md",
    "add_cta": "platform_patterns.md",
}


def _append_to_section(path, heading: str, text: str) -> None:
    # 単純な末尾追記だと下位セクション (Evaluator Insights) に紛れ込むため、
    # 対象見出しの末尾 (次の "## " の直前) に挿入する
    content = path.read_text(encoding="utf-8") if path.exists() else ""
    idx = content.find(heading)
    if idx < 0:
        append_md(path, text)
        return
    nxt = content.find("\n## ", idx + len(heading))
    if nxt < 0:
        append_md(path, text)
        return
    path.write_text(content[:nxt] + text + content[nxt:], encoding="utf-8")


def update_skills(history: list, intent: dict, best: dict, hooks: list, cfg) -> None:
    """history: [{loop, total, scores, applied_actions}, ...] 時系列。"""
    date = today()

    # --- アクション有効性の分析 (次ループとのスコア差分で判定) ---
    action_deltas: dict = {}
    expert_deltas: dict = {}
    for prev, nxt in zip(history, history[1:]):
        delta = nxt["total"] - prev["total"]
        for a in prev.get("applied_actions", []):
            if not a["changed"]:
                continue
            action_deltas.setdefault(a["action"], []).append(delta)
            expert_deltas.setdefault(a["expert"], []).append(delta)

    # --- evaluator_profiles: 有効な専門家の重みを上げ、無効なら下げる ---
    profiles = load_json(cfg.agent_dir / "evaluator_profiles.json", {})
    for expert, deltas in expert_deltas.items():
        avg = sum(deltas) / len(deltas)
        p = profiles.setdefault(expert, {"multiplier": 1.0, "history": []})
        step = 0.05 if avg > 0.2 else (-0.05 if avg < -0.2 else 0.0)
        p["multiplier"] = round(max(0.5, min(1.5, p["multiplier"] + step)), 2)
        p["history"].append({"date": date, "avg_delta": round(avg, 2),
                             "multiplier": p["multiplier"]})
        p["history"] = p["history"][-20:]
    save_json(cfg.agent_dir / "evaluator_profiles.json", profiles)

    # --- hook_patterns: 採用Hookを実績へ、下位候補を low_performers へ ---
    hp = load_json(cfg.agent_dir / "hook_patterns.json",
                   {"templates": [], "high_performers": [], "low_performers": []})
    if best.get("hook_text"):
        if best["hook_text"] not in hp["high_performers"]:
            hp["high_performers"].insert(0, best["hook_text"])
        hp["high_performers"] = hp["high_performers"][:30]
    for text, _ in hooks[-3:]:
        if text not in hp["low_performers"] and text != best.get("hook_text"):
            hp["low_performers"].append(text)
    hp["low_performers"] = hp["low_performers"][-30:]
    save_json(cfg.agent_dir / "hook_patterns.json", hp)

    # --- memory.json: 実行履歴 ---
    memory = load_json(cfg.agent_dir / "memory.json", {"runs": []})
    memory["runs"].append({
        "date": datetime.now().isoformat(timespec="seconds"),
        "theme": intent["theme"], "duration": intent["duration"],
        "platforms": intent["platforms"],
        "final_score": best["total"], "grade": best.get("grade", ""),
        "loops": len(history), "hook": best.get("hook_text", ""),
        "effective_actions": sorted(
            [a for a, d in action_deltas.items() if sum(d) > 0],
            key=lambda a: -sum(action_deltas[a])),
    })
    memory["runs"] = memory["runs"][-50:]
    save_json(cfg.agent_dir / "memory.json", memory)

    # --- agent.skill.md: 学習ルールを追記 ---
    lines = [f"\n### Learned Rule ({date})\n",
             f"- Theme: {intent['theme']} / Duration: {intent['duration']}s / "
             f"Final: {best['total']}点 ({best.get('grade', '')})\n"]
    for action, deltas in sorted(action_deltas.items(), key=lambda x: -sum(x[1])):
        total_delta = sum(deltas)
        if total_delta > 0.2:
            lines.append(f"- 「{action}」は有効だった (+{total_delta:.1f}点)。次回も優先する\n")
        elif total_delta < -0.2:
            lines.append(f"- 「{action}」は逆効果だった ({total_delta:.1f}点)。次回は慎重に\n")
    if best.get("hook_text"):
        lines.append(f"- 高得点Hook: 「{best['hook_text']}」\n")
    _append_to_section(cfg.agent_dir / "agent.skill.md", "## Learned Rules",
                       "".join(lines))

    # --- knowledge: 有効だったアクションを対応ファイルへ追記 ---
    for action, deltas in action_deltas.items():
        total_delta = sum(deltas)
        fname = ACTION_KNOWLEDGE_FILE.get(action)
        if not fname:
            continue
        if total_delta > 0.2:
            append_md(cfg.knowledge / fname,
                      f"- {date}: {action} が総合+{total_delta:.1f}点 "
                      f"(theme={intent['theme']}, {intent['duration']}s)\n")
        elif total_delta < -0.5:
            append_md(cfg.knowledge / "failure_patterns.md",
                      f"- {date}: {action} が総合{total_delta:.1f}点で逆効果 "
                      f"(theme={intent['theme']})\n")

    # --- skill_update_log.md ---
    append_md(cfg.logs / "skill_update_log.md",
              f"\n## {datetime.now().isoformat(timespec='seconds')}\n"
              f"- 最終スコア: {best['total']}点 / ループ数: {len(history)}\n"
              f"- 有効アクション: {[a for a, d in action_deltas.items() if sum(d) > 0]}\n"
              f"- evaluator重み更新: "
              f"{ {e: profiles[e]['multiplier'] for e in expert_deltas if e in profiles} }\n")

    log.info("agent.skill.md / memory.json / evaluator_profiles.json / knowledge を更新")
