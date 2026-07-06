"""指定秒数に合わせたストーリー構成。役割テンプレートにシーンを割り当ててEditPlanを作る。"""
from __future__ import annotations

import logging
from collections import Counter

from models import Clip, EditPlan
from utils import load_json

log = logging.getLogger("vtv")


def _template_for(duration: float, patterns: dict) -> dict:
    for t in patterns["duration_templates"].values():
        if duration <= t["max_duration"]:
            return t
    return patterns["duration_templates"]["long"]


def _pick_scene(role: str, bank: list, used: set, patterns: dict, variant: int):
    prefs = patterns["role_category_preference"].get(role, [])
    candidates = [s for s in bank if s.scene_id not in used]
    if not candidates:
        candidates = bank  # 全て使用済みなら再利用を許す
    # variant で並びを揺らし、rebuild_story 時に別解を出す
    ranked = sorted(
        candidates,
        key=lambda s: (
            -(len(prefs) - prefs.index(s.category)) * 20 if s.category in prefs else 0,
            -s.appeal,
        ))
    return ranked[variant % max(1, min(2, len(ranked))) if role != "hook" else 0]


def _subrange(scene, dur: float) -> tuple:
    dur = min(dur, scene.duration)
    mid = (scene.start + scene.end) / 2
    start = max(scene.start, min(mid - dur / 2, scene.end - dur))
    return round(start, 2), round(start + dur, 2)


def build_story(bank: list, intent: dict, cfg, variant: int = 0) -> EditPlan:
    patterns = load_json(cfg.agent_dir / "edit_patterns.json")
    target = float(intent["duration"])
    tpl = _template_for(target, patterns)
    min_cut, max_cut = patterns["min_cut_sec"], patterns["max_cut_sec"]

    roles = list(tpl["roles"])
    weights = list(tpl["role_weights"])

    # 目標尺が長い場合は body 系の役割を繰り返して埋める
    while target / len(roles) > max_cut:
        roles.insert(len(roles) - 1, "scenery" if len(roles) % 2 else "experience")
        weights.insert(len(weights) - 1, weights[len(weights) // 2])
    wsum = sum(weights)
    weights = [w / wsum for w in weights]

    used: set = set()
    clips = []
    for role, w in zip(roles, weights):
        scene = _pick_scene(role, bank, used, patterns, variant)
        used.add(scene.scene_id)
        dur = max(min_cut, min(max_cut, target * w))
        s, e = _subrange(scene, dur)
        clips.append(Clip(scene_id=scene.scene_id, source=scene.source,
                          start=s, end=e, role=role))

    plan = EditPlan(clips=clips, target_duration=target)
    fit_to_duration(plan, bank, cfg)
    log.info("ストーリー構成: %d cuts / %.1fs (roles=%s)",
             len(plan.clips), plan.duration, roles)
    return plan


def fit_to_duration(plan: EditPlan, bank: list, cfg, rescale: bool = True) -> None:
    """クリップ長を調整し、合計を target_duration に一致させる。

    rescale=False の場合は既存クリップの長さを変えず、不足分をシーン追加で埋める。
    shorten_cuts 等「カットを短くする」改善の後に再スケーリングすると
    短縮が打ち消されてしまうため、改善アクション後は rescale=False で呼ぶこと。
    """
    patterns = load_json(cfg.agent_dir / "edit_patterns.json")
    min_cut, max_cut = patterns["min_cut_sec"], patterns["max_cut_sec"]
    scenes = {s.scene_id: s for s in bank}
    target = plan.target_duration

    total = plan.duration
    if total <= 0:
        return
    if rescale:
        factor = target / total
        for c in plan.clips:
            scene = scenes.get(c.scene_id)
            new_dur = max(min_cut, min(max_cut, c.duration * factor))
            if scene:
                new_dur = min(new_dur, scene.duration)
                mid = (c.start + c.end) / 2
                start = max(scene.start, min(mid - new_dur / 2, scene.end - new_dur))
            else:
                start = c.start
            c.start, c.end = round(start, 2), round(start + new_dur, 2)
    elif total > target:
        # 超過分は末尾側のクリップから min_cut を下限に削る
        excess = total - target
        for c in reversed(plan.clips):
            cut = min(excess, c.duration - min_cut)
            if cut > 0:
                c.end = round(c.end - cut, 2)
                excess -= cut
            if excess <= 0.05:
                break

    # 端数は未使用シーンの追加または末尾調整で吸収。
    # 未使用シーンが尽きたら別の切り出し位置での再利用を許す（1シーン最大3回）
    diff = target - plan.duration
    usage = Counter(c.scene_id for c in plan.clips)
    while diff > min_cut:
        fresh = [s for s in bank if usage[s.scene_id] == 0]
        if fresh:
            scene = fresh[0]
        else:
            candidates = [s for s in bank
                          if usage[s.scene_id] < 3 and s.duration >= min_cut]
            if not candidates:
                break
            scene = min(candidates, key=lambda s: usage[s.scene_id])
        dur = min(max_cut, max(min_cut, diff), scene.duration)
        n = usage[scene.scene_id]
        if n == 0:
            s, e = _subrange(scene, dur)
        else:
            # 再利用時は端から切り出して映像の重複を避ける
            start = scene.start if n % 2 else max(scene.start, scene.end - dur)
            s, e = round(start, 2), round(start + dur, 2)
        usage[scene.scene_id] += 1
        plan.clips.insert(len(plan.clips) - 1,
                          Clip(scene_id=scene.scene_id, source=scene.source,
                               start=s, end=e, role="body"))
        diff = target - plan.duration

    if plan.clips and abs(diff) > 0.05:
        last = plan.clips[-1]
        scene = scenes.get(last.scene_id)
        new_end = last.end + diff
        if scene:
            new_end = min(new_end, scene.end)
        if new_end - last.start >= min_cut * 0.7:
            last.end = round(new_end, 2)
