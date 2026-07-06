"""EditPlan を実際の動画にレンダリングする。カット→クロップ→色補正→結合→BGM→字幕。"""
from __future__ import annotations

import logging
from pathlib import Path

from color_engine import color_filter
from crop_engine import crop_filter
from ffmpeg_utils import FFmpeg
from subtitle_renderer import build_ass, burn_subtitles

log = logging.getLogger("vtv")


def _source_dims(ff: FFmpeg, path: str, cache: dict) -> tuple:
    if path not in cache:
        info = ff.probe(path)
        vstream = next((s for s in info.get("streams", [])
                        if s.get("codec_type") == "video"), {})
        w, h = int(vstream.get("width", 1920)), int(vstream.get("height", 1080))
        rotate = int(vstream.get("side_data_list", [{}])[0].get("rotation", 0)
                     if vstream.get("side_data_list") else 0)
        if abs(rotate) in (90, 270):
            w, h = h, w
        cache[path] = (w, h)
    return cache[path]


def render(plan, scenes_by_id: dict, intent: dict, cfg, ff: FFmpeg, tag: str) -> Path:
    """plan をレンダリングして動画パスを返す。"""
    v = cfg["video"]
    clip_dir = cfg.drafts / "clips"
    clip_dir.mkdir(parents=True, exist_ok=True)
    dims_cache: dict = {}
    cfilter = color_filter(plan.color, ff)
    face_priority = intent.get("face_priority", "low")

    clip_paths = []
    for i, clip in enumerate(plan.clips):
        w, h = _source_dims(ff, clip.source, dims_cache)
        scene = scenes_by_id.get(clip.scene_id)
        keyframe = scene.keyframe if scene else ""
        vf = (crop_filter(w, h, v["width"], v["height"], keyframe, face_priority)
              + f",fps={v['fps']}," + cfilter + ",format=yuv420p")
        out = clip_dir / f"{tag}_{i:02d}.mp4"
        ff.run(["-ss", f"{clip.start:.2f}", "-t", f"{clip.duration:.2f}",
                "-i", clip.source, "-vf", vf, "-an",
                "-c:v", "libx264", "-preset", v["preset"], "-crf", v["crf"],
                out], f"クリップ{i}")
        clip_paths.append(out)

    concat_list = clip_dir / f"{tag}_list.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
        encoding="utf-8")
    video_only = cfg.drafts / f"{tag}_video.mp4"
    ff.run(["-f", "concat", "-safe", "0", "-i", concat_list,
            "-c", "copy", video_only], "結合")

    with_audio = cfg.drafts / f"{tag}_audio.mp4"
    dur = plan.duration
    if plan.music.path:
        afilters = ["afade=t=in:st=0:d=0.6",
                    f"afade=t=out:st={max(0.0, dur - 1.2):.2f}:d=1.2"]
        if ff.has_filter("loudnorm"):
            afilters.append("loudnorm=I=-14:TP=-1.0:LRA=11")
        else:
            afilters.append(f"volume={plan.music.gain_db}dB")
        ff.run(["-i", video_only,
                "-ss", f"{plan.music.offset:.2f}", "-t", f"{dur:.2f}",
                "-i", plan.music.path,
                "-filter_complex", f"[1:a]{','.join(afilters)}[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", with_audio], "BGM合成")
    else:
        ff.run(["-i", video_only, "-f", "lavfi", "-t", f"{dur:.2f}",
                "-i", "anullsrc=r=44100:cl=stereo",
                "-map", "0:v", "-map", "1:a",
                "-c:v", "copy", "-c:a", "aac", "-shortest", with_audio],
               "無音トラック付与")

    final = cfg.drafts / f"{tag}.mp4"
    if plan.captions:
        ass_path = cfg.drafts / f"{tag}.ass"
        build_ass(plan, intent, cfg, ass_path)
        burn_subtitles(with_audio, ass_path, final, cfg, ff)
    else:
        with_audio.replace(final)

    log.info("レンダリング完了: %s (%.1fs, %d cuts)", final.name, dur, len(plan.clips))
    return final
