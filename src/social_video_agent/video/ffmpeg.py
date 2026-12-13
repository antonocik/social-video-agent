from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


class FFmpegError(RuntimeError):
    pass


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def require_ffmpeg() -> None:
    if not ffmpeg_available():
        raise FFmpegError(
            "ffmpeg/ffprobe not found. Install it first, e.g. `sudo apt-get install -y ffmpeg`."
        )


def run(cmd: list[str], *, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        tail = (result.stderr or "").strip().splitlines()[-12:]
        raise FFmpegError("Command failed: " + " ".join(cmd) + "\n" + "\n".join(tail))
    return result


def probe_duration(path: Path) -> float:
    result = run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)]
    )
    data = json.loads(result.stdout or "{}")
    return round(float(data.get("format", {}).get("duration", 0.0)), 3)


def generate_silence(path: Path, seconds: float, sample_rate: int = 44100) -> Path:
    run(
        [
            FFMPEG, "-y", "-f", "lavfi", "-i",
            f"anullsrc=r={sample_rate}:cl=stereo", "-t", f"{seconds:.3f}",
            "-c:a", "aac", "-b:a", "128k", str(path),
        ]
    )
    return path
