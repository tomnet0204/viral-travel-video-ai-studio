"""BGMのビート検出とカット同期。numpyのみで動作 (librosa不要)。"""
from __future__ import annotations

import logging
import wave
from pathlib import Path

import numpy as np

log = logging.getLogger("vtv")

HOP = 512
FRAME = 1024


def _load_wav(path: str) -> tuple:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        raw = w.readframes(n)
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return data, sr


def _energy_envelope(data: np.ndarray) -> np.ndarray:
    n_frames = max(1, (len(data) - FRAME) // HOP)
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(n_frames)[:, None]
    rms = np.sqrt(np.mean(data[idx] ** 2, axis=1))
    onset = np.maximum(0, np.diff(rms, prepend=rms[0]))
    if onset.max() > 0:
        onset = onset / onset.max()
    return onset


def analyze_music(wav_path: str) -> dict:
    """{'beats': [sec,...], 'tempo': bpm, 'envelope': ndarray, 'frame_sec': float}"""
    try:
        data, sr = _load_wav(wav_path)
    except (wave.Error, OSError) as e:
        log.warning("BGM解析失敗: %s", e)
        return {"beats": [], "tempo": 0.0, "envelope": np.zeros(1), "frame_sec": 0.023}

    env = _energy_envelope(data)
    frame_sec = HOP / sr

    # 自己相関でテンポ推定 (60-180 BPM)
    ac = np.correlate(env, env, mode="full")[len(env):]
    min_lag = int(60 / 180 / frame_sec)
    max_lag = min(int(60 / 60 / frame_sec), len(ac) - 1)
    if max_lag <= min_lag:
        return {"beats": [], "tempo": 0.0, "envelope": env, "frame_sec": frame_sec}
    lag = min_lag + int(np.argmax(ac[min_lag:max_lag]))
    tempo = 60.0 / (lag * frame_sec)

    # 最初の強オンセットを位相の起点にビートグリッドを敷く
    thresh = env.mean() + 1.0 * env.std()
    strong = np.nonzero(env > thresh)[0]
    phase = int(strong[0]) if len(strong) else 0
    beats = [round(f * frame_sec, 3)
             for f in range(phase, len(env), lag)]
    log.info("ビート解析: tempo=%.1f BPM, beats=%d", tempo, len(beats))
    return {"beats": beats, "tempo": round(tempo, 1),
            "envelope": env, "frame_sec": frame_sec}


def best_window_offset(env: np.ndarray, frame_sec: float,
                       window_sec: float, total_sec: float) -> float:
    """エネルギーが最大の区間 (サビ想定) の開始秒を返す。"""
    win = max(1, int(window_sec / frame_sec))
    if len(env) <= win:
        return 0.0
    cumsum = np.cumsum(env)
    sums = cumsum[win:] - cumsum[:-win]
    offset = float(np.argmax(sums)) * frame_sec
    return round(min(offset, max(0.0, total_sec - window_sec)), 2)


def snap_cuts_to_beats(plan, scenes_by_id: dict, tolerance_ratio: float = 0.4) -> float:
    """カット境界を最寄りビートへスナップし、同期率 (0-1) を返す。"""
    beats = plan.music.beats
    if len(beats) < 4 or not plan.clips:
        plan.beat_sync_ratio = 0.0
        return 0.0
    beats_arr = np.array(beats) - plan.music.offset
    beats_arr = beats_arr[(beats_arr > 0.3)]
    if len(beats_arr) < 2:
        plan.beat_sync_ratio = 0.0
        return 0.0
    interval = float(np.median(np.diff(beats_arr)))
    tol = tolerance_ratio * interval

    synced = 0
    t = 0.0
    for clip in plan.clips[:-1]:
        boundary = t + clip.duration
        nearest = float(beats_arr[np.argmin(np.abs(beats_arr - boundary))])
        diff = nearest - boundary
        scene = scenes_by_id.get(clip.scene_id)
        if abs(diff) <= tol and scene:
            new_end = clip.end + diff
            if scene.start + 0.5 <= new_end <= scene.end and new_end - clip.start >= 0.6:
                clip.end = round(new_end, 2)
                synced += 1
        elif abs(diff) <= 0.12:
            synced += 1  # 既にビート上
        t += clip.duration

    ratio = synced / max(1, len(plan.clips) - 1)
    plan.beat_sync_ratio = round(ratio, 3)
    log.info("ビート同期: %d/%d cuts (%.0f%%)", synced, len(plan.clips) - 1, ratio * 100)
    return ratio
