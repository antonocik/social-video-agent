from __future__ import annotations

import logging
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..models import VideoScript
from .assets import hex_to_rgb, make_background, render_card
from .ffmpeg import FFMPEG, probe_duration, require_ffmpeg, run
from .tts import synthesize_scenes

log = logging.getLogger(__name__)


@dataclass
class RenderResult:
    video: Path
    thumbnail: Path
    duration: float
    work_dir: Path
    script: VideoScript
    narration_used: bool


def slugify(text: str, limit: int = 40) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return (slug or "video")[:limit].strip("-")


def _scene_segment(
    card: Path, audio: Path, duration: float, start: float, total: float,
    out: Path, settings: Settings,
) -> Path:
    v = settings.video
    accent = "0x" + "".join(f"{c:02X}" for c in hex_to_rgb(settings.brand.accent))
    fade_out = max(0.0, duration - 0.3)
    zoom = f"scale={int(v.width * 1.1)}:{int(v.height * 1.1)}:flags=lanczos"
    bar = f"color=c={accent}@0.92:s={v.width}x12:r={v.fps}"
    filters = (
        f"[2:v]format=rgba[bar];"
        f"[0:v]{zoom},"
        "zoompan=z='min(zoom+0.0007,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d=1:s={v.width}x{v.height}:fps={v.fps},"
        f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out:.3f}:d=0.30[v0];"
        f"[v0][bar]overlay=x='-w+W*({start:.3f}+t)/{total:.3f}':y=H-12:format=auto,"
        "format=yuv420p[v];"
        f"[1:a]apad=whole_dur={duration:.3f},atrim=0:{duration:.3f},"
        "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a]"
    )
    run(
        [
            FFMPEG, "-y", "-loop", "1", "-framerate", str(v.fps), "-i", str(card),
            "-i", str(audio), "-f", "lavfi", "-i", bar, "-t", f"{duration:.3f}",
            "-filter_complex", filters, "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-profile:v", "high", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart", str(out),
        ],
        timeout=300,
    )
    return out


def _music_bed(total: float, out: Path) -> Path:
    fade_start = max(0.0, total - 2.0)
    source = (
        "aevalsrc=0.05*sin(2*PI*196*t)+0.045*sin(2*PI*246.94*t)"
        "+0.04*sin(2*PI*293.66*t)+0.02*sin(2*PI*392*t):s=44100"
    )
    run(
        [
            FFMPEG, "-y", "-f", "lavfi", "-i", f"{source}:d={total:.3f}",
            "-af", f"tremolo=f=0.12:d=0.25,lowpass=f=1000,volume=0.7,"
                   f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_start:.3f}:d=2,"
                   "aformat=channel_layouts=stereo",
            "-c:a", "pcm_s16le", "-ar", "44100", str(out),
        ],
        timeout=120,
    )
    return out


def render_video(
    script: VideoScript,
    settings: Settings,
    *,
    out_path: Path | None = None,
    work_dir: Path | None = None,
    progress=print,
) -> RenderResult:
    require_ffmpeg()
    settings.ensure_dirs()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    work_dir = work_dir or settings.output_dir / f"{slugify(script.topic)}-{stamp}"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_path or work_dir / "final.mp4"

    progress(f"[1/6] Narrating {len(script.scenes)} scenes (voice: {settings.video.voice})")
    narration = synthesize_scenes(script.scenes, settings.video.voice, settings.video.rate, work_dir / "audio")
    used_tts = all(item.used_tts for item in narration)
    if not used_tts:
        log.warning("Some scenes have no narration audio; using timed silence.")

    durations = []
    for scene, audio in zip(script.scenes, narration):
        duration = max(settings.video.scene_min_seconds, audio.duration + 0.45)
        scene.duration = round(duration, 2)
        durations.append(scene.duration)
    total = round(sum(durations), 2)
    if total < 6:
        raise ValueError("Script is too short to render a meaningful video (add more scenes).")

    progress(f"[2/6] Drawing scene cards ({settings.video.width}x{settings.video.height})")
    cards: list[Path] = []
    for index, scene in enumerate(script.scenes):
        background = make_background(
            settings.video.width, settings.video.height, settings.brand, seed=1000 + index * 7
        )
        card = render_card(scene, index, len(script.scenes), script, settings.brand, settings.video, background)
        card_path = work_dir / f"card_{index:02d}.png"
        card.save(card_path)
        cards.append(card_path)

    progress("[3/6] Rendering animated segments")
    segments: list[Path] = []
    offset = 0.0
    for index, (card, audio, duration) in enumerate(zip(cards, narration, durations)):
        segment = work_dir / f"segment_{index:02d}.mp4"
        _scene_segment(card, audio.audio_path, duration, offset, total, segment, settings)
        segments.append(segment)
        offset += duration

    progress("[4/6] Joining scenes")
    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{segment.resolve().as_posix()}'" for segment in segments), encoding="utf-8"
    )
    silent = work_dir / "silent.mp4"
    run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(silent)])

    progress("[5/6] Mixing background music and normalizing loudness")
    final = out_path
    try:
        music = _music_bed(total, work_dir / "music.wav")
        filters = (
            "[1:a]volume=0.14,afade=t=out:st="
            f"{max(0.0, total - 2.0):.3f}:d=2[m];"
            "[0:a][m]amix=inputs=2:duration=first:normalize=0,"
            "loudnorm=I=-15:TP=-1.2:LRA=9[a]"
        )
        run(
            [
                FFMPEG, "-y", "-i", str(silent), "-i", str(music),
                "-filter_complex", filters, "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                "-movflags", "+faststart", str(final),
            ],
            timeout=300,
        )
    except Exception as exc:
        log.warning("Music mix failed (%s); keeping narration-only audio.", exc)
        shutil.copy2(silent, final)

    progress("[6/6] Writing thumbnail and metadata")
    thumbnail = work_dir / "thumbnail.jpg"
    from PIL import Image

    with Image.open(cards[0]) as first_card:
        first_card.convert("RGB").save(thumbnail, quality=92)
    script.save(work_dir / "script.json")
    duration = probe_duration(final)

    return RenderResult(
        video=final,
        thumbnail=thumbnail,
        duration=duration,
        work_dir=work_dir,
        script=script,
        narration_used=used_tts,
    )
