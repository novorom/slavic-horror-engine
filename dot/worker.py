"""Operator-assisted Flow queue and deterministic reel assembly."""
import argparse
import json
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from contract import FILES, PROJECT, REPO, check_manifest, digest, now, require, scenario, subtitles

LEDGER = Path.home() / ".dot-flow.sqlite3"


def load(path):
    return scenario(json.loads(path.read_text()))


def reserve(db, paths, cost):
    require(1 <= cost <= 50, f"quote={cost} expected 1..50")
    # One operator. Serialize reservations across both checkouts and crashes.
    pending = db.execute("SELECT id FROM jobs WHERE state='pending'").fetchone()
    if pending:
        raise ValueError(f"Settle outstanding reservation {pending[0]} first")
    last = db.execute("SELECT project, slot FROM jobs ORDER BY id DESC LIMIT 1").fetchone()
    stories = sorted(paths, key=lambda path: last is not None and load(path)["project"] == last[0])
    for path in stories:
        story = load(path)
        fingerprint = digest(path)
        accepted = dict(db.execute(
            "SELECT scene, fingerprint FROM jobs WHERE project=? AND story=? AND state='accepted'",
            (story["project"], story["scenario_id"])))
        require(all(value == fingerprint for value in accepted.values()), "Use new scenario id for edits")
        for index, scene in enumerate(story["scenes"], 1):
            if index not in accepted:
                break
        else:
            continue
        stamp = now()
        for offset in range(7):
            slot = ((last[1] if last else 0) + offset) % 7 + 1
            spent, blocked = db.execute(
                """SELECT coalesce(sum(cost),0), max(state='exhausted') FROM jobs
                   WHERE slot=? AND substr(stamp,1,10)=?""", (slot, stamp[:10])).fetchone()
            if not blocked and spent + cost <= 50:
                job = db.execute("""INSERT INTO jobs
                    (project, story, fingerprint, scene, slot, cost, stamp, state)
                    VALUES (?,?,?,?,?,?,?,'pending')""",
                    (story["project"], story["scenario_id"], fingerprint, index, slot, cost, stamp))
                print(job.lastrowid, story["project"], story["scenario_id"], index, f"s{slot}",
                      f"{scene['seconds']}s", story["aspect"], story["style"], story["character"],
                      scene["prompt"])
                return job.lastrowid
        raise ValueError("No eligible slots. Wait for confirmed free reset")
    raise ValueError("Queue complete")


def settle(db, job, status, spent, source=None):
    row = db.execute("SELECT scene, cost FROM jobs WHERE id=? AND state='pending'", (job,)).fetchone()
    require(row and 0 <= spent <= row[1], "Check pending job and reserved maximum")
    checksum = None
    if status == "accepted":
        require(spent and source and source.name == f"{row[0]}.mp4", "Expected charged scene MP4")
        checksum = digest(source)
    db.execute("UPDATE jobs SET state=?, cost=?, source=?, stamp=? WHERE id=?",
               (status, spent, checksum, now(), job))


def render(story, root, out):
    # Normalize each take, discard Flow audio, pad only the recorded narration.
    inputs, filters, pairs = [], [], []
    for i, scene in enumerate(story["scenes"]):
        seconds = scene["seconds"]
        for suffix in ("mp4", "wav"):
            source = root / f"{i+1}.{suffix}"
            stream = "v" if suffix == "mp4" else "a"
            duration = float(subprocess.check_output([
                "ffprobe", "-v", "error", "-select_streams", stream + ":0",
                "-show_entries", "stream=duration", "-of", "csv=p=0", source]))
            ok = duration >= seconds if stream == "v" else 0.5 <= duration <= seconds
            require(ok, f"{source.name} duration={duration}s scene={seconds}s")
            inputs.extend(["-i", source])
        filters.extend([
            f"[{2*i}:v]fps=30,trim=duration={seconds},setpts=PTS-STARTPTS,"
            f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[v{i}]",
            f"[{2*i+1}:a]aresample=48000,apad,atrim=duration={seconds},asetpts=PTS-STARTPTS[a{i}]",
        ])
        pairs.append(f"[v{i}][a{i}]")
    filters.extend([
        "".join(pairs) + f"concat=n={len(pairs)}:v=1:a=1[picture][sound]",
        "[picture]subtitles=subtitles.srt:force_style='FontSize=14,MarginV=42,Outline=2'[v]",
        "[sound]loudnorm=I=-16:TP=-2:LRA=7[a]",
    ])
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *inputs, "-i", "subtitles.srt",
                    "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
                    "-map", f"{len(pairs)*2}:s", "-c:s", "mov_text", "-c:v", "libx264",
                    "-preset", "veryfast", "-pix_fmt", "yuv420p", "-crf", "19",
                    "-maxrate", "8M", "-bufsize", "8M", "-c:a", "aac", "-ar", "48000",
                    "-movflags", "+faststart", "video.mp4"], cwd=out, check=True)


def build(db, path, dest):
    story = load(path)
    require(story["project"] == PROJECT and not dest.exists(), "Check project and use fresh destination")
    root = path.resolve().parent
    clips = []
    for index, slot, spent, stamp, checksum in db.execute(
            """SELECT scene,slot,cost,stamp,source FROM jobs
               WHERE fingerprint=? AND state='accepted' ORDER BY scene""", (digest(path),)):
        require(digest(root / f"{index}.mp4") == checksum, f"changed source {index}")
        clips.append(dict(scene=index, slot=f"s{slot}", spent=spent, generated_at=stamp,
                          source_sha256=checksum))
    require(len(clips) == len(story["scenes"]), "Missing accepted clips")
    dest = dest.resolve()
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        out = Path(folder)
        (out / "subtitles.srt").write_text(subtitles(story))
        render(story, root, out)
        data = dict(version=1, scenario=story, finished_at=now(), clips=clips,
                    credits=sum(c["spent"] for c in clips), video_sha256=digest(out / "video.mp4"),
                    srt_sha256=digest(out / "subtitles.srt"))
        check_manifest(data)
        (out / "manifest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
        out.rename(dest)


def upload(folder):
    path = folder / "manifest.json"
    data = json.loads(path.read_text())
    check_manifest(data)
    for name, field in zip(FILES, ("video_sha256", "srt_sha256")):
        require(digest(folder / name) == data[field], f"changed {name}")
    pin = digest(path)
    tag = "dot-" + pin
    subprocess.run(["gh", "release", "create", tag, "--repo", REPO, "--draft",
                    "--title", tag, "--notes", "Private intake. Never publish this draft.",
                    *(folder / name for name in FILES)], check=True)
    print("Manifest SHA-256", pin)
    subprocess.run(["gh", "release", "view", tag, "--repo", REPO, "--json", "apiUrl"], check=True)


def transaction():
    db = sqlite3.connect(LEDGER)
    db.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY, project TEXT, story TEXT, fingerprint TEXT, scene INTEGER,
        slot INTEGER, cost INTEGER, stamp TEXT, state TEXT, source TEXT)""")
    db.execute("BEGIN IMMEDIATE")
    return db


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    queue = commands.add_parser("reserve")
    queue.add_argument("cost", type=int)
    queue.add_argument("stories", type=Path, nargs="+")
    finish = commands.add_parser("settle")
    finish.add_argument("job", type=int)
    finish.add_argument("status", choices=["accepted", "rejected", "exhausted"])
    finish.add_argument("spent", type=int)
    finish.add_argument("source", type=Path, nargs="?")
    assemble = commands.add_parser("build")
    assemble.add_argument("story", type=Path)
    assemble.add_argument("folder", type=Path)
    commands.add_parser("upload").add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "upload":
        upload(args.folder)
    else:
        with transaction() as db:
            if args.command == "reserve":
                reserve(db, args.stories, args.cost)
            elif args.command == "settle":
                settle(db, args.job, args.status, args.spent, args.source)
            else:
                build(db, args.story, args.folder)
