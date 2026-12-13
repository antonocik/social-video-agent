import json
from dataclasses import replace

from social_video_agent.config import Settings
from social_video_agent.history import PublishHistory
from social_video_agent.models import Scene, VideoScript
from social_video_agent.platforms.base import PublishResult


def test_history_record_and_read(tmp_path):
    history = PublishHistory(tmp_path)
    script = VideoScript(
        topic="Topik", title="Judul", description="Deskripsi",
        scenes=[Scene(headline="A", narration="Satu")],
    )
    entry = history.record(
        script=script,
        video=tmp_path / "v.mp4",
        results=[PublishResult(platform="youtube", ok=True, detail="ok", url="https://x")],
    )
    assert entry["title"] == "Judul"

    entries = history.entries()
    assert len(entries) == 1
    assert entries[0]["results"][0]["platform"] == "youtube"
    assert json.loads(history.path.read_text().strip())["topic"] == "Topik"


def test_history_skips_broken_lines(tmp_path):
    history = PublishHistory(tmp_path)
    history.path.write_text('{"ok": 1}\nnot-json\n')
    assert len(history.entries()) == 1


def test_settings_dirs_created(tmp_path):
    settings = Settings.from_env()
    settings = replace(settings, output_dir=tmp_path / "o", data_dir=tmp_path / "d")
    settings.ensure_dirs()
    assert settings.output_dir.exists() and settings.data_dir.exists()
