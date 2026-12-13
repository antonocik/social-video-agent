# AGENTS.md

Panduan kerja untuk agent yang mengembangkan repo ini.

## Ringkasan

`social-video-agent` membuat video pendek vertikal dari sebuah topik (naskah →
TTS → render ffmpeg) dan mengunggahnya ke YouTube, TikTok, Facebook, dan
Instagram. Package ada di `src/social_video_agent`, CLI entry point `sva`.

## Perintah penting

```bash
pip install -e ".[llm,dev]"       # instal dependensi
python -m social_video_agent doctor
python -m social_video_agent web --no-browser   # dashboard tombol Hubungkan
python -m social_video_agent produce --topic "..." --dry-run
python -m pytest -q
```

Butuh `ffmpeg`, `ffprobe`, dan font TrueType. Di Debian:
`sudo apt-get install -y ffmpeg fonts-dejavu-core`.

## Arsitektur

- `agent.py` — `SocialVideoAgent`: pipeline `produce()` dan loop tool calling
  `run()`. Tool: `generate_script`, `render_video`, `publish_video`,
  `list_recent_publishes`.
- `scriptwriter.py` — LLM OpenAI-compatible; fallback `template_script()` supaya
  pipeline tetap jalan tanpa API key.
- `video/renderer.py` — render per scene (zoompan + overlay progress bar),
  concat, lalu mix musik dan `loudnorm`.
- `video/assets.py` — kartu 1080×1920 dengan Pillow. Warna diambil dari
  `BRAND_ACCENT`.
- `platforms/*.py` — satu class per platform, semua mengembalikan
  `PublishResult` dan mendukung `dry_run=True` tanpa network.
- `history.py` — JSONL di `data/publish_history.jsonl`.
- `connections.py` + `oauth.py` — dashboard `sva web` menjalankan OAuth dan
  menyimpan token di `data/connections.json` (0600). `Settings.from_env()`
  menggabungkan token tersimpan dengan `.env`; env selalu menang.
- `web.py` — server `http.server` stdlib, hanya di-import oleh perintah `web`.
  State OAuth disimpan in-memory dan kedaluwarsa setelah 15 menit.

## Konvensi

- Semua platform harus tetap bisa di-`dry_run` tanpa kredensial dan tanpa
  network.
- Kegagalan satu platform tidak boleh menghentikan platform lain
  (`SocialVideoAgent.publish` menangkap exception per platform).
- Jangan menambahkan dependency berat; `openai` dan `boto3` bersifat opsional
  dan di-import lazy.
- Teks yang digambar ke kartu harus melewati `strip_emoji` karena font DejaVu
  tidak punya glyph emoji.
- `Scene.duration` diisi saat render; jangan mengandalkan estimasi di tempat
  lain.

## Jebakan yang sudah ditemukan

- `drawbox` dengan ekspresi `t` gagal (`Position, size or thickness out of
  range` / `Error reinitializing filters`). Progress bar memakai overlay dari
  `lavfi color` yang digeser, bukan `drawbox`.
- `Image.linear_gradient(...).rotate(..., expand=False)` meninggalkan segitiga
  hitam. Gradient dibuat dari blend vertikal + horizontal tanpa rotasi.
- `cards` di renderer berisi `Path`, bukan `PIL.Image`.
- `apad=whole_dur` butuh `atrim` supaya audio tepat sepanjang scene.
- TikTok: file ≤ 64 MB memakai satu chunk; chunk lain minimal 5 MB.
- Instagram butuh URL video publik; jangan asumsikan file lokal bisa dipakai.

## Kredensial

Jangan commit `.env` atau `data/connections.json`. Variabel platform: `YT_*`,
`TIKTOK_*`, `FB_*`, `IG_*`, `S3_*`. Helper OAuth ada di
`scripts/youtube_oauth.py` dan `scripts/tiktok_token.py`, tetapi alur utama
sekarang lewat dashboard `sva web`.
