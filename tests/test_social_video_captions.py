from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

from core.engines.publishing_engine import PublishingEngine, _video_captions
from core.models.story import Story


def _fixture() -> Story:
    path = Path(__file__).resolve().parents[1] / "scripts" / "fixtures" / "leshy-y-el-farol.json"
    return Story.model_validate_json(path.read_text(encoding="utf-8"))


def test_platform_captions_include_figure_and_original_hook_with_a_grounded_youtube_description(tmp_path):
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
    title, description = files["youtube"].read_text(encoding="utf-8").split("\n", 1)
    assert title == "El Leshy y el farol | Folclore eslavo"
    assert description.strip() == f"{story.scenes[0].text}\n\n{story.hook}\n\n#Leshy #FolcloreEslavo #CuentosDeTerror"
    assert files["hashtags"].read_bytes() == f"{shared}\n".encode()


def test_platform_captions_keep_figure_missing_from_title_and_fallback_for_empty_hook():
    story = _fixture()
    story.title = "La casa junto al bosque"
    story.monster = "Baba Yagá"
    story.hook = ""
    _, instagram, tiktok = _video_captions(story)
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
    _, _, tiktok = _video_captions(story)
    assert tiktok.startswith("La casa de Bába Yagá |")
    assert "\n\n¿Oíste eso?\n\n" in tiktok
    assert "#fyp" not in tiktok


def test_youtube_title_is_single_line_and_within_limit():
    story = _fixture()
    story.title = "<" + "Una casa en el bosque " * 12 + ">\n"
    story.monster = "Baba Yagá"
    youtube, _, _ = _video_captions(story)
    title, description = youtube.split("\n", 1)
    assert len(title) <= 100
    assert "<" not in title and ">" not in title
    assert title.endswith("(Baba Yagá) | Folclore eslavo")
    assert len(description.encode("utf-8")) <= 5000
