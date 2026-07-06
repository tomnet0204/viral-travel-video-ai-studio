"""パイプライン全体で共有するデータモデル。"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class SceneMetrics:
    brightness: float = 0.0   # 0-255 平均輝度
    blur: float = 0.0         # Laplacian分散 (高いほどシャープ)
    shake: float = 0.0        # フレーム間差分 0-1 (高いほどブレ/動き)
    quality: float = 0.0      # 総合 0-100


@dataclass
class Scene:
    scene_id: str
    source: str
    start: float
    end: float
    metrics: SceneMetrics = field(default_factory=SceneMetrics)
    category: str = "other"
    tags: list = field(default_factory=list)
    appeal: float = 0.0       # ユーザー意図との適合度 0-100
    keyframe: str = ""
    face_ratio: float = 0.0

    @property
    def duration(self) -> float:
        return self.end - self.start

    def to_dict(self) -> dict:
        d = asdict(self)
        d["duration"] = round(self.duration, 2)
        return d


@dataclass
class Clip:
    scene_id: str
    source: str
    start: float
    end: float
    role: str = "body"

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Caption:
    text: str
    start: float
    end: float
    style: str = "body"  # hook / body / cta


@dataclass
class ColorParams:
    saturation: float = 1.15
    contrast: float = 1.06
    brightness: float = 0.02
    temperature: int = 6500
    boost_level: int = 0


@dataclass
class MusicPlan:
    path: str = ""
    offset: float = 0.0
    gain_db: float = -2.0
    mood_match: bool = False
    beats: list = field(default_factory=list)


@dataclass
class EditPlan:
    clips: list = field(default_factory=list)
    hook_text: str = ""
    captions: list = field(default_factory=list)
    music: MusicPlan = field(default_factory=MusicPlan)
    color: ColorParams = field(default_factory=ColorParams)
    target_duration: float = 30.0
    beat_sync_ratio: float = 0.0
    version: int = 1

    @property
    def duration(self) -> float:
        return sum(c.duration for c in self.clips)

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "target_duration": self.target_duration,
            "actual_duration": round(self.duration, 2),
            "hook_text": self.hook_text,
            "beat_sync_ratio": round(self.beat_sync_ratio, 3),
            "color": asdict(self.color),
            "music": {"path": self.music.path, "offset": round(self.music.offset, 2),
                      "mood_match": self.music.mood_match},
            "clips": [{"scene_id": c.scene_id, "role": c.role,
                       "start": round(c.start, 2), "end": round(c.end, 2),
                       "duration": round(c.duration, 2)} for c in self.clips],
            "captions": [asdict(c) for c in self.captions],
        }
