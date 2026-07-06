"""Viral Travel Video AI Studio — エントリポイント。

input_videos の素材から、ユーザー意図に最適化された9:16縦型旅行Vlogを
自動生成 → 10評価AIで採点 → 自動改善ループ → 最高スコア版をfinalへ出力する。

使い方:
  python src/main.py                       # 対話モード
  python src/main.py --theme "沖縄の家族旅行" --duration 30 \
      --platforms tiktok instagram_reels --style "cinematic emotional" \
      --language ja --max_loops 5 --target_score 95
"""
from __future__ import annotations

import argparse
import copy
import sys
import traceback

from ai_client import AI
from auto_editor import render
from beat_sync import snap_cuts_to_beats
from caption_generator import generate_captions
from color_engine import params_for_style
from config_loader import Config
from consensus_engine import consensus
from evaluator_agents import evaluate
from export_manager import export_final
from ffmpeg_utils import FFmpeg, FFmpegError
from hook_generator import generate_hooks
from improvement_engine import Improver
from intent_interviewer import collect_intent
from music_selector import select_music
from post_text_generator import generate_post
from report_generator import write_reports
from scene_classifier import classify_scenes
from scene_selector import score_and_select
from skill_updater import update_skills
from story_builder import build_story
from utils import save_json, setup_logger
from video_analyzer import analyze_inputs


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Viral Travel Video AI Studio")
    p.add_argument("--theme", default="")
    p.add_argument("--purpose", default="")
    p.add_argument("--duration", type=int, default=0)
    p.add_argument("--platforms", nargs="+", default=None)
    p.add_argument("--style", default="")
    p.add_argument("--language", default="")
    p.add_argument("--face_priority", default="", choices=["", "high", "medium", "low"])
    p.add_argument("--music_mood", default="")
    p.add_argument("--must_include", default="", help="カンマ区切り")
    p.add_argument("--avoid", default="", help="カンマ区切り")
    p.add_argument("--auto_improve", type=lambda s: s.lower() != "false", default=True)
    p.add_argument("--max_loops", type=int, default=0)
    p.add_argument("--target_score", type=float, default=0)
    p.add_argument("--no_interview", action="store_true")
    return p.parse_args()


def main() -> int:
    cfg = Config()
    log = setup_logger(cfg.logs)
    args = parse_args()

    try:
        ff = FFmpeg(cfg.ffmpeg, cfg.ffprobe)
        ai = AI(cfg)

        # 1. 意図ヒアリング
        intent = collect_intent(args, cfg)

        # 2-10. 解析・分類・選定（ff を渡すことで input_images/ の画像も処理対象になる）
        scenes = analyze_inputs(cfg, ff)
        classify_scenes(scenes, ai, cfg)
        bank = score_and_select(scenes, intent, cfg)
        scenes_by_id = {s.scene_id: s for s in bank}

        # 11-17. 構成・Hook・BGM・字幕・色
        plan = build_story(bank, intent, cfg)
        hooks = generate_hooks(intent, ai, cfg)
        plan.hook_text = hooks[0][0]
        plan.color = params_for_style(intent["style"])
        plan.music = select_music(intent, cfg, ff, scenes=bank)
        if plan.music.path:
            snap_cuts_to_beats(plan, scenes_by_id)
        generate_captions(plan, scenes_by_id, intent, cfg)

        improver = Improver(bank, intent, cfg, ff, hooks)
        target = intent["target_score"]
        max_loops = intent["max_loops"] if intent["auto_improve"] else 1

        # 18-23. レンダリング → 評価 → 改善ループ
        history: list = []
        tried: set = set()
        best = {"total": -1.0}
        plans_log = []

        for loop in range(1, max_loops + 1):
            video = render(plan, scenes_by_id, intent, cfg, ff, f"v{plan.version}")
            evals = evaluate(plan, scenes_by_id, intent, cfg, ai)
            result = consensus(evals, cfg, loop, tried)
            result["video"] = str(video)
            plans_log.append(plan.to_dict())

            if result["total"] > best["total"]:
                best = {**result, "hook_text": plan.hook_text,
                        "plan": copy.deepcopy(plan)}
            log.info("Loop %d/%d: %.1f点 (ベスト %.1f点, 目標 %s点)",
                     loop, max_loops, result["total"], best["total"], target)

            if result["total"] >= target:
                log.info("目標スコア達成 🎉")
                history.append(result)
                break
            if loop == max_loops or not result["actions"]:
                history.append(result)
                break

            applied = improver.apply(plan, result["actions"], loop)
            result["applied_actions"] = applied
            history.append(result)
            # 効果がなかったアクションは以降のループで再提案しない
            for a in applied:
                if not a["changed"]:
                    tried.add(a["action"])
            if not any(a["changed"] for a in applied):
                log.info("適用可能な改善が尽きたためループ終了")
                break

        save_json(cfg.logs / "edit_decisions_history.json", plans_log)

        # 24-27. 最高スコア版をエクスポート・投稿文・レポート
        best_plan = best["plan"]
        best_video = cfg.drafts / f"v{best_plan.version}.mp4"
        if not best_video.exists():
            best_video = cfg.drafts / f"v{plan.version}.mp4"
        outputs = export_final(best_video, intent, cfg, ff)
        post = generate_post(intent, best_plan.hook_text, ai, cfg)
        write_reports(history, best, best_plan, scenes_by_id, intent,
                      post, outputs, cfg)

        # 28-29. 自己成長
        update_skills(history, intent, best, hooks, cfg)

        print("\n" + "=" * 60)
        print(f"✅ 生成完了: 総合 {best['total']}点 ({best.get('grade', '')})")
        print(f"   Hook: 「{best['hook_text']}」")
        print(f"   最終動画: {outputs['main']}")
        for pf in intent["platforms"]:
            if pf in outputs:
                print(f"   {pf}: {outputs[pf]}")
        print(f"   レポート: {cfg.reports}")
        print("=" * 60)
        return 0

    except SystemExit as e:
        print(f"\n⚠ {e}")
        return 2
    except FFmpegError as e:
        log.error("FFmpegエラーで停止: %s", e)
        return 3
    except Exception:
        log.error("予期しないエラー:\n%s", traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
