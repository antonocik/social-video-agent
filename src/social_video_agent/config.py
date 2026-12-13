from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from .connections import TokenStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _path(name: str, default: str) -> Path:
    raw = Path(_env(name, default)).expanduser()
    return raw if raw.is_absolute() else (PROJECT_ROOT / raw)


@dataclass(frozen=True)
class LLMSettings:
    api_key: str
    base_url: str
    model: str

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


@dataclass(frozen=True)
class BrandSettings:
    name: str
    handle: str
    accent: str
    accent_2: str


@dataclass(frozen=True)
class VideoSettings:
    width: int
    height: int
    fps: int
    voice: str
    rate: str
    scene_min_seconds: float


@dataclass(frozen=True)
class YouTubeSettings:
    client_id: str
    client_secret: str
    refresh_token: str
    privacy_status: str
    category_id: str

    @property
    def configured(self) -> bool:
        return all([self.client_id, self.client_secret, self.refresh_token])


@dataclass(frozen=True)
class TikTokSettings:
    access_token: str
    privacy_level: str
    client_key: str = ""
    client_secret: str = ""
    refresh_token: str = ""
    expires_at: float = 0.0
    open_id: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.access_token)


@dataclass(frozen=True)
class MetaSettings:
    graph_version: str
    page_id: str
    page_token: str
    ig_user_id: str
    ig_token: str
    app_id: str = ""
    app_secret: str = ""

    @property
    def facebook_configured(self) -> bool:
        return bool(self.page_id and self.page_token)

    @property
    def instagram_configured(self) -> bool:
        return bool(self.ig_user_id and (self.ig_token or self.page_token))


@dataclass(frozen=True)
class StorageSettings:
    bucket: str
    region: str
    endpoint_url: str
    access_key_id: str
    secret_access_key: str
    public_base_url: str

    @property
    def configured(self) -> bool:
        return bool(self.bucket and self.access_key_id and self.secret_access_key)


@dataclass(frozen=True)
class Settings:
    llm: LLMSettings
    brand: BrandSettings
    video: VideoSettings
    youtube: YouTubeSettings
    tiktok: TikTokSettings
    meta: MetaSettings
    storage: StorageSettings
    output_dir: Path
    data_dir: Path
    ig_video_url: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        store = TokenStore(_path("DATA_DIR", "data"))
        yt = store.get("youtube")
        tt = store.get("tiktok")
        fb = store.get("facebook")
        ig = store.get("instagram")
        return cls(
            llm=LLMSettings(
                api_key=_env("LLM_API_KEY"),
                base_url=_env("LLM_BASE_URL", "https://api.openai.com/v1"),
                model=_env("LLM_MODEL", "gpt-4o-mini"),
            ),
            brand=BrandSettings(
                name=_env("BRAND_NAME", "Studio Kreatif"),
                handle=_env("BRAND_HANDLE", "@studiokreatif"),
                accent=_env("BRAND_ACCENT", "#FF5A3C"),
                accent_2=_env("BRAND_ACCENT_2", "#FFB13C"),
            ),
            video=VideoSettings(
                width=_int("VIDEO_WIDTH", 1080),
                height=_int("VIDEO_HEIGHT", 1920),
                fps=_int("VIDEO_FPS", 30),
                voice=_env("TTS_VOICE", "id-ID-ArdiNeural"),
                rate=_env("TTS_RATE", "+6%"),
                scene_min_seconds=_float("SCENE_MIN_SECONDS", 2.5),
            ),
            youtube=YouTubeSettings(
                client_id=_env("YT_CLIENT_ID"),
                client_secret=_env("YT_CLIENT_SECRET"),
                refresh_token=_env("YT_REFRESH_TOKEN") or yt.get("refresh_token", ""),
                privacy_status=_env("YT_PRIVACY_STATUS", "public"),
                category_id=_env("YT_CATEGORY_ID", "22"),
            ),
            tiktok=TikTokSettings(
                access_token=_env("TIKTOK_ACCESS_TOKEN") or tt.get("access_token", ""),
                privacy_level=_env("TIKTOK_PRIVACY_LEVEL", "SELF_ONLY"),
                client_key=_env("TIKTOK_CLIENT_KEY"),
                client_secret=_env("TIKTOK_CLIENT_SECRET"),
                refresh_token=_env("TIKTOK_REFRESH_TOKEN") or tt.get("refresh_token", ""),
                expires_at=float(tt.get("expires_at") or 0),
                open_id=tt.get("open_id", ""),
            ),
            meta=MetaSettings(
                graph_version=_env("GRAPH_API_VERSION", "v23.0"),
                page_id=_env("FB_PAGE_ID") or fb.get("page_id", "") or ig.get("page_id", ""),
                page_token=(
                    _env("FB_PAGE_ACCESS_TOKEN")
                    or fb.get("page_token", "")
                    or ig.get("access_token", "")
                ),
                ig_user_id=_env("IG_USER_ID") or ig.get("ig_user_id", ""),
                ig_token=_env("IG_ACCESS_TOKEN") or ig.get("access_token", ""),
                app_id=_env("FB_APP_ID"),
                app_secret=_env("FB_APP_SECRET"),
            ),
            storage=StorageSettings(
                bucket=_env("S3_BUCKET"),
                region=_env("S3_REGION", "us-east-1"),
                endpoint_url=_env("S3_ENDPOINT_URL"),
                access_key_id=_env("S3_ACCESS_KEY_ID"),
                secret_access_key=_env("S3_SECRET_ACCESS_KEY"),
                public_base_url=_env("S3_PUBLIC_BASE_URL"),
            ),
            output_dir=_path("OUTPUT_DIR", "output"),
            data_dir=_path("DATA_DIR", "data"),
            ig_video_url=_env("IG_VIDEO_URL"),
        )

    def ensure_dirs(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
