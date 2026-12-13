from __future__ import annotations

import json
import logging
import re
from typing import Any

from .config import LLMSettings, Settings
from .models import Scene, VideoScript, normalize_hashtags, strip_emoji

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
Kamu adalah penulis naskah video pendek (TikTok/Reels/Shorts) yang tajam dan \
berorientasi retensi. Tulis dalam Bahasa Indonesia yang santai, jelas, dan \
langsung ke inti. Hindari klise kosong dan basa-basi.

Balas HANYA dengan satu objek JSON valid tanpa markdown, dengan skema:
{
  "title": "judul video maksimal 90 karakter",
  "description": "deskripsi 2-3 kalimat untuk caption",
  "hashtags": ["#tag1", "#tag2"],
  "hook": "kalimat pembuka 3 detik pertama",
  "cta": "ajakan aksi singkat",
  "scenes": [
    {"headline": "teks besar di layar, maks 45 karakter",
     "subline": "pendukung singkat, maks 60 karakter",
     "narration": "kalimat yang diucapkan, 12-28 kata"}
  ],
  "captions": {
    "youtube": "judul + deskripsi singkat untuk YouTube",
    "tiktok": "caption TikTok dengan hook",
    "instagram": "caption Instagram",
    "facebook": "caption Facebook"
  }
}
Aturan: 5-7 scene. Scene pertama adalah hook kuat. Scene terakhir berisi CTA. \
Total narasi harus cocok untuk video sekitar {target} detik. Jangan memakai emoji.
"""


class Scriptwriter:
    def __init__(self, settings: Settings):
        self.settings = settings

    def generate(
        self,
        topic: str,
        *,
        language: str = "id",
        tone: str = "informatif dan santai",
        target_seconds: int = 40,
        extra_context: str = "",
    ) -> VideoScript:
        if self.settings.llm.configured:
            try:
                return self._generate_with_llm(
                    topic, language=language, tone=tone,
                    target_seconds=target_seconds, extra_context=extra_context,
                )
            except Exception as exc:  # network/model errors should not kill the pipeline
                log.warning("LLM script generation failed (%s); using template.", exc)
        return self.template_script(topic, language=language, target_seconds=target_seconds)

    def _generate_with_llm(
        self, topic: str, *, language: str, tone: str,
        target_seconds: int, extra_context: str,
    ) -> VideoScript:
        from openai import OpenAI

        client = OpenAI(api_key=self.settings.llm.api_key, base_url=self.settings.llm.base_url)
        user = (
            f"Topik: {topic}\nBahasa: {language}\nGaya: {tone}\n"
            f"Durasi target: {target_seconds} detik\n"
        )
        if extra_context:
            user += f"Konteks tambahan: {extra_context}\n"

        response = client.chat.completions.create(
            model=self.settings.llm.model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT.format(target=target_seconds)},
                {"role": "user", "content": user},
            ],
            temperature=0.8,
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content or "{}"
        script = self._parse_script(raw, topic=topic, language=language)
        script.generated_by = f"llm:{self.settings.llm.model}"
        return script

    def _parse_script(self, raw: str, *, topic: str, language: str) -> VideoScript:
        data = _loads_json(raw)
        scenes = []
        for item in data.get("scenes", []):
            if not isinstance(item, dict):
                continue
            headline = strip_emoji(str(item.get("headline", "")))[:90]
            narration = str(item.get("narration", "")).strip()
            if not narration:
                continue
            scenes.append(
                Scene(
                    headline=headline or topic[:45],
                    narration=narration,
                    subline=strip_emoji(str(item.get("subline", "")))[:90],
                )
            )
        if len(scenes) < 3:
            raise ValueError(f"LLM returned only {len(scenes)} usable scenes")

        captions = {
            str(k).lower(): str(v).strip()
            for k, v in (data.get("captions") or {}).items()
            if v
        }
        title = strip_emoji(str(data.get("title") or topic))[:100]
        return VideoScript(
            topic=topic,
            title=title,
            description=str(data.get("description") or "").strip(),
            scenes=scenes,
            hashtags=normalize_hashtags(data.get("hashtags")),
            hook=str(data.get("hook") or scenes[0].narration),
            cta=str(data.get("cta") or ""),
            captions=captions,
            language=language,
        )

    def template_script(self, topic: str, *, language: str = "id", target_seconds: int = 40) -> VideoScript:
        """Deterministic fallback so the pipeline works without an LLM."""
        clean = topic.strip().rstrip(".")
        short = clean[:45]
        frames = [
            (short, "Kenapa ini penting?",
             f"Kamu mungkin sering dengar soal {clean}, tapi belum sempat memahami intinya."),
            ("Apa sebenarnya?", "Definisi singkat",
             f"Sederhananya, {clean} adalah hal yang memengaruhi cara kita bekerja dan mengambil keputusan setiap hari."),
            ("Yang sering terlewat", "Perhatikan ini",
             f"Banyak orang melewatkan satu hal penting soal {clean}: konteksnya lebih penting daripada sekadar ikut tren."),
            ("Langkah praktis", "Bisa mulai hari ini",
             f"Mulai dari langkah kecil. Catat satu tujuan, pilih satu kebiasaan, lalu evaluasi hasilnya setiap minggu."),
            ("Simpan untuk nanti", "Bagikan ke temanmu",
             f"Kalau video ini membantu, simpan dan bagikan ke teman yang juga sedang belajar soal {clean}."),
        ]
        if target_seconds >= 60:
            frames.insert(3, ("Kesalahan umum", "Hindari jebakan ini",
                              f"Kesalahan paling umum adalah langsung mengambil keputusan besar tanpa menguji asumsi soal {clean}."))

        scenes = [
            Scene(headline=headline, subline=subline, narration=narration)
            for headline, subline, narration in frames
        ]
        hashtags = normalize_hashtags([clean.replace(" ", ""), "edukasi", "tips", "viral", "fyp"])
        description = (
            f"{clean} dalam satu menit. Penjelasan singkat, langkah praktis, dan hal yang sering terlewat."
        )
        captions = {
            "youtube": f"{clean} dalam 1 menit | penjelasan singkat dan praktis",
            "tiktok": f"Kamu perlu tahu ini soal {clean} sebelum terlambat",
            "instagram": f"{clean}, dijelaskan singkat. Simpan untuk nanti.",
            "facebook": f"Penjelasan singkat soal {clean} plus langkah praktis yang bisa langsung dicoba.",
        }
        return VideoScript(
            topic=topic,
            title=f"{clean} dalam 1 menit"[:100],
            description=description,
            scenes=scenes,
            hashtags=hashtags,
            hook=scenes[0].narration,
            cta="Simpan dan bagikan video ini.",
            captions=captions,
            language=language,
            generated_by="template",
        )


def _loads_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))
