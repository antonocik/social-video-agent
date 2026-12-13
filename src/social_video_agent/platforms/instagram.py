from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path

from ..config import Settings
from ..models import VideoScript
from .base import BasePlatform, PlatformError, PublishResult, http

log = logging.getLogger(__name__)


class InstagramPlatform(BasePlatform):
    name = "instagram"
    label = "Instagram Reels"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.cfg = settings.meta

    def missing_config(self) -> list[str]:
        missing = []
        if not self.cfg.ig_user_id:
            missing.append("IG_USER_ID")
        if not (self.cfg.ig_token or self.cfg.page_token):
            missing.append("IG_ACCESS_TOKEN")
        return missing

    @property
    def _token(self) -> str:
        return self.cfg.ig_token or self.cfg.page_token

    @property
    def _graph(self) -> str:
        return f"https://graph.facebook.com/{self.cfg.graph_version}"

    def _public_video_url(self, video: Path) -> str:
        if self.settings.ig_video_url:
            return self.settings.ig_video_url
        storage = self.settings.storage
        if not storage.configured:
            raise PlatformError(
                "Instagram requires a public https video URL. Set IG_VIDEO_URL, "
                "or configure S3_BUCKET/S3_ACCESS_KEY_ID/S3_SECRET_ACCESS_KEY "
                "so the agent can upload the file itself."
            )
        try:
            import boto3
        except ImportError as exc:
            raise PlatformError("boto3 is required for automatic S3 upload: pip install '.[s3]'") from exc

        key = f"social-video-agent/{uuid.uuid4().hex}-{video.name}"
        client = boto3.client(
            "s3",
            region_name=storage.region,
            endpoint_url=storage.endpoint_url or None,
            aws_access_key_id=storage.access_key_id,
            aws_secret_access_key=storage.secret_access_key,
        )
        client.upload_file(
            str(video), storage.bucket, key, ExtraArgs={"ContentType": "video/mp4", "ACL": "public-read"}
        )
        if storage.public_base_url:
            return f"{storage.public_base_url.rstrip('/')}/{key}"
        if storage.endpoint_url:
            return f"{storage.endpoint_url.rstrip('/')}/{storage.bucket}/{key}"
        return f"https://{storage.bucket}.s3.{storage.region}.amazonaws.com/{key}"

    def publish(self, video: Path, script: VideoScript, *, dry_run: bool = False) -> PublishResult:
        if dry_run:
            return self._dry_run(script, video)
        missing = self.missing_config()
        if missing:
            raise PlatformError("Instagram is not configured; missing " + ", ".join(missing))

        video_url = self._public_video_url(video)
        container = http(
            "POST",
            f"{self._graph}/{self.cfg.ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": self._caption(script)[:2200],
                "share_to_feed": "true",
                "access_token": self._token,
            },
        ).json()
        creation_id = container.get("id")
        if not creation_id:
            raise PlatformError(f"Instagram container creation failed: {container}")

        status = self._wait_for_container(creation_id)
        if status != "FINISHED":
            raise PlatformError(f"Instagram video processing ended with status {status}")

        published = http(
            "POST",
            f"{self._graph}/{self.cfg.ig_user_id}/media_publish",
            data={"creation_id": creation_id, "access_token": self._token},
        ).json()
        media_id = published.get("id")
        if not media_id:
            raise PlatformError(f"Instagram publish failed: {published}")

        permalink = None
        try:
            permalink = http(
                "GET",
                f"{self._graph}/{media_id}",
                params={"fields": "permalink", "access_token": self._token},
            ).json().get("permalink")
        except PlatformError:
            log.debug("Could not fetch Instagram permalink", exc_info=True)

        return PublishResult(
            platform=self.name,
            ok=True,
            detail=f"reel published (media id: {media_id})",
            post_id=media_id,
            url=permalink,
        )

    def _wait_for_container(self, creation_id: str, timeout: int = 600) -> str:
        deadline = time.time() + timeout
        status = "IN_PROGRESS"
        while time.time() < deadline:
            payload = http(
                "GET",
                f"{self._graph}/{creation_id}",
                params={"fields": "status_code,status", "access_token": self._token},
            ).json()
            status = payload.get("status_code", status)
            if status in ("FINISHED", "ERROR", "EXPIRED"):
                return status
            time.sleep(8)
        return status
