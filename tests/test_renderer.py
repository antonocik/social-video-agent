from dataclasses import replace

import pytest

from social_video_agent.config import Settings
from social_video_agent.models import Scene, VideoScript
from social_video_agent.video import ffmpeg_available, probe_duration, render_video

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg is not installed")


def test_render_produces_vertical_video(tmp_path):
    settings = replace(
        Settings.from_env(),
        output_dir=tmp_path / "out",
        data_dir=tmp_path / "data",
    )
    script = VideoScript(
        topic="Tes render video",
        title="Tes render video",
        description="Deskripsi tes",
        scenes=[
            Scene(headline="Halo dunia", subline="Scene pertama", narration="Halo, ini tes render video."),
            Scene(headline="Selesai", subline="Scene kedua", narration="Render selesai dengan baik."),
        ],
    )
    result = render_video(script, settings, progress=lambda *_: None)

    assert result.video.exists()
    assert result.video.stat().st_size > 10_000
    assert result.thumbnail.exists()
    assert (result.work_dir / "script.json").exists()
    assert probe_duration(result.video) > 5
    assert result.duration == pytest.approx(probe_duration(result.video), abs=0.2)
