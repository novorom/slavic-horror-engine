import logging

import numpy as np
import pytest
from PIL import Image,ImageDraw

from core.config import ProjectConfig
from core.engines.camera_engine import CameraEngine
from core.engines.subtitle_engine import SubtitleEngine
from core.engines.video_engine import VideoEngine


@pytest.fixture(autouse=True)
def enable_director(monkeypatch):
    monkeypatch.setenv("FOLKLORE_DIRECTOR_V2", "1")


def test_interior_text_stays_locked_over_moving_art(tmp_path):
    cfg = ProjectConfig(root=tmp_path)
    cfg.video.width, cfg.video.height = 192, 336
    cfg.paths.cache = tmp_path / "cache"
    art = Image.new("RGB",cfg.video.size,(41,56,61))
    draw = ImageDraw.Draw(art)
    for x in range(0,192,10):
        draw.line((x,0,x,335),fill=(160,110,60),width=3)
    path=tmp_path / "frame.png"; art.save(path)
    overlay=SubtitleEngine(cfg,logging.getLogger()).overlay("¿Quién dejó la llave aquí?",2)
    opaque=np.asarray(overlay)[...,3] == 255
    assert opaque.any()
    with VideoEngine(cfg,CameraEngine(),logging.getLogger())._animated_image_clip(
            path,2,2,caption=overlay) as clip:
        a,b=clip.get_frame(0.0),clip.get_frame(1.95)
        assert np.array_equal(a[opaque],b[opaque])
        assert np.abs(a[:150].astype(float)-b[:150]).mean()>1
    x1,y1,x2,y2=overlay.getbbox()
    assert 0 < x1 < x2 < cfg.video.width * .87
    assert cfg.video.height*.35 < y1 < y2 < cfg.video.height*.82

def test_clue_hold_and_bounded_zoom():
    camera=CameraEngine()
    m=camera.move_for_scene(4)
    assert camera.interpolate(m,0,3) == camera.interpolate(m,2.9,3)
    assert max(max(camera.move_for_scene(i).start_zoom,camera.move_for_scene(i).end_zoom)
               for i in range(1,9)) <= 1.055
