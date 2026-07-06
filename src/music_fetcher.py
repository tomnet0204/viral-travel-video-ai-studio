"""動画の内容キーワードからJamendo APIで旅行向けBGMを取得してキャッシュする。

APIキー未設定・ネットワーク不可時はローカルファイルへのフォールバックを想定している。
Jamendo利用規約: https://www.jamendo.com/legal/terms-of-service
  - 個人・非商用利用はCC BY-SA 3.0 / CC BY-NC-SA 3.0ライセンスで無料
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import urllib.request
from pathlib import Path
from typing import Optional

log = logging.getLogger("vtv")

JAMENDO_BASE = "https://api.jamendo.com/v3.0/tracks/"

# シーンカテゴリ → Jamendoタグのマッピング
CATEGORY_TO_TAGS: dict[str, list[str]] = {
    "sea":       ["beach", "ocean", "summer", "chill"],
    "sky":       ["cinematic", "atmospheric", "peaceful"],
    "mountain":  ["nature", "adventure", "epic"],
    "nature":    ["nature", "relaxing", "peaceful"],
    "city":      ["urban", "indie", "modern"],
    "street":    ["folk", "indie", "walking"],
    "night":     ["jazz", "lounge", "ambient"],
    "food":      ["happy", "upbeat", "pop"],
    "hotel":     ["luxury", "lounge", "elegant"],
    "transport": ["cinematic", "driving", "road"],
    "scenery":   ["cinematic", "travel", "beautiful"],
    "people":    ["upbeat", "happy", "pop"],
    "other":     ["travel", "cinematic"],
}

MOOD_TO_TAGS: dict[str, list[str]] = {
    "emotional":  ["emotional", "piano", "cinematic"],
    "chill":      ["chill", "lofi", "relax"],
    "fresh":      ["happy", "summer", "upbeat"],
    "fast":       ["energetic", "rock", "driving"],
    "energetic":  ["energetic", "dance", "upbeat"],
    "luxury":     ["jazz", "elegant", "lounge"],
    "lofi":       ["lofi", "chill", "ambient"],
    "upbeat":     ["upbeat", "happy", "pop"],
    "elegant":    ["elegant", "classical", "piano"],
    "cinematic":  ["cinematic", "epic", "film"],
}


def _extract_content_keywords(scenes: list, intent: dict) -> list[str]:
    """シーン分類結果とユーザー意図からJamendo検索キーワードを生成する。"""
    tags: list[str] = []

    # シーン分類の多数決トップ3カテゴリからタグを追加
    if scenes:
        category_counts: dict[str, int] = {}
        for s in scenes:
            cat = getattr(s, "category", "other")
            category_counts[cat] = category_counts.get(cat, 0) + 1
        top_cats = sorted(category_counts, key=lambda c: category_counts[c], reverse=True)[:3]
        for cat in top_cats:
            tags.extend(CATEGORY_TO_TAGS.get(cat, [])[:2])

    # 音楽ムードからタグを追加
    for token in intent.get("music_mood", "").lower().split():
        tags.extend(MOOD_TO_TAGS.get(token, [token])[:2])

    # スタイルからタグを追加
    style_str = " ".join(intent.get("style", [])).lower()
    for key, mood_tags in MOOD_TO_TAGS.items():
        if key in style_str:
            tags.extend(mood_tags[:1])

    # テーマキーワードの英語変換（簡易マッピング）
    theme_map = {
        "沖縄": "okinawa beach", "京都": "traditional calm", "東京": "urban modern",
        "北海道": "nature winter", "温泉": "relaxing spa", "家族": "happy family",
        "カップル": "romantic", "ひとり": "solo indie", "グルメ": "food upbeat",
        "絶景": "cinematic scenery", "海": "ocean", "山": "mountain adventure",
        "街歩き": "walking folk", "ホテル": "luxury lounge", "夜景": "night jazz",
    }
    theme = intent.get("theme", "")
    for ja, en in theme_map.items():
        if ja in theme:
            tags.extend(en.split())

    # 重複除去・最大10タグに絞る
    seen: set[str] = set()
    unique: list[str] = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            unique.append(t)
        if len(unique) >= 10:
            break

    return unique if unique else ["travel", "cinematic"]


def _cache_key(tags: list[str], duration: int) -> str:
    raw = ",".join(sorted(tags)) + f"|d{duration}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


def _load_cache_index(cache_dir: Path) -> dict:
    idx_path = cache_dir / "index.json"
    if idx_path.exists():
        try:
            return json.loads(idx_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_cache_index(cache_dir: Path, index: dict) -> None:
    idx_path = cache_dir / "index.json"
    idx_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


def _jamendo_search(client_id: str, tags: list[str], min_duration: int) -> Optional[dict]:
    """Jamendo APIでトラックを検索し、最初のマッチを返す。"""
    # fuzzytags は空白区切り; durationfilter でBGM長さを絞る
    fuzz = "+".join(tags[:6])
    url = (
        f"{JAMENDO_BASE}?client_id={client_id}"
        f"&fuzzytags={fuzz}"
        f"&audioformat=mp32"
        f"&boost=popularity_week"
        f"&durationbetween={max(min_duration, 30)}_300"
        f"&limit=5"
        f"&format=json"
        f"&include=musicinfo"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VTV/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = data.get("results") or []
        return results[0] if results else None
    except Exception as e:
        log.warning("Jamendo検索失敗 (%s): %s", fuzz, e)
        return None


def _safe_filename(text: str, max_len: int = 40) -> str:
    """APIレスポンス文字列をファイル名として安全な形式に変換する。"""
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in text)
    return safe[:max_len] or "track"


def _download_audio(audio_url: str, dest: Path, cache_dir: Path) -> bool:
    """audio_url からMP3をダウンロードして dest に保存する。

    dest がキャッシュディレクトリの外を指す場合（パストラバーサル対策）は拒否する。
    """
    try:
        dest_resolved = dest.resolve()
        if not str(dest_resolved).startswith(str(cache_dir.resolve())):
            log.warning("不正なダウンロード先を拒否: %s", dest)
            return False
        req = urllib.request.Request(audio_url, headers={"User-Agent": "VTV/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        dest.write_bytes(data)
        return True
    except urllib.error.HTTPError as e:
        log.warning("Jamendo HTTPエラー %s: %s", e.code, dest.name)
    except urllib.error.URLError as e:
        log.warning("Jamendo ダウンロード失敗: %s", e.reason)
    except OSError as e:
        log.warning("ファイル書き込み失敗: %s", e)
    if dest.exists():
        dest.unlink()
    return False


def fetch_music_for_content(
    scenes: list,
    intent: dict,
    cache_dir: Path,
) -> Optional[Path]:
    """
    動画コンテンツとユーザー意図からキーワードを抽出し、Jamendo APIで
    最適なBGMを取得してキャッシュパスを返す。

    Returns:
        取得成功時はMP3ファイルのPath、失敗時はNone（ローカルへのフォールバックを想定）
    """
    client_id = os.getenv("JAMENDO_CLIENT_ID", "").strip()
    if not client_id:
        log.info("JAMENDO_CLIENT_ID 未設定: ローカル input_music/ を使用します")
        return None

    tags = _extract_content_keywords(scenes, intent)
    duration = int(intent.get("duration", 30))
    key = _cache_key(tags, duration)

    cache_dir.mkdir(parents=True, exist_ok=True)
    index = _load_cache_index(cache_dir)

    # キャッシュヒット
    if key in index:
        cached = Path(index[key]["path"])
        if cached.exists():
            log.info("BGMキャッシュ使用: %s (tags=%s)", cached.name, tags[:4])
            return cached
        del index[key]

    log.info("Jamendo BGM検索: tags=%s", tags[:6])
    track = _jamendo_search(client_id, tags, duration)
    if not track:
        # タグを絞って再試行
        fallback_tags = ["travel", "cinematic"] + tags[:2]
        log.info("再試行: tags=%s", fallback_tags)
        time.sleep(0.5)
        track = _jamendo_search(client_id, fallback_tags, duration)
    if not track:
        log.warning("Jamendo: マッチなし → ローカルへフォールバック")
        return None

    audio_url = track.get("audio", "")
    if not audio_url:
        log.warning("Jamendo: audio URLなし → ローカルへフォールバック")
        return None

    track_id = _safe_filename(str(track.get("id", key)), max_len=20)
    artist = track.get("artist_name", "unknown")
    title = track.get("name", "track")
    dest = cache_dir / f"{track_id}_{_safe_filename(title)}.mp3"

    log.info("BGMダウンロード中: %s — %s", artist, title)
    if not _download_audio(audio_url, dest, cache_dir):
        return None

    index[key] = {
        "path": str(dest),
        "tags": tags,
        "track_id": track_id,
        "artist": artist,
        "title": title,
        "jamendo_url": track.get("shareurl", ""),
    }
    _save_cache_index(cache_dir, index)
    log.info("BGM取得成功: %s — %s (cached: %s)", artist, title, dest.name)
    return dest
