"""Verify the pinned bundle before handing off a complete reel."""
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

from contract import check_manifest, digest, require, subtitles

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from buffer_tiktok import load_inputs
from verify_reel import verify

LIMITS = {"YouTube": 300_000_000, "Buffer": 104_857_600, "Zernio": 300_000_000,
          "Telegram": 50_000_000}


def measure(label, value, low, high):
    report = f"{label}={value} expected {low}..{high}"
    require(low <= value <= high, report)
    print(report)


def probe(video, target):
    for platform, cap in LIMITS.items():
        measure(platform + " bytes", video.stat().st_size, 1, cap)
    media = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", video],
        stderr=subprocess.DEVNULL))
    require("mp4" in media["format"]["format_name"].split(","), "Expected MP4")
    tracks = media["streams"]
    for kind, codec in [("video", "h264"), ("audio", "aac"), ("subtitle", "mov_text")]:
        matches = [track for track in tracks if track["codec_type"] == kind]
        measure(kind + " tracks", len(matches), 1, 1)
        track = matches[0]
        require(track["codec_name"] == codec, f"{kind} codec={track['codec_name']} expected {codec}")
        measure(kind + " start", float(track["start_time"]), -0.05, 0.05)
        measure(kind + " seconds", float(track["duration"]), target - 0.1, target + 0.1)
        if kind == "video":
            measure("width", track["width"], 1080, 1080)
            measure("height", track["height"], 1920, 1920)
            measure("fps", float(Fraction(track["avg_frame_rate"])), 29.99, 30.01)
            require(track["pix_fmt"] == "yuv420p", "Expected yuv420p")
    measure("tracks", len(tracks), 3, 3)
    measure("container seconds", float(media["format"]["duration"]), 25, 35)


def decode(video, story):
    result = subprocess.run([
        "ffmpeg", "-nostdin", "-xerror", "-i", video, "-map", "0:a", "-af", "volumedetect",
        "-f", "null", "-", "-map", "0:v", "-vf", "fps=2,scale=54:96,format=gray",
        "-f", "rawvideo", "pipe:1"], capture_output=True, check=True)
    for label, low, high in [("mean_volume", -32, -10), ("max_volume", -18, -0.1)]:
        match = re.search(rf"{label}: ([-\d.inf]+) dB", result.stderr.decode(errors="replace"))
        require(match, f"Missing {label}")
        measure(label + " dB", float(match[1]), low, high)
    pixels = 54 * 96
    frames = [result.stdout[i:i+pixels] for i in range(0, len(result.stdout), pixels)]
    for index, scene in enumerate(story["scenes"], 1):
        count = scene["seconds"] * 2
        samples, frames = frames[:count], frames[count:]
        measure(f"scene {index} samples", len(samples), count, count)
        changes = [sum(abs(x-y) for x, y in zip(a, b)) / pixels
                   for a, b in zip(samples, samples[1:])]
        measure(f"scene {index} moving pairs", sum(change >= 1 for change in changes),
                math.ceil(len(changes) / 3), len(changes))


def check_cues(video, sidecar, story):
    embedded = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", video, "-map", "0:s:0", "-f", "srt", "-"],
        stderr=subprocess.DEVNULL).decode()
    expected = subtitles(story).strip().split("\n\n")
    for name, text in [("sidecar", sidecar.read_text()), ("embedded", embedded)]:
        blocks = text.strip().split("\n\n")
        measure(name + " cues", len(blocks), len(expected), len(expected))
        for i, (actual, wanted) in enumerate(zip(blocks, expected), 1):
            times = re.findall(r"\d\d:\d\d:\d\d,\d{3}", actual)
            require(actual == wanted, f"{name} cue {i} timing/text mismatch "
                    f"times={times} expected={wanted.splitlines()[1]}")


def package(folder, pin, dest, history):
    path = folder / "manifest.json"
    require(digest(path) == pin, "Manifest digest mismatch")
    data = json.loads(path.read_text())
    story = check_manifest(data)
    video = folder / "video.mp4"
    srt = folder / "subtitles.srt"
    for source, key in [(video, "video_sha256"), (srt, "srt_sha256")]:
        actual = digest(source)
        require(actual == data[key], f"{source.name} sha256={actual} expected {data[key]}")
    probe(video, sum(scene["seconds"] for scene in story["scenes"]))
    check_cues(video, srt, story)
    decode(video, story)
    tags = " ".join(story["hashtags"])
    caption = story["caption"] + "\n\n" + tags
    measure("caption UTF16 units", len(caption.encode("utf-16-le")) // 2, 1, 1024)
    description = story["description"] + "\n\n" + tags
    require(not re.search("[<>]", story["title"] + description), "Invalid YouTube text")
    require(not dest.exists(), "Use fresh output directory")
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        out = Path(temp)
        for source in (video, srt):
            shutil.copyfile(source, out / source.name)
        subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", video, "-frames:v", "1",
                        out / "thumbnail.jpg"], check=True, stderr=subprocess.DEVNULL)
        for platform in ("tiktok", "instagram"):
            (out / f"{platform}.txt").write_text(caption + "\n")
        load_inputs(out / "video.mp4", out / "tiktok.txt")
        (out / "youtube.txt").write_text(story["title"] + "\n" + description + "\n")
        metadata = dict(monster=story["topic"], title=story["title"], scene_count=len(story["scenes"]),
                        scenario_id=story["scenario_id"], manifest_sha256=pin)
        (out / "metadata.json").write_text(json.dumps(metadata))
        date = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
        name = verify(out, date, history)
        require(name.endswith("-" + data["video_sha256"]), "Video changed during verification")
        out.rename(dest)
        return name


if __name__ == "__main__":
    folder, pin, dest, history = sys.argv[1:]
    try:
        print(package(Path(folder), pin, Path(dest), Path(history).read_text().splitlines()))
    except ValueError as exc:
        sys.exit(f"HELD: {exc}")
