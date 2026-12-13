from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from ..models import Scene, strip_emoji
from .ffmpeg import generate_silence, probe_duration

log = logging.getLogger(__name__)


class NarrationResult:
    def __init__(self, audio_path: Path, duration: float, used_tts: bool):
        self.audio_path = audio_path
        self.duration = duration
        self.used_tts = used_tts


async def _synthesize_one(text: str, voice: str, rate: str, out_path: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_path))


async def _synthesize_all(
    texts: list[str], voice: str, rate: str, out_dir: Path, concurrency: int = 3
) -> list[Path | None]:
    semaphore = asyncio.Semaphore(concurrency)
    results: list[Path | None] = [None] * len(texts)

    async def worker(index: int, text: str) -> None:
        out = out_dir / f"narration_{index:02d}.mp3"
        async with semaphore:
            try:
                await _synthesize_one(text, voice, rate, out)
                if out.exists() and out.stat().st_size > 1024:
                    results[index] = out
                else:
                    log.warning("TTS produced an empty file for scene %s", index)
            except Exception as exc:
                log.warning("TTS failed for scene %s: %s", index, exc)

    await asyncio.gather(*(worker(i, t) for i, t in enumerate(texts)))
    return results


def synthesize_scenes(
    scenes: list[Scene], voice: str, rate: str, work_dir: Path
) -> list[NarrationResult]:
    """Create one narration audio file per scene, falling back to silence."""
    work_dir.mkdir(parents=True, exist_ok=True)
    texts = [strip_emoji(scene.narration) or scene.narration for scene in scenes]
    paths = asyncio.run(_synthesize_all(texts, voice, rate, work_dir))

    results: list[NarrationResult] = []
    for index, (scene, path) in enumerate(zip(scenes, paths)):
        if path is not None:
            results.append(NarrationResult(path, probe_duration(path), used_tts=True))
            continue
        seconds = max(1.5, scene.estimate_seconds())
        fallback = work_dir / f"narration_{index:02d}.m4a"
        generate_silence(fallback, seconds)
        results.append(NarrationResult(fallback, seconds, used_tts=False))
    return results
