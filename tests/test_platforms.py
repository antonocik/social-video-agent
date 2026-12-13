from pathlib import Path

import pytest

from social_video_agent.config import Settings
from social_video_agent.models import Scene, VideoScript
from social_video_agent.platforms import build_platforms, parse_targets
from social_video_agent.platforms.base import PlatformError
from social_video_agent.platforms.tiktok import MAX_SINGLE_CHUNK, MIN_CHUNK, plan_chunks


def script() -> VideoScript:
    return VideoScript(
        topic="Topik", title="Judul", description="Deskripsi",
        scenes=[Scene(headline="A", narration="Satu dua tiga")],
        hashtags=["#satu"],
    )


@pytest.fixture
def dummy_video(tmp_path: Path) -> Path:
    path = tmp_path / "video.mp4"
    path.write_bytes(b"0" * 1024)
    return path


def test_plan_chunks_single_when_small():
    assert plan_chunks(10 * 1024 * 1024) == [(0, 10 * 1024 * 1024)]


def test_plan_chunks_large_file_respects_limits():
    size = 200 * 1024 * 1024
    chunks = plan_chunks(size)
    assert len(chunks) > 1
    assert chunks[0][0] == 0
    assert chunks[-1][1] == size
    for start, end in chunks[:-1]:
        assert MIN_CHUNK <= end - start <= MAX_SINGLE_CHUNK
    assert 0 < chunks[-1][1] - chunks[-1][0] <= MAX_SINGLE_CHUNK
    for (_, prev_end), (next_start, _) in zip(chunks, chunks[1:]):
        assert prev_end == next_start


def test_all_platforms_support_dry_run(dummy_video):
    settings = Settings.from_env()
    results = [p.publish(dummy_video, script(), dry_run=True) for p in build_platforms(settings)]
    assert {r.platform for r in results} == {"youtube", "tiktok", "facebook", "instagram"}
    assert all(r.ok and r.dry_run for r in results)


def test_missing_config_is_reported(dummy_video):
    settings = Settings.from_env()
    youtube = next(p for p in build_platforms(settings, ["youtube"]))
    if not youtube.is_configured():
        with pytest.raises(PlatformError):
            youtube.publish(dummy_video, script())


def test_parse_targets():
    assert parse_targets("all") == ["all"]
    assert parse_targets("youtube, tiktok") == ["youtube", "tiktok"]
    assert set(parse_targets(None)) == {"youtube", "tiktok", "facebook", "instagram"}


def test_unknown_platform_raises():
    with pytest.raises(PlatformError):
        build_platforms(Settings.from_env(), ["myspace"])
