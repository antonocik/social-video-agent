from __future__ import annotations

from ..config import Settings
from .base import BasePlatform, PlatformError, PublishResult
from .facebook import FacebookPlatform
from .instagram import InstagramPlatform
from .tiktok import TikTokPlatform
from .youtube import YouTubePlatform

PLATFORM_CLASSES: dict[str, type[BasePlatform]] = {
    "youtube": YouTubePlatform,
    "tiktok": TikTokPlatform,
    "facebook": FacebookPlatform,
    "instagram": InstagramPlatform,
}


def build_platforms(settings: Settings, targets: list[str] | None = None) -> list[BasePlatform]:
    names = targets or list(PLATFORM_CLASSES)
    if "all" in names:
        names = list(PLATFORM_CLASSES)
    platforms: list[BasePlatform] = []
    for name in names:
        key = name.strip().lower()
        if key not in PLATFORM_CLASSES:
            raise PlatformError(
                f"Unknown platform '{name}'. Choose from: {', '.join(PLATFORM_CLASSES)} or all."
            )
        platforms.append(PLATFORM_CLASSES[key](settings))
    return platforms


def parse_targets(raw: str | list[str] | None) -> list[str]:
    if raw is None:
        return list(PLATFORM_CLASSES)
    if isinstance(raw, str):
        items = [item for item in raw.replace(" ", "").split(",") if item]
    else:
        items = list(raw)
    return items or list(PLATFORM_CLASSES)


__all__ = [
    "BasePlatform",
    "PlatformError",
    "PublishResult",
    "build_platforms",
    "parse_targets",
    "PLATFORM_CLASSES",
]
