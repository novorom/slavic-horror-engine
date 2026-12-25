"""Local A/B for one ORIGINAL fixed episode. No public delivery or generative API calls."""
import argparse
import asyncio
import logging
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.config import ProjectConfig
from core.models.story import Story
from core.pipeline import SlavicHorrorPipeline


async def run(output, *, factory=SlavicHorrorPipeline):
    output = Path(output).resolve()
    # Do not overwrite any previously generated or published material.
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    story = Story.model_validate_json((ROOT / "scripts/fixtures/director-bell-preview.json").read_text())
    for name, flag in (("control", "0"), ("director", "1")):
        cfg = ProjectConfig.load(ROOT / "settings.yaml", load_env=False)
        cfg.paths.output = output / name
        cfg.paths.logs = output / name / "logs"
        cfg.paths.cache = output / name / "cache"
        with patch.dict(os.environ, {"FOLKLORE_DIRECTOR_V2":flag, "FOLKLORE_CF_HERO":"0"}):
            pipe = factory(cfg, logging.getLogger("director-preview"))
            # Compare the same spoken episode. No music, accents, or stingers in either audition.
            pipe.sound_engine.prepare_scene_layers = lambda *a, **k: (None, None, None)
            pipe.sound_engine.prepare_final_stinger = lambda *a, **k: None
            await pipe.run(story=story.model_copy(deep=True))
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, help="New directory for two private renders")
    print(asyncio.run(run(cli.parse_args().output)))
