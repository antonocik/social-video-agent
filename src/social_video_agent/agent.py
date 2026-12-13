from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from .config import Settings
from .history import PublishHistory
from .models import VideoScript
from .platforms import PublishResult, build_platforms, parse_targets
from .scriptwriter import Scriptwriter
from .video import RenderResult, render_video

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
Kamu adalah Social Video Producer: agent yang membuat video pendek untuk media \
sosial dan mempublikasikannya ke YouTube Shorts, TikTok, Facebook Reels, dan \
Instagram Reels.

Alur kerja standar:
1. Panggil generate_script dengan topik dari pengguna.
2. Panggil render_video untuk membuat file video vertikal.
3. Panggil publish_video untuk mengunggah ke semua platform yang diminta.
4. Laporkan hasilnya: judul, durasi, path file, dan tautan tiap platform.

Aturan:
- Jangan pernah mengarang tautan. Laporkan hanya tautan yang dikembalikan tool.
- Jika sebuah platform gagal, lanjutkan platform lain dan jelaskan penyebabnya.
- Jika pengguna meminta uji coba, gunakan dry_run=true.
- Jawab dalam Bahasa Indonesia yang ringkas.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "generate_script",
            "description": "Buat naskah video pendek (hook, scene, caption, hashtag) dari sebuah topik.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "Topik atau ide video"},
                    "tone": {"type": "string", "description": "Gaya bahasa, mis. santai, edukatif, lucu"},
                    "target_seconds": {"type": "integer", "description": "Perkiraan durasi video dalam detik"},
                    "context": {"type": "string", "description": "Konteks tambahan, audiens, atau poin wajib"},
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_video",
            "description": "Render naskah terakhir menjadi video vertikal MP4 dengan narasi suara.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "publish_video",
            "description": "Unggah video terakhir ke platform media sosial.",
            "parameters": {
                "type": "object",
                "properties": {
                    "platforms": {
                        "type": "string",
                        "description": "Daftar dipisah koma: youtube,tiktok,facebook,instagram atau all",
                    },
                    "dry_run": {"type": "boolean", "description": "Simulasikan tanpa mengunggah"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_recent_publishes",
            "description": "Tampilkan riwayat publikasi terakhir.",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer"}},
            },
        },
    },
]


class SocialVideoAgent:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings.from_env()
        self.settings.ensure_dirs()
        self.scriptwriter = Scriptwriter(self.settings)
        self.history = PublishHistory(self.settings.data_dir)
        self.last_script: VideoScript | None = None
        self.last_render: RenderResult | None = None

    # ------------------------------------------------------------------ tools
    def tool_generate_script(
        self, topic: str, tone: str = "informatif dan santai",
        target_seconds: int = 40, context: str = "",
    ) -> dict[str, Any]:
        script = self.scriptwriter.generate(
            topic, tone=tone, target_seconds=target_seconds, extra_context=context
        )
        self.last_script = script
        return {
            "title": script.title,
            "scenes": len(script.scenes),
            "estimated_seconds": script.total_estimated_seconds,
            "generated_by": script.generated_by,
            "hashtags": script.hashtags,
        }

    def tool_render_video(self) -> dict[str, Any]:
        if self.last_script is None:
            raise ValueError("Belum ada naskah. Panggil generate_script lebih dulu.")
        result = render_video(self.last_script, self.settings)
        self.last_render = result
        return {
            "video": str(result.video),
            "thumbnail": str(result.thumbnail),
            "duration_seconds": result.duration,
            "narration": result.narration_used,
        }

    def tool_publish_video(self, platforms: str = "all", dry_run: bool = False) -> list[dict[str, Any]]:
        if self.last_render is None or self.last_script is None:
            raise ValueError("Belum ada video. Panggil render_video lebih dulu.")
        results = self.publish(
            self.last_render.video, self.last_script,
            targets=parse_targets(platforms), dry_run=dry_run,
        )
        return [result.to_dict() for result in results]

    def tool_list_recent_publishes(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.history.entries(limit=limit)

    # -------------------------------------------------------------- pipeline
    def publish(
        self, video: Path, script: VideoScript, *,
        targets: list[str] | None = None, dry_run: bool = False,
    ) -> list[PublishResult]:
        results: list[PublishResult] = []
        for platform in build_platforms(self.settings, targets):
            try:
                result = platform.publish(video, script, dry_run=dry_run)
            except Exception as exc:  # one platform failing must not stop the rest
                log.error("%s publish failed: %s", platform.name, exc)
                result = PublishResult(platform=platform.name, ok=False, detail=str(exc))
            results.append(result)
        return results

    def produce(
        self, topic: str, *,
        targets: list[str] | None = None,
        publish: bool = True,
        dry_run: bool = False,
        target_seconds: int = 40,
        tone: str = "informatif dan santai",
        language: str = "id",
        script: VideoScript | None = None,
        context: str = "",
        out_path: Path | None = None,
        progress=print,
    ) -> dict[str, Any]:
        script = script or self.scriptwriter.generate(
            topic, language=language, tone=tone,
            target_seconds=target_seconds, extra_context=context,
        )
        self.last_script = script
        script.save(self.settings.output_dir / "last_script.json")

        progress(f"Naskah siap: {script.title} ({len(script.scenes)} scene, "
                 f"~{script.total_estimated_seconds:.0f}s, via {script.generated_by})")
        render = render_video(script, self.settings, out_path=out_path, progress=progress)
        self.last_render = render
        progress(f"Video siap: {render.video} ({render.duration:.1f}s)")

        results: list[PublishResult] = []
        if publish:
            results = self.publish(render.video, script, targets=targets, dry_run=dry_run)
            for result in results:
                icon = "OK " if result.ok else "ERR"
                link = f" -> {result.url}" if result.url else ""
                progress(f"[{icon}] {result.platform}: {result.detail}{link}")

        entry = self.history.record(
            script=script, video=render.video, results=results, dry_run=dry_run,
            extra={"duration_seconds": render.duration},
        )
        return {
            "script": script.to_dict(),
            "video": str(render.video),
            "thumbnail": str(render.thumbnail),
            "duration_seconds": render.duration,
            "results": [result.to_dict() for result in results],
            "history_entry": entry,
        }

    # ------------------------------------------------------------------ agent
    def run(self, goal: str, *, max_steps: int = 12, dry_run: bool = False) -> str:
        if not self.settings.llm.configured:
            log.warning("LLM_API_KEY is not set; running the deterministic pipeline instead of the tool loop.")
            summary = self.produce(goal, dry_run=dry_run)
            lines = [f"Video: {summary['video']} ({summary['duration_seconds']:.1f}s)"]
            for result in summary["results"]:
                lines.append(f"- {result['platform']}: {result['detail']} {result.get('url') or ''}".strip())
            return "\n".join(lines)

        from openai import OpenAI

        client = OpenAI(api_key=self.settings.llm.api_key, base_url=self.settings.llm.base_url)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": goal + ("\n\nGunakan dry_run=true untuk semua publikasi." if dry_run else ""),
            },
        ]
        for _ in range(max_steps):
            response = client.chat.completions.create(
                model=self.settings.llm.model,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                temperature=0.4,
            )
            message = response.choices[0].message
            messages.append(message.model_dump(exclude_none=True))
            if not message.tool_calls:
                return message.content or "Selesai."

            for call in message.tool_calls:
                try:
                    args = json.loads(call.function.arguments or "{}")
                    output = self._execute(call.function.name, args)
                    content = json.dumps(output, ensure_ascii=False, default=str)
                except Exception as exc:
                    content = json.dumps({"error": str(exc)})
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": content}
                )
        return "Batas langkah agent tercapai. Periksa output dan riwayat publikasi."

    def _execute(self, name: str, args: dict[str, Any]) -> Any:
        handlers = {
            "generate_script": self.tool_generate_script,
            "render_video": self.tool_render_video,
            "publish_video": self.tool_publish_video,
            "list_recent_publishes": self.tool_list_recent_publishes,
        }
        if name not in handlers:
            raise ValueError(f"Tool tidak dikenal: {name}")
        return handlers[name](**args)
