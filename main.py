from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from core.config import ProjectConfig
from core.models.story import Story
from core.pipeline import SlavicHorrorPipeline
from core.utils.logging import configure_logging


async def async_main() -> int:
    root = Path(__file__).resolve().parent
    config = ProjectConfig.load(Path(os.environ.get("FOLKLORE_SETTINGS_FILE", root / "settings.yaml")))
    logger = configure_logging(config)

    try:
        pipeline = SlavicHorrorPipeline(config, logger)
        story_path = os.environ.get("FOLKLORE_STORY_FILE")
        story = Story.model_validate_json(Path(story_path).read_text(encoding="utf-8")) if story_path else None
        result = await pipeline.run(story=story)
    except Exception:
        logger.exception("Pipeline failed")
        return 1

    logger.info("Done: %s", result.video_path)
    print()
    print("Slavic Horror Engine v2 готов.")
    print(f"Видео: {result.video_path}")
    print(f"Обложка: {result.thumbnail_path}")
    print(f"История: {result.story_path}")
    print(f"Метаданные: {result.metadata_path}")
    print(f"Субтитры: {result.subtitle_path}")
    return 0


def main() -> int:
    return asyncio.run(async_main())


if __name__ == "__main__":
    sys.exit(main())
