"""score_report / edit_decision_report / improvement_report / post_text / hashtags を出力する。"""
from __future__ import annotations

import logging
from datetime import datetime

from utils import save_json

log = logging.getLogger("vtv")

EXPERT_LABELS = {
    "hook": "Hook Expert", "retention": "Retention Expert",
    "visual": "Visual Expert", "travel": "Travel Expert",
    "story": "Story Expert", "platform": "Platform Expert",
    "subtitle": "Subtitle Expert", "sound": "Sound Expert",
    "marketing": "Marketing Expert", "human": "Human Reviewer Simulator",
}


def write_reports(history: list, best: dict, plan, scenes_by_id: dict,
                  intent: dict, post: dict, outputs: dict, cfg) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    # --- score_report.md ---
    lines = [f"# Score Report\n\n生成日時: {now}\n",
             f"テーマ: {intent['theme']} / 尺: {intent['duration']}s / "
             f"投稿先: {', '.join(intent['platforms'])}\n",
             f"\n## 最終スコア: **{best['total']}点** ({best['grade']})\n",
             "\n## ループ別スコア推移\n\n| Loop | 総合 | " +
             " | ".join(EXPERT_LABELS[k].split()[0] for k in EXPERT_LABELS) + " |\n",
             "|---" * (len(EXPERT_LABELS) + 2) + "|\n"]
    for h in history:
        row = f"| {h['loop']} | **{h['total']}** | " + " | ".join(
            str(h["scores"].get(k, "-")) for k in EXPERT_LABELS) + " |\n"
        lines.append(row)
    lines.append("\n## 最終ループの指摘事項\n")
    for name, issues in history[-1].get("issues", {}).items():
        for issue in issues:
            lines.append(f"- **{EXPERT_LABELS.get(name, name)}**: {issue}\n")
    (cfg.reports / "score_report.md").write_text("".join(lines), encoding="utf-8")

    # --- edit_decision_report.md ---
    lines = [f"# Edit Decision Report\n\n生成日時: {now}\n",
             f"\nHook: 「{plan.hook_text}」\n",
             f"BGM: {plan.music.path or 'なし'} (offset {plan.music.offset:.1f}s, "
             f"ビート同期率 {plan.beat_sync_ratio:.0%})\n",
             f"色補正: 彩度x{plan.color.saturation:.2f} boost_lv{plan.color.boost_level}\n",
             "\n| # | 役割 | シーン | カテゴリ | 品質 | 開始 | 長さ |\n|---|---|---|---|---|---|---|\n"]
    for i, c in enumerate(plan.clips, 1):
        s = scenes_by_id.get(c.scene_id)
        lines.append(f"| {i} | {c.role} | {c.scene_id} | "
                     f"{s.category if s else '?'} | "
                     f"{s.metrics.quality if s else '?'} | "
                     f"{c.start:.1f}s | {c.duration:.1f}s |\n")
    lines.append("\n## 字幕\n\n")
    for cap in plan.captions:
        lines.append(f"- [{cap.style}] {cap.start:.1f}-{cap.end:.1f}s: "
                     f"{cap.text.replace(chr(92) + 'N', ' / ')}\n")
    (cfg.reports / "edit_decision_report.md").write_text("".join(lines), encoding="utf-8")

    # --- improvement_report.md ---
    lines = [f"# Improvement Report\n\n生成日時: {now}\n"]
    for prev, nxt in zip(history, history[1:]):
        delta = nxt["total"] - prev["total"]
        sign = "+" if delta >= 0 else ""
        lines.append(f"\n## Loop {prev['loop']} → {nxt['loop']} "
                     f"({prev['total']} → {nxt['total']}, {sign}{delta:.1f})\n")
        for a in prev.get("applied_actions", []):
            mark = "✅" if a["changed"] else "⏭"
            lines.append(f"- {mark} {a['action']} ({a['expert']}): {a['note']}\n")
    if len(history) == 1:
        lines.append("\n初回出力が目標を満たしたため、改善ループは実行されませんでした。\n")
    (cfg.reports / "improvement_report.md").write_text("".join(lines), encoding="utf-8")

    # --- post_text.md / hashtags.md ---
    tags_all = []
    for platform, tags in post["hashtags"].items():
        tags_all.append(f"\n## {platform}\n\n" + " ".join(tags) + "\n")
    (cfg.reports / "post_text.md").write_text(
        f"# 投稿文\n\n{post['post']}\n\n" +
        " ".join(next(iter(post["hashtags"].values()), [])) + "\n",
        encoding="utf-8")
    (cfg.reports / "hashtags.md").write_text(
        "# ハッシュタグ\n" + "".join(tags_all), encoding="utf-8")

    save_json(cfg.logs / "edit_decisions.json",
              {"final_plan": plan.to_dict(),
               "outputs": {k: str(v) for k, v in outputs.items()}})
    log.info("レポート出力完了: %s", cfg.reports)
