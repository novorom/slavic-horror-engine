"""Shared wire contract for the Mac and runner."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

PROJECT = "folklore"
REPO = "novorom/slavic-horror-engine"
SCHEMA = json.loads(Path(__file__).with_name("schema.json").read_text())
FILES = ("video.mp4", "subtitles.srt", "manifest.json")


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(data, schema=SCHEMA):
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    error = next(validator.iter_errors(data), None)
    if error:
        # Avoid echoing private scenarios into public Actions logs.
        raise ValueError(f"Schema violation at {error.json_path}: {error.validator}")


def scenario(data):
    validate(data, SCHEMA["properties"]["scenario"])
    seconds = sum(scene["seconds"] for scene in data["scenes"])
    require(25 <= seconds <= 35, f"scenario={seconds}s expected 25..35")
    for field in ("title", "caption", "scenario_id"):
        require(not re.search(r"[\x00-\x1f]", data[field]), f"invalid {field}")
    require("#" not in data["caption"], "Use hashtags field")
    for scene in data["scenes"]:
        require(not re.search(r"[\x00-\x1f<>{}\\]", scene["subtitle"]), "plain subtitles only")
    return data


def subtitles(story):
    start = 0
    blocks = []
    for i, scene in enumerate(story["scenes"], 1):
        end = start + scene["seconds"]
        blocks.append(f"{i}\n00:00:{start:02},000 --> 00:00:{end:02},000\n{scene['subtitle']}\n")
        start = end
    return "\n".join(blocks)


def check_manifest(data):
    validate(data)
    story = scenario(data["scenario"])
    require(story["project"] == PROJECT, "wrong project")
    clips = data["clips"]
    require([c["scene"] for c in clips] == list(range(1, len(story["scenes"]) + 1)),
            f"clips={len(clips)} expected ordered scenes={len(story['scenes'])}")
    require(len({c["source_sha256"] for c in clips}) == len(clips), "duplicate source clip")
    spent = sum(c["spent"] for c in clips)
    require(data["credits"] == spent, f"credits={data['credits']} clip sum={spent}")
    finished = datetime.fromisoformat(data["finished_at"])
    totals = {}
    for clip in clips:
        generated = datetime.fromisoformat(clip["generated_at"])
        require(generated <= finished, "clip generated after finish")
        key = clip["slot"], generated.astimezone(timezone.utc).date()
        totals[key] = totals.get(key, 0) + clip["spent"]
        require(totals[key] <= 50, f"daily credits={totals[key]} limit=50")
    return story
