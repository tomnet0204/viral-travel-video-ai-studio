"""最高スコア版をfinalへ保存し、プラットフォーム別バリアントとサムネイルを出力する。"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from utils import load_json

log = logging.getLogger("vtv")


def export_final(best_video: Path, intent: dict, cfg, ff) -> dict:
    rules = load_json(cfg.agent_dir / "platform_rules.json", {})
    outputs = {}

    final_main = cfg.final / "final_video.mp4"
    # copy2はWSL/ネットワークマウントでタイムスタンプ設定に失敗するためcopyfileを使う
    shutil.copyfile(best_video, final_main)
    outputs["main"] = final_main

    for platform in intent["platforms"]:
        r = rules.get(platform, {})
        out = cfg.final / f"final_video_{platform}.mp4"
        ff.run(["-i", best_video,
                "-c:v", "libx264", "-preset", "medium",
                "-crf", r.get("crf", 20),
                "-r", r.get("fps", 30),
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", out], f"{platform}版出力")
        outputs[platform] = out

    thumb = cfg.thumbnails / "final_thumbnail.jpg"
    ff.run(["-ss", "0.5", "-i", final_main, "-frames:v", "1",
            "-q:v", "2", thumb], "サムネイル")
    outputs["thumbnail"] = thumb

    log.info("最終出力: %s", ", ".join(p.name for p in outputs.values()))
    return outputs
