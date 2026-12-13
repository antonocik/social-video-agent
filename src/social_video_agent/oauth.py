from __future__ import annotations

import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode

import requests

from .config import Settings
from .connections import TokenStore


class OAuthError(RuntimeError):
    """Raised when a provider rejects the OAuth flow."""


YOUTUBE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
YOUTUBE_TOKEN = "https://oauth2.googleapis.com/token"
YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube.upload"

TIKTOK_AUTH = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_TOKEN = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_SCOPES = "user.info.basic,video.publish,video.upload"

GRAPH = "https://graph.facebook.com"
META_SCOPES = (
    "pages_show_list,pages_read_engagement,pages_manage_posts,"
    "instagram_basic,instagram_content_publish"
)

PLATFORM_LABELS = {
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "facebook": "Facebook Reels",
    "instagram": "Instagram Reels",
}


def _json(response: requests.Response) -> dict:
    try:
        payload = response.json()
    except ValueError as exc:
        raise OAuthError(f"Respons tidak valid dari provider (HTTP {response.status_code})") from exc
    if response.status_code >= 400:
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("error_user_msg") or str(error)
        else:
            message = payload.get("error_description") or error or response.text[:300]
        raise OAuthError(f"{message} (HTTP {response.status_code})")
    return payload


def missing_app_credentials(settings: Settings, platform: str) -> list[str]:
    if platform == "youtube":
        pairs = {
            "YT_CLIENT_ID": settings.youtube.client_id,
            "YT_CLIENT_SECRET": settings.youtube.client_secret,
        }
    elif platform == "tiktok":
        pairs = {
            "TIKTOK_CLIENT_KEY": settings.tiktok.client_key,
            "TIKTOK_CLIENT_SECRET": settings.tiktok.client_secret,
        }
    elif platform in ("facebook", "instagram"):
        pairs = {
            "FB_APP_ID": settings.meta.app_id,
            "FB_APP_SECRET": settings.meta.app_secret,
        }
    else:
        raise OAuthError(f"Platform tidak dikenal: {platform}")
    return [key for key, value in pairs.items() if not value]


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def auth_url(settings: Settings, platform: str, redirect_uri: str, state: str) -> tuple[str, str]:
    """Build the provider consent URL. Returns (url, code_verifier)."""
    if platform == "youtube":
        params = {
            "client_id": settings.youtube.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": YOUTUBE_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        return f"{YOUTUBE_AUTH}?{urlencode(params)}", ""

    if platform == "tiktok":
        verifier, challenge = _pkce_pair()
        params = {
            "client_key": settings.tiktok.client_key,
            "response_type": "code",
            "scope": TIKTOK_SCOPES,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{TIKTOK_AUTH}?{urlencode(params)}", verifier

    if platform in ("facebook", "instagram"):
        params = {
            "client_id": settings.meta.app_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": META_SCOPES,
            "state": state,
        }
        return f"{GRAPH}/{settings.meta.graph_version}/dialog/oauth?{urlencode(params)}", ""

    raise OAuthError(f"Platform tidak dikenal: {platform}")


def exchange_code(
    settings: Settings, platform: str, code: str, redirect_uri: str, verifier: str = ""
) -> dict:
    if platform == "youtube":
        return _exchange_youtube(settings, code, redirect_uri)
    if platform == "tiktok":
        return _exchange_tiktok(settings, code, redirect_uri, verifier)
    if platform in ("facebook", "instagram"):
        return _exchange_meta(settings, platform, code, redirect_uri)
    raise OAuthError(f"Platform tidak dikenal: {platform}")


def _exchange_youtube(settings: Settings, code: str, redirect_uri: str) -> dict:
    payload = _json(
        requests.post(
            YOUTUBE_TOKEN,
            data={
                "code": code,
                "client_id": settings.youtube.client_id,
                "client_secret": settings.youtube.client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=30,
        )
    )
    refresh_token = payload.get("refresh_token")
    if not refresh_token:
        raise OAuthError(
            "Google tidak mengirim refresh token. Cabut akses aplikasi di "
            "myaccount.google.com/permissions lalu hubungkan ulang."
        )
    return {
        "refresh_token": refresh_token,
        "account": _youtube_channel(payload.get("access_token", "")),
        "scope": payload.get("scope", ""),
    }


def _youtube_channel(access_token: str) -> str:
    if not access_token:
        return ""
    try:
        payload = _json(
            requests.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=30,
            )
        )
    except OAuthError:
        return ""
    items = payload.get("items") or []
    return items[0].get("snippet", {}).get("title", "") if items else ""


def _exchange_tiktok(settings: Settings, code: str, redirect_uri: str, verifier: str) -> dict:
    payload = _json(
        requests.post(
            TIKTOK_TOKEN,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_key": settings.tiktok.client_key,
                "client_secret": settings.tiktok.client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
            timeout=30,
        )
    )
    access_token = payload.get("access_token")
    if not access_token:
        raise OAuthError(payload.get("error_description") or "TikTok tidak mengirim access token.")
    return {
        "access_token": access_token,
        "refresh_token": payload.get("refresh_token", ""),
        "expires_at": time.time() + int(payload.get("expires_in") or 86400),
        "open_id": payload.get("open_id", ""),
        "scope": payload.get("scope", ""),
        "account": _tiktok_user(access_token),
    }


def _tiktok_user(access_token: str) -> str:
    try:
        payload = _json(
            requests.get(
                "https://open.tiktokapis.com/v2/user/info/",
                params={"fields": "display_name,username"},
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=30,
            )
        )
    except OAuthError:
        return ""
    user = (payload.get("data") or {}).get("user") or {}
    return user.get("display_name") or user.get("username") or ""


def _exchange_meta(settings: Settings, platform: str, code: str, redirect_uri: str) -> dict:
    cfg = settings.meta
    base = f"{GRAPH}/{cfg.graph_version}"
    short = _json(
        requests.get(
            f"{base}/oauth/access_token",
            params={
                "client_id": cfg.app_id,
                "client_secret": cfg.app_secret,
                "redirect_uri": redirect_uri,
                "code": code,
            },
            timeout=30,
        )
    )
    long_lived = _json(
        requests.get(
            f"{base}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": cfg.app_id,
                "client_secret": cfg.app_secret,
                "fb_exchange_token": short.get("access_token", ""),
            },
            timeout=30,
        )
    )
    user_token = long_lived.get("access_token") or short.get("access_token", "")
    expires_in = int(long_lived.get("expires_in") or 0)
    pages = _json(
        requests.get(
            f"{base}/me/accounts",
            params={"fields": "id,name,access_token", "access_token": user_token},
            timeout=30,
        )
    )
    data = pages.get("data") or []
    if not data:
        raise OAuthError("Tidak ada Facebook Page yang bisa dipakai. Buat Page dulu lalu ulangi.")
    page = data[0]
    page_id = page["id"]
    page_token = page["access_token"]
    page_name = page.get("name", "")
    info = _json(
        requests.get(
            f"{base}/{page_id}",
            params={
                "fields": "instagram_business_account{id,username}",
                "access_token": page_token,
            },
            timeout=30,
        )
    )
    ig = info.get("instagram_business_account") or {}
    common = {
        "page_id": page_id,
        "page_name": page_name,
        "expires_at": (time.time() + expires_in) if expires_in else 0,
    }
    if platform == "instagram":
        if not ig.get("id"):
            raise OAuthError(
                "Page ini belum terhubung ke akun Instagram Business/Creator. "
                "Hubungkan lewat pengaturan Page lalu ulangi."
            )
        username = ig.get("username", "")
        return {
            **common,
            "ig_user_id": ig["id"],
            "ig_username": username,
            "access_token": page_token,
            "account": f"@{username}" if username else ig["id"],
        }
    return {**common, "page_token": page_token, "user_token": user_token, "account": page_name}


def refresh_tiktok(settings: Settings) -> dict:
    cfg = settings.tiktok
    if not (cfg.client_key and cfg.client_secret and cfg.refresh_token):
        raise OAuthError("Refresh token TikTok tidak tersedia. Hubungkan ulang akun.")
    payload = _json(
        requests.post(
            TIKTOK_TOKEN,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_key": cfg.client_key,
                "client_secret": cfg.client_secret,
                "grant_type": "refresh_token",
                "refresh_token": cfg.refresh_token,
            },
            timeout=30,
        )
    )
    access_token = payload.get("access_token")
    if not access_token:
        raise OAuthError("TikTok menolak refresh token. Hubungkan ulang akun.")
    values = {
        "access_token": access_token,
        "refresh_token": payload.get("refresh_token") or cfg.refresh_token,
        "expires_at": time.time() + int(payload.get("expires_in") or 86400),
    }
    TokenStore(settings.data_dir).set("tiktok", values)
    return values
