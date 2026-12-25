import asyncio
import json
import logging
import os
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import yaml

from core.director import director_enabled
from core.engines.camera_engine import CameraEngine
from core.engines.publishing_engine import _video_captions
from core.engines.story_engine import StoryEngine
from core.models.story import Story
from core.prompts.story import STORY_SYSTEM_PROMPT, STORY_USER_PROMPT, selected_story_prompts
from scripts.private_director_preview import run as preview

ROOT=Path(__file__).resolve().parents[1]
def example():
    return Story.model_validate_json((ROOT/"scripts/fixtures/director-bell-preview.json").read_text())

@pytest.mark.parametrize("value",[None,"","0","true","yes","01"])
def test_default_and_nonexplicit_values_keep_legacy(monkeypatch,value):
    if value is None: monkeypatch.delenv("FOLKLORE_DIRECTOR_V2",raising=False)
    else: monkeypatch.setenv("FOLKLORE_DIRECTOR_V2",value)
    s=example()
    assert not director_enabled()
    assert selected_story_prompts()==(STORY_SYSTEM_PROMPT,STORY_USER_PROMPT)
    assert "ÚLTIMA ESCENA — PREGUNTA VIRAL" in selected_story_prompts()[1]
    assert "opening_image_prompt" not in s.as_json_dict()
    assert not _video_captions(s)[2].startswith(s.hook)
    assert CameraEngine().move_for_scene(2).end_zoom == 1.085
    cfg=Mock(); cfg.story.monsters=["Leshy","Bannik"]
    with patch.dict(os.environ,{"GITHUB_EVENT_NAME":"schedule","GITHUB_RUN_NUMBER":"118"}), \
         patch("core.engines.story_engine.random.choice",return_value="Leshy") as choose:
        provider=Mock(); provider.generate_story.return_value=s
        StoryEngine(cfg,provider,logging.getLogger()).generate()
        choose.assert_called_once_with(cfg.story.monsters)

def test_view_and_model_inputs_do_not_leak_between_modes(monkeypatch):
    s=example()
    monkeypatch.setenv("FOLKLORE_DIRECTOR_V2","1")
    assert director_enabled()
    assert "opening_image_prompt" in selected_story_prompts()[1]
    assert "opening_image_prompt" in s.as_json_dict()
    assert _video_captions(s)[2].startswith(s.hook)
    assert CameraEngine().move_for_scene(2).start_zoom == 1.055
    monkeypatch.delenv("FOLKLORE_DIRECTOR_V2")
    assert "opening_image_prompt" not in selected_story_prompts()[1]
    assert "opening_image_prompt" not in s.as_json_dict()

def test_preview_is_same_input_separate_outputs_and_never_uses_cloud(monkeypatch,tmp_path):
    seen=[]
    class LocalHarness:
        def __init__(self,cfg,log): self.cfg=cfg; self.sound_engine=Mock()
        async def run(self,*,story):
            assert os.environ["FOLKLORE_CF_HERO"]=="0"
            assert self.sound_engine.prepare_scene_layers("",0,0)==(None,None,None)
            assert self.sound_engine.prepare_final_stinger("",0,0) is None
            seen.append((director_enabled(),story.hook,self.cfg.paths.output,self.cfg.paths.cache))
    root=tmp_path/"private"
    asyncio.run(preview(root,factory=LocalHarness))
    assert [r[0] for r in seen]==[False,True] and seen[0][1]==seen[1][1]
    assert seen[0][2:]!=seen[1][2:] and all(r[2].is_relative_to(root) for r in seen)
    with pytest.raises(FileExistsError): asyncio.run(preview(root,factory=LocalHarness))

def test_public_repository_preview_job_is_private_only_and_not_a_source_workflow():
    workflows=ROOT/".github/workflows"
    read=lambda name: yaml.load((workflows/name).read_text(),Loader=yaml.BaseLoader)
    wf=read("director-private-preview.yml");job=wf["jobs"]["preview"]
    assert set(wf["on"])=={"workflow_dispatch"}
    assert "github.event.repository.private == true" in job["if"]
    assert "inputs.confirm_private_preview == true" in job["if"]
    assert wf["on"]["workflow_dispatch"]["inputs"]["confirm_private_preview"]["default"]=="false"
    preview_steps=json.dumps(job["steps"])
    for excluded in ("secrets.", "youtube_uploader.py","publish_extra_social","--publish","--live"):
        assert excluded not in preview_steps
    assert wf["permissions"]=={"contents":"read"}
    for sub in ("buffer-tiktok.yml","instagram-folklore-reel.yml"):
        source=read(sub)["on"]["workflow_run"]["workflows"]
        assert wf["name"] not in source and "Daily Horror Reel Upload" in source
    prod=read("youtube-upload.yml")
    env=next(s["env"] for s in prod["jobs"]["generate-and-upload"]["steps"] if s.get("name")=="Generate video")
    assert env["FOLKLORE_DIRECTOR_V2"]=="0"
    # The paired-lane PR intentionally wires the schedule; the standalone preview still has no token.
    assert env["FOLKLORE_CF_HERO"] == "${{ vars.FOLKLORE_CF_HERO || '0' }}"
    assert env["FOLKLORE_CF_TOKEN"] == (
        "${{ github.event_name == 'schedule' && github.run_attempt == '1' && "
        "vars.FOLKLORE_CF_HERO == '1' && vars.CF_PAIRED_BUDGET_PROTOCOL == 'utc-lanes-v1' && "
        "vars.FOLKLORE_CF_ACCOUNT_ID != '' && "
        "vars.FOLKLORE_CF_CONFIRMED_FREE_ACCOUNT == vars.FOLKLORE_CF_ACCOUNT_ID && "
        "secrets.FOLKLORE_CF_TOKEN || '' }}"
    )
