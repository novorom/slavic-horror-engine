from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

from core.engines.publishing_engine import PublishingEngine, _social_video_captions
from core.models.story import Story


def _fixture() -> Story:
    path = Path(__file__).resolve().parents[1] / "scripts" / "fixtures" / "leshy-y-el-farol.json"
    return Story.model_validate_json(path.read_text(encoding="utf-8"))


def test_platform_captions_include_figure_and_original_hook_without_polluting_youtube(tmp_path):
    story = _fixture()
    story.social.instagram_caption = "Genérico #fyp"
    story.social.tiktok_caption = "Genérico #viral"
    cfg = SimpleNamespace(paths=SimpleNamespace(output=tmp_path))
    files = PublishingEngine(cfg, logging.getLogger(__name__)).write_social_files(story)
    instagram = files["instagram"].read_text(encoding="utf-8")
    tiktok = files["tiktok"].read_text(encoding="utf-8")
    headline = "El Leshy y el farol | Cuento de terror del folclore eslavo"
    tags = "#Leshy #FolcloreEslavo #CuentosDeTerror #LeyendasEslavas"
    assert instagram == f"{headline}\n\n{story.scenes[0].text}\n\n{tags}\n"
    assert tiktok == f"{headline}\n\n{story.hook}\n\n{tags}\n"
    shared = " ".join(story.social.hashtags)
    assert files["youtube"].read_bytes() == (
        f"{story.social.youtube_title}\n\n{story.social.youtube_description}\n\n{shared}\n"
    ).encode()
    assert files["hashtags"].read_bytes() == f"{shared}\n".encode()


def test_platform_captions_keep_figure_missing_from_title_and_fallback_for_empty_hook():
    story = _fixture()
    story.title = "La casa junto al bosque"
    story.monster = "Baba Yagá"
    story.hook = ""
    instagram, tiktok = _social_video_captions(story)
    assert instagram == tiktok
    assert instagram.startswith("La casa junto al bosque (Baba Yagá) |")
    assert instagram.splitlines()[-1].split() == [
        "#BabaYaga", "#FolcloreEslavo", "#CuentosDeTerror", "#LeyendasEslavas",
    ]


def test_tiktok_does_not_duplicate_a_figure_already_in_title():
    story = _fixture()
    story.title = "La casa de Bába Yagá"
    story.monster = "Baba Yaga"
    story.hook = f"¿Oíste eso? #fyp"
    _, tiktok = _social_video_captions(story)
    assert tiktok.startswith("La casa de Bába Yagá |")
    assert "\n\n¿Oíste eso?\n\n" in tiktok
    assert "#fyp" not in tiktok
