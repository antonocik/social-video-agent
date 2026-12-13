from __future__ import annotations

import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest

from social_video_agent import oauth
from social_video_agent.config import Settings

CREDENTIAL_KEYS = (
    "YT_CLIENT_ID",
    "YT_CLIENT_SECRET",
    "TIKTOK_CLIENT_KEY",
    "TIKTOK_CLIENT_SECRET",
    "FB_APP_ID",
    "FB_APP_SECRET",
)


def make_settings(monkeypatch, tmp_path, **env) -> Settings:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for key in CREDENTIAL_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings.from_env()


def test_missing_app_credentials(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path)
    assert oauth.missing_app_credentials(settings, "youtube") == ["YT_CLIENT_ID", "YT_CLIENT_SECRET"]
    assert oauth.missing_app_credentials(settings, "tiktok") == [
        "TIKTOK_CLIENT_KEY",
        "TIKTOK_CLIENT_SECRET",
    ]
    assert oauth.missing_app_credentials(settings, "facebook") == ["FB_APP_ID", "FB_APP_SECRET"]
    assert oauth.missing_app_credentials(settings, "instagram") == ["FB_APP_ID", "FB_APP_SECRET"]


def test_youtube_auth_url(monkeypatch, tmp_path):
    settings = make_settings(
        monkeypatch, tmp_path, YT_CLIENT_ID="client-1", YT_CLIENT_SECRET="secret-1"
    )
    url, verifier = oauth.auth_url(
        settings, "youtube", "http://127.0.0.1:8000/callback/youtube", "state-1"
    )
    parsed = urlparse(url)
    query = parse_qs(parsed.query)

    assert parsed.netloc == "accounts.google.com"
    assert query["client_id"] == ["client-1"]
    assert query["redirect_uri"] == ["http://127.0.0.1:8000/callback/youtube"]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert query["state"] == ["state-1"]
    assert verifier == ""


def test_tiktok_auth_url_uses_pkce(monkeypatch, tmp_path):
    settings = make_settings(
        monkeypatch, tmp_path, TIKTOK_CLIENT_KEY="key-1", TIKTOK_CLIENT_SECRET="secret-1"
    )
    url, verifier = oauth.auth_url(
        settings, "tiktok", "https://example.test/callback/tiktok", "state-2"
    )
    query = parse_qs(urlparse(url).query)
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )

    assert query["client_key"] == ["key-1"]
    assert query["code_challenge"] == [expected]
    assert query["code_challenge_method"] == ["S256"]
    assert verifier


def test_meta_auth_url(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path, FB_APP_ID="app-1", FB_APP_SECRET="secret-1")
    url, verifier = oauth.auth_url(
        settings, "instagram", "https://example.test/callback/instagram", "state-3"
    )
    parsed = urlparse(url)
    query = parse_qs(parsed.query)

    assert parsed.netloc == "graph.facebook.com"
    assert parsed.path.endswith("/dialog/oauth")
    assert query["client_id"] == ["app-1"]
    assert "instagram_content_publish" in query["scope"][0]
    assert query["state"] == ["state-3"]
    assert verifier == ""


def test_unknown_platform_raises(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path)
    with pytest.raises(oauth.OAuthError):
        oauth.auth_url(settings, "myspace", "http://localhost/cb", "state")
    with pytest.raises(oauth.OAuthError):
        oauth.exchange_code(settings, "myspace", "code", "http://localhost/cb")
