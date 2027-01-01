"""Manual artifacts and schedule-only publication contracts."""
import hashlib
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


PRODUCER = "youtube-upload.yml"


@pytest.mark.parametrize(("name", "flag"), [
    ("buffer-tiktok.yml", "BUFFER_TIKTOK_ENABLED"),
    ("instagram-folklore-reel.yml", "FOLKLORE_INSTAGRAM_REELS_ENABLED"),
    ("telegram-folklore.yml", "FOLKLORE_TELEGRAM_ENABLED"),
])
def test_scheduled_followers(name, flag):
    workflow = read(name)
    assert workflow["permissions"] == {}
    assert workflow["on"] == {"workflow_run": {
        "workflows": [read(PRODUCER)["name"]], "types": ["completed"], "branches": ["master"],
    }}
    job, = workflow["jobs"].values()
    gate = job["if"]
    assert "||" not in gate
    for check in ("vars.AUTO_PUBLISH_ENABLED == 'true'", f"vars.{flag} == 'true'",
                  "workflow_run.event == 'schedule'", "workflow_run.conclusion == 'success'",
                  "workflow_run.head_repository.full_name == github.repository",
                  "workflow_run.head_sha == github.sha", "github.run_attempt == 1",
                  "workflow_run.run_attempt == 1", f"workflow_run.path == '.github/workflows/{PRODUCER}'"):
        assert check in gate
    assert job["steps"][1]["uses"] == "./.github/actions/download-reel"
    assert "secrets." in json.dumps(job["steps"][-1]["env"])
    if name.startswith("telegram"):
        assert "TELEGRAM_LEGACY_ISOLATED == 'true'" in gate


def test_download_reel(tmp_path):
    action = read("../actions/download-reel/action.yml")
    download, verify_digest = action["runs"]["steps"]
    assert download["with"]["run-id"] == "${{ github.event.workflow_run.id }}"
    assert download["with"]["pattern"] == "folklore-reel-*"
    digest = hashlib.sha256(b"video").hexdigest()
    reel = tmp_path / "reels" / ("folklore-reel-2027-01-01-topic-" + digest)
    reel.mkdir(parents=True)
    (reel / "metadata.json").write_text(json.dumps({"sha256": digest}))

    def download_status():
        return subprocess.run(["bash", "-eo", "pipefail", "-c", verify_digest["run"]],
                              cwd=tmp_path, env={"RUNNER_TEMP": str(tmp_path)}).returncode

    (reel / "video.mp4").write_bytes(b"wrong")
    assert download_status() != 0
    (reel / "video.mp4").write_bytes(b"video")
    extra = reel.parent / "folklore-reel-other"
    extra.mkdir()
    assert download_status() != 0
    extra.rmdir()
    assert download_status() == 0
    assert (tmp_path / "validated-episode/video.mp4").read_bytes() == b"video"


def test_manual_artifact_and_scheduled_upload():
    producer = read(PRODUCER)
    assert "workflow_dispatch" in producer["on"]
    assert set(producer["on"]) <= {"workflow_dispatch", "schedule"}
    if "schedule" in producer["on"]:
        assert producer["on"]["schedule"] == [{"cron": "0 18 * * *"}]
    assert producer["permissions"] == {"contents": "read", "actions": "read"}
    job, = producer["jobs"].values()
    assert job["name"] == "generate-and-upload"
    assert "github.run_attempt == 1" in job["if"]
    *steps, upload = job["steps"]
    assert upload["name"] == "Upload to YouTube"
    assert upload["if"] == "github.event_name == 'schedule' && vars.AUTO_PUBLISH_ENABLED == 'true'"
    assert "youtube_uploader.py output/video.mp4" in upload["run"]
    assert "YOUTUBE_" not in json.dumps(steps)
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
        "output/tiktok.txt", "output/youtube.txt", "output/subtitles.srt", "output/metadata.json",
    }


def test_upload_receipt_offline(tmp_path):
    from scripts.youtube_release_proof import read_video_id

    output = tmp_path / "output"
    output.mkdir()
    (output / "youtube.txt").write_text("El bosque\n\nUn cuento con 'comillas'\n#Historia\n")
    (tmp_path / "youtube_uploader.py").write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['output/video.mp4', 'El bosque', \"\\nUn cuento con 'comillas'\\n#Historia\"]\n"
        "print('Video uploaded: https://www.youtube.com/watch?v=abcdefghijk')\n"
    )
    upload = read(PRODUCER)["jobs"]["generate"]["steps"][-1]
    receipt = subprocess.check_output(["bash", "-e", "-c", upload["run"]], cwd=tmp_path, text=True)
    log = f"generate-and-upload\tUpload to YouTube\t2027-01-01T18:00:00Z {receipt}"
    assert read_video_id(log) == "abcdefghijk"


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
