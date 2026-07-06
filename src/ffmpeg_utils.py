"""FFmpeg/ffprobe の安全なラッパー。

- コマンドは常にリスト引数で構築する (shell=False, インジェクション不能)
- 失敗時は stderr 末尾をログへ出して例外を投げる
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger("vtv")


class FFmpegError(RuntimeError):
    pass


class FFmpeg:
    def __init__(self, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> None:
        self.ffmpeg = self._resolve(ffmpeg)
        self.ffprobe = self._resolve(ffprobe)
        self._filters: set | None = None

    @staticmethod
    def _resolve(binary: str) -> str:
        found = shutil.which(binary)
        if found:
            return found
        # winget (Gyan.FFmpeg) の標準的な配置場所を探す
        import os
        links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links"
        cand = links / f"{Path(binary).stem}.exe"
        if cand.exists():
            return str(cand)
        pkg_root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        if pkg_root.exists():
            hits = list(pkg_root.glob(f"Gyan.FFmpeg*/**/bin/{Path(binary).stem}.exe"))
            if hits:
                return str(hits[0])
        return binary  # 実行時にエラーで気付ける

    def run(self, args: list, desc: str = "") -> None:
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)]
        log.debug("ffmpeg %s: %s", desc, " ".join(cmd))
        res = subprocess.run(cmd, capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        if res.returncode != 0:
            tail = (res.stderr or "")[-2000:]
            log.error("FFmpeg失敗 (%s): %s", desc, tail)
            raise FFmpegError(f"{desc}: {tail}")

    def probe(self, path: str | Path) -> dict:
        cmd = [self.ffprobe, "-v", "quiet", "-print_format", "json",
               "-show_format", "-show_streams", str(path)]
        res = subprocess.run(cmd, capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        if res.returncode != 0:
            raise FFmpegError(f"ffprobe失敗: {path}")
        return json.loads(res.stdout or "{}")

    def duration(self, path: str | Path) -> float:
        info = self.probe(path)
        return float(info.get("format", {}).get("duration", 0.0))

    def extract_audio(self, src: str | Path, out_wav: str | Path,
                      sr: int = 22050) -> None:
        self.run(["-i", src, "-vn", "-ac", "1", "-ar", sr,
                  "-c:a", "pcm_s16le", out_wav], "音声抽出")

    def has_filter(self, name: str) -> bool:
        if self._filters is None:
            res = subprocess.run([self.ffmpeg, "-hide_banner", "-filters"],
                                 capture_output=True, text=True,
                                 encoding="utf-8", errors="replace")
            self._filters = {ln.split()[1] for ln in res.stdout.splitlines()
                             if len(ln.split()) > 2 and not ln.startswith(" Filters")}
        return name in self._filters


def ass_filter_path(p: str | Path) -> str:
    """subtitles/assフィルタ用にWindowsパスをエスケープする。"""
    s = str(Path(p).resolve()).replace("\\", "/")
    return s.replace(":", "\\:")
