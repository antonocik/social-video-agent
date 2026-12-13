#!/usr/bin/env python3
"""Get a YouTube Data API v3 refresh token using the installed-app loopback flow.

Usage:
    python scripts/youtube_oauth.py --client-id ID --client-secret SECRET

Create the OAuth client in Google Cloud Console as an "Desktop app" client and
enable "YouTube Data API v3" first. The refresh token is printed at the end.
"""

from __future__ import annotations

import argparse
import http.server
import os
import secrets
import threading
import urllib.parse
import webbrowser

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
PORT = 8765
REDIRECT_URI = f"http://127.0.0.1:{PORT}/oauth2callback"


class _Handler(http.server.BaseHTTPRequestHandler):
    code: str | None = None
    state: str | None = None

    def do_GET(self) -> None:  # noqa: N802
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if query.get("state", [None])[0] != _Handler.state:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"State mismatch")
            return
        _Handler.code = query.get("code", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"<h2>YouTube OAuth selesai. Tutup tab ini.</h2>")

    def log_message(self, *args) -> None:  # silence request logs
        return


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--client-id", default=os.getenv("YT_CLIENT_ID", ""))
    parser.add_argument("--client-secret", default=os.getenv("YT_CLIENT_SECRET", ""))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not args.client_id or not args.client_secret:
        parser.error("--client-id and --client-secret are required (or set YT_CLIENT_ID/YT_CLIENT_SECRET)")

    _Handler.state = secrets.token_urlsafe(16)
    params = {
        "client_id": args.client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": _Handler.state,
    }
    url = AUTH_URL + "?" + urllib.parse.urlencode(params)
    print("Buka URL berikut dan setujui akses:\n")
    print(url + "\n")
    if not args.no_browser:
        webbrowser.open(url)

    server = http.server.HTTPServer(("127.0.0.1", PORT), _Handler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    thread.join(timeout=300)
    server.server_close()

    if not _Handler.code:
        print("Tidak ada kode otorisasi yang diterima (timeout).")
        return 1

    response = requests.post(
        TOKEN_URL,
        data={
            "code": _Handler.code,
            "client_id": args.client_id,
            "client_secret": args.client_secret,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=60,
    )
    if response.status_code >= 400:
        print("Gagal menukar kode:", response.text)
        return 1
    payload = response.json()
    print("\nSimpan nilai ini di .env:\n")
    print(f"YT_REFRESH_TOKEN={payload.get('refresh_token', '')}")
    print(f"YT_CLIENT_ID={args.client_id}")
    print(f"YT_CLIENT_SECRET={args.client_secret}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
