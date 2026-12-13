from __future__ import annotations

import http.client
import json
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from social_video_agent import web
from social_video_agent.config import Settings
from social_video_agent.connections import TokenStore

CREDENTIAL_KEYS = (
    "YT_CLIENT_ID",
    "YT_CLIENT_SECRET",
    "YT_REFRESH_TOKEN",
    "TIKTOK_CLIENT_KEY",
    "TIKTOK_CLIENT_SECRET",
    "TIKTOK_ACCESS_TOKEN",
    "FB_APP_ID",
    "FB_APP_SECRET",
    "FB_PAGE_ID",
    "FB_PAGE_ACCESS_TOKEN",
    "IG_USER_ID",
    "IG_ACCESS_TOKEN",
)


@pytest.fixture
def server(tmp_path, monkeypatch):
    running = []

    def start(**env):
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        for key in CREDENTIAL_KEYS:
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        settings = Settings.from_env()
        dashboard = web.Dashboard(settings, port=0)
        httpd = dashboard.build_server()
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        running.append((httpd, thread))
        return dashboard, httpd.server_address[1]

    yield start

    for httpd, thread in running:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def request(port: int, path: str, method: str = "GET"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path)
    response = conn.getresponse()
    body = response.read()
    headers = dict(response.getheaders())
    conn.close()
    return response.status, headers, body


def test_dashboard_page_lists_all_platforms(server):
    _, port = server()
    status, _, body = request(port, "/")
    text = body.decode()

    assert status == 200
    assert "Hubungkan akun media sosial" in text
    for label in ("YouTube", "TikTok", "Facebook Reels", "Instagram Reels"):
        assert label in text
    assert text.count("Belum terhubung") == 4


def test_status_api(server):
    _, port = server()
    status, headers, body = request(port, "/api/status")
    payload = json.loads(body)

    assert status == 200
    assert headers["Content-Type"].startswith("application/json")
    assert payload["total"] == 4
    assert payload["connected"] == 0
    assert [item["name"] for item in payload["platforms"]] == [
        "youtube",
        "tiktok",
        "facebook",
        "instagram",
    ]
    assert payload["platforms"][0]["redirect_uri"].endswith("/callback/youtube")


def test_connect_without_credentials_shows_helpful_error(server):
    _, port = server()
    status, headers, _ = request(port, "/connect/youtube")

    assert status == 302
    location = unquote(headers["Location"])
    assert location.startswith("/?error=")
    assert "YT_CLIENT_ID" in location


def test_connect_redirects_to_google_with_state(server):
    dashboard, port = server(YT_CLIENT_ID="client-1", YT_CLIENT_SECRET="secret-1")
    status, headers, _ = request(port, "/connect/youtube")

    assert status == 302
    location = urlparse(headers["Location"])
    assert location.netloc == "accounts.google.com"
    state = parse_qs(location.query)["state"][0]
    assert state in dashboard.pending


def test_callback_rejects_unknown_state(server):
    _, port = server()
    status, headers, _ = request(port, "/callback/youtube?code=abc&state=unknown")

    assert status == 302
    assert "Sesi OAuth kedaluwarsa" in unquote(headers["Location"])


def test_callback_saves_tokens(server, monkeypatch):
    dashboard, port = server(YT_CLIENT_ID="client-1", YT_CLIENT_SECRET="secret-1")
    dashboard.pending["state-1"] = {"platform": "youtube", "verifier": "", "created": time.time()}
    monkeypatch.setattr(
        web.oauth,
        "exchange_code",
        lambda *args, **kwargs: {"refresh_token": "refresh-1", "account": "Studio"},
    )

    status, headers, _ = request(port, "/callback/youtube?code=abc&state=state-1")

    assert status == 302
    assert headers["Location"] == "/?connected=youtube"
    entry = TokenStore(dashboard.settings.data_dir).get("youtube")
    assert entry["refresh_token"] == "refresh-1"
    assert entry["account"] == "Studio"


def test_disconnect_clears_tokens(server, tmp_path):
    TokenStore(tmp_path).set("tiktok", {"access_token": "abc"})
    _, port = server()

    status, headers, _ = request(port, "/disconnect/tiktok", method="POST")

    assert status == 302
    assert headers["Location"] == "/?disconnected=tiktok"
    assert TokenStore(tmp_path).get("tiktok") == {}


def test_status_reflects_saved_connection(server, tmp_path):
    TokenStore(tmp_path).set("youtube", {"refresh_token": "refresh-1", "account": "Studio"})
    _, port = server(YT_CLIENT_ID="client-1", YT_CLIENT_SECRET="secret-1")
    _, _, body = request(port, "/api/status")
    payload = json.loads(body)

    youtube = payload["platforms"][0]
    assert payload["connected"] == 1
    assert youtube["connected"] is True
    assert youtube["account"] == "Studio"


def test_unknown_platform_returns_404(server):
    _, port = server()
    status, _, _ = request(port, "/connect/myspace")
    assert status == 404
