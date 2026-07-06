"""config.yaml と .env を読み込み、プロジェクトのパス群を解決する。"""
from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


class Config:
    def __init__(self) -> None:
        load_dotenv(ROOT / ".env")
        with open(ROOT / "config.yaml", encoding="utf-8") as f:
            self.raw: dict = yaml.safe_load(f)

        self.root = ROOT
        self.input_videos = ROOT / "input_videos"
        self.input_images = ROOT / "input_images"
        self.input_music = ROOT / "input_music"
        self.output = ROOT / "output"
        self.drafts = ROOT / "output" / "drafts"
        self.final = ROOT / "output" / "final"
        self.reports = ROOT / "output" / "reports"
        self.thumbnails = ROOT / "output" / "thumbnails"
        self.agent_dir = ROOT / "agent"
        self.knowledge = ROOT / "knowledge"
        self.logs = ROOT / "logs"
        self.fonts = ROOT / "assets" / "fonts"
        self.sfx = ROOT / "assets" / "sfx"

        for p in (self.input_videos, self.input_images, self.input_music, self.drafts,
                  self.final, self.reports, self.thumbnails, self.logs, self.fonts, self.sfx):
            p.mkdir(parents=True, exist_ok=True)

        self.ffmpeg = os.getenv("VTV_FFMPEG") or self.raw.get("ffmpeg", "ffmpeg")
        self.ffprobe = os.getenv("VTV_FFPROBE") or self.raw.get("ffprobe", "ffprobe")
        self.model = os.getenv("VTV_MODEL") or self.raw["ai"]["model"]
        self.api_key = os.getenv("ANTHROPIC_API_KEY", "")

    def __getitem__(self, key: str):
        return self.raw[key]

    def get(self, key: str, default=None):
        return self.raw.get(key, default)
