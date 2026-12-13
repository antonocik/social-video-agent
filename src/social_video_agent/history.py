from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .models import VideoScript
from .platforms.base import PublishResult


class PublishHistory:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "publish_history.jsonl"

    def record(
        self,
        *,
        script: VideoScript,
        video: Path,
        results: list[PublishResult],
        dry_run: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "topic": script.topic,
            "title": script.title,
            "video": str(video),
            "generated_by": script.generated_by,
            "dry_run": dry_run,
            "results": [result.to_dict() for result in results],
            **(extra or {}),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def entries(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        entries = []
        for line in reversed(lines[-max(limit, 1) * 5 :]):
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return entries[-limit:][::-1]
