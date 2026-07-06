"""input_music からムードに合うBGMを選び、サビ位置オフセットとビートを解析する。"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from beat_sync import analyze_music, best_window_offset
from models import MusicPlan

log = logging.getLogger("vtv")

MUSIC_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}

MOOD_KEYWORDS = {
    "emotional": ["emo", "emotional", "sad", "piano", "cinematic", "epic"],
    "chill": ["chill", "lofi", "relax", "calm", "mellow"],
    "fresh": ["fresh", "happy", "summer", "upbeat", "pop", "sunny"],
    "fast": ["fast", "drive", "edm", "energy", "dance", "rock"],
    "energetic": ["edm", "energy", "dance", "beat"],
    "luxury": ["luxury", "jazz", "elegant", "lounge", "classy"],
    "lofi": ["lofi", "chill"],
    "upbeat": ["upbeat", "happy", "pop"],
    "elegant": ["elegant", "jazz", "piano"],
}


def rank_music(intent: dict, cfg) -> list:
    files = sorted(p for p in cfg.input_music.iterdir()
                   if p.suffix.lower() in MUSIC_EXTS)
    if not files:
        return []
    mood_tokens = intent.get("music_mood", "").lower().split()
    keywords: set = set()
    for tok in mood_tokens:
        keywords.update(MOOD_KEYWORDS.get(tok, [tok]))

    def match_score(p: Path) -> int:
        name = p.stem.lower()
        return sum(1 for kw in keywords if kw in name)

    return sorted(files, key=match_score, reverse=True)


def select_music(intent: dict, cfg, ff, candidate_index: int = 0) -> MusicPlan:
    ranked = rank_music(intent, cfg)
    if not ranked:
        log.warning("input_music が空: BGMなしで生成します (無音トラックを付与)")
        return MusicPlan()

    path = ranked[candidate_index % len(ranked)]
    mood_tokens = intent.get("music_mood", "").lower().split()
    keywords: set = set()
    for tok in mood_tokens:
        keywords.update(MOOD_KEYWORDS.get(tok, [tok]))
    mood_match = any(kw in path.stem.lower() for kw in keywords)

    wav = Path(tempfile.gettempdir()) / f"vtv_music_{path.stem}.wav"
    try:
        ff.extract_audio(path, wav, cfg["audio"]["sample_rate"])
        info = analyze_music(str(wav))
        total = ff.duration(path)
        offset = best_window_offset(info["envelope"], info["frame_sec"],
                                    float(intent["duration"]), total)
        beats = info["beats"]
    except Exception as e:
        log.warning("BGM解析でエラー (%s): 先頭から使用します", e)
        offset, beats = 0.0, []

    log.info("BGM選定: %s (offset=%.1fs, mood_match=%s)", path.name, offset, mood_match)
    return MusicPlan(path=str(path), offset=offset,
                     gain_db=cfg["audio"]["music_gain_db"],
                     mood_match=mood_match, beats=beats)
