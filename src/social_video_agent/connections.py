from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

PLATFORMS = ("youtube", "tiktok", "facebook", "instagram")
TOKEN_KEYS = ("access_token", "refresh_token", "page_token")


def is_connected(entry: dict[str, Any]) -> bool:
    return any(bool(entry.get(key)) for key in TOKEN_KEYS)


class TokenStore:
    """Local token store written by the dashboard OAuth flow."""

    def __init__(self, data_dir: Path | str):
        self.path = Path(data_dir) / "connections.json"

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def get(self, platform: str) -> dict[str, Any]:
        entry = self._read().get(platform, {})
        return entry if isinstance(entry, dict) else {}

    def set(self, platform: str, values: dict[str, Any]) -> dict[str, Any]:
        data = self._read()
        now = int(time.time())
        entry = {**data.get(platform, {}), **values}
        entry.setdefault("connected_at", now)
        entry["updated_at"] = now
        data[platform] = entry
        self._write(data)
        return entry

    def clear(self, platform: str) -> None:
        data = self._read()
        if data.pop(platform, None) is not None:
            self._write(data)

    def all(self) -> dict[str, dict[str, Any]]:
        return self._read()

    def is_connected(self, platform: str) -> bool:
        return is_connected(self.get(platform))
