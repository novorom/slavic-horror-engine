from __future__ import annotations

import logging
import os
from pathlib import Path

from core.director import director_enabled

from core.config import ProjectConfig
from core.engines.audio_engine import AudioEngine
from core.engines.camera_engine import CameraEngine
from core.engines.image_engine import ImageEngine
from core.engines.publishing_engine import PublishingEngine
from core.engines.sound_engine import SoundEngine
from core.engines.story_engine import StoryEngine
from core.engines.subtitle_engine import SubtitleEngine
from core.engines.video_engine import VideoEngine
from core.models.assets import RenderResult, SceneAssets
from core.models.story import Story
from core.providers.edge_tts_provider import EdgeTTSProvider
from core.providers.gemini_provider import GeminiStoryProvider
from core.providers.local_image_provider import LocalImageProvider
from core.providers.cloudflare_hero import CloudflareHero
from core.providers.piper_provider import PiperTTSProvider
from core.providers.gtts_provider import GTTSProvider


class SlavicHorrorPipeline:
    def __init__(self, config: ProjectConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.story_engine = StoryEngine(config, GeminiStoryProvider(config, logger), logger)
        if config.providers.image != "local":
            raise ValueError(f"Unsupported image provider: {config.providers.image}")
        self.image_engine = ImageEngine(config, LocalImageProvider(config, logger), logger)

        if config.providers.tts == "piper":
            tts_provider = PiperTTSProvider(config, logger)
        elif config.providers.tts == "gtts":
            tts_provider = GTTSProvider(config, logger)
        elif config.providers.tts == "edge":
            tts_provider = EdgeTTSProvider(config, logger)
        else:
            raise ValueError(f"Unsupported narration provider: {config.providers.tts}")

        self.audio_engine = AudioEngine(config, tts_provider, logger)
        self.sound_engine = SoundEngine(config, logger)
        self.subtitle_engine = SubtitleEngine(config, logger)
        self.video_engine = VideoEngine(config, CameraEngine(), logger)
        self.publishing_engine = PublishingEngine(config, logger)

    async def run(self, story: Story | None = None) -> RenderResult:
        self.config.ensure_directories()
        self.logger.info("Starting Slavic Horror Engine v2")

        # A supplied file/fixture may contain private or third-party creative material.
        # External processing is permitted here only for this pipeline's original generated story.
        self.image_engine.hero_provider = (None if story is not None else CloudflareHero.from_env(
            os.environ, self.image_engine.provider, self.config.video.size, self.logger))
        story = story if story is not None else self.story_engine.generate()
        story_path = self.publishing_engine.write_story(story)
        social_paths = self.publishing_engine.write_social_files(story)

        image_paths = self.image_engine.generate_scene_images(story)
        thumbnail_path = self.image_engine.generate_thumbnail(story)

        lines = story.narration_lines()
        audio_paths = await self.audio_engine.generate_voiceovers(lines)

        assets, durations = self._build_scene_assets(story, image_paths, audio_paths)
        if director_enabled():
            video_path = self.video_engine.render(assets, self.config.paths.output / "video.mp4")
            durations = list(self.video_engine.last_rendered_slide_durations)
            if len(durations) != len(lines) or not all(d > 0 for d in durations):
                raise RuntimeError("Rendered timeline does not match the narration lines")
            subtitle_path = self.subtitle_engine.write_srt(lines, durations)
        else:
            # Preserve the scheduled job's narration-time SRT/metadata until promotion.
            subtitle_path = self.subtitle_engine.write_srt(lines, durations)
            video_path = self.video_engine.render(assets, self.config.paths.output / "video.mp4")
        duration = sum(durations)

        result = RenderResult(
            video_path=video_path,
            thumbnail_path=thumbnail_path,
            story_path=story_path,
            metadata_path=self.config.paths.output / "metadata.json",
            youtube_path=social_paths["youtube"],
            instagram_path=social_paths["instagram"],
            tiktok_path=social_paths["tiktok"],
            hashtags_path=social_paths["hashtags"],
            subtitle_path=subtitle_path,
            duration=duration,
            scene_count=len(assets),
        )
        metadata_path = self.publishing_engine.write_metadata(story, result)
        return result.model_copy(update={"metadata_path": metadata_path})

    def _build_scene_assets(
        self,
        story,
        image_paths: list[Path],
        audio_paths: list[Path],
    ) -> tuple[list[SceneAssets], list[float]]:
        assets: list[SceneAssets] = []
        durations: list[float] = []
        
        lines = story.narration_lines()
        expected = len(story.scenes) + 2
        if not (len(lines) == len(image_paths) == len(audio_paths) == expected):
            raise RuntimeError(
                f"Expected {expected} narrated slides; "
                f"got {len(image_paths)} illustrations and {len(audio_paths)} audio tracks"
            )
        if len(set(image_paths)) != expected or len(set(audio_paths)) != expected:
            raise RuntimeError("Each slide must have its own illustration and audio track")

        for index, (text, image_path, audio_path) in enumerate(
            zip(lines, image_paths, audio_paths, strict=True)
        ):
            final = index == expected - 1
            duration = self.video_engine.audio_duration(audio_path)
            durations.append(duration)
            ambient, accent, whisper = self.sound_engine.prepare_scene_layers(
                index, text, duration, is_final_scene=final
            )
            stinger = self.sound_engine.prepare_final_stinger(index, text, duration) if final else None
            subtitle_image = self.subtitle_engine.burn(image_path, text, index)
            assets.append(SceneAssets(
                index=index, text=text, image_path=image_path, subtitle_image_path=subtitle_image,
                audio_path=audio_path, ambient_path=ambient, accent_path=accent,
                whisper_path=whisper, stinger_path=stinger, duration=duration,
            ))
        return assets, durations
