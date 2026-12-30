"""Only the manual producer can package a reel. Senders remain inert."""
import json
import subprocess
from pathlib import Path

import pytest
import yaml
from PIL import Image

from scripts.verify_reel import BLOCKED, unique_name, verify

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


def read(name):
    return yaml.load((WORKFLOWS / name).read_text(), Loader=yaml.BaseLoader)


@pytest.mark.parametrize("name", [
    "buffer-tiktok.yml", "instagram-folklore-reel.yml", "telegram-folklore.yml",
])
def test_permissionless_hold(name, tmp_path):
    workflow = read(name)
    assert workflow["permissions"] == {}
    assert "workflow_dispatch" in workflow["on"]
    if name in ("buffer-tiktok.yml", "instagram-folklore-reel.yml"):
        assert "workflow_run" in workflow["on"]
    assert set(workflow["jobs"]) == {"held"}
    job = workflow["jobs"]["held"]
    assert job.get("permissions", {}) == {}
    step, = job["steps"]
    assert "uses" not in step
    assert step["run"].strip().splitlines() == [
        'printf "%s\\n" "HELD/AWAIT_PRIVATE_DECISION" | tee -a "$GITHUB_STEP_SUMMARY"',
        "exit 78",
    ]
    result = subprocess.run(["bash", "-eu", "-c", step["run"]],
                            env={"GITHUB_STEP_SUMMARY": str(tmp_path / "summary")})
    assert result.returncode == 78


def test_artifact_only():
    producer = read("youtube-upload.yml")
    assert set(producer["on"]) == {"workflow_dispatch"}
    assert producer["permissions"] == {"contents": "read", "actions": "read"}
    assert set(producer["jobs"]) == {"generate"}
    steps = producer["jobs"]["generate"]["steps"]
    assert [step["uses"].split("@")[0] for step in steps if "uses" in step] == [
        "actions/checkout", "actions/setup-python", "actions/upload-artifact",
    ]
    assert all("continue-on-error" not in step for step in steps)
    assert "if" not in steps[-1]
    assert steps[-3]["run"] == "python main.py"
    assert "gh api --paginate" in steps[-2]["run"]
    assert "python scripts/verify_reel.py" in steps[-2]["run"]
    assert steps[-1]["uses"].startswith("actions/upload-artifact@")
    assert steps[-1]["with"]["name"] == "${{ steps.verify.outputs.name }}"
    assert set(steps[-1]["with"]["path"].split()) == {
        "output/video.mp4", "output/thumbnail.jpg", "output/instagram.txt",
        "output/subtitles.srt", "output/metadata.json",
    }
    for path in WORKFLOWS.glob("*.y*ml"):
        workflow = read(path.name)
        assert "schedule" not in workflow["on"]
        assert producer["name"] not in workflow["on"].get("workflow_run", {}).get("workflows", [])
        text = path.read_text().lower()
        if path.name == "youtube-upload.yml":
            text = text.replace("secrets.gemini_api_keys", "").replace("secrets.gemini_api_key", "")
        for forbidden in ("secrets.", "secrets[", "youtube_uploader", "publish_classic",
                          "social_publisher", "instagram_publisher", "tiktok_publisher",
                          "telegram_notifier", "--publish", "--live"):
            assert forbidden not in text


def test_duplicate_guards():
    old = unique_name("El Bosque", "2026-12-30", "a" * 64, [])
    with pytest.raises(ValueError, match="Blocked"):
        unique_name("Other", "2026-12-31", BLOCKED, [])
    with pytest.raises(ValueError, match="Duplicate"):
        unique_name(" el  BOSQUE ", "2026-12-30", "b" * 64, [old])
    with pytest.raises(ValueError, match="Duplicate"):
        unique_name("Other", "2026-12-31", "a" * 64, [old])
    assert unique_name("El Bosque", "2026-12-31", "b" * 64, [old]) != old


def test_render_gate(tmp_path, monkeypatch):
    media = {"streams": [{"codec_type": "video"}], "format": {"duration": 30}}
    monkeypatch.setattr(subprocess, "check_output", lambda command: json.dumps(media))
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps({"monster": "Bosque", "scene_count": 1}))
    (tmp_path / "video.mp4").write_bytes(b"test video")
    Image.new("RGB", (32, 32)).save(tmp_path / "thumbnail.jpg")
    spanish = "La sombra de la montaña se extendía sobre el pueblo al caer la noche."
    caption = tmp_path / "instagram.txt"
    caption.write_text(spanish)
    subtitles = tmp_path / "subtitles.srt"
    subtitles.write_text("1\n00:00:00,000 --> 00:00:04,000\n" + spanish)
    date = "2026-12-30"
    name = verify(tmp_path, date, [])
    data = json.loads(metadata.read_text())
    assert data["date"] == date and data["topic"] == "Bosque"
    assert len(data["sha256"]) == 64 and name.endswith(data["sha256"])

    for duration in (24.9, 35.1):
        media["format"]["duration"] = duration
        with pytest.raises(ValueError, match="video"):
            verify(tmp_path, date, [])
    media["format"]["duration"] = 30
    caption.write_text("The shadow of the mountain stretched across the village at night.")
    with pytest.raises(ValueError, match="Spanish"):
        verify(tmp_path, date, [])
    caption.write_text(spanish)
    subtitles.write_text("")
    with pytest.raises(ValueError, match="subtitles"):
        verify(tmp_path, date, [])
