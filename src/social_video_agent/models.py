from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U0000FE0F\U00002B00-\U00002BFF]"
)


def strip_emoji(text: str) -> str:
    return EMOJI_RE.sub("", text).strip()


@dataclass
class Scene:
    headline: str
    narration: str
    subline: str = ""
    duration: float | None = None

    def estimate_seconds(self, words_per_second: float = 2.6) -> float:
        words = max(1, len(self.narration.split()))
        return round(words / words_per_second, 2)


@dataclass
class VideoScript:
    topic: str
    title: str
    description: str
    scenes: list[Scene]
    hashtags: list[str] = field(default_factory=list)
    hook: str = ""
    cta: str = ""
    captions: dict[str, str] = field(default_factory=dict)
    language: str = "id"
    generated_by: str = "template"

    @property
    def total_estimated_seconds(self) -> float:
        return round(sum(s.estimate_seconds() for s in self.scenes), 2)

    def caption_for(self, platform: str) -> str:
        base = self.captions.get(platform) or self.captions.get("default") or self.description
        tags = " ".join(self.hashtags)
        return f"{base}\n\n{tags}".strip() if tags else base

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VideoScript":
        scenes = [
            Scene(**{k: v for k, v in s.items() if k in Scene.__dataclass_fields__})
            for s in data.get("scenes", [])
        ]
        allowed = {k: v for k, v in data.items() if k in cls.__dataclass_fields__ and k != "scenes"}
        return cls(scenes=scenes, **allowed)

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "VideoScript":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def normalize_hashtags(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items = re.split(r"[\s,]+", raw)
    else:
        items = list(raw)
    tags: list[str] = []
    seen: set[str] = set()
    for item in items:
        tag = strip_emoji(str(item)).strip().lstrip("#").replace(" ", "")
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(f"#{tag}")
    return tags[:12]
