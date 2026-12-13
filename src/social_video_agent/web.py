from __future__ import annotations

import html
import json
import logging
import secrets
import time
import webbrowser
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from . import oauth
from .config import Settings
from .connections import TokenStore
from .platforms import build_platforms

log = logging.getLogger(__name__)

PLATFORM_META = {
    "youtube": {
        "label": "YouTube",
        "desc": "Upload otomatis sebagai Shorts",
        "color": "#ff3b30",
        "soft": "rgba(255,59,48,.14)",
        "env": "YT_CLIENT_ID, YT_CLIENT_SECRET",
        "docs": "console.cloud.google.com",
    },
    "tiktok": {
        "label": "TikTok",
        "desc": "Posting video vertikal ke TikTok",
        "color": "#25f4ee",
        "soft": "rgba(37,244,238,.12)",
        "env": "TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET",
        "docs": "developers.tiktok.com",
    },
    "facebook": {
        "label": "Facebook Reels",
        "desc": "Reels ke Facebook Page",
        "color": "#4d8dff",
        "soft": "rgba(77,141,255,.14)",
        "env": "FB_APP_ID, FB_APP_SECRET",
        "docs": "developers.facebook.com",
    },
    "instagram": {
        "label": "Instagram Reels",
        "desc": "Reels ke Instagram Business",
        "color": "#f06292",
        "soft": "rgba(240,98,146,.14)",
        "env": "FB_APP_ID, FB_APP_SECRET",
        "docs": "developers.facebook.com",
    },
}

ICONS = {
    "youtube": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="5.5" width="19" height="13" rx="4"/><path d="M10 9.5l5 2.5-5 2.5z"/></svg>',
    "tiktok": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4v9.5a3.5 3.5 0 1 1-3-3.46"/><path d="M14 6.5c.7 1.9 2.2 3.1 4.5 3.3"/></svg>',
    "facebook": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14.5 8.5H17V5.5h-2.5c-2.2 0-4 1.8-4 4v2H8v3h2.5v6h3v-6h2.6l.9-3h-3.5v-2c0-.6.4-1 1-1z"/></svg>',
    "instagram": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="5"/><circle cx="12" cy="12" r="3.4"/><circle cx="17" cy="7" r=".9" fill="currentColor" stroke="none"/></svg>',
}


def _platform_state(settings: Settings, store: TokenStore) -> list[dict]:
    cards = []
    for platform in build_platforms(settings):
        meta = PLATFORM_META[platform.name]
        entry = store.get(platform.name)
        missing = platform.missing_config()
        missing_app = oauth.missing_app_credentials(settings, platform.name)
        account = entry.get("account", "")
        if platform.name == "instagram" and entry.get("ig_username"):
            account = f"@{entry['ig_username']}"
        if not account and entry.get("page_name"):
            account = entry["page_name"]
        cards.append(
            {
                "name": platform.name,
                "label": meta["label"],
                "desc": meta["desc"],
                "color": meta["color"],
                "soft": meta["soft"],
                "env": meta["env"],
                "docs": meta["docs"],
                "connected": platform.is_configured(),
                "missing": missing,
                "missing_app": missing_app,
                "account": account,
                "store_managed": bool(entry),
            }
        )
    return cards


def _card_html(card: dict, redirect_uri: str) -> str:
    name = html.escape(card["name"])
    if card["connected"]:
        pill = '<span class="pill on">Terhubung</span>'
    elif card["store_managed"]:
        pill = '<span class="pill warn">Perlu setup</span>'
    else:
        pill = '<span class="pill off">Belum terhubung</span>'

    account = html.escape(card["account"]) if card["account"] else "Belum ada akun tersimpan"
    button_label = "Hubungkan ulang" if card["store_managed"] else "Hubungkan"

    disconnect = ""
    if card["store_managed"]:
        disconnect = f"""
        <form method="post" action="/disconnect/{name}" class="inline">
          <button class="btn ghost" type="submit">Putuskan</button>
        </form>"""

    missing_note = ""
    if card["missing_app"]:
        missing_note = (
            f'<p class="note">Butuh <code>{html.escape(", ".join(card["missing_app"]))}</code> '
            f'di <code>.env</code> sebelum tombol ini bisa dipakai.</p>'
        )

    return f"""
    <article class="card" style="--brand:{card['color']};--soft:{card['soft']}">
      <div class="card-head">
        <div class="icon">{ICONS[card['name']]}</div>
        <div class="titles">
          <div class="name-row"><h2>{html.escape(card['label'])}</h2>{pill}</div>
          <p>{html.escape(card['desc'])}</p>
        </div>
      </div>
      <div class="account" title="Akun tersimpan">{account}</div>
      <div class="actions">
        <a class="btn primary" href="/connect/{name}">{button_label}</a>
        {disconnect}
      </div>
      {missing_note}
      <details>
        <summary>Detail koneksi</summary>
        <div class="detail">
          <span>Redirect URI</span>
          <div class="copy-row">
            <code>{html.escape(redirect_uri)}</code>
            <button class="copy" type="button" data-copy="{html.escape(redirect_uri)}">Salin</button>
          </div>
          <span>Kredensial aplikasi</span>
          <code>{html.escape(card['env'])}</code>
          <span>Portal developer</span>
          <code>{html.escape(card['docs'])}</code>
        </div>
      </details>
    </article>"""


def render_page(cards: list[dict], base_url: str, flash: dict | None = None) -> str:
    connected = sum(1 for card in cards if card["connected"])
    total = len(cards)
    body = "\n".join(
        _card_html(card, f"{base_url}/callback/{card['name']}") for card in cards
    )
    toast = ""
    if flash:
        kind = "ok" if flash.get("kind") == "ok" else "err"
        toast = f'<div class="toast {kind}">{html.escape(flash.get("text", ""))}</div>'

    return f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hubungkan akun - Social Video Agent</title>
<style>
  :root {{
    color-scheme: dark;
    --bg:#080a10; --panel:#121722; --line:rgba(255,255,255,.09);
    --text:#eef2f8; --muted:#9aa6ba;
  }}
  * {{ box-sizing:border-box; }}
  body {{
    margin:0; min-height:100vh; color:var(--text); font-family:-apple-system,BlinkMacSystemFont,
    "Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif;
    background:
      radial-gradient(900px 500px at 12% -10%, rgba(255,90,60,.16), transparent 60%),
      radial-gradient(800px 500px at 95% 0%, rgba(64,120,255,.14), transparent 55%),
      var(--bg);
  }}
  main {{ max-width:940px; margin:0 auto; padding:56px 22px 72px; }}
  .eyebrow {{
    display:inline-flex; align-items:center; gap:8px; font-size:11px; letter-spacing:.16em;
    text-transform:uppercase; color:#ffb39f; background:rgba(255,90,60,.1);
    border:1px solid rgba(255,90,60,.22); padding:7px 12px; border-radius:999px;
  }}
  .dot {{ width:6px; height:6px; border-radius:50%; background:#ff6a4d; box-shadow:0 0 10px #ff6a4d; }}
  h1 {{ font-size:clamp(28px,4vw,42px); line-height:1.1; margin:18px 0 10px; letter-spacing:-.02em; }}
  .lede {{ margin:0; color:var(--muted); font-size:16px; max-width:620px; line-height:1.6; }}
  .summary {{
    display:flex; align-items:center; gap:10px; margin:26px 0 22px; color:var(--muted);
    font-size:14px;
  }}
  .bar {{ flex:1; height:6px; border-radius:999px; background:rgba(255,255,255,.07); overflow:hidden; }}
  .bar span {{ display:block; height:100%; width:{int(connected / total * 100)}%;
    background:linear-gradient(90deg,#ff6a4d,#ffb13c); }}
  .grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; }}
  @media (max-width:720px) {{ .grid {{ grid-template-columns:1fr; }} }}
  .card {{
    position:relative; background:linear-gradient(160deg,#161c28,#10141d);
    border:1px solid var(--line); border-radius:18px; padding:20px;
    box-shadow:0 18px 40px rgba(0,0,0,.28); overflow:hidden;
  }}
  .card::before {{ content:""; position:absolute; inset:0 0 auto; height:2px;
    background:linear-gradient(90deg,var(--brand),transparent 70%); opacity:.9; }}
  .card-head {{ display:flex; align-items:flex-start; gap:12px; }}
  .icon {{
    width:44px; height:44px; flex:none; border-radius:13px; display:grid; place-items:center;
    background:var(--soft); color:var(--brand); border:1px solid rgba(255,255,255,.07);
  }}
  .icon svg {{ width:23px; height:23px; fill:none; stroke:currentColor; stroke-width:1.7;
    stroke-linecap:round; stroke-linejoin:round; }}
  .titles {{ flex:1; min-width:0; }}
  .name-row {{ display:flex; align-items:center; gap:8px; flex-wrap:wrap; }}
  .titles h2 {{ margin:1px 0 3px; font-size:16px; letter-spacing:-.01em; white-space:nowrap; }}
  .titles p {{ margin:0; color:var(--muted); font-size:12.5px; line-height:1.45; }}
  .pill {{ flex:none; font-size:11px; padding:5px 9px; border-radius:999px; border:1px solid transparent; }}
  .pill.on {{ color:#7ff0ad; background:rgba(46,204,113,.12); border-color:rgba(46,204,113,.28); }}
  .pill.off {{ color:#9aa6ba; background:rgba(255,255,255,.05); border-color:var(--line); }}
  .pill.warn {{ color:#ffcf7a; background:rgba(255,177,60,.12); border-color:rgba(255,177,60,.28); }}
  .account {{ margin:16px 0 4px; font-size:13px; color:#c7d0df; min-height:18px;
    overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
  .actions {{ display:flex; gap:8px; margin-top:14px; }}
  .inline {{ margin:0; }}
  .btn {{
    display:inline-flex; align-items:center; justify-content:center; height:40px; padding:0 16px;
    border-radius:11px; font-size:13.5px; font-weight:600; text-decoration:none; cursor:pointer;
    border:1px solid transparent; transition:transform .12s ease, filter .12s ease;
  }}
  .btn:hover {{ transform:translateY(-1px); filter:brightness(1.08); }}
  .btn.primary {{ flex:1; color:#0a0c10; background:var(--brand); }}
  .btn.ghost {{ color:#d7deea; background:transparent; border-color:var(--line); }}
  .note {{ margin:12px 0 0; font-size:12px; line-height:1.5; color:#ffcf7a; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11.5px;
    color:#c9d4e6; background:rgba(255,255,255,.05); padding:3px 6px; border-radius:6px; }}
  details {{ margin-top:14px; border-top:1px solid var(--line); padding-top:12px; }}
  summary {{ cursor:pointer; font-size:12px; color:var(--muted); }}
  .detail {{ display:grid; gap:6px; margin-top:10px; }}
  .detail > span {{ font-size:11px; color:#7f8ba0; text-transform:uppercase; letter-spacing:.08em; }}
  .copy-row {{ display:flex; gap:8px; align-items:center; }}
  .copy-row code {{ flex:1; overflow:auto; white-space:nowrap; }}
  .copy {{ background:rgba(255,255,255,.06); color:#cfd8e6; border:1px solid var(--line);
    border-radius:7px; font-size:11px; padding:4px 8px; cursor:pointer; }}
  .toast {{
    position:fixed; bottom:24px; left:50%; transform:translateX(-50%); z-index:10;
    padding:11px 16px; border-radius:11px; font-size:13px; max-width:min(560px,90vw);
    border:1px solid var(--line); background:#161c28; box-shadow:0 12px 30px rgba(0,0,0,.4);
  }}
  .toast.ok {{ border-color:rgba(46,204,113,.4); color:#8ff0b7; }}
  .toast.err {{ border-color:rgba(255,90,60,.45); color:#ffb4a4; }}
  footer {{ margin-top:28px; color:#77839a; font-size:12px; line-height:1.6; }}
  footer code {{ font-size:11px; }}
</style>
</head>
<body>
<main>
  <span class="eyebrow"><span class="dot"></span>Social Video Agent</span>
  <h1>Hubungkan akun media sosial</h1>
  <p class="lede">Satu klik untuk memberi izin upload. Token disimpan lokal di
  <code>data/connections.json</code> dan dipakai otomatis oleh agent.</p>
  <div class="summary"><span>{connected} / {total} terhubung</span><div class="bar"><span></span></div></div>
  <section class="grid">{body}</section>
  <footer>
    Dashboard hanya mendengarkan di perangkat ini. Untuk TikTok dan Meta, daftarkan
    <code>{html.escape(base_url)}/callback/&lt;platform&gt;</code> sebagai redirect URI di portal developer.
    Jika memakai tunnel HTTPS, jalankan <code>sva web --base-url https://...</code>.
  </footer>
</main>
{toast}
<script>
document.querySelectorAll('.copy').forEach(function (button) {{
  button.addEventListener('click', function () {{
    navigator.clipboard.writeText(button.dataset.copy).then(function () {{
      button.textContent = 'Tersalin';
      setTimeout(function () {{ button.textContent = 'Salin'; }}, 1200);
    }});
  }});
}});
</script>
</body>
</html>"""


class Dashboard:
    def __init__(
        self,
        settings: Settings,
        host: str = "127.0.0.1",
        port: int = 8000,
        base_url: str = "",
    ):
        self.settings = settings
        self.host = host
        self.port = port
        self._base_url = base_url.rstrip("/")
        self.pending: dict[str, dict] = {}

    @property
    def base_url(self) -> str:
        if self._base_url:
            return self._base_url
        host = "127.0.0.1" if self.host in ("", "0.0.0.0", "::") else self.host
        return f"http://{host}:{self.port}"

    def build_server(self) -> ThreadingHTTPServer:
        httpd = ThreadingHTTPServer((self.host, self.port), partial(_Handler, dashboard=self))
        httpd.daemon_threads = True
        self.port = httpd.server_address[1]
        return httpd

    def prune(self) -> None:
        cutoff = time.time() - 900
        for state, item in list(self.pending.items()):
            if item["created"] < cutoff:
                self.pending.pop(state, None)


class _Handler(BaseHTTPRequestHandler):
    server_version = "SocialVideoAgent/0.1"

    def __init__(self, *args, dashboard: Dashboard, **kwargs):
        self.dashboard = dashboard
        super().__init__(*args, **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        log.debug("%s - %s", self.address_string(), fmt % args)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self._send(status, body, "application/json; charset=utf-8")

    def _html(self, markup: str, status: int = 200) -> None:
        self._send(status, markup.encode(), "text/html; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        path = url.path
        query = parse_qs(url.query)
        self.dashboard.prune()

        if path == "/":
            cards = _platform_state(self.dashboard.settings, TokenStore(self.dashboard.settings.data_dir))
            flash = None
            if query.get("connected"):
                label = PLATFORM_META.get(query["connected"][0], {}).get("label", "Akun")
                flash = {"kind": "ok", "text": f"{label} berhasil terhubung."}
            elif query.get("disconnected"):
                label = PLATFORM_META.get(query["disconnected"][0], {}).get("label", "Akun")
                flash = {"kind": "ok", "text": f"{label} diputuskan."}
            elif query.get("error"):
                flash = {"kind": "err", "text": query["error"][0]}
            self._html(render_page(cards, self.dashboard.base_url, flash))
            return

        if path == "/api/status":
            store = TokenStore(self.dashboard.settings.data_dir)
            cards = _platform_state(self.dashboard.settings, store)
            for card in cards:
                card["redirect_uri"] = f"{self.dashboard.base_url}/callback/{card['name']}"
            self._json(
                {
                    "connected": sum(1 for card in cards if card["connected"]),
                    "total": len(cards),
                    "platforms": cards,
                }
            )
            return

        if path.startswith("/connect/"):
            self._connect(path.rsplit("/", 1)[-1])
            return

        if path.startswith("/callback/"):
            self._callback(path.rsplit("/", 1)[-1], query)
            return

        if path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
            return

        self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path.startswith("/disconnect/"):
            platform = path.rsplit("/", 1)[-1]
            if platform not in PLATFORM_META:
                self._json({"error": "unknown platform"}, 404)
                return
            TokenStore(self.dashboard.settings.data_dir).clear(platform)
            self._redirect(f"/?disconnected={quote(platform)}")
            return
        self._json({"error": "not found"}, 404)

    def _connect(self, platform: str) -> None:
        if platform not in PLATFORM_META:
            self._json({"error": "unknown platform"}, 404)
            return
        missing = oauth.missing_app_credentials(self.dashboard.settings, platform)
        if missing:
            message = f"Lengkapi {', '.join(missing)} di .env lalu jalankan ulang dashboard."
            self._redirect("/?error=" + quote(message))
            return
        state = secrets.token_urlsafe(24)
        url, verifier = oauth.auth_url(
            self.dashboard.settings,
            platform,
            f"{self.dashboard.base_url}/callback/{platform}",
            state,
        )
        self.dashboard.pending[state] = {
            "platform": platform,
            "verifier": verifier,
            "created": time.time(),
        }
        self._redirect(url)

    def _callback(self, platform: str, query: dict[str, list[str]]) -> None:
        if platform not in PLATFORM_META:
            self._json({"error": "unknown platform"}, 404)
            return
        state = (query.get("state") or [""])[0]
        code = (query.get("code") or [""])[0]
        error = (query.get("error_description") or query.get("error") or [""])[0]
        pending = self.dashboard.pending.pop(state, None)
        if error:
            self._redirect("/?error=" + quote(error))
            return
        if not pending or pending["platform"] != platform or not code:
            self._redirect("/?error=" + quote("Sesi OAuth kedaluwarsa. Klik Hubungkan lagi."))
            return
        try:
            values = oauth.exchange_code(
                self.dashboard.settings,
                platform,
                code,
                f"{self.dashboard.base_url}/callback/{platform}",
                pending.get("verifier", ""),
            )
            TokenStore(self.dashboard.settings.data_dir).set(platform, values)
        except oauth.OAuthError as exc:
            self._redirect("/?error=" + quote(str(exc)[:300]))
            return
        except Exception as exc:  # pragma: no cover - network/provider edge cases
            log.exception("OAuth callback failed for %s", platform)
            self._redirect("/?error=" + quote(f"Gagal menghubungkan: {exc}"[:300]))
            return
        self._redirect(f"/?connected={quote(platform)}")


def serve(
    settings: Settings,
    host: str = "127.0.0.1",
    port: int = 8000,
    base_url: str = "",
    open_browser: bool = True,
) -> None:
    dashboard = Dashboard(settings, host=host, port=port, base_url=base_url)
    httpd = dashboard.build_server()
    url = dashboard.base_url
    print(f"Dashboard: {url}")
    print("Tekan Ctrl+C untuk berhenti.")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # pragma: no cover - headless environments
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBerhenti.")
    finally:
        httpd.server_close()
