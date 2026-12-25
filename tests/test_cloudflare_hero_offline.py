import base64
from datetime import date
from io import BytesIO
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from PIL import Image, ImageDraw

from core.engines.image_engine import ImageEngine
from core.providers.cloudflare_hero import CloudflareHero, HeroMotif, motif_from_prompt, approved, SIZE

ACCOUNT="b"*32
ENV={"FOLKLORE_CF_HERO":"1","FOLKLORE_CF_ACCOUNT_ID":ACCOUNT,"FOLKLORE_CF_TOKEN":"local-test",
     "FOLKLORE_CF_CONFIRMED_FREE_ACCOUNT":ACCOUNT,"FOLKLORE_CF_FREE_CHECKED_UTC":"2026-12-24"}

def test_default_off_and_explicit_current_free_attestation():
    today=date(2026,12,25)
    assert not approved({},today)
    assert approved(ENV,today)
    for k,v in [("FOLKLORE_CF_TOKEN",""),("FOLKLORE_CF_CONFIRMED_FREE_ACCOUNT","a"*32),
                ("FOLKLORE_CF_FREE_CHECKED_UTC","2026-12-11"),("FOLKLORE_CF_FREE_CHECKED_UTC","2027-01-01"),
                ("FOLKLORE_CF_FREE_CHECKED_UTC","bad"),("GITHUB_RUN_ATTEMPT","2"),("FOLKLORE_CF_HERO","0")]:
        assert not approved(ENV|{k:v},today)

def encoded_photo(size=SIZE):
    pic=Image.new("RGB",size,"#314e5a")
    ImageDraw.Draw(pic).rectangle((size[0]//3,0,size[0]//2,size[1]), fill="#ffe2aa")
    b=BytesIO();pic.save(b,format="PNG")
    return base64.b64encode(b.getvalue()).decode()

class Response:
    def __init__(self,status,body):self.status_code=status;self.body=body
    def __enter__(self):return self
    def __exit__(self,*_):return False
    def iter_content(self,n):yield self.body

def envelope(b64):
    return json.dumps({"success":True,"result":{"image":b64}}).encode()

def hero(result):
    local=Mock();local.is_safe_image.return_value=True
    transport=Mock(return_value=result)
    return CloudflareHero(ACCOUNT,"offline-only",local,(192,336),logging.getLogger(),transport),transport

def test_text_only_closed_vocabulary_every_time_and_no_third_attempt():
    h,t=hero(Response(200,envelope(encoded_photo())))
    raw = "A lantern marked PRIVATE_NAME, owner@example.test, https://private.test/keynote."
    motif = motif_from_prompt(raw)
    assert motif is HeroMotif.LANTERN
    assert h.try_frame("opening", raw) is None  # not even an allowed literal from an untyped caller
    assert h.try_frame("opening", motif.value) is None
    assert h.try_frame("interior", motif) is None
    t.assert_not_called()
    assert h.try_frame("opening", motif).size == (192,336)
    assert h.try_frame("opening", motif) is None
    assert h.try_frame("ending", motif).size == (192,336)
    assert h.try_frame("ending", motif) is None and t.call_count == 2
    for call, shot in zip(t.call_args_list, ("A wide establishing shot", "A tight detail shot")):
        fields = call.kwargs["files"]
        assert set(fields) == {"prompt", "width", "height"}
        assert fields["prompt"] == (None, shot + " of an old oil lantern. Illustrated Slavic folktale, "
                                    "amber and teal oil painting. One clear subject; no words or lettering.")
        assert call.kwargs["allow_redirects"] is False


@pytest.mark.parametrize("free_text,expected", [
    ("Campana roja", HeroMotif.BELL), ("An upside-down boot", HeroMotif.BOOT),
    ("Snow and blue shadows", None), ("A bell next to a boot", None),
    ("Bluebell woods", None), ("well done", None), ("old key" * 400, None), (None,None),
])
def test_only_one_unambiguous_authored_motif_can_leave(free_text,expected):
    assert motif_from_prompt(free_text) is expected

@pytest.mark.parametrize("response",[
    Response(403,b""),Response(429,b""),Response(503,b""),Response(200,b"not JSON"),
    Response(200,envelope("not base64")),Response(200,envelope(encoded_photo((8,8)))),
    Response(200,b'{"result":{"image":null}}'),Response(302,b"")])
def test_failure_never_retries_or_uses_more_credits(response):
    h,t=hero(response)
    assert h.try_frame("opening",HeroMotif.BELL) is None
    assert h.try_frame("ending",HeroMotif.BELL) is None and t.call_count==1

def test_same_safety_filter_is_applied_and_no_reference_retained():
    h,t=hero(Response(200,envelope(encoded_photo())))
    h.local.is_safe_image.return_value=False
    assert h.try_frame("opening",HeroMotif.BELL) is None
    h.local.is_safe_image.assert_called_once()
    assert h.try_frame("ending",HeroMotif.BELL) is None

def test_timeout_aborts_episode_without_logging_tokens(caplog):
    import requests
    h,t=hero(None)
    t.side_effect=requests.Timeout("Bearer SECRET; retry")
    with caplog.at_level(logging.WARNING):
        assert h.try_frame("opening",HeroMotif.BELL) is None
        assert h.try_frame("ending",HeroMotif.BELL) is None
    assert t.call_count==1 and "SECRET" not in caplog.text and "offline-only" not in caplog.text

def test_missing_remote_or_external_images_never_required():
    h,t=hero(Response(200,envelope(encoded_photo())))
    assert h.try_frame("ending",HeroMotif.BELL).size==(192,336)
    assert "input_image_0" not in t.call_args.kwargs["files"]


SMALL = (96, 168)


def painted(index, size=SMALL):
    # Deliberately simple, distinct synthetic bars; no image model or asset download.
    image = Image.new("RGB", size, "#224466")
    x = 4 + index * 10
    ImageDraw.Draw(image).rectangle((x, 4, x + 8, size[1] - 8), fill="#ffd577")
    return image


def episode(tmp_path, monkeypatch, optional, opening="the bell", ending="a boot"):
    monkeypatch.setenv("FOLKLORE_DIRECTOR_V2", "1")
    local = Mock()
    saved = {}
    def produce(prompt, path):
        painted(len(saved)).save(path, quality=95, optimize=True)
        saved[path] = path.read_bytes()
        return path
    local.generate_image.side_effect = produce
    cfg = SimpleNamespace(paths=SimpleNamespace(cache=tmp_path, output=tmp_path),
                          video=SimpleNamespace(size=SMALL))
    engine = ImageEngine(cfg, local, logging.getLogger(__name__))
    engine.hero_provider = optional
    story = SimpleNamespace(monster="Private Name", opening_image_prompt=opening,
                            ending_image_prompt=ending,
                            scenes=[SimpleNamespace(index=1, image_prompt="private interior")])
    return engine, story, saved


@pytest.mark.parametrize("failure", ["first-local", "future-interior", "future-ending", "reencoded",
                                      "blank", "wrong-size", "invalid-file", "save-refusal", "request-refusal"])
def test_bad_optional_candidate_never_touches_local_episode_or_retries(tmp_path, monkeypatch, failure):
    optional = Mock()
    engine, story, saved = episode(tmp_path, monkeypatch, optional)
    def attempt(slot, motif):
        assert slot == "opening" and motif is HeroMotif.BELL
        assert len(saved) == 3  # opening, middle AND ending already safely on disk
        if failure in ("first-local", "future-interior", "future-ending", "reencoded"):
            i = {"first-local": 0, "future-interior": 1, "future-ending": 2, "reencoded": 1}[failure]
            if failure != "reencoded":
                return painted(i)
            with Image.open(list(saved)[i]) as jpeg:
                return jpeg.copy()  # second JPEG encode changes pixels, not the scene
        if failure == "blank": return Image.new("RGB", SMALL)
        if failure == "wrong-size": return painted(3,(72,100))
        if failure == "request-refusal": return None
        candidate = Mock()
        if failure == "save-refusal":
            candidate.save.side_effect = OSError("private material: do not log")
        else:
            candidate.save.side_effect = lambda path, **_: path.write_bytes(b"not a JPEG")
        return candidate
    optional.try_frame.side_effect = attempt
    paths = engine.generate_scene_images(story)
    assert len(paths) == 3 and all(p.read_bytes() == saved[p] for p in paths)
    assert set(engine.image_dir.iterdir()) == set(paths)
    optional.try_frame.assert_called_once_with("opening",HeroMotif.BELL)
    assert engine.provider.generate_image.call_count == 3


def test_accepted_opening_then_duplicate_ending_keeps_local_ending(tmp_path, monkeypatch):
    optional = Mock()
    engine, story, saved = episode(tmp_path, monkeypatch, optional)
    optional.try_frame.side_effect = [painted(5), painted(5)]
    paths = engine.generate_scene_images(story)
    assert paths[0].read_bytes() != saved[paths[0]]
    assert all(p.read_bytes() == saved[p] for p in paths[1:])
    assert [c.args for c in optional.try_frame.call_args_list] == [
        ("opening", HeroMotif.BELL), ("ending", HeroMotif.BOOT)]
    assert len({engine._visual_digest(p) for p in paths}) == len(paths)
    assert set(engine.image_dir.iterdir()) == set(paths)


def test_two_good_candidates_replace_only_endpoints_and_thumbnail_is_local(tmp_path, monkeypatch):
    optional = Mock()
    engine, story, saved = episode(tmp_path, monkeypatch, optional)
    optional.try_frame.side_effect = [painted(5), painted(7)]
    paths = engine.generate_scene_images(story)
    assert [p.read_bytes() == saved[p] for p in paths] == [False, True, False]
    thumb = engine.generate_thumbnail(story)
    assert thumb.read_bytes() == saved[thumb] and optional.try_frame.call_count == 2


def test_unknown_or_ambiguous_cues_never_attempt_either_slot(tmp_path, monkeypatch):
    optional = Mock()
    engine, story, saved = episode(tmp_path, monkeypatch, optional, "secret text", "key and boot")
    paths = engine.generate_scene_images(story)
    optional.try_frame.assert_not_called()
    assert all(p.read_bytes() == saved[p] for p in paths)


def test_opt_out_remains_all_local_and_old_duplicate_guard_still_applies(tmp_path, monkeypatch):
    engine, story, saved = episode(tmp_path, monkeypatch, None)
    paths = engine.generate_scene_images(story)
    assert all(p.read_bytes() == saved[p] for p in paths)
    def duplicate(prompt, path):
        painted(1).save(path); return path
    engine.provider.generate_image.side_effect = duplicate
    with pytest.raises(RuntimeError, match="same illustration"):
        engine.generate_scene_images(story)


def test_supplied_story_clears_any_previous_provider_before_processing():
    import asyncio
    from core.pipeline import SlavicHorrorPipeline
    p = SlavicHorrorPipeline.__new__(SlavicHorrorPipeline)
    p.config, p.logger, p.image_engine = Mock(), Mock(), Mock()
    p.image_engine.hero_provider = object()
    p.publishing_engine = Mock()
    p.publishing_engine.write_story.side_effect = RuntimeError("stop before rendering")
    with patch("core.pipeline.CloudflareHero.from_env") as admission:
        with pytest.raises(RuntimeError, match="before rendering"):
            asyncio.run(p.run(story=Mock()))
    admission.assert_not_called()
    assert p.image_engine.hero_provider is None
