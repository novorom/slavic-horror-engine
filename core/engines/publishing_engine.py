from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path

from core.director import director_enabled

from core.config import ProjectConfig
from core.models.assets import RenderResult
from core.models.story import Story


def _without_tags(text: str) -> str:
    return " ".join(re.sub(r"(?<!\w)#[\w]+", "", text).replace("<", "").replace(">", "").split()).strip()


def _slug_words(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text)
    return re.findall(r"[A-Za-z0-9]+", "".join(c for c in normalized if not unicodedata.combining(c)))


def _caption_sentence(text: str, max_chars: int = 180) -> str:
    text = _without_tags(text)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return text if not text or text.endswith((".", "!", "?", "…")) else text + "."


def _video_captions(story: Story) -> tuple[str, str, str]:
    title = _without_tags(story.title)
    monster = _without_tags(story.monster)
    title_words = " ".join(word.casefold() for word in _slug_words(title))
    monster_words = _slug_words(monster)
    folded_monster = " ".join(word.casefold() for word in monster_words)
    if not title:
        title = monster
    elif monster and folded_monster and f" {folded_monster} " not in f" {title_words} ":
        title = f"{title} ({monster})"
    headline = f"{title} | Cuento de terror del folclore eslavo" if title else "Cuento de terror del folclore eslavo"

    opening = next((_caption_sentence(scene.text) for scene in story.scenes if _without_tags(scene.text)), "")
    hook = _caption_sentence(story.hook)
    tags = ["#FolcloreEslavo", "#CuentosDeTerror", "#LeyendasEslavas"]
    entity = "#" + "".join(word[:1].upper() + word[1:] for word in monster_words)
    if 1 < len(entity) <= 48 and entity.casefold() not in {tag.casefold() for tag in tags}:
        tags.insert(0, entity)
    tag_line = " ".join(tags)

    def format_caption(detail: str) -> str:
        return "\n\n".join(part for part in (headline, detail, tag_line) if part) + "\n"

    # GitHub passes the first line as the title and the rest as the description.
    suffix = " | Folclore eslavo"
    max_title = 100 - len(suffix)
    if len(title) > max_title:
        figure = f" ({monster})" if monster and len(monster) <= 45 else ""
        short = title[:max_title - len(figure) - 1]
        short = short.rsplit(" ", 1)[0] if " " in short else short
        if figure and f" {folded_monster} " in f" {' '.join(w.casefold() for w in _slug_words(short))} ":
            figure = ""
        title = short.rstrip(" ,;:") + "…" + figure
    youtube_title = (title + suffix) if title else "Cuento de terror del folclore eslavo"
    premise = opening or hook
    preview = hook if hook != premise else ""
    youtube = youtube_title + "\n\n" + "\n\n".join(
        part for part in (premise, preview, " ".join(tags[:3])) if part
    ) + "\n"
    if director_enabled() and story.opening_image_prompt and story.ending_image_prompt:
        # Put the episode's concrete moment above the fold rather than a repeated series label.
        # Use the actual spoken lines, never an unverified claim or the final spoiler.
        safe_title = _caption_sentence(story.title, 70)
        origin = f"Un relato original de folclore eslavo: {monster}." if monster else "Un relato original de folclore eslavo."
        def unique_lines(*parts: str) -> str:
            seen = set()
            output = []
            for part in parts:
                key = part.casefold().rstrip(".!?… ")
                if key and key not in seen:
                    seen.add(key)
                    output.append(part)
            return "\n\n".join(output) + "\n"
        youtube = youtube_title + "\n\n" + unique_lines(hook, opening, origin, " ".join(tags[:3]))
        return youtube, unique_lines(opening or hook, safe_title, tag_line), unique_lines(hook or opening, safe_title, tag_line)
    return youtube, format_caption(opening or hook), format_caption(hook or opening)


class PublishingEngine:
    def __init__(self, config: ProjectConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger

    def write_story(self, story: Story) -> Path:
        path = self.config.paths.output / "story.json"
        path.write_text(
            json.dumps(story.as_json_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def write_social_files(self, story: Story) -> dict[str, Path]:
        social = story.social
        files = {
            "youtube": self.config.paths.output / "youtube.txt",
            "instagram": self.config.paths.output / "instagram.txt",
            "tiktok": self.config.paths.output / "tiktok.txt",
            "hashtags": self.config.paths.output / "hashtags.txt",
        }
        youtube, instagram, tiktok = _video_captions(story)
        files["youtube"].write_text(youtube, encoding="utf-8")
        files["instagram"].write_text(instagram, encoding="utf-8")
        files["tiktok"].write_text(tiktok, encoding="utf-8")
        files["hashtags"].write_text(" ".join(social.hashtags) + "\n", encoding="utf-8")
        return files

    def write_metadata(self, story: Story, result: RenderResult) -> Path:
        path = self.config.paths.output / "metadata.json"
        payload = {
            "project": self.config.project.name,
            "title": story.title,
            "monster": story.monster,
            "language": self.config.project.language,
            "video": str(result.video_path),
            "thumbnail": str(result.thumbnail_path),
            "subtitle": str(result.subtitle_path),
            "duration": round(result.duration, 2),
            "scene_count": result.scene_count,
            "size": {"width": self.config.video.width, "height": self.config.video.height},
            "providers": self.config.providers.model_dump(),
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
