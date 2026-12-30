"""Publish a verified folklore artifact to one opted-in Instagram account."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import time
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import NAMESPACE_URL, uuid5

REPOSITORY = "novorom/slavic-horror-engine"
SOURCE_NAME = "Daily Horror Reel Upload"
EXTRA_TITLE = "Folklore extra episode (YouTube, TikTok, Instagram)"
RECOVERY_SOURCE = "47952338264"
SOURCE_PATH = ".github/workflows/youtube-upload.yml"
API_BASE = "https://zernio.com/api/v1"
MAX_BYTES = 300_000_000
CAPTION_HASHTAG = re.compile(r"(?<!\w)#[\w]+")


class PilotError(RuntimeError):
    pass


def require(condition, summary: str) -> None:
    if not condition:
        raise PilotError(summary)


def validate_run(run: dict, expected_id: str, *, live: bool) -> None:
    require(re.fullmatch(r"[1-9][0-9]{0,20}", expected_id), "Invalid source run ID")
    for condition, explanation in (
        (str(run.get("id")) == expected_id, "Run ID mismatch"),
        (run.get("path") == SOURCE_PATH and
         (run.get("name") == SOURCE_NAME or (
             run.get("name") == EXTRA_TITLE and run.get("event") == "workflow_dispatch"
             and run.get("display_title") == EXTRA_TITLE
         )), "Unexpected source workflow"),
        (run.get("repository", {}).get("full_name") == REPOSITORY, "Unexpected run repository"),
        (run.get("head_repository", {}).get("full_name") == REPOSITORY, "Unexpected head repository"),
        (run.get("head_branch") == "master", "Source is not master"),
        (run.get("event") == "schedule" or (
            run.get("event") == "workflow_dispatch" and run.get("display_title") == EXTRA_TITLE
        ), "Source is not scheduled or explicitly opted in"),
        (run.get("status") == "completed" and run.get("conclusion") == "success", "Source did not succeed"),
        (re.fullmatch(r"[0-9a-f]{40}", run.get("head_sha", "")), "Invalid source SHA"),
    ):
        require(condition, explanation)
    if live:
        require(run.get("run_attempt") == 1, "Source reruns cannot publish")
        age = datetime.now(timezone.utc) - datetime.fromisoformat(run["created_at"])
        require(timedelta(0) <= age < timedelta(hours=18), "Source is outside the replay-safe window")


def validate_caption(text: str) -> None:
    require(0 < len(text.encode("utf-16-le")) // 2 <= 2200 and "\x00" not in text, "Invalid Instagram caption")
    require(1 <= len(CAPTION_HASHTAG.findall(text)) <= 5, "Instagram caption needs 1 to 5 hashtags")
    description = CAPTION_HASHTAG.sub("", text)
    require(any(char.isalpha() for char in description), "Instagram caption needs a description beyond hashtags")


def artifact_files(root: Path) -> tuple[Path, str]:
    mp4, caption = root / "video.mp4", root / "instagram.txt"
    require(all(p.is_file() and not p.is_symlink() for p in (mp4, caption)),
            "The archive needs video.mp4 and instagram.txt")
    require(0 < mp4.stat().st_size <= MAX_BYTES, "MP4 is empty or over 300 MB")
    require(0 < caption.stat().st_size <= 8800, "Caption file is empty or too large")
    text = caption.read_text(encoding="utf-8").strip()
    validate_caption(text)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-show_entries",
         "format=format_name,duration:stream=codec_type,codec_name,width,height,avg_frame_rate",
         "-of", "json", str(mp4.resolve())],
        capture_output=True, check=True, timeout=30,
    )
    metadata = json.loads(probe.stdout)
    tracks = metadata["streams"]
    videos = [track for track in tracks if track["codec_type"] == "video"]
    audio = [track for track in tracks if track["codec_type"] == "audio"]
    require(len(videos) == 1 and len(audio) == 1 and len(tracks) == 2, "Need one video and one audio track")
    video = videos[0]
    duration = float(metadata["format"]["duration"])
    require("mp4" in metadata["format"]["format_name"].split(",") and math.isfinite(duration) and 3 <= duration <= 900,
            "Expected an MP4 Reel between 3 and 900 seconds")
    require(video["codec_name"] == "h264" and audio[0]["codec_name"] == "aac"
            and (video["width"], video["height"]) == (1080, 1920)
            and Fraction(video["avg_frame_rate"]) == 30,
            "Expected the original 1080x1920, H.264/AAC, 30 fps vertical Reel")
    return mp4, text


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Zernio:
    def __init__(self, token: str):
        require(bool(token) and "\n" not in token and "\r" not in token, "Missing or invalid Zernio API key")
        self.token = token
        self.opener = build_opener(NoRedirect)

    def json_call(self, method, path, body=None, *, idempotency_key=None):
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        request = Request(API_BASE + path, data=None if body is None else json.dumps(
            body, ensure_ascii=False).encode(), headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=120) as reply:
                raw = reply.read(2_000_001)
                require(len(raw) <= 2_000_000, "API response exceeded size limit")
                return json.loads(raw)
        except HTTPError as exc:
            raise PilotError(f"Zernio {method} {path.split('?')[0]} returned HTTP {exc.code}; no automatic retry") from None
        except (URLError, TimeoutError, OSError):
            raise PilotError(f"Zernio {method} {path.split('?')[0]} outcome unconfirmed; no automatic retry") from None

    def upload(self, url: str, mp4: Path):
        with mp4.open("rb") as file:
            request = Request(url, data=file, method="PUT", headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(mp4.stat().st_size),
            })
            try:
                with self.opener.open(request, timeout=120) as reply:
                    require(200 <= reply.status < 300, "The MP4 upload was not confirmed")
            except HTTPError as exc:
                raise PilotError(f"Media upload returned HTTP {exc.code}; no Reel was submitted") from None
            except (URLError, TimeoutError, OSError):
                raise PilotError("Media upload outcome unconfirmed; no Reel was submitted") from None


def verified_https(url: str, *, hostname_ok) -> bool:
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.hostname is not None
            and parts.username is None and parts.password is None
            and parts.port in (None, 443) and not parts.fragment and hostname_ok(parts.hostname))


def canonical_handle(handle: str) -> str:
    return handle.removeprefix("@").casefold()


def verify_account(client: Zernio, account_id: str, handle: str) -> None:
    expected_handle = canonical_handle(handle)
    require(re.fullmatch(r"[0-9a-f]{24}", account_id), "Set the exact Zernio Instagram account ID")
    require(re.fullmatch(r"[a-z0-9._]{1,30}", expected_handle), "Set the exact expected Instagram @handle")
    query = urlencode({"search": account_id, "platform": "instagram", "status": "connected", "excludeHidden": "true"})
    accounts = client.json_call("GET", "/accounts?" + query)["accounts"]
    require(len(accounts) == 1, "Exactly one matching connected account is required")
    account = accounts[0]
    require(account.get("_id") == account_id and account.get("platform") == "instagram"
            and account.get("isActive") is True and account.get("enabled") is not False
            and canonical_handle(account.get("username") or "") == expected_handle,
            "Connected account does not match the authorized Instagram ID and @handle")



REEL_URL = re.compile(r"https://(?:www\.)?instagram\.com/(?:reel|p)/[A-Za-z0-9_-]+/?\Z")


def confirm_reel(read_post, response, account_id):
    """Check only the post already created; never repeat upload or creation."""
    post = response.get("post") or {}
    post_id = post.get("_id", "")
    for delay in (0, 10, 15, 20, 25, 30):
        if delay:
            require(isinstance(post_id, str) and re.fullmatch(r"[a-fA-F0-9]{24}", post_id),
                    "Zernio did not return a valid post ID; do not retry.")
            time.sleep(delay)
            post = read_post("/posts/" + post_id).get("post") or {}
            require(post.get("_id") == post_id, "Zernio confirmation post ID did not match; do not retry.")
        platforms = post.get("platforms")
        if platforms is not None:
            require(isinstance(platforms, list) and len(platforms) == 1
                    and isinstance(platforms[0], dict),
                    "Unexpected platform confirmation; do not retry.")
            target = platforms[0]
            account = target.get("accountId")
            if isinstance(account, dict):
                account = account.get("_id")
            require(target.get("platform") == "instagram" and account == account_id,
                    "Confirmation did not match the requested account; do not retry.")
            status = target.get("status")
            require(status not in ("failed", "cancelled") and post.get("status") not in
                    ("failed", "cancelled", "partial"), "Zernio reports publication failed; do not retry.")
            url = target.get("platformPostUrl")
            if status == "published" and isinstance(url, str) and REEL_URL.fullmatch(url):
                return url
        else:
            require(post.get("status") not in ("failed", "cancelled", "partial"),
                    "Zernio reports publication failed; do not retry.")
    raise PilotError("Instagram publication still unconfirmed; check the same post in Zernio. Do not repost.")


def publish_reel(client: Zernio, mp4: Path, caption: str, run_id: str, account_id: str,
                 handle: str) -> str:
    validate_caption(caption)
    require(re.fullmatch(r"[1-9][0-9]{0,20}", run_id), "Invalid source run ID")
    verify_account(client, account_id, handle)
    presign = client.json_call("POST", "/media/presign", {
        "filename": f"folklore-{run_id}.mp4", "contentType": "video/mp4", "size": mp4.stat().st_size,
    })
    storage = presign["uploadUrl"]
    public = presign["publicUrl"]
    require(verified_https(storage, hostname_ok=lambda h: h.endswith(".r2.cloudflarestorage.com"))
            and verified_https(public, hostname_ok=lambda h: h == "media.zernio.com")
            and urlsplit(public).path.endswith(".mp4"),
            "Unexpected media host or file type; no upload or Reel submitted")
    client.upload(storage, mp4)
    # Independent of the media URL; API deduplicates on this key for 24 hours.
    key = str(uuid5(NAMESPACE_URL, f"https://github.com/{REPOSITORY}/actions/runs/{run_id}/instagram-reel"))
    response = client.json_call("POST", "/posts", {
        "content": caption,
        "mediaItems": [{"url": public, "type": "video"}],
        "platforms": [{"platform": "instagram", "accountId": account_id, "platformSpecificData": {"isAiGenerated": True}}],
        "publishNow": True,
        "metadata": {"sourceRepository": REPOSITORY, "sourceRunId": run_id},
    }, idempotency_key=key)
    # Retain only the validated reference, never the API response or upload URL.
    post_id = (response.get("post") or {}).get("_id")
    if isinstance(post_id, str) and re.fullmatch(r"[a-fA-F0-9]{24}", post_id):
        print(f"Zernio creation receipt: source={run_id} post={post_id}; not proof of publication.", flush=True)
    url = confirm_reel(lambda path: client.json_call("GET", path), response, account_id)
    return "https://www.instagram.com" + urlsplit(url).path


def live_invocation(source_id, env):
    event = env.get("GITHUB_EVENT_NAME")
    regular = event == "workflow_run"
    repair = (event == "workflow_dispatch" and source_id == RECOVERY_SOURCE
              and env.get("GITHUB_REF") == "refs/heads/master"
              and env.get("FOLKLORE_INSTAGRAM_RECOVERY_APPROVED") == "true")
    return ((regular or repair) and env.get("GITHUB_RUN_ATTEMPT") == "1"
            and env.get("FOLKLORE_INSTAGRAM_REELS_ENABLED") == "true")


def check_existing_reel(post_id, source_id, env):
    """Read an existing provider post for the specified source; never create a post."""
    require(isinstance(source_id, str) and re.fullmatch(r"[1-9][0-9]{0,20}", source_id),
            "An exact source run ID is required")
    require(isinstance(post_id, str) and re.fullmatch(r"[a-fA-F0-9]{24}", post_id),
            "An exact provider post ID is required")
    account_id = env.get("ZERNIO_INSTAGRAM_ACCOUNT_ID", "")
    require(re.fullmatch(r"[0-9a-f]{24}", account_id), "Invalid target Instagram account ID")
    client = Zernio(env.get("ZERNIO_API_KEY", ""))
    def get_existing(path):
        data = client.json_call("GET", path)
        post = data.get("post") or {}
        metadata = post.get("metadata") or {}
        require(post.get("_id") == post_id and isinstance(metadata, dict)
                and metadata.get("sourceRepository") == REPOSITORY
                and str(metadata.get("sourceRunId", "")) == source_id,
                "Stored post or source could not be verified; do not repost.")
        return data
    path = "/posts/" + post_id
    return confirm_reel(get_existing, get_existing(path), account_id)


def main(argv=None) -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--source-run-id")
    arg.add_argument("--run-json", type=Path)
    arg.add_argument("--artifact", type=Path)
    arg.add_argument("--live", action="store_true")
    arg.add_argument("--check-post-id", help="Read an existing Zernio receipt; never upload or publish")
    args = arg.parse_args(argv)
    try:
        if args.check_post_id is not None:
            require(not (args.live or args.artifact or args.run_json),
                    "Receipt checks cannot be combined with publishing or artifact arguments")
            url = check_existing_reel(args.check_post_id, args.source_run_id, os.environ)
            print(f"Confirmed existing Reel: {url}")
            return 0
        require(args.source_run_id and args.run_json, "Source run ID and metadata are required")
        if args.live:
            require(live_invocation(args.source_run_id, os.environ),
                    "Live Instagram publishing is not enabled for this invocation")
            require(args.artifact, "Live publishing needs an artifact")
        validate_run(json.loads(args.run_json.read_text(encoding="utf-8")), args.source_run_id, live=args.live)
        if args.artifact:
            mp4, caption = artifact_files(args.artifact)
            if args.live:
                permalink = publish_reel(Zernio(os.getenv("ZERNIO_API_KEY", "")), mp4, caption, args.source_run_id,
                                         os.getenv("ZERNIO_INSTAGRAM_ACCOUNT_ID", ""),
                                         os.getenv("FOLKLORE_INSTAGRAM_HANDLE", ""))
                print(f"Confirmed Reel: {permalink}")
            else:
                print(f"Dry run validated the original MP4 and caption ({len(caption)} characters). No Zernio calls.")
        else:
            print("Validated scheduled source workflow.")
        return 0
    except PilotError as exc:
        print(f"Instagram Reel pilot: {exc}", file=sys.stderr)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
        print("Instagram Reel pilot: invalid input/media or unconfirmed service response; no automatic retry.",
              file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
