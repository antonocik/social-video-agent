from __future__ import annotations

import logging
import math
import time
from pathlib import Path

from ..config import Settings
from ..models import VideoScript
from .base import BasePlatform, PlatformError, PublishResult, http

log = logging.getLogger(__name__)

INIT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
MAX_SINGLE_CHUNK = 64 * 1024 * 1024
MIN_CHUNK = 5 * 1024 * 1024


def plan_chunks(size: int, chunk_size: int = 10 * 1024 * 1024) -> list[tuple[int, int]]:
    """Return (start, end_exclusive) ranges following TikTok chunk rules."""
    if size <= MAX_SINGLE_CHUNK:
        return [(0, size)]
    chunk_size = max(MIN_CHUNK, min(chunk_size, MAX_SINGLE_CHUNK))
    count = math.ceil(size / chunk_size)
    chunks = []
    for index in range(count):
        start = index * chunk_size
        end = min(size, start + chunk_size)
        chunks.append((start, end))
    return chunks


class TikTokPlatform(BasePlatform):
    name = "tiktok"
    label = "TikTok"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.cfg = settings.tiktok

    def missing_config(self) -> list[str]:
        return [] if self.cfg.access_token else ["TIKTOK_ACCESS_TOKEN"]

    def _access_token(self) -> str:
        cfg = self.cfg
        if cfg.refresh_token and cfg.expires_at and time.time() > cfg.expires_at - 120:
            from ..oauth import refresh_tiktok

            return refresh_tiktok(self.settings)["access_token"]
        return cfg.access_token

    def publish(self, video: Path, script: VideoScript, *, dry_run: bool = False) -> PublishResult:
        if dry_run:
            return self._dry_run(script, video)
        if not self.cfg.access_token:
            raise PlatformError("TikTok is not configured; missing TIKTOK_ACCESS_TOKEN")
        access_token = self._access_token()

        size = video.stat().st_size
        chunks = plan_chunks(size)
        chunk_size = chunks[0][1] - chunks[0][0]
        init = http(
            "POST",
            INIT_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
            },
            json={
                "post_info": {
                    "title": self._caption(script)[:2200],
                    "privacy_level": self.cfg.privacy_level,
                    "disable_duet": False,
                    "disable_comment": False,
                    "disable_stitch": False,
                    "video_cover_timestamp_ms": 1000,
                },
                "source_info": {
                    "source": "FILE_UPLOAD",
                    "video_size": size,
                    "chunk_size": chunk_size,
                    "total_chunk_count": len(chunks),
                },
            },
        )
        data = init.json().get("data", {})
        upload_url = data.get("upload_url")
        publish_id = data.get("publish_id")
        if not upload_url or not publish_id:
            raise PlatformError(f"TikTok init failed: {init.text[:400]}")

        with video.open("rb") as handle:
            for start, end in chunks:
                handle.seek(start)
                payload = handle.read(end - start)
                response = http(
                    "PUT",
                    upload_url,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(len(payload)),
                        "Content-Range": f"bytes {start}-{end - 1}/{size}",
                    },
                    data=payload,
                    timeout=900,
                )
                if response.status_code not in (200, 201, 206):
                    raise PlatformError(f"TikTok chunk upload failed: {response.text[:300]}")

        status = self._wait_for_publish(publish_id)
        return PublishResult(
            platform=self.name,
            ok=status == "PUBLISH_COMPLETE",
            detail=f"publish status: {status} (publish_id: {publish_id}, privacy: {self.cfg.privacy_level})",
            post_id=publish_id,
        )

    def _wait_for_publish(self, publish_id: str, timeout: int = 180) -> str:
        deadline = time.time() + timeout
        status = "PROCESSING_UPLOAD"
        while time.time() < deadline:
            response = http(
                "POST",
                STATUS_URL,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json; charset=UTF-8",
                },
                json={"publish_id": publish_id},
            )
            status = response.json().get("data", {}).get("status", status)
            if status in ("PUBLISH_COMPLETE", "FAILED"):
                return status
            time.sleep(5)
        return status
