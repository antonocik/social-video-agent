from __future__ import annotations

import logging
from pathlib import Path

from ..config import Settings
from ..models import VideoScript
from .base import BasePlatform, PlatformError, PublishResult, http

log = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"


class YouTubePlatform(BasePlatform):
    name = "youtube"
    label = "YouTube"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.cfg = settings.youtube

    def missing_config(self) -> list[str]:
        return [
            key
            for key, value in {
                "YT_CLIENT_ID": self.cfg.client_id,
                "YT_CLIENT_SECRET": self.cfg.client_secret,
                "YT_REFRESH_TOKEN": self.cfg.refresh_token,
            }.items()
            if not value
        ]

    def _access_token(self) -> str:
        response = http(
            "POST",
            TOKEN_URL,
            data={
                "client_id": self.cfg.client_id,
                "client_secret": self.cfg.client_secret,
                "refresh_token": self.cfg.refresh_token,
                "grant_type": "refresh_token",
            },
        )
        token = response.json().get("access_token")
        if not token:
            raise PlatformError(f"YouTube token refresh failed: {response.text[:300]}")
        return token

    def publish(self, video: Path, script: VideoScript, *, dry_run: bool = False) -> PublishResult:
        if dry_run:
            return self._dry_run(script, video)
        missing = self.missing_config()
        if missing:
            raise PlatformError("YouTube is not configured; missing " + ", ".join(missing))

        token = self._access_token()
        title = script.title if "#shorts" in script.title.lower() else f"{script.title} #Shorts"
        description = self._caption(script)
        if len(description) > 5000:
            description = description[:4997] + "..."

        body = {
            "snippet": {
                "title": title[:100],
                "description": description,
                "tags": [tag.lstrip("#") for tag in script.hashtags][:15],
                "categoryId": self.cfg.category_id,
            },
            "status": {
                "privacyStatus": self.cfg.privacy_status,
                "selfDeclaredMadeForKids": False,
            },
        }
        size = video.stat().st_size
        init = http(
            "POST",
            UPLOAD_URL,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(size),
                "X-Upload-Content-Type": "video/mp4",
            },
            json=body,
        )
        upload_url = init.headers.get("Location")
        if not upload_url:
            raise PlatformError("YouTube did not return a resumable upload URL")

        with video.open("rb") as handle:
            result = http(
                "PUT",
                upload_url,
                headers={"Content-Type": "video/mp4", "Content-Length": str(size)},
                data=handle,
                timeout=1800,
            )
        payload = result.json()
        video_id = payload.get("id")
        if not video_id:
            raise PlatformError(f"YouTube upload did not return a video id: {result.text[:300]}")
        return PublishResult(
            platform=self.name,
            ok=True,
            detail=f"uploaded as {self.cfg.privacy_status}",
            post_id=video_id,
            url=f"https://youtu.be/{video_id}",
        )
