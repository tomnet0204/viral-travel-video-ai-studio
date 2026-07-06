"""Consensus AI: 評価結果を重み付き合議し、総合点・グレード・改善アクションを決定する。"""
from __future__ import annotations

import logging

from utils import load_json, save_json

log = logging.getLogger("vtv")


def consensus(evaluations: list, cfg, loop_index: int, tried_actions: set) -> dict:
    rules = load_json(cfg.agent_dir / "scoring_rules.json")
    profiles = load_json(cfg.agent_dir / "evaluator_profiles.json", {})
    base_weights = rules["weights"]
    threshold = rules.get("improvement_threshold", 80)
    max_actions = rules.get("max_actions_per_loop", 4)

    # evaluator_profiles の multiplier で重みを補正して正規化
    weights = {}
    for e in evaluations:
        mult = profiles.get(e["name"], {}).get("multiplier", 1.0)
        weights[e["name"]] = base_weights.get(e["name"], 1) * mult
    wsum = sum(weights.values())

    total = sum(e["score"] * weights[e["name"]] for e in evaluations) / wsum

    grades = rules["grades"]
    if total >= grades["masterpiece_candidate"]:
        grade = "Masterpiece Candidate"
    elif total >= grades["viral_candidate"]:
        grade = "Viral Candidate"
    elif total >= grades["excellent"]:
        grade = "Excellent"
    else:
        grade = "Needs Improvement"

    # 閾値未満の専門家から、重み順に未実施アクションを選ぶ
    weak = sorted([e for e in evaluations if e["score"] < threshold],
                  key=lambda e: (weights[e["name"]], threshold - e["score"]),
                  reverse=True)
    actions = []
    for e in weak:
        for act in e["suggestions"]:
            # tried_actions には過去に changed=False だったアクションが入る
            if act not in [a["action"] for a in actions] and act not in tried_actions:
                actions.append({"action": act, "expert": e["name"],
                                "score": e["score"], "issues": e["issues"]})
                break
        if len(actions) >= max_actions:
            break

    result = {
        "loop": loop_index,
        "total": round(total, 2),
        "grade": grade,
        "scores": {e["name"]: e["score"] for e in evaluations},
        "issues": {e["name"]: e["issues"] for e in evaluations if e["issues"]},
        "actions": actions,
    }

    log_path = cfg.logs / "evaluation_log.json"
    history = load_json(log_path, [])
    history.append(result)
    save_json(log_path, history)

    log.info("総合 %.1f点 [%s] / 改善アクション: %s",
             total, grade, [a["action"] for a in actions] or "なし")
    return result
