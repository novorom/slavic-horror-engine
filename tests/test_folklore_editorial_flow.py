"""Offline editorial checks: do not generate media or call a service."""
import asyncio
import json
import logging
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from core.engines.image_engine import ImageEngine
from core.engines.publishing_engine import _video_captions
from core.engines.story_engine import StoryEngine
from core.models.story import Story
from core.pipeline import SlavicHorrorPipeline
from core.prompts.story import selected_story_prompts

FIXTURE = Path(__file__).resolve().parents[1] / "scripts/fixtures/leshy-y-el-farol.json"

def story():
    s = Story.model_validate_json(FIXTURE.read_text())
    s.opening_image_prompt = "A single muddy boot hanging upside-down from a pine branch"
    s.ending_image_prompt = "The same muddy boot filled with fresh pine needles"
    return s

@patch.dict(os.environ, {"FOLKLORE_DIRECTOR_V2": "1"})
class EditorialFlow(unittest.TestCase):
    def test_prompt_contract_uses_separate_spoken_line_and_shots(self):
        p = selected_story_prompts()[1].format(monster="Leshy", scene_count=8)
        shape = json.loads(p.split("Return this exact JSON shape:", 1)[1])
        self.assertIn("opening_image_prompt", shape)
        self.assertIn("ending_image_prompt", shape)
        self.assertIn("Only the separate ending_question", p)

    def test_schedule_rotation_and_user_override(self):
        m = ["Leshy", "Bannik", "Gamayun", "Bannik"]
        provider = Mock()
        provider.generate_story.side_effect = lambda name: SimpleNamespace(title=name, scenes=[])
        engine = StoryEngine(SimpleNamespace(story=SimpleNamespace(monsters=m)), provider, logging.getLogger("test"))
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule"}):
            batch = []
            for n in range(10, 13):
                with patch.dict(os.environ, {"GITHUB_RUN_NUMBER": str(n)}):
                    batch.append(engine.generate().title)
                    self.assertEqual(engine.generate().title, batch[-1])
                    self.assertEqual(engine.generate("My figure").title, "My figure")
            self.assertEqual(set(batch), set(m))

    def test_first_and_last_images_show_actions_from_the_story(self):
        s = story()
        engine = ImageEngine.__new__(ImageEngine)
        engine.image_dir = Path("images"); engine.logger = logging.getLogger("test")
        engine._generate_checked = Mock(side_effect=lambda prompt,path: path)
        engine._visual_digest = lambda path: path.name
        paths = engine.generate_scene_images(s)
        calls = engine._generate_checked.call_args_list
        self.assertEqual(len(paths), len(s.scenes) + 2)
        self.assertEqual(calls[0].args[0], s.opening_image_prompt)
        self.assertEqual(calls[-1].args[0], s.ending_image_prompt)

    def test_social_copy_leads_with_action_not_series_tag(self):
        s = story()
        yt, ig, tt = _video_captions(s)
        self.assertEqual(tt.splitlines()[0], s.hook)
        self.assertEqual(ig.splitlines()[0], s.scenes[0].text)
        self.assertNotIn(s.ending_question, yt)
        self.assertLessEqual(len(yt.splitlines()[0]), 100)
        self.assertLessEqual(len(ig.splitlines()[-1].split()), 5)

    def test_actual_slide_timings_drive_srt_and_metadata(self):
        s = story()
        n = len(s.narration_lines())
        pipe = SlavicHorrorPipeline.__new__(SlavicHorrorPipeline)
        pipe.config = SimpleNamespace(ensure_directories=Mock(), paths=SimpleNamespace(output=Path("output")))
        pipe.logger = logging.getLogger("test")
        pipe.publishing_engine = Mock()
        pipe.publishing_engine.write_story.return_value=Path("story.json")
        pipe.publishing_engine.write_social_files.return_value={k:Path(k) for k in ("youtube","instagram","tiktok","hashtags")}
        pipe.publishing_engine.write_metadata.return_value=Path("metadata.json")
        pipe.image_engine = Mock(); pipe.image_engine.generate_thumbnail.return_value=Path("thumbnail.jpg")
        pipe.audio_engine = SimpleNamespace(generate_voiceovers=AsyncMock(return_value=[]))
        pipe._build_scene_assets=lambda *_: ([Mock() for _ in range(n)], [2.0]*n)
        pipe.video_engine=SimpleNamespace(render=Mock(return_value=Path("video.mp4")),last_rendered_slide_durations=[3.5]*n)
        pipe.subtitle_engine=SimpleNamespace(write_srt=Mock(return_value=Path("subtitles.srt")))
        result = asyncio.run(pipe.run(s))
        self.assertEqual(result.duration, 3.5*n)
        pipe.subtitle_engine.write_srt.assert_called_once_with(s.narration_lines(),[3.5]*n)

    def test_legacy_fixture_still_works(self):
        s = Story.model_validate_json(FIXTURE.read_text())
        self.assertEqual(s.opening_image_prompt, "")
        self.assertIn("Cuento de terror del folclore eslavo", _video_captions(s)[1])
