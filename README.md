# Social Video Agent

Agent yang menulis naskah video pendek, membuat video vertikal lengkap dengan
narasi suara, lalu mengunggahnya otomatis ke **YouTube Shorts, TikTok, Facebook
Reels, dan Instagram Reels**.

Cukup beri satu topik. Agent akan membuat hook, scene, caption, hashtag,
merender video 1080×1920, dan mempublikasikannya.

Pratinjau dashboard: **https://antonocik.github.io/social-video-agent/**

> Halaman itu statis (GitHub Pages). Koneksi akun dan upload berjalan di
> komputer Anda lewat dashboard lokal `sva web`.

```bash
python -m social_video_agent produce --topic "Cara mengatur uang gaji 5 juta"
```

## Fitur

- **Naskah otomatis** — memakai LLM apa pun yang kompatibel dengan OpenAI
  (OpenAI, OpenRouter, Ollama, vLLM). Tanpa API key, agent tetap jalan memakai
  template naskah bawaan.
- **Narasi suara** — text-to-speech Bahasa Indonesia via `edge-tts` (gratis,
  tanpa API key). Jika TTS gagal, scene memakai durasi hening.
- **Video siap unggah** — vertikal 1080×1920, 30 fps, H.264 + AAC, faststart,
  animasi zoom, kartu teks, caption, progress bar, dan musik latar.
- **Upload 4 platform** — YouTube Data API v3, TikTok Content Posting API,
  Facebook Reels, dan Instagram Reels.
- **Koneksi sekali klik** — dashboard `sva web` dengan tombol Hubungkan per
  platform; token OAuth disimpan lokal dan langsung dipakai agent.
- **Aman dicoba** — mode `--dry-run` memvalidasi konfigurasi tanpa mengunggah.
- **Riwayat** — setiap publikasi dicatat di `data/publish_history.jsonl`.
- **Agentic** — mode `agent` memakai tool calling: `generate_script`,
  `render_video`, `publish_video`, `list_recent_publishes`.

## Arsitektur

```
Topik / goal
    │
    ▼
Scriptwriter ──► naskah JSON (hook, scene, caption, hashtag)
    │
    ▼
TTS (edge-tts) ──► audio per scene
    │
    ▼
Renderer (Pillow + ffmpeg) ──► video 1080×1920 + thumbnail
    │
    ▼
Uploader ──► YouTube / TikTok / Facebook / Instagram
    │
    ▼
data/publish_history.jsonl
```

## Prasyarat

- Python 3.10+
- `ffmpeg` dan `ffprobe`
- Font TrueType (DejaVu atau Noto)

```bash
sudo apt-get update
sudo apt-get install -y ffmpeg fonts-dejavu-core
```

## Instalasi

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[llm]"
cp .env.example .env
```

Untuk upload Instagram lewat S3, tambahkan `".[llm,s3]"`.

## Konfigurasi

Semua konfigurasi ada di `.env`.

| Variabel | Wajib | Keterangan |
| --- | --- | --- |
| `LLM_API_KEY` | tidak | Tanpa ini, naskah memakai template bawaan |
| `LLM_BASE_URL` | tidak | Default `https://api.openai.com/v1` |
| `LLM_MODEL` | tidak | Default `gpt-4o-mini` |
| `BRAND_NAME`, `BRAND_HANDLE` | tidak | Tampil di setiap kartu video |
| `BRAND_ACCENT`, `BRAND_ACCENT_2` | tidak | Warna aksen (hex) |
| `TTS_VOICE` | tidak | Default `id-ID-ArdiNeural` |
| `VIDEO_WIDTH`, `VIDEO_HEIGHT`, `VIDEO_FPS` | tidak | Default 1080×1920, 30 fps |
| `OUTPUT_DIR`, `DATA_DIR` | tidak | Default `output/`, `data/` |

Kredensial platform dijelaskan di bagian berikut.

## Mulai cepat

```bash
# 1. Cek environment dan kredensial
python -m social_video_agent doctor

# 2. Latihan tanpa mengunggah
python -m social_video_agent produce --topic "3 kebiasaan pagi yang bikin fokus" --dry-run

# 3. Upload ke platform tertentu
python -m social_video_agent produce \
  --topic "3 kebiasaan pagi yang bikin fokus" \
  --targets youtube,tiktok,instagram

# 4. Jalankan sebagai agent dengan tool calling
python -m social_video_agent agent \
  --goal "Buat video 30 detik soal hemat energi, upload ke TikTok dan Instagram"
```

Hasil render ada di `output/<slug>-<timestamp>/`:

```
final.mp4      video siap unggah
thumbnail.jpg  cover
script.json    naskah lengkap
card_XX.png    kartu tiap scene
```

## Dashboard: hubungkan akun sekali klik

Jalankan dashboard lokal:

```bash
sva web
```

Buka `http://127.0.0.1:8000`. Setiap platform punya tombol **Hubungkan**:

- **YouTube** — login Google, simpan refresh token.
- **TikTok** — OAuth v2 dengan PKCE; access token diperbarui otomatis.
- **Facebook** dan **Instagram** — satu login Meta; Page dan akun Instagram
  Business dideteksi otomatis.
- **Putuskan** menghapus token dari `data/connections.json`.

Token disimpan dengan permission `0600` dan langsung dipakai `sva produce` /
`sva publish` tanpa mengedit `.env`.

### Yang disiapkan sekali

Isi kredensial aplikasi di `.env`:

| Platform | Variabel | Redirect URI |
| --- | --- | --- |
| YouTube | `YT_CLIENT_ID`, `YT_CLIENT_SECRET` | `http://127.0.0.1:8000/callback/youtube` |
| TikTok | `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` | `http://127.0.0.1:8000/callback/tiktok` |
| Facebook | `FB_APP_ID`, `FB_APP_SECRET` | `http://127.0.0.1:8000/callback/facebook` |
| Instagram | `FB_APP_ID`, `FB_APP_SECRET` | `http://127.0.0.1:8000/callback/instagram` |

TikTok dan Meta mewajibkan HTTPS untuk redirect URI. Untuk mencoba lokal,
jalankan dashboard di belakang tunnel HTTPS:

```bash
sva web --base-url https://xxxx.ngrok-free.app
```

Daftarkan `https://xxxx.ngrok-free.app/callback/<platform>` di portal developer
masing-masing. Aplikasi Meta/TikTok yang belum diaudit hanya bisa posting ke
akun tester dengan visibilitas terbatas.

## Setup kredensial

### YouTube (Data API v3)

1. Buat project di [Google Cloud Console](https://console.cloud.google.com/).
2. Aktifkan **YouTube Data API v3**.
3. Isi **OAuth consent screen** (External, tambahkan akun Google kamu sebagai
   test user).
4. Buat **OAuth client ID** dengan tipe **Desktop app**.
5. Simpan Client ID dan Client Secret, lalu jalankan:

```bash
python scripts/youtube_oauth.py --client-id ID --client-secret SECRET
```

6. Salin `YT_REFRESH_TOKEN`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET` ke `.env`.

Catatan:

- Scope yang dipakai hanya `youtube.upload`.
- Kuota default 10.000 unit/hari. Satu upload memakai ~1.600 unit, jadi sekitar
  6 upload per hari.
- Jika OAuth consent masih berstatus *Testing*, refresh token bisa kedaluwarsa
  dalam 7 hari. Publish app atau ulangi langkah 5 secara berkala.
- Video vertikal ≤ 3 menit otomatis dianggap Shorts. Judul diberi `#Shorts`.

### TikTok (Content Posting API)

1. Buat app di [TikTok for Developers](https://developers.tiktok.com/).
2. Tambahkan produk **Login Kit** dan **Content Posting API**.
3. Aktifkan scope `video.publish`, `video.upload`, `user.info.basic`.
4. Daftarkan redirect URI, lalu ambil token:

```bash
python scripts/tiktok_token.py auth-url --redirect-uri https://example.com/callback
# buka URL, setujui, lalu tukar code:
python scripts/tiktok_token.py exchange \
  --code CODE --verifier VERIFIER --redirect-uri https://example.com/callback
```

5. Isi `TIKTOK_ACCESS_TOKEN` di `.env`.

Catatan:

- App yang belum lolos audit hanya bisa posting **private** (`SELF_ONLY`).
  Set `TIKTOK_PRIVACY_LEVEL=SELF_ONLY` sampai app diaudit, lalu ubah ke
  `PUBLIC_TO_EVERYONE`.
- Access token berumur pendek (~24 jam). Perbarui dengan:

```bash
python scripts/tiktok_token.py refresh --refresh-token REFRESH_TOKEN
```

- Upload memakai chunk 10 MB (aturan TikTok: 5–64 MB per chunk).

### Facebook Reels + Instagram Reels (Meta Graph API)

1. Buat app bertipe **Business** di [Meta for Developers](https://developers.facebook.com/).
2. Tambahkan produk **Facebook Login for Business** dan **Instagram Graph API**.
3. Siapkan:
   - Facebook Page (untuk Reels).
   - Akun Instagram **Business/Creator** yang terhubung ke Page tersebut.
4. Minta izin: `pages_manage_posts`, `pages_read_engagement`,
   `instagram_basic`, `instagram_content_publish`.
5. Ambil **Page access token** jangka panjang lewat Graph API Explorer atau
   token debugger, lalu isi:

```env
FB_PAGE_ID=...
FB_PAGE_ACCESS_TOKEN=...
IG_USER_ID=...
# opsional; kalau kosong, IG memakai Page token
IG_ACCESS_TOKEN=...
```

Catatan:

- Instagram **wajib** memakai URL video publik (HTTPS). Pilih salah satu:
  - isi `IG_VIDEO_URL` (URL file yang sudah publik), atau
  - isi konfigurasi S3 agar agent mengunggah sendiri:
    `S3_BUCKET`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`,
    `S3_PUBLIC_BASE_URL` (opsional).
- Batas Instagram: 50 posting per 24 jam.
- Facebook Reels memakai alur `upload_phase=start` → upload ke
  `rupload.facebook.com` → `upload_phase=finish`.
- `GRAPH_API_VERSION` default `v23.0`.

## Perintah CLI

| Perintah | Fungsi |
| --- | --- |
| `doctor` | Cek ffmpeg, font, TTS, LLM, dan kredensial platform |
| `web` | Dashboard tombol Hubungkan untuk YouTube, TikTok, Facebook, Instagram |
| `script --topic ...` | Buat naskah JSON saja |
| `render --script ...` | Render naskah menjadi MP4 |
| `publish --video ... --script ...` | Unggah video yang sudah ada |
| `produce --topic ...` | Naskah + render + upload sekaligus |
| `agent --goal "..."` | Jalankan agent dengan tool calling |
| `history` | Tampilkan riwayat publikasi |

Opsi penting:

- `--targets youtube,tiktok,facebook,instagram` atau `all`
- `--dry-run` — validasi tanpa upload
- `--no-publish` — hanya render
- `--script-file naskah.json` — pakai naskah sendiri
- `--seconds 30` — target durasi
- `--tone "lucu dan santai"` — gaya bahasa
- `--out path.mp4` — lokasi file hasil

Contoh memakai naskah sendiri:

```bash
python -m social_video_agent script --topic "Tips foto produk" --out naskah.json
# edit naskah.json sesuka hati
python -m social_video_agent produce --topic "Tips foto produk" \
  --script-file naskah.json --targets instagram --dry-run
```

## Format naskah

```json
{
  "topic": "Tips foto produk",
  "title": "3 tips foto produk pakai HP",
  "description": "Deskripsi singkat video.",
  "hashtags": ["#fotoproduk", "#tips"],
  "scenes": [
    {
      "headline": "Teks besar di layar",
      "subline": "Pendukung singkat",
      "narration": "Kalimat yang diucapkan narator."
    }
  ],
  "captions": {
    "youtube": "Caption YouTube",
    "tiktok": "Caption TikTok",
    "instagram": "Caption Instagram",
    "facebook": "Caption Facebook"
  }
}
```

Durasi tiap scene dihitung dari panjang audio narasi, minimal 2,5 detik.

## Struktur proyek

```
src/social_video_agent/
├── agent.py          orchestrator + tool calling
├── cli.py            antarmuka perintah
├── config.py         pembacaan .env + token tersimpan
├── connections.py    penyimpanan token lokal
├── oauth.py          alur OAuth YouTube/TikTok/Meta
├── web.py            dashboard tombol Hubungkan
├── models.py         VideoScript / Scene
├── scriptwriter.py   LLM + template fallback
├── history.py        riwayat publikasi
├── video/
│   ├── assets.py     kartu scene (Pillow)
│   ├── ffmpeg.py     utilitas ffmpeg
│   ├── renderer.py   perakitan video
│   └── tts.py        narasi edge-tts
└── platforms/
    ├── youtube.py
    ├── tiktok.py
    ├── facebook.py
    └── instagram.py

.agents/agents/social-video-producer.md   subagent untuk OpenHands
scripts/                                  helper OAuth
```

## Pengujian

```bash
pip install -e ".[dev]"
python -m pytest -q
```

Tes mencakup naskah, aturan chunk TikTok, dry-run semua platform, riwayat, dan
render video sungguhan (dilewati otomatis jika `ffmpeg` tidak ada).

## Troubleshooting

| Gejala | Penyebab / solusi |
| --- | --- |
| `ffmpeg/ffprobe not found` | `sudo apt-get install -y ffmpeg` |
| Video tanpa suara | Jaringan ke edge-tts diblokir; cek log, narasi jatuh ke hening |
| YouTube `quotaExceeded` | Kuota harian habis; tunggu reset atau minta kuota tambahan |
| YouTube `invalid_grant` | Refresh token kedaluwarsa; ulangi `scripts/youtube_oauth.py` |
| TikTok `unaudited_client_can_only_post_to_private_accounts` | App belum diaudit; pakai `SELF_ONLY` |
| TikTok `access_token_invalid` | Access token kedaluwarsa; jalankan `scripts/tiktok_token.py refresh` |
| Instagram `video_url` error | URL video harus publik HTTPS; isi `IG_VIDEO_URL` atau S3 |
| Instagram `Media container ... ERROR` | Video belum selesai diproses atau rasio tidak didukung |
| Facebook `(#100) ... permission` | Token kurang izin atau bukan Page token |
| Teks terpotong di kartu | Perpendek `headline`/`subline` di naskah |

## Batasan

- Video dibuat dari kartu teks + narasi, belum memakai b-roll atau avatar.
- Satu video = satu bahasa (default Indonesia).
- Belum ada penjadwalan otomatis; jalankan lewat cron/automation bila perlu.

## Keamanan

- Jangan commit `.env`; file itu sudah masuk `.gitignore`.
- Token memberi akses posting ke akunmu. Simpan di secret manager untuk
  produksi.
- Mulai dengan `--dry-run` sebelum publikasi massal.
