from __future__ import annotations

import logging

import numpy as np
from PIL import Image, ImageDraw

from core.config import ProjectConfig
from core.engines.camera_engine import CameraEngine
from core.engines.subtitle_engine import SubtitleEngine
from core.engines.video_engine import VideoEngine


def test_bookends_move_art_without_moving_or_fading_captions(tmp_path):
    log = logging.getLogger("test-bookends")
    config = ProjectConfig(root=tmp_path)
    config.paths.cache = tmp_path / "cache"
    config.video.width, config.video.height = 192, 336
    image = Image.new("RGB", config.video.size, (85, 100, 110))
    ImageDraw.Draw(image).ellipse((28, 12, 150, 178), fill=(242, 188, 52))
    path = tmp_path / "illustration.png"
    image.save(path)
    caption = SubtitleEngine(config, log).overlay("El farol se apaga.", 0)
    opaque = np.asarray(caption)[..., 3] == 255
    assert opaque.any()
    engine = VideoEngine(config, CameraEngine(), log)
    for bookend in ("opening", "ending"):
        with engine._animated_image_clip(path, 0, 3.0, bookend=bookend, caption=caption) as clip:
            before, after = clip.get_frame(0.0), clip.get_frame(2.98)
            assert clip.duration == 3.0
            assert np.array_equal(before[opaque], after[opaque])
            assert np.abs(before[:150].astype(float) - after[:150]).mean() > 2
            if bookend == "ending":
                assert after[:150].mean() < before[:150].mean() * 0.24
