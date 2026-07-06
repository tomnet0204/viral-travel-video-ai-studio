"""改善エンジン。Consensusが決めたアクションでEditPlanを実際に変異させる。"""
from __future__ import annotations

import logging

from beat_sync import snap_cuts_to_beats
from caption_generator import generate_captions
from color_engine import apply_boost
from hook_generator import shorten_hook
from models import Clip
from music_selector import select_music
from story_builder import build_story, fit_to_duration
from utils import append_md

log = logging.getLogger("vtv")

STRONG_CATS = {"sea", "scenery", "mountain", "night", "sky"}


class Improver:
    def __init__(self, bank: list, intent: dict, cfg, ff, hooks: list) -> None:
        self.bank = bank
        self.scenes = {s.scene_id: s for s in bank}
        self.intent = intent
        self.cfg = cfg
        self.ff = ff
        self.hooks = hooks          # [(text, score), ...] 降順
        self.music_index = 0
        self.hook_index = 0
        self.sync_tolerance = 0.4

    # --- 各アクション: plan を変更して (changed, note) を返す ---

    def strengthen_hook(self, plan) -> tuple:
        notes = []
        best = max(self.bank,
                   key=lambda s: s.appeal + (15 if s.category in STRONG_CATS else 0))
        first = plan.clips[0]
        if first.scene_id != best.scene_id:
            dur = min(first.duration, best.duration)
            mid = (best.start + best.end) / 2
            start = max(best.start, min(mid - dur / 2, best.end - dur))
            plan.clips[0] = Clip(scene_id=best.scene_id, source=best.source,
                                 start=round(start, 2), end=round(start + dur, 2),
                                 role="hook")
            notes.append(f"冒頭カットを最強シーン {best.scene_id} ({best.category}) に差し替え")
        if len(plan.hook_text) > 12:
            plan.hook_text = shorten_hook(plan.hook_text)
            notes.append(f"Hookを短縮: 「{plan.hook_text}」")
        elif self.hook_index + 1 < len(self.hooks):
            self.hook_index += 1
            cand = self.hooks[self.hook_index][0]
            if len(cand) <= 12:
                plan.hook_text = cand
                notes.append(f"Hookを次候補へ変更: 「{cand}」")
        return bool(notes), " / ".join(notes) or "変更なし"

    def shorten_cuts(self, plan) -> tuple:
        for c in plan.clips:
            new_dur = max(0.9, c.duration * 0.85)
            c.end = round(c.start + new_dur, 2)
        # rescale=True だと短縮が引き伸ばしで打ち消されるため fill のみ行う
        fit_to_duration(plan, self.bank, self.cfg, rescale=False)
        return True, "全カットを15%短縮し、不足分を新シーンで補填"

    def remove_duplicates(self, plan) -> tuple:
        removed = 0
        i = 1
        while i < len(plan.clips) and len(plan.clips) > 3:
            prev = self.scenes.get(plan.clips[i - 1].scene_id)
            cur = self.scenes.get(plan.clips[i].scene_id)
            if prev and cur and prev.category == cur.category:
                weaker = i if cur.appeal <= prev.appeal else i - 1
                del plan.clips[weaker]
                removed += 1
            else:
                i += 1
        fit_to_duration(plan, self.bank, self.cfg, rescale=False)
        return removed > 0, f"連続する類似シーンを{removed}本削除"

    def remove_weak_scenes(self, plan) -> tuple:
        if len(plan.clips) <= 3:
            return False, "カット数が少なくスキップ"
        weakest = min(plan.clips[1:],
                      key=lambda c: self.scenes[c.scene_id].metrics.quality
                      if c.scene_id in self.scenes else 100)
        q = (self.scenes[weakest.scene_id].metrics.quality
             if weakest.scene_id in self.scenes else 0)
        plan.clips.remove(weakest)
        fit_to_duration(plan, self.bank, self.cfg, rescale=False)
        return True, f"最低品質シーン {weakest.scene_id} (quality={q:.0f}) を除去"

    def boost_color(self, plan) -> tuple:
        if plan.color.boost_level >= 3:
            return False, "色補正は上限に到達済み"
        apply_boost(plan.color)
        return True, f"色補正を強化 (level={plan.color.boost_level})"

    def reorder_scenery_first(self, plan) -> tuple:
        for i, c in enumerate(plan.clips[1:], start=1):
            scene = self.scenes.get(c.scene_id)
            if scene and scene.category in STRONG_CATS and i > 1:
                plan.clips.insert(1, plan.clips.pop(i))
                return True, f"絶景シーン {c.scene_id} を前半へ移動"
        return False, "移動可能な絶景シーンなし"

    def rebuild_story(self, plan) -> tuple:
        new_plan = build_story(self.bank, self.intent, self.cfg,
                               variant=plan.version)
        plan.clips = new_plan.clips
        fit_to_duration(plan, self.bank, self.cfg)
        return True, f"ストーリーを variant={plan.version} で再構築"

    def platform_fit(self, plan) -> tuple:
        fit_to_duration(plan, self.bank, self.cfg)
        for c in plan.captions:
            if len(c.text) > 14 and "\\N" not in c.text:
                c.text = c.text[:13]
        return True, "尺を指定秒数へ再調整・長すぎる字幕を短縮"

    def simplify_subtitles(self, plan) -> tuple:
        before = len(plan.captions)
        plan.captions = [c for c in plan.captions
                         if c.style != "body" or c.end - c.start >= 1.0]
        for c in plan.captions:
            if c.style == "body" and c.end - c.start < 1.6:
                c.end = round(c.start + 1.6, 2)
        return True, f"字幕を整理 ({before}→{len(plan.captions)}本)・表示時間を確保"

    def change_music(self, plan) -> tuple:
        self.music_index += 1
        new_music = select_music(self.intent, self.cfg, self.ff, self.music_index)
        if not new_music.path or new_music.path == plan.music.path:
            return False, "代替BGMなし"
        plan.music = new_music
        snap_cuts_to_beats(plan, self.scenes, self.sync_tolerance)
        return True, f"BGMを変更: {new_music.path.rsplit(chr(92), 1)[-1]}"

    def tighten_beat_sync(self, plan) -> tuple:
        if not plan.music.path:
            return False, "BGMがないためスキップ"
        self.sync_tolerance = min(0.6, self.sync_tolerance + 0.1)
        ratio = snap_cuts_to_beats(plan, self.scenes, self.sync_tolerance)
        fit_to_duration(plan, self.bank, self.cfg, rescale=False)
        return True, f"ビート同期を強化 (同期率 {ratio:.0%})"

    def add_cta(self, plan) -> tuple:
        if any(c.style == "cta" for c in plan.captions):
            return False, "CTAは既に存在"
        generate_captions(plan, self.scenes, self.intent, self.cfg)
        return True, "CTA字幕を追加"

    # --- 適用 ---

    def apply(self, plan, actions: list, loop_index: int) -> list:
        applied = []
        for a in actions:
            handler = getattr(self, a["action"], None)
            if handler is None:
                continue
            changed, note = handler(plan)
            applied.append({"action": a["action"], "expert": a["expert"],
                            "changed": changed, "note": note})
            log.info("改善 [%s→%s]: %s", a["expert"], a["action"], note)

        # クリップ構成が変わった可能性があるため字幕とビート同期を再構成
        generate_captions(plan, self.scenes, self.intent, self.cfg)
        if plan.music.path:
            snap_cuts_to_beats(plan, self.scenes, self.sync_tolerance)
        plan.version += 1

        lines = [f"\n## Loop {loop_index} → v{plan.version}\n"]
        for a in applied:
            mark = "✅" if a["changed"] else "⏭"
            lines.append(f"- {mark} **{a['action']}** ({a['expert']}): {a['note']}\n")
        append_md(self.cfg.logs / "improvement_log.md", "".join(lines))
        return applied
