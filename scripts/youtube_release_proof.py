"""Confirm public, already-uploaded YouTube videos from trusted GitHub runs."""
import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request

_VIDEO_ID = r"[A-Za-z0-9_-]{11}"
_LOG_LINE = re.compile(
    r"(?m)^[^\n\t]+\tUpload to YouTube\t"
    r"\d{4}-\d{2}-\d{2}T[0-9:.]+Z +"
    r"Video uploaded: https://www\.youtube\.com/watch\?v=(" + _VIDEO_ID + r")[ \t\r]*$"
)
_CHANNEL = re.compile(r"https://www\.youtube\.com/(?:@(?:[A-Za-z0-9_.-]|%[A-Fa-f0-9]{2})+|channel/UC[A-Za-z0-9_-]{22})/?\Z")


class PublicationUnconfirmed(RuntimeError):
    """No Telegram attempt is permitted."""


def select_upload_job(payload, run_id):
    jobs = payload.get("jobs", [])
    matches = [
        job for job in jobs
        if job.get("name") == "generate-and-upload"
        and job.get("run_id") == run_id
        and job.get("status") == "completed"
        and job.get("conclusion") == "success"
        and type(job.get("id")) is int
        and job["id"] > 0
        and sum(
            step.get("name") == "Upload to YouTube"
            and step.get("status") == "completed"
            and step.get("conclusion") == "success"
            for step in job.get("steps", [])
        ) == 1
    ]
    if len(matches) != 1:
        raise PublicationUnconfirmed("No unique successful YouTube upload job/step.")
    return matches[0]["id"]


def read_video_id(log):
    matches = _LOG_LINE.findall(log)
    if len(matches) != 1:
        raise PublicationUnconfirmed("No unique successful YouTube upload ID in the source log.")
    return matches[0]


def validate_oembed(payload, expected_channel):
    channel = payload.get("author_url", "")
    if (payload.get("type") != "video" or payload.get("provider_name") != "YouTube"
            or not isinstance(channel, str) or not _CHANNEL.fullmatch(channel)
            or urllib.parse.unquote(channel.rstrip("/")).casefold() != urllib.parse.unquote(expected_channel.rstrip("/")).casefold()
            or not isinstance(payload.get("title"), str) or not payload["title"].strip()):
        raise PublicationUnconfirmed("YouTube receipt did not match the approved public channel.")


def _gh(args, env):
    try:
        result = subprocess.run(["gh", *args], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=40, check=False)
    except (TimeoutError, subprocess.SubprocessError, OSError):
        raise PublicationUnconfirmed("GitHub upload receipt unavailable.") from None
    if result.returncode or len(result.stdout) > 10_000_000:
        raise PublicationUnconfirmed("GitHub upload receipt unavailable or exceeds its size limit.")
    return result.stdout.decode("utf-8", errors="replace")


def _oembed(video_url):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    uri = "https://www.youtube.com/oembed?" + urllib.parse.urlencode({"url": video_url, "format": "json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(uri, timeout=12) as res:
            return json.loads(res.read(65536))
    except (OSError, ValueError):
        raise PublicationUnconfirmed("YouTube has not confirmed the video is publicly viewable.") from None


def verify_publication(repo, run_id, expected_channel, gh_token):
    if (not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo)
            or not re.fullmatch(r"[1-9][0-9]{0,20}", str(run_id))
            or not _CHANNEL.fullmatch(expected_channel)
            or not gh_token):
        raise PublicationUnconfirmed("YouTube proof guard is missing approved configuration.")
    env = {"PATH": os.defpath + ":/usr/local/bin", "GH_TOKEN": gh_token, "GH_PROMPT_DISABLED": "1",
           "GH_HOST": "github.com", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}
    try:
        payload = json.loads(_gh(["api", f"repos/{repo}/actions/runs/{run_id}/attempts/1/jobs"], env))
        job_id = select_upload_job(payload, int(run_id))
        log = _gh(["run", "view", "--repo", repo, "--job", str(job_id), "--log"], env)
        video_id = read_video_id(log)
        video_url = f"https://www.youtube.com/watch?v={video_id}"
        for delay in (0, 5, 15, 30, 60):
            if delay:
                time.sleep(delay)
            try:
                metadata = _oembed(video_url)
            except PublicationUnconfirmed:
                if delay == 60:
                    raise
                continue
            validate_oembed(metadata, expected_channel)
            break
        return video_id
    except (ValueError, KeyError, TypeError, AttributeError):
        raise PublicationUnconfirmed("Invalid GitHub or YouTube evidence.") from None
