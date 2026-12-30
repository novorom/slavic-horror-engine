import base64
from datetime import date
from io import BytesIO
import json
import logging
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from PIL import Image, ImageDraw

from core.engines.image_engine import ImageEngine
from core.providers.cloudflare_hero import CloudflareHero, approved, SIZE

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

def test_two_attempts_same_episode_no_third_call_or_arbitrary_reference():
    h,t=hero(Response(200,envelope(encoded_photo())))
    assert h.try_frame("interior","no").__class__ is type(None)
    assert h.try_frame("opening","an original well").size==(192,336)
    assert h.try_frame("opening","again") is None
    assert h.try_frame("ending","the same well in sunlight").size==(192,336)
    assert h.try_frame("ending","repeat") is None and t.call_count==2
    first,second=t.call_args_list
    assert first.kwargs["allow_redirects"] is False
    assert first.kwargs["files"].keys()=={"prompt","width","height"}
    assert second.kwargs["files"]["input_image_0"][0]=="first-shot.jpg"
    with Image.open(BytesIO(second.kwargs["files"]["input_image_0"][1])) as ref:
        assert max(ref.size)<512 and not ref.getexif()

@pytest.mark.parametrize("response",[
    Response(403,b""),Response(429,b""),Response(503,b""),Response(200,b"not JSON"),
    Response(200,envelope("not base64")),Response(200,envelope(encoded_photo((8,8)))),
    Response(200,b'{"result":{"image":null}}'),Response(302,b"")])
def test_failure_never_retries_or_uses_more_credits(response):
    h,t=hero(response)
    assert h.try_frame("opening","original") is None
    assert h.try_frame("ending","original") is None and t.call_count==1

def test_same_safety_filter_is_applied_and_no_reference_retained():
    h,t=hero(Response(200,envelope(encoded_photo())))
    h.local.is_safe_image.return_value=False
    assert h.try_frame("opening","original") is None
    h.local.is_safe_image.assert_called_once()
    assert h._reference is None and h.try_frame("ending","original") is None

def test_engine_falls_back_to_local_and_keeps_interiors_offline(tmp_path):
    e=ImageEngine.__new__(ImageEngine)
    e.config=Mock();e.config.video.size=(192,336)
    e.hero_provider=Mock();e.hero_provider.try_frame.return_value=None
    e._hero_paths={tmp_path/"scene_00.jpg":"opening"}
    def fake_local(prompt,out):
        with Image.open(BytesIO(base64.b64decode(encoded_photo((192,336))))) as img: img.save(out)
        return out
    e.provider=Mock();e.provider.generate_image.side_effect=fake_local
    for name in ("scene_00.jpg","scene_02.jpg","thumbnail.jpg"):
        out=tmp_path/name
        assert e._generate_checked("synthetic QA",out)==out
    assert e.provider.generate_image.call_count==3
    e.hero_provider.try_frame.assert_called_once_with("opening","synthetic QA")

def test_timeout_aborts_episode_without_logging_tokens(caplog):
    import requests
    h,t=hero(None)
    t.side_effect=requests.Timeout("Bearer SECRET; retry")
    with caplog.at_level(logging.WARNING):
        assert h.try_frame("opening","an original clue") is None
        assert h.try_frame("ending","payoff") is None
    assert t.call_count==1 and "SECRET" not in caplog.text and "offline-only" not in caplog.text

def test_missing_remote_or_external_images_never_required():
    h,t=hero(Response(200,envelope(encoded_photo())))
    assert h.try_frame("ending","original ending").size==(192,336)
    assert "input_image_0" not in t.call_args.kwargs["files"]
