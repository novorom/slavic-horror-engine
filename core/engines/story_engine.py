from __future__ import annotations

import hashlib
import logging
import os
import random

from core.director import director_enabled

from core.config import ProjectConfig
from core.models.story import Story
from core.providers.base import StoryProvider


class StoryEngine:
    def __init__(self, config: ProjectConfig, provider: StoryProvider, logger: logging.Logger):
        self.config = config
        self.provider = provider
        self.logger = logger

    def generate(self, monster: str | None = None) -> Story:
        choices = self.config.story.monsters
        run = os.getenv("GITHUB_RUN_NUMBER", "")
        if director_enabled() and monster is None and os.getenv("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch") and run.isascii() and run.isdigit() and 0 < len(run) <= 12 and int(run) > 0 and choices:
            # Current schedule gets one full reproducible rotation; reruns retain the entity.
            bag = sorted(dict.fromkeys(choices), key=lambda x: hashlib.sha256(("folklore-v1:" + x).encode()).digest())
            monster = bag[(int(run) - 1) % len(bag)]
        monster = monster or random.choice(choices)
        self.logger.info("Generating story about %s", monster)
        story = self.provider.generate_story(monster)
        self.logger.info("Story ready: %s (%s scenes)", story.title, len(story.scenes))
        return story
