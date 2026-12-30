from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.director import director_enabled

from core.config import ProjectConfig
from core.utils.image import cover_resize, grade_folklore_illustration
from core.utils.text import srt_timestamp, wrap_subtitle


class SubtitleEngine:
    def __init__(self, config: ProjectConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.subtitle_dir = config.paths.cache / "subtitles"
        self.subtitle_dir.mkdir(parents=True, exist_ok=True)

    def burn(self, image_path: Path, text: str, index: int) -> Path:
        # Key on the source pixels, narration and caption style.
        identity = hashlib.sha256(
            image_path.read_bytes()
            + text.encode("utf-8")
            + self.config.subtitles.model_dump_json().encode("utf-8")
        ).hexdigest()[:16]
        output = self.subtitle_dir / f"safe_caption_v{3 if director_enabled() else 2}_{index:02}_{identity}.jpg"
        if output.exists():
            return output

        with Image.open(image_path) as source:
            image = grade_folklore_illustration(cover_resize(source, self.config.video.size)).convert("RGBA")
        self._paint(image, text, index).convert("RGB").save(output, quality=95, optimize=True)
        return output

    def overlay(self, text: str, index: int) -> Image.Image:
        """Return the same caption artwork on transparency for moving backgrounds."""
        return self._paint(Image.new("RGBA", self.config.video.size), text, index)

    def _paint(self, image: Image.Image, text: str, index: int) -> Image.Image:
        width, height = image.size
        scale = width / 1080
        center_x = round(width * 0.465)
        max_width = round(width * 0.73)
        padding_x = max(3, round(26 * scale))
        padding_y = max(3, round(14 * scale))
        stroke = max(1, round(self.config.subtitles.stroke_width * scale))
        bottom = height - max(round(height * 0.23), round(self.config.subtitles.bottom_margin * height / 1920))

        measure = ImageDraw.Draw(image)
        # Keep whole words where possible; use actual font width before placing them.
        text = " ".join(text.split()) if director_enabled() else text.upper()
        lines = wrap_subtitle(text, self.config.subtitles.max_chars_per_line)
        if not lines:
            raise RuntimeError(f"No narration text for slide {index}")
        font_size = max(8, round(self.config.subtitles.font_size * scale))
        # Prefer natural case and a balanced pair of lines at a readable size.
        # If the phrase is too long retain the general multiline fallback.
        if director_enabled():
            words = text.split()
            limit = max_width - 2 * padding_x
            for size in range(font_size, max(8, round(50 * scale)) - 1, -1):
                face = self._font(size)
                def w(line):
                    box = measure.textbbox((0, 0), line, font=face, stroke_width=stroke)
                    return box[2] - box[0]
                if w(text) <= limit:
                    font_size, lines = size, [text]
                    break
                candidates = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
                fits = [(abs(w(left) - w(right)), left, right) for left, right in candidates
                        if max(w(left), w(right)) <= limit]
                if fits:
                    _, left, right = min(fits)
                    font_size, lines = size, [left, right]
                    break
        while True:
            font = self._font(font_size)
            boxes = [measure.textbbox((0, 0), line, font=font, stroke_width=stroke) for line in lines]
            ink_width = max(b[2] - b[0] for b in boxes)
            line_height = max(round(font_size * 1.18), max(b[3] - b[1] for b in boxes))
            if ink_width + 2 * padding_x <= max_width and line_height * len(lines) <= height * 0.34:
                break
            if font_size <= 8:
                raise RuntimeError(f"Caption is too long to fit on slide {index}")
            font_size -= 1
        top = bottom - line_height * len(lines)
        box = (center_x - ink_width // 2 - padding_x, top - padding_y,
               center_x + ink_width // 2 + padding_x, bottom + padding_y)
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        ImageDraw.Draw(overlay).rounded_rectangle(
            box, radius=max(3, round(18 * scale)),
            fill=(8, 8, 10, self.config.subtitles.box_opacity),
        )
        image = Image.alpha_composite(image, overlay)
        draw = ImageDraw.Draw(image)
        for i, line in enumerate(lines):
            y = top + i * line_height + line_height // 2
            draw.text((center_x, y), line, font=font, anchor="mm",
                      fill=self.config.subtitles.text_color, stroke_width=stroke,
                      stroke_fill=self.config.subtitles.stroke_color)

        return image

    def write_srt(self, lines: list[str], durations: list[float]) -> Path:
        output = self.config.paths.output / "subtitles.srt"
        cursor = 0.0
        blocks: list[str] = []
        for index, (line, duration) in enumerate(zip(lines, durations), start=1):
            start = cursor
            end = cursor + duration
            blocks.append(f"{index}\n{srt_timestamp(start)} --> {srt_timestamp(end)}\n{line}\n")
            cursor = end
        output.write_text("\n".join(blocks), encoding="utf-8")
        return output

    def _font(self, font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        candidates = [
            self.config.subtitles.font_file,
            str(self.config.paths.fonts / "BebasNeue.ttf"),
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        for candidate in candidates:
            if candidate and Path(candidate).exists():
                try:
                    return ImageFont.truetype(candidate, font_size)
                except Exception:
                    continue
        return ImageFont.load_default(size=font_size)
