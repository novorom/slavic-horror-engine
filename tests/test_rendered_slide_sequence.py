"""Reproduce the production scene assembly and ffmpeg encoding using offline fixtures."""
from __future__ import annotations

import logging
import wave
from io import BytesIO

import moviepy as mp
import pytest
from PIL import Image, ImageDraw

from core.config import ProjectConfig
from core.models.story import SocialMetadata, Story, StoryScene
from core.pipeline import SlavicHorrorPipeline
from core.providers.pollinations_provider import PollinationsImageProvider

COLORS = ("#1b59a9", "#bd561a", "#167250", "#b02b45", "#4934b6",
          "#964887", "#2c7d7e", "#c68321", "#6f8e20", "#3c3757", "#2475ab")


def fixture_frame(color):
    image = Image.new("RGB", (192, 336), color)
    draw = ImageDraw.Draw(image)
    draw.ellipse((35, 18, 152, 134), fill="#ffe2a0")
    draw.polygon(((0, 272), (89, 190), (191, 265), (191, 335), (0, 335)), fill="#26313d")
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def test_complete_encoded_episode_and_guard(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    config = ProjectConfig.load("settings.yaml", load_env=False)
    config.video.width, config.video.height = 192, 336
    config.video.fps, config.video.preset = 12, "ultrafast"
    config.paths.cache, config.paths.output = tmp_path / "cache", tmp_path / "output"
    config.paths.logs = tmp_path / "logs"
    story = Story(
        title="El duende del bosque", monster="Leshy", hook="El bosque susurra.",
        scenes=[StoryScene(index=i, text=f"Camina en la niebla. Escena {i}.", image_prompt=f"Wide shot {i}")
                for i in range(1, 9)],
        ending_question="¿Qué escuchaste en el bosque?",
        social=SocialMetadata(youtube_title="El duende", youtube_description="Sinopsis",
                              instagram_caption="Vista previa", tiktok_caption="Prueba"),
    )
    monkeypatch.setenv("POLLINATIONS_API_KEY", "fixture-not-a-token")
    calls = []

    def fixture_request(url, **kwargs):
        n = len(calls)
        calls.append(url)
        assert kwargs["allow_redirects"] is False
        return SimpleNamespace(status_code=200, headers={"Content-Type": "image/png"},
                               content=fixture_frame(COLORS[n]), raise_for_status=lambda: None)

    monkeypatch.setattr("core.providers.pollinations_provider.requests.get", fixture_request)
    pipeline = SlavicHorrorPipeline(config, logging.getLogger("test-render"))
    monkeypatch.setattr(pipeline.story_engine, "generate", lambda: story)
    monkeypatch.setattr(pipeline.sound_engine, "prepare_scene_layers", lambda *_a, **_kw: (None, None, None))
    monkeypatch.setattr(pipeline.sound_engine, "prepare_final_stinger", lambda *_a: None)

    async def wav_fixtures(lines):
        audios = []
        for i, _ in enumerate(lines):
            path = tmp_path / f"voice_{i:02}.wav"
            with wave.open(str(path), "wb") as target:
                target.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
                target.writeframes(b"\0\0" * (22500 + i * 100))
            audios.append(path)
        return audios

    monkeypatch.setattr(pipeline.audio_engine, "generate_voiceovers", wav_fixtures)
    result = asyncio.run(pipeline.run())
    assert result.scene_count == 10
    assert len(calls) == 11  # 10 story slides and one separate thumbnail
    assert len(list((config.paths.cache / "images").glob("scene_*.jpg"))) == 10
    assert result.video_path.is_file()
    assert not list(config.paths.output.glob("*.unverified.mp4"))

    # Wrong/blank encode of the correct duration must not pass the publishing gate.
    with mp.ColorClip(config.video.size, color=(0, 0, 0), duration=1) as bad:
        corrupt = tmp_path / "bad-video.mp4"
        bad.write_videofile(str(corrupt), fps=config.video.fps, logger=None)
        with mp.ColorClip(config.video.size, color=(206, 85, 24), duration=1) as expected:
            with pytest.raises(RuntimeError, match="does not match"):
                pipeline.video_engine._verify_render(corrupt, [expected])
    with pytest.raises(RuntimeError, match="Expected 10 narrated slides"):
        pipeline._build_scene_assets(story, [], [])


def test_missing_key_and_replacement_provider_never_write_placeholder(tmp_path, monkeypatch):
    config = ProjectConfig(root=tmp_path)
    config.paths.cache = tmp_path / "cache"
    path = tmp_path / "scene.jpg"
    provider = PollinationsImageProvider(config, logging.getLogger("test-render"))
    monkeypatch.delenv("POLLINATIONS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="missing"):
        provider.generate_image("forest", path)
    assert not path.exists()
