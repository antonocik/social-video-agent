from __future__ import annotations

import logging
from pathlib import Path

from ..config import Settings
from ..models import VideoScript
from .base import BasePlatform, PlatformError, PublishResult, http

log = logging.getLogger(__name__)


class FacebookPlatform(BasePlatform):
    name = "facebook"
    label = "Facebook Reels"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.cfg = settings.meta

    def missing_config(self) -> list[str]:
        missing = []
        if not self.cfg.page_id:
            missing.append("FB_PAGE_ID")
        if not self.cfg.page_token:
            missing.append("FB_PAGE_ACCESS_TOKEN")
        return missing

    @property
    def _graph(self) -> str:
        return f"https://graph.facebook.com/{self.cfg.graph_version}"

    def publish(self, video: Path, script: VideoScript, *, dry_run: bool = False) -> PublishResult:
        if dry_run:
            return self._dry_run(script, video)
        missing = self.missing_config()
        if missing:
            raise PlatformError("Facebook is not configured; missing " + ", ".join(missing))

        start = http(
            "POST",
            f"{self._graph}/{self.cfg.page_id}/video_reels",
            data={
                "upload_phase": "start",
                "access_token": self.cfg.page_token,
            },
        ).json()
        video_id = start.get("video_id")
        upload_url = start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{self.cfg.graph_version}/{video_id}"
        if not video_id:
            raise PlatformError(f"Facebook reel init failed: {start}")

        size = video.stat().st_size
        with video.open("rb") as handle:
            http(
                "POST",
                upload_url,
                headers={
                    "Authorization": f"OAuth {self.cfg.page_token}",
                    "offset": "0",
                    "file_size": str(size),
                    "Content-Type": "application/octet-stream",
                },
                data=handle,
                timeout=1800,
            )

        finish = http(
            "POST",
            f"{self._graph}/{self.cfg.page_id}/video_reels",
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": self._caption(script)[:63000],
                "access_token": self.cfg.page_token,
            },
        ).json()
        if not finish.get("success", True):
            raise PlatformError(f"Facebook reel publish failed: {finish}")
        return PublishResult(
            platform=self.name,
            ok=True,
            detail="reel published",
            post_id=video_id,
            url=f"https://www.facebook.com/reel/{video_id}",
        )
