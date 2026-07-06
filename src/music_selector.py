"""BGM選定: Jamendo APIでコンテンツキーワード検索 → ローカルファイルへフォールバック。"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from beat_sync import analyze_music, best_window_offset
from models import MusicPlan
from music_fetcher import fetch_music_for_content

log = logging.getLogger("vtv")

MUSIC_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}

MOOD_KEYWORDS = {
    "emotional": ["emo", "emotional", "sad", "piano", "cinematic", "epic"],
    "chill":     ["chill", "lofi", "relax", "calm", "mellow"],
    "fresh":     ["fresh", "happy", "summer", "upbeat", "pop", "sunny"],
    "fast":      ["fast", "drive", "edm", "energy", "dance", "rock"],
    "energetic": ["edm", "energy", "dance", "beat"],
    "luxury":    ["luxury", "jazz", "elegant", "lounge", "classy"],
    "lofi":      ["lofi", "chill"],
    "upbeat":    ["upbeat", "happy", "pop"],
    "elegant":   ["elegant", "jazz", "piano"],
}


def _analyze_plan(path: Path, intent: dict, cfg, ff) -> tuple[float, list]:
    """BGMファイルのオフセットとビートを解析する。失敗時は (0.0, []) を返す。"""
    wav = Path(tempfile.gettempdir()) / f"vtv_music_{path.stem}.wav"
    try:
        ff.extract_audio(path, wav, cfg["audio"]["sample_rate"])
        info = analyze_music(str(wav))
        total = ff.duration(path)
        offset = best_window_offset(
            info["envelope"], info["frame_sec"],
            float(intent["duration"]), total,
        )
        return offset, info["beats"]
    except Exception as e:
        log.warning("BGM解析エラー (%s): 先頭から使用します", e)
        return 0.0, []


def _mood_keywords(intent: dict) -> set[str]:
    """intent の music_mood からムードキーワードセットを返す。"""
    keywords: set[str] = set()
    for tok in intent.get("music_mood", "").lower().split():
        keywords.update(MOOD_KEYWORDS.get(tok, [tok]))
    return keywords


def _rank_local(intent: dict, cfg) -> list[Path]:
    """input_music/ 内のファイルをムードマッチスコアで降順ソートして返す。"""
    if not cfg.input_music.exists():
        return []
    files = sorted(
        p for p in cfg.input_music.iterdir()
        if p.suffix.lower() in MUSIC_EXTS
    )
    if not files:
        return []
    keywords = _mood_keywords(intent)

    def match_score(p: Path) -> int:
        name = p.stem.lower()
        return sum(1 for kw in keywords if kw in name)

    return sorted(files, key=match_score, reverse=True)


def select_music(
    intent: dict,
    cfg,
    ff,
    scenes: list | None = None,
    candidate_index: int = 0,
) -> MusicPlan:
    """
    BGMを選定して MusicPlan を返す。

    優先順位:
      1. Jamendo API（JAMENDO_CLIENT_ID 設定時）— 動画コンテンツに合致したBGMを取得
      2. input_music/ のローカルファイル（ムードキーワードでランク付け）
      3. BGMなし（無音トラック）
    """
    cache_dir = cfg.input_music / "cache"

    # 1. API取得を試みる
    api_path = fetch_music_for_content(scenes or [], intent, cache_dir)

    if api_path:
        offset, beats = _analyze_plan(api_path, intent, cfg, ff)
        log.info("BGM選定 (API): %s (offset=%.1fs)", api_path.name, offset)
        return MusicPlan(
            path=str(api_path), offset=offset,
            gain_db=cfg["audio"]["music_gain_db"],
            mood_match=True, beats=beats,
        )

    # 2. ローカルファイルへフォールバック
    ranked = _rank_local(intent, cfg)
    if not ranked:
        log.warning("input_music が空かつAPI未設定: BGMなし（無音トラック）")
        return MusicPlan()

    path = ranked[candidate_index % len(ranked)]
    mood_match = any(kw in path.stem.lower() for kw in _mood_keywords(intent))

    offset, beats = _analyze_plan(path, intent, cfg, ff)
    log.info("BGM選定 (ローカル): %s (offset=%.1fs, mood_match=%s)",
             path.name, offset, mood_match)
    return MusicPlan(
        path=str(path), offset=offset,
        gain_db=cfg["audio"]["music_gain_db"],
        mood_match=mood_match, beats=beats,
    )
