from core.config import ProjectConfig
from core.providers.gemini_provider import GeminiStoryProvider
from core.utils.logging import configure_logging


def test_fallback_story_is_valid(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    config = ProjectConfig.load("settings.yaml")
    logger = configure_logging(config)
    provider = GeminiStoryProvider(config, logger)

    story = provider.generate_story("Leshy")

    assert story.monster == "Leshy"
    assert len(story.scenes) >= 4
    assert story.social.youtube_title
    assert story.ending_question.endswith("?")
    assert story.narration_lines()[-1] == story.ending_question

def test_cold_open_prompt_keeps_existing_story_shape() -> None:
    import json
    from core.prompts.story import STORY_USER_PROMPT

    prompt = STORY_USER_PROMPT.format(monster="Leshy", scene_count=8)
    assert "first spoken line" in prompt
    assert "at most 12 words" in prompt
    assert "actually happens in this episode" in prompt
    assert "No greeting, channel intro" in prompt
    shape = json.loads(prompt.split("Return this exact JSON shape:", 1)[1])
    assert shape["monster"] == "Leshy"
    assert {"hook", "scenes", "ending_question", "social"} <= shape.keys()


def test_invalid_hook_uses_grounded_local_story(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    config = ProjectConfig.load("settings.yaml")
    provider = GeminiStoryProvider(config, configure_logging(config))
    scenes = [
        {"text": "El farol se apagó junto al río."},
        {"text": "Algo golpeó por debajo de la madera."},
        {"text": "El agua se quedó inmóvil."},
        {"text": "Volvieron sin el farol."},
    ]

    for hook in (" ", "EL FAROL se apagó   junto al río.", "palabra " * 13):
        story = provider._coerce_story({"hook": hook, "scenes": scenes}, "Leshy")
        assert story.hook == "Bajo el hielo negro, algo respiró."
        assert story.narration_lines()[0] == story.hook
        assert story.hook != story.scenes[0].text
        assert any("respira debajo del hielo negro" in scene.text for scene in story.scenes)

    story = provider._coerce_story({"hook": "Algo apagó el farol desde el agua.", "scenes": scenes}, "Leshy")
    assert story.hook == "Algo apagó el farol desde el agua."
    assert story.scenes[0].text == scenes[0]["text"]
    assert len(story.scenes) == len(scenes)


def test_local_fallback_opens_on_story_action(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    config = ProjectConfig.load("settings.yaml")
    provider = GeminiStoryProvider(config, configure_logging(config))
    story = provider.generate_story("Leshy")

    assert story.narration_lines()[0] == "Bajo el hielo negro, algo respiró."
    assert len(story.hook.split()) <= 12
    assert any("respira debajo del hielo negro" in scene.text for scene in story.scenes)
