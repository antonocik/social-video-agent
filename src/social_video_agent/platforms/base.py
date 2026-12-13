from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import requests

from ..config import Settings
from ..models import VideoScript

log = logging.getLogger(__name__)


class PlatformError(RuntimeError):
    """Raised when a platform rejects a publish request."""


@dataclass
class PublishResult:
    platform: str
    ok: bool
    detail: str
    post_id: str | None = None
    url: str | None = None
    dry_run: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def http(
    method: str, url: str, *, retries: int = 3, timeout: int = 180, **kwargs: Any
) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            response = requests.request(method, url, timeout=timeout, **kwargs)
            if response.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            if response.status_code >= 400:
                raise PlatformError(
                    f"{method} {url} -> HTTP {response.status_code}: {response.text[:600]}"
                )
            return response
        except requests.RequestException as exc:
            last_error = exc
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
    raise PlatformError(f"{method} {url} failed: {last_error}")


class BasePlatform:
    name = "base"
    label = "Base"

    def __init__(self, settings: Settings):
        self.settings = settings

    def missing_config(self) -> list[str]:
        raise NotImplementedError

    def is_configured(self) -> bool:
        return not self.missing_config()

    def publish(self, video: Path, script: VideoScript, *, dry_run: bool = False) -> PublishResult:
        raise NotImplementedError

    def _dry_run(self, script: VideoScript, video: Path) -> PublishResult:
        missing = self.missing_config()
        note = "configuration complete" if not missing else "missing: " + ", ".join(missing)
        log.info("[dry-run] %s: %s", self.name, note)
        return PublishResult(
            platform=self.name,
            ok=True,
            detail=f"dry-run, would upload {video.name} ({note})",
            dry_run=True,
        )

    def _caption(self, script: VideoScript) -> str:
        return script.caption_for(self.name)
