"""ASS字幕ファイルの生成とFFmpegでの焼き込み。プラットフォーム安全マージンを考慮する。"""
from __future__ import annotations

import logging
from pathlib import Path

from ffmpeg_utils import ass_filter_path
from utils import load_json

log = logging.getLogger("vtv")


def _ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_ass(plan, intent: dict, cfg, out_path: Path) -> Path:
    sub = cfg["subtitle"]
    font = sub["font_name"]
    # プロジェクトにフォントファイルがあればそれを優先 (ファミリー名はファイル名から推定)
    custom_fonts = list(cfg.fonts.glob("*.ttf")) + list(cfg.fonts.glob("*.otf"))
    if custom_fonts:
        font = custom_fonts[0].stem

    platform = (intent.get("platforms") or ["tiktok"])[0]
    rules = load_json(cfg.agent_dir / "platform_rules.json", {})
    margin_v = rules.get(platform, {}).get("caption_margin_v", 300)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {cfg['video']['width']}
PlayResY: {cfg['video']['height']}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,{font},{sub['hook_size']},&H00FFFFFF,&H00FFFFFF,&H00181818,&H7F000000,-1,0,0,0,100,100,0,0,1,7,2,5,60,60,0,1
Style: Body,{font},{sub['body_size']},&H00FFFFFF,&H00FFFFFF,&H00181818,&H7F000000,-1,0,0,0,100,100,0,0,1,5,2,2,60,60,{margin_v},1
Style: CTA,{font},{sub['cta_size']},&H00FFFFFF,&H00FFFFFF,&H00181818,&H7F000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,{margin_v + 60},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    style_map = {"hook": "Hook", "body": "Body", "cta": "CTA"}
    lines = []
    for c in plan.captions:
        style = style_map.get(c.style, "Body")
        text = c.text.replace("\n", "\\N")
        lines.append(f"Dialogue: 0,{_ass_time(c.start)},{_ass_time(c.end)},"
                     f"{style},,0,0,0,,{{\\fad(120,150)}}{text}")

    out_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def burn_subtitles(video_in: Path, ass_path: Path, video_out: Path, cfg, ff) -> Path:
    vf = f"ass='{ass_filter_path(ass_path)}'"
    custom_fonts = list(cfg.fonts.glob("*.ttf")) + list(cfg.fonts.glob("*.otf"))
    if custom_fonts:
        vf += f":fontsdir='{ass_filter_path(cfg.fonts)}'"
    ff.run(["-i", video_in, "-vf", vf, "-c:a", "copy",
            "-c:v", "libx264", "-preset", cfg["video"]["preset"],
            "-crf", cfg["video"]["crf"], "-pix_fmt", "yuv420p", video_out],
           "字幕焼き込み")
    return video_out
