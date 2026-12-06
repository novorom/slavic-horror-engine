from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path

from core.config import ProjectConfig
from core.models.assets import RenderResult
from core.models.story import Story


def _without_tags(text: str) -> str:
    return " ".join(re.sub(r"(?<!\w)#[\w]+", "", text).split()).strip()


def _slug_words(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text)
    return re.findall(r"[A-Za-z0-9]+", "".join(c for c in normalized if not unicodedata.combining(c)))


def _caption_sentence(text: str, max_chars: int = 180) -> str:
    text = _without_tags(text)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return text if not text or text.endswith((".", "!", "?", "…")) else text + "."


def _social_video_captions(story: Story) -> tuple[str, str]:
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

    return format_caption(opening or hook), format_caption(hook or opening)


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
        files["youtube"].write_text(
            f"{social.youtube_title}\n\n{social.youtube_description}\n\n{' '.join(social.hashtags)}\n",
            encoding="utf-8",
        )
        instagram, tiktok = _social_video_captions(story)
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
