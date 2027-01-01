"""Offline contract and media tests. Run with python -m pytest dot."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

import intake
import qc
import worker
from contract import PROJECT, SCHEMA, check_manifest, digest, validate

ROOT = Path(__file__).resolve().parent


@pytest.fixture
def story(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "LEDGER", tmp_path / "ledger")
    return Path(shutil.copy(ROOT / "example.json", tmp_path))


def test_manual_only():
    workflow = yaml.load((ROOT.parent / ".github/workflows/dot-flow.yml").read_text(), yaml.BaseLoader)
    assert list(workflow["on"]) == ["workflow_dispatch"]
    assert workflow["permissions"] == {"contents": "write", "actions": "read"}
    action = (ROOT / "action.yml").read_text()
    for forbidden in ("secrets.", "upload-artifact", "--publish", "--live", "workflow_run"):
        assert forbidden not in json.dumps(workflow) + action


def test_queue(story):
    other = story.with_name("other.json")
    project = "folklore" if PROJECT == "classic" else "classic"
    other.write_text(json.dumps(dict(worker.load(story), project=project)))
    with worker.transaction() as db:
        for i in range(7):
            job = worker.reserve(db, [story, other], 50)
            assert db.execute("SELECT slot,project FROM jobs WHERE id=?", (job,)).fetchone() == (
                i+1, project if i % 2 else PROJECT)
            with pytest.raises(ValueError, match="outstanding"):
                worker.reserve(db, [story], 1)
            worker.settle(db, job, "exhausted" if i == 0 else "rejected", 0 if i == 0 else 50)
        with pytest.raises(ValueError, match="No eligible"):
            worker.reserve(db, [story], 1)


@pytest.mark.parametrize("field,value", [("aspect", "16:9"), ("scenes", []), ("account", "s1")])
def test_scenario_schema(story, field, value):
    with pytest.raises(ValueError, match="Schema"):
        validate(dict(worker.load(story), **{field: value}), SCHEMA["properties"]["scenario"])


def test_public_release_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "check_output", lambda cmd: b'{"draft":false}')
    with pytest.raises(ValueError, match="Wrong draft"):
        intake.fetch(tmp_path / "incoming", "12", "a" * 64)


def test_media(story, tmp_path):
    bundle = tmp_path / "bundle"
    with worker.transaction() as db:
        for i in range(1, 5):
            job = worker.reserve(db, [story], 10)
            source = tmp_path / f"{i}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            f"testsrc2=size=270x480:rate=30:duration=7,hue=h={i*35}",
                            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                            "-map", "0:v", "-preset", "ultrafast", source,
                            "-map", "1:a", source.with_suffix(".wav")], check=True)
            worker.settle(db, job, "accepted", 10, source)
        worker.build(db, story, bundle)
    path = bundle / "manifest.json"
    data = json.loads(path.read_text())
    pin = digest(path)
    out = tmp_path / "out"
    name = qc.package(bundle, pin, out, [])
    assert name.startswith(PROJECT + "-reel-") and name.endswith(data["video_sha256"])
    assert len(list(out.iterdir())) == 7
    assert data["credits"] == 40
    assert (out / "youtube.txt").read_text().splitlines()[0] == data["scenario"]["title"]
    with pytest.raises(ValueError, match="Manifest digest"):
        qc.package(bundle, "0" * 64, tmp_path / "bad", [])
    with pytest.raises(ValueError, match="Schema"):
        check_manifest(dict(data, clips=[dict(data["clips"][0], slot="s8")]))
    with pytest.raises(ValueError, match="clip sum"):
        check_manifest(dict(data, credits=30))
    sidecar = bundle / "subtitles.srt"
    sidecar.write_text(sidecar.read_text().replace("07,000", "08,000"))
    with pytest.raises(ValueError, match="sha256"):
        qc.package(bundle, pin, tmp_path / "bad", [])
    with pytest.raises(ValueError, match="cue 1"):
        qc.check_cues(bundle / "video.mp4", sidecar, data["scenario"])
    with pytest.raises(ValueError, match="Telegram bytes"):
        with (bundle / "video.mp4").open("ab") as file:
            file.truncate(51_000_000)
        qc.probe(bundle / "video.mp4", 28)
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize("event,approved,attempt,expected", [
    ("workflow_dispatch", False, 1, True),
    ("schedule", False, 1, False),
    ("schedule", True, 1, True),
    ("schedule", True, 2, False),
    ("workflow_dispatch", True, 1, False),
])
def test_gate(event, approved, attempt, expected):
    action = yaml.safe_load((ROOT / "action.yml").read_text())
    workflow = "dot-flow" if event == "workflow_dispatch" and not approved else "youtube-upload"
    today = qc.datetime.now(qc.ZoneInfo("Europe/Madrid")).date()
    env = dict(GITHUB_WORKFLOW_REF=f"novorom/slavic-horror-engine/.github/workflows/{workflow}.yml@refs/heads/master",
               GITHUB_EVENT_NAME=event, GITHUB_RUN_ATTEMPT=str(attempt), PIN="a"*64,
               APPROVAL=f"{today}:" + "a"*64 if approved else "")
    result = subprocess.run(["bash", "-eo", "pipefail", "-c", action["runs"]["steps"][0]["run"]], env=env)
    assert (result.returncode == 0) == expected


def test_draft_roundtrip(monkeypatch, tmp_path):
    assets = []
    folder = tmp_path / "source"
    folder.mkdir()
    for i, name in enumerate(intake.FILES):
        (folder / name).write_bytes(name.encode())
        assets.append(dict(name=name, id=i, size=len(name), state="uploaded"))
    pin = digest(folder / "manifest.json")
    draft = dict(draft=True, tag_name="dot-" + pin, assets=assets)

    def download(command, stdout, check):
        assert check and command[:2] == ["gh", "api"]
        i = int(command[-1].split("/")[-1])
        stdout.write(assets[i]["name"].encode())

    monkeypatch.setattr(subprocess, "check_output", lambda cmd: json.dumps(draft).encode())
    monkeypatch.setattr(subprocess, "run", download)
    dest = tmp_path / "received"
    intake.fetch(dest, "123", pin)
    assert all(digest(dest / name) == digest(folder / name) for name in intake.FILES)


@pytest.mark.parametrize("fault,expected", [
    ("audio", "audio tracks=0"),
    ("fps", "fps=24"),
    ("duration", "video seconds=23"),
])
def test_bad_tracks(monkeypatch, tmp_path, fault, expected):
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fixture")
    track = dict(codec_type="video", codec_name="h264", width=1080, height=1920,
                 start_time=0, duration=23 if fault == "duration" else 28, pix_fmt="yuv420p",
                 avg_frame_rate="24/1" if fault == "fps" else "30/1")
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: json.dumps(
        dict(format=dict(format_name="mp4"), streams=[track])))
    with pytest.raises(ValueError, match=expected):
        qc.probe(video, 28)


@pytest.mark.parametrize("mean,expected", [(-91, "mean_volume"), (-15, "moving pairs=0")])
def test_silence_and_stills(monkeypatch, story, mean, expected):
    levels = f"mean_volume: {mean} dB max_volume: -5 dB".encode()
    result = subprocess.CompletedProcess([], 0, bytes(54*96*56), levels)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: result)
    with pytest.raises(ValueError, match=expected):
        qc.decode(Path("video.mp4"), worker.load(story))
