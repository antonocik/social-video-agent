#!/usr/bin/env python3
"""TikTok OAuth helper for the Content Posting API.

Examples:
    python scripts/tiktok_token.py auth-url --redirect-uri https://example.com/callback
    python scripts/tiktok_token.py exchange --code CODE --verifier VERIFIER \
        --redirect-uri https://example.com/callback
    python scripts/tiktok_token.py refresh --refresh-token REFRESH_TOKEN

Client key/secret can also come from TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import secrets
import urllib.parse

import requests

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
SCOPES = "user.info.basic,video.publish,video.upload"


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def _creds(args: argparse.Namespace) -> tuple[str, str]:
    key = args.client_key or os.getenv("TIKTOK_CLIENT_KEY", "")
    secret = args.client_secret or os.getenv("TIKTOK_CLIENT_SECRET", "")
    if not key:
        raise SystemExit("--client-key (atau TIKTOK_CLIENT_KEY) wajib diisi")
    return key, secret


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    auth = sub.add_parser("auth-url", help="Cetak URL otorisasi (PKCE)")
    auth.add_argument("--client-key")
    auth.add_argument("--redirect-uri", required=True)

    exchange = sub.add_parser("exchange", help="Tukar authorization code menjadi token")
    exchange.add_argument("--client-key")
    exchange.add_argument("--client-secret")
    exchange.add_argument("--code", required=True)
    exchange.add_argument("--verifier", required=True)
    exchange.add_argument("--redirect-uri", required=True)

    refresh = sub.add_parser("refresh", help="Perbarui access token")
    refresh.add_argument("--client-key")
    refresh.add_argument("--client-secret")
    refresh.add_argument("--refresh-token", required=True)

    args = parser.parse_args()
    key, secret = _creds(args)

    if args.command == "auth-url":
        verifier, challenge = _pkce_pair()
        params = {
            "client_key": key,
            "response_type": "code",
            "scope": SCOPES,
            "redirect_uri": args.redirect_uri,
            "state": secrets.token_urlsafe(12),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        print(AUTH_URL + "?" + urllib.parse.urlencode(params))
        print("\nSimpan code_verifier ini untuk langkah exchange:\n" + verifier)
        return 0

    if args.command == "exchange":
        response = requests.post(
            TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_key": key,
                "client_secret": secret,
                "code": args.code,
                "grant_type": "authorization_code",
                "redirect_uri": args.redirect_uri,
                "code_verifier": args.verifier,
            },
            timeout=60,
        )
    else:
        response = requests.post(
            TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_key": key,
                "client_secret": secret,
                "grant_type": "refresh_token",
                "refresh_token": args.refresh_token,
            },
            timeout=60,
        )

    if response.status_code >= 400:
        print("Gagal:", response.text)
        return 1
    payload = response.json()
    print(f"TIKTOK_ACCESS_TOKEN={payload.get('access_token', '')}")
    print(f"TIKTOK_REFRESH_TOKEN={payload.get('refresh_token', '')}")
    print(f"expires_in={payload.get('expires_in')} scope={payload.get('scope')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
