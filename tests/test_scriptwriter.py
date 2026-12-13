from dataclasses import replace
from pathlib import Path

from social_video_agent.config import LLMSettings, Settings
from social_video_agent.models import VideoScript, normalize_hashtags, strip_emoji
from social_video_agent.scriptwriter import Scriptwriter, _loads_json


def make_settings(tmp_path, *, with_llm=False):
    settings = Settings.from_env()
    llm = settings.llm if with_llm else LLMSettings("", settings.llm.base_url, settings.llm.model)
    return replace(settings, llm=llm, output_dir=tmp_path / "out", data_dir=tmp_path / "data")


def test_template_script_is_usable_without_llm(tmp_path):
    settings = make_settings(tmp_path)
    script = Scriptwriter(settings).template_script("Kopi spesialti")

    assert script.generated_by == "template"
    assert len(script.scenes) >= 5
    assert script.scenes[0].headline
    assert script.title
    assert script.hashtags
    assert 20 <= script.total_estimated_seconds <= 90
    for scene in script.scenes:
        assert scene.narration


def test_script_roundtrip(tmp_path):
    script = VideoScript(
        topic="Topik", title="Judul", description="Deskripsi",
        scenes=[],
        hashtags=["#satu"],
        captions={"tiktok": "halo"},
    )
    path = script.save(tmp_path / "script.json")
    loaded = VideoScript.load(path)
    assert loaded == script


def test_caption_includes_hashtags():
    script = VideoScript(
        topic="t", title="t", description="desc", scenes=[],
        hashtags=["#a", "#b"], captions={"youtube": "yt caption"},
    )
    assert script.caption_for("youtube") == "yt caption\n\n#a #b"
    assert script.caption_for("unknown") == "desc\n\n#a #b"


def test_normalize_hashtags_dedupes_and_strips_emoji():
    tags = normalize_hashtags(["#Tips", "tips", "belajar cepat", "🔥viral"])
    assert tags == ["#Tips", "#belajarcepat", "#viral"]


def test_strip_emoji():
    assert strip_emoji("Halo 🔥 dunia ✨") == "Halo  dunia"


def test_loads_json_handles_code_fences():
    payload = _loads_json('```json\n{"title": "ok"}\n```')
    assert payload["title"] == "ok"
