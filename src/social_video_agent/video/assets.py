"""Visual assets: fonts, gradients and scene cards rendered with Pillow."""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from ..config import BrandSettings, VideoSettings
from ..models import Scene, VideoScript, strip_emoji

FONT_CANDIDATES_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
FONT_CANDIDATES_REGULAR = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def font_file(bold: bool = True) -> str | None:
    for candidate in FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REGULAR:
        if Path(candidate).exists():
            return candidate
    return None


def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    path = font_file(bold)
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


def make_background(width: int, height: int, brand: BrandSettings, seed: int) -> Image.Image:
    rng = random.Random(seed)
    dark = _mix(hex_to_rgb(brand.accent), (10, 10, 18), 0.82)
    mid = _mix(hex_to_rgb(brand.accent), (12, 12, 24), 0.55)
    accent = hex_to_rgb(brand.accent)
    accent_2 = hex_to_rgb(brand.accent_2)

    vertical = Image.linear_gradient("L").resize((width, height))
    horizontal = Image.linear_gradient("L").rotate(90).resize((width, height))
    gradient = Image.blend(vertical, horizontal, rng.uniform(0.35, 0.65))
    base = ImageOps.colorize(gradient, black=dark, white=mid).convert("RGB")

    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    for _ in range(3):
        radius = rng.randint(width // 3, width)
        cx = rng.randint(-width // 4, width + width // 4)
        cy = rng.randint(-height // 6, height // 2)
        color = accent if rng.random() > 0.45 else accent_2
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(*color, 46))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=140))
    base = Image.alpha_composite(base.convert("RGBA"), glow).convert("RGB")

    grain = Image.effect_noise((width, height), 14).convert("RGB")
    base = Image.blend(base, grain, 0.035)

    vignette_mask = ImageOps.invert(Image.radial_gradient("L").resize((width, height)))
    black = Image.new("RGB", (width, height), (0, 0, 0))
    return Image.composite(black, base, vignette_mask.point(lambda v: int(v * 0.55)))


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _fit(
    draw: ImageDraw.ImageDraw, text: str, max_width: int, max_height: int,
    start: int, minimum: int, bold: bool = True, max_lines: int = 5,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    size = start
    while size > minimum:
        font = load_font(size, bold=bold)
        lines = wrap_text(draw, text, font, max_width)
        line_height = int(size * 1.16)
        if len(lines) <= max_lines and len(lines) * line_height <= max_height:
            return font, lines
        size -= 4
    font = load_font(minimum, bold=bold)
    return font, wrap_text(draw, text, font, max_width)[:max_lines]


def _draw_lines(
    draw: ImageDraw.ImageDraw, lines: list[str], font: ImageFont.FreeTypeFont,
    x: int, y: int, fill: tuple[int, int, int], line_spacing: float = 1.16,
) -> int:
    line_height = int(font.size * line_spacing)
    for index, line in enumerate(lines):
        draw.text((x, y + index * line_height), line, font=font, fill=fill)
    return y + len(lines) * line_height


def render_card(
    scene: Scene, index: int, total: int, script: VideoScript,
    brand: BrandSettings, video: VideoSettings, background: Image.Image,
) -> Image.Image:
    width, height = video.width, video.height
    card = background.copy()
    draw = ImageDraw.Draw(card, "RGBA")
    margin = int(width * 0.072)
    accent = hex_to_rgb(brand.accent)
    accent_2 = hex_to_rgb(brand.accent_2)
    white = (255, 255, 255)
    muted = (232, 232, 240, 205)

    # Top bar: brand handle + scene counter
    brand_font = load_font(int(height * 0.016), bold=True)
    draw.text((margin, int(height * 0.058)), strip_emoji(brand.handle), font=brand_font, fill=(255, 255, 255, 215))

    counter_text = f"{index + 1:02d} / {total:02d}"
    counter_font = load_font(int(height * 0.015), bold=True)
    counter_w = draw.textlength(counter_text, font=counter_font)
    pill = (width - margin - counter_w - 40, int(height * 0.048), width - margin, int(height * 0.088))
    draw.rounded_rectangle(pill, radius=40, outline=(*accent, 200), width=2)
    draw.text(
        (pill[0] + 20, pill[1] + (pill[3] - pill[1] - counter_font.size) // 2 - 2),
        counter_text, font=counter_font, fill=(255, 255, 255, 235),
    )

    # Topic kicker
    kicker_font = load_font(int(height * 0.0145), bold=True)
    kicker = strip_emoji(script.topic).upper()
    max_kicker_width = width - margin * 2
    while (
        draw.textlength(" ".join(kicker), font=kicker_font) > max_kicker_width
        and kicker_font.size > int(height * 0.0095)
    ):
        kicker_font = load_font(kicker_font.size - 1, bold=True)
    words = kicker.split()
    while words and draw.textlength(" ".join(" ".join(words)), font=kicker_font) > max_kicker_width:
        words.pop()
    spaced = " ".join(" ".join(words))
    draw.text((margin, int(height * 0.165)), spaced, font=kicker_font, fill=(*accent_2, 255))

    # Headline
    headline = strip_emoji(scene.headline) or strip_emoji(script.title)
    headline_font, headline_lines = _fit(
        draw, headline, width - margin * 2, int(height * 0.30),
        start=int(height * 0.062), minimum=int(height * 0.034), max_lines=4,
    )
    y = _draw_lines(draw, headline_lines, headline_font, margin, int(height * 0.245), white)

    # Accent rule
    y += int(height * 0.022)
    draw.rounded_rectangle(
        (margin, y, margin + int(width * 0.18), y + 12), radius=6, fill=(*accent, 255)
    )
    y += int(height * 0.038)

    # Subline
    if scene.subline:
        sub_font, sub_lines = _fit(
            draw, strip_emoji(scene.subline), width - margin * 2, int(height * 0.11),
            start=int(height * 0.026), minimum=int(height * 0.018), bold=False, max_lines=2,
        )
        _draw_lines(draw, sub_lines, sub_font, margin, y, muted)

    # Narration caption in a translucent panel near the bottom
    caption = strip_emoji(scene.narration)
    if caption:
        cap_font, cap_lines = _fit(
            draw, caption, width - margin * 2 - 64, int(height * 0.13),
            start=int(height * 0.0225), minimum=int(height * 0.016), bold=False, max_lines=3,
        )
        line_height = int(cap_font.size * 1.3)
        panel_h = len(cap_lines) * line_height + 52
        panel_top = height - int(height * 0.215) - panel_h
        draw.rounded_rectangle(
            (margin, panel_top, width - margin, panel_top + panel_h),
            radius=28, fill=(0, 0, 0, 120),
        )
        _draw_lines(draw, cap_lines, cap_font, margin + 32, panel_top + 26, (245, 245, 250, 235), 1.3)

    # Footer: brand name + progress dots
    footer_y = height - int(height * 0.155)
    name_font = load_font(int(height * 0.0135), bold=True)
    draw.text((margin, footer_y), strip_emoji(brand.name), font=name_font, fill=(255, 255, 255, 190))

    dot_radius = 6
    gap = 26
    total_w = total * gap
    x = width - margin - total_w + gap // 2
    for i in range(total):
        color = (*accent, 255) if i == index else (255, 255, 255, 70)
        draw.ellipse(
            (x + i * gap - dot_radius, footer_y + 8 - dot_radius,
             x + i * gap + dot_radius, footer_y + 8 + dot_radius),
            fill=color,
        )
    return card
