"""shorten_cuts / fit_to_duration 修正の検証スクリプト。

前回の実運用ログと同条件 (シーン6本・12s・tiktok) を再現し、
- shorten_cuts 適用で平均カット長が実際に下がること
- 合計尺が target_duration 近傍に保たれること
- remove_weak_scenes 後もクリップが引き伸ばされないこと
- tighten_beat_sync が BGM なしで changed=False を返すこと
を確認する。
"""
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from models import Clip, EditPlan, Scene, SceneMetrics
from story_builder import build_story, fit_to_duration


class Cfg:
    agent_dir = ROOT / "agent"
    logs = ROOT / "logs"


def make_bank():
    cats = ["scenery", "street", "food", "scenery", "night", "street"]
    bank = []
    for i, cat in enumerate(cats):
        m = SceneMetrics(quality=50 + i * 8)
        bank.append(Scene(scene_id=f"f{i // 2}s{i % 2}", source=f"clip{i // 2}.mp4",
                          start=0.0, end=8.0, metrics=m, category=cat,
                          appeal=40 + i * 10))
    return bank


def stats(plan):
    cuts = [c.duration for c in plan.clips]
    return len(cuts), statistics.mean(cuts), plan.duration


def main():
    cfg = Cfg()
    bank = make_bank()
    intent = {"duration": 12, "platforms": ["tiktok"], "style": ["cinematic"],
              "purpose": "travel"}

    plan = build_story(bank, intent, cfg)
    n0, avg0, total0 = stats(plan)
    print(f"初期構成: {n0} cuts / 平均 {avg0:.2f}s / 合計 {total0:.2f}s")

    # --- shorten_cuts 相当 (improvement_engine と同じ手順) ---
    for _ in range(3):
        for c in plan.clips:
            new_dur = max(0.9, c.duration * 0.85)
            c.end = round(c.start + new_dur, 2)
        fit_to_duration(plan, bank, cfg, rescale=False)
    n1, avg1, total1 = stats(plan)
    print(f"shorten×3後: {n1} cuts / 平均 {avg1:.2f}s / 合計 {total1:.2f}s")

    assert avg1 < avg0 * 0.75, f"平均カット長が下がっていない: {avg0:.2f} → {avg1:.2f}"
    assert abs(total1 - 12) <= 1.2, f"合計尺が目標から乖離: {total1:.2f}s"

    # --- remove_weak_scenes 相当: 除去後に既存カットが伸びないこと ---
    before = {id(c): c.duration for c in plan.clips}
    weakest = min(plan.clips[1:], key=lambda c: c.duration)
    plan.clips.remove(weakest)
    fit_to_duration(plan, bank, cfg, rescale=False)
    stretched = [c for c in plan.clips[:-1]
                 if id(c) in before and c.duration > before[id(c)] + 0.05]
    assert not stretched, f"既存カットが引き伸ばされた: {len(stretched)}本"
    n2, avg2, total2 = stats(plan)
    print(f"weak除去後: {n2} cuts / 平均 {avg2:.2f}s / 合計 {total2:.2f}s")
    assert abs(total2 - 12) <= 1.2, f"除去後の尺が目標から乖離: {total2:.2f}s"

    # --- 再利用上限: bank をほぼ使い切っても無限ループしないこと ---
    tiny = make_bank()[:2]
    small_plan = build_story(tiny, intent, cfg)
    fit_to_duration(small_plan, tiny, cfg, rescale=False)
    print(f"小バンク(2シーン): {len(small_plan.clips)} cuts / 合計 {small_plan.duration:.2f}s")

    # --- tighten_beat_sync: BGMなしでスキップされること ---
    import importlib
    try:
        ie = importlib.import_module("improvement_engine")
        imp = ie.Improver(bank, intent, cfg, ff=None, hooks=[("テスト", 90)])
        changed, note = imp.tighten_beat_sync(plan)
        assert changed is False and "BGM" in note, f"BGMなしスキップ失敗: {changed}, {note}"
        print(f"tighten_beat_sync (BGMなし): changed={changed} / {note}")
    except ImportError as e:
        print(f"⚠ improvement_engine の依存が環境に無いため直接テストをスキップ: {e}")

    print("\n✅ 全テスト通過")


if __name__ == "__main__":
    main()
