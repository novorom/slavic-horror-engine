"""Gate the manual reel artifact against measured media and prior uploads."""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from langdetect import DetectorFactory, detect
from PIL import Image

DetectorFactory.seed = 0
PREFIX = "folklore-reel-"
# MP4 inside the 2026-12-27 artifact 18002712868, independent of Actions retention.
BLOCKED = "c648394f9c04b69555b71ee6cbdfa76cfe4d6f4e7e22e05cb5c25e196438cbfa"


def unique_name(topic, date, digest, history):
    normalized = " ".join(topic.casefold().split())
    if not normalized:
        raise ValueError("Missing topic")
    topic_hash = hashlib.sha256(normalized.encode()).hexdigest()
    edition = f"{PREFIX}{date}-{topic_hash}-"
    if digest == BLOCKED:
        raise ValueError("Blocked December 27 render")
    for name in history:
        if name.startswith(PREFIX) and (name.startswith(edition) or name.endswith("-" + digest)):
            raise ValueError("Duplicate topic/date or MP4")
    return edition + digest


def verify(output, date, history):
    metadata = output / "metadata.json"
    data = json.loads(metadata.read_text())
    topic = data["monster"].strip()
    video = output / "video.mp4"
    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(video),
    ])
    media = json.loads(probe)
    duration = float(media["format"]["duration"])
    if not media["streams"] or not 25 <= duration <= 35:
        raise ValueError(f"Expected a 25–35s video, measured {duration}s")

    with Image.open(output / "thumbnail.jpg") as cover:
        cover.verify()
    caption = re.sub(r"#\w+", "", (output / "instagram.txt").read_text())
    srt = (output / "subtitles.srt").read_text()
    cues = re.findall(r"^\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}\n([^\n]+)", srt, re.M)
    if not cues or len(cues) != data["scene_count"]:
        raise ValueError("Missing or incomplete subtitles")
    for text in (caption, " ".join(cues)):
        if not text.strip() or detect(text) != "es":
            raise ValueError("Expected Spanish caption and subtitles")

    with video.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    name = unique_name(topic, date, digest, history)
    data.update(topic=topic, date=date, sha256=digest, duration=duration)
    metadata.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return name


if __name__ == "__main__":
    history = Path(sys.argv[1]).read_text().splitlines()
    today = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
    name = verify(Path("output"), today, history)
    with open(os.environ["GITHUB_OUTPUT"], "a") as outputs:
        print(f"name={name}", file=outputs)
