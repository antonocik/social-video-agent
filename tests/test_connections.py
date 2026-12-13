from __future__ import annotations

import json
import stat

from social_video_agent.config import Settings
from social_video_agent.connections import TokenStore, is_connected


def test_store_roundtrip_and_permissions(tmp_path):
    store = TokenStore(tmp_path)
    store.set("youtube", {"refresh_token": "refresh-1", "account": "Studio"})

    entry = store.get("youtube")
    assert entry["refresh_token"] == "refresh-1"
    assert entry["account"] == "Studio"
    assert store.is_connected("youtube")
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600

    store.clear("youtube")
    assert store.get("youtube") == {}
    assert not store.is_connected("youtube")


def test_store_keeps_connected_at_on_update(tmp_path):
    store = TokenStore(tmp_path)
    first = store.set("tiktok", {"access_token": "a"})
    second = store.set("tiktok", {"access_token": "b"})
    assert second["access_token"] == "b"
    assert second["connected_at"] == first["connected_at"]


def test_store_ignores_corrupt_file(tmp_path):
    (tmp_path / "connections.json").write_text("{not json")
    assert TokenStore(tmp_path).all() == {}


def test_is_connected_detects_any_token():
    assert is_connected({"page_token": "x"})
    assert is_connected({"refresh_token": "x"})
    assert not is_connected({"account": "only-label"})


def test_settings_merge_stored_tokens(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for key in (
        "YT_REFRESH_TOKEN",
        "TIKTOK_ACCESS_TOKEN",
        "TIKTOK_REFRESH_TOKEN",
        "FB_PAGE_ID",
        "FB_PAGE_ACCESS_TOKEN",
        "IG_USER_ID",
        "IG_ACCESS_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)

    store = TokenStore(tmp_path)
    store.set("youtube", {"refresh_token": "yt-refresh", "account": "Channel"})
    store.set(
        "tiktok",
        {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": 123.0},
    )
    store.set("facebook", {"page_id": "page-1", "page_token": "page-token", "account": "Page"})
    store.set("instagram", {"ig_user_id": "ig-1", "access_token": "ig-token", "ig_username": "studio"})

    settings = Settings.from_env()

    assert settings.youtube.refresh_token == "yt-refresh"
    assert settings.tiktok.access_token == "tt-access"
    assert settings.tiktok.refresh_token == "tt-refresh"
    assert settings.tiktok.expires_at == 123.0
    assert settings.meta.page_id == "page-1"
    assert settings.meta.page_token == "page-token"
    assert settings.meta.ig_user_id == "ig-1"
    assert settings.meta.ig_token == "ig-token"


def test_env_wins_over_store(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("YT_REFRESH_TOKEN", "from-env")
    TokenStore(tmp_path).set("youtube", {"refresh_token": "from-store"})
    assert Settings.from_env().youtube.refresh_token == "from-env"


def test_instagram_connection_can_drive_facebook(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("FB_PAGE_ID", raising=False)
    monkeypatch.delenv("FB_PAGE_ACCESS_TOKEN", raising=False)
    TokenStore(tmp_path).set(
        "instagram",
        {"ig_user_id": "ig-1", "access_token": "page-token", "page_id": "page-9"},
    )

    settings = Settings.from_env()
    assert settings.meta.page_id == "page-9"
    assert settings.meta.page_token == "page-token"
