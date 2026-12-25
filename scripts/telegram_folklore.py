"""Publish an already-rendered Folklore episode, with at-most-once GitHub claims."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import urllib.error
import urllib.request

if __package__:
    from .youtube_release_proof import PublicationUnconfirmed, verify_publication
else:
    from youtube_release_proof import PublicationUnconfirmed, verify_publication

REPO = "novorom/slavic-horror-engine"
PATH = ".github/workflows/youtube-upload.yml"
CHAT = -1006012835412
HANDLE = "skazochki_roman"
BOT = "novokan_bot"
YOUTUBE_CHANNEL = "https://www.youtube.com/@CuentosTerrorEslavo"


class Stop(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def require(value, message):
    if not value:
        raise Stop(message)


def transport(url, *, data=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            status = response.status
            body = response.read(2_000_000)
    except urllib.error.HTTPError as error:
        return error.code, {}
    except (TimeoutError, OSError):
        raise Stop("Network result uncertain; do not retry an existing claim.") from None
    try:
        return status, json.loads(body)
    except ValueError:
        raise Stop("Non-JSON API response.") from None


def validate_run(run, source_id, cutoff, now=None):
    require(re.fullmatch(r"[1-9][0-9]{0,20}", source_id), "Invalid source ID.")
    require(
        str(run.get("id")) == source_id
        and run.get("path") == PATH
        and run.get("head_repository", {}).get("full_name") == REPO
        and run.get("head_branch") == "master"
        and run.get("event") == "schedule"
        and run.get("status") == "completed"
        and run.get("conclusion") == "success"
        and run.get("run_attempt") == 1
        and re.fullmatch(r"[0-9a-f]{40}", run.get("head_sha", "")),
        "Untrusted source run.",
    )
    if cutoff:
        stamp = dt.datetime.fromisoformat(run["created_at"])
        start = dt.datetime.fromisoformat(cutoff)
        now = now or dt.datetime.now(dt.timezone.utc)
        require(stamp.tzinfo and start.tzinfo and start <= stamp <= now
                and now - stamp <= dt.timedelta(hours=12), "Run predates activation or is no longer fresh.")


def read_episode(folder):
    video = folder / "video.mp4"
    raw_caption = folder / "instagram.txt"
    require(all(p.is_file() and not p.is_symlink() for p in (video, raw_caption)), "Missing episode files.")
    require(0 < video.stat().st_size <= 50_000_000, "Video must be under the standard Bot API upload limit.")
    require(0 < raw_caption.stat().st_size <= 4096, "Invalid caption byte length.")
    caption = raw_caption.read_text(encoding="utf-8").strip()
    require(0 < len(caption.encode("utf-16-le")) // 2 <= 1024, "Invalid Telegram caption length.")
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
         "-of", "json", str(video)], capture_output=True, timeout=20, check=False,
    )
    require(result.returncode == 0, "Invalid MP4.")
    meta = json.loads(result.stdout)
    require({"audio", "video"} <= {x["codec_type"] for x in meta["streams"]}
            and 0 < float(meta["format"]["duration"]) <= 900, "Invalid MP4 tracks or duration.")
    return video.read_bytes(), caption


def check_target(telegram):
    me = telegram("getMe")
    require(me.get("is_bot") is True and me.get("username", "").lower() == BOT
            and type(me.get("id")) is int, "Credential does not identify @novokan_bot.")
    chat = telegram("getChat", {"chat_id": CHAT})
    require(chat.get("id") == CHAT and chat.get("type") == "supergroup"
            and chat.get("username", "").lower() == HANDLE, "Destination does not exactly match approved group.")
    member = telegram("getChatMember", {"chat_id": CHAT, "user_id": me["id"]})
    require(member.get("user", {}).get("id") == me["id"], "Membership refers to a different bot.")
    status = member.get("status")
    allowed = status in {"administrator", "creator"} or (
        status == "member" and chat.get("permissions", {}).get("can_send_videos") is True
    ) or (
        status == "restricted" and member.get("is_member") is True and member.get("can_send_videos") is True
    )
    require(allowed, "Bot video permission not verified.")


def publish(telegram, claim, receipt, source_id, youtube_id, sha, video, caption):
    require(re.fullmatch(r"[A-Za-z0-9_-]{11}", youtube_id or ""), "YouTube publication is not confirmed.")
    check_target(telegram)
    digest = hashlib.sha256(video).hexdigest()
    prefix = "telegram-folklore-v1"
    if not claim(f"{prefix}/run/{source_id}", sha):
        return "Skipped: source run already claimed."
    if not claim(f"{prefix}/youtube/{youtube_id}", sha):
        return "Skipped: YouTube video already claimed."
    if not claim(f"{prefix}/media/{digest}", sha):
        return "Skipped: matching rendered media already claimed."
    # This is intentionally a single attempt. If the network fails after Telegram
    # accepts it, the durable claims prevent an ambiguous double-post.
    msg = telegram("sendVideo", {"chat_id": CHAT, "caption": caption, "supports_streaming": "true"}, video)
    message_id = msg.get("message_id")
    require(type(message_id) is int and message_id > 0
            and msg.get("chat", {}).get("id") == CHAT and msg.get("video"),
            "Unexpected send receipt; do not retry this claim.")
    require(receipt(f"{prefix}/confirmed/{source_id}/{message_id}", sha),
            "Post confirmed by Telegram but audit ref could not be created; do not retry.")
    return f"Published: https://t.me/{HANDLE}/{message_id}"


def main():
    mode, source_id, folder = sys.argv[1:]
    require(mode in {"source", "dry-run", "publish"}, "Invalid mode.")
    require(re.fullmatch(r"[1-9][0-9]{0,20}", source_id), "Invalid source ID.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPO, "Wrong repository.")
    cutoff = os.getenv("FOLKLORE_TELEGRAM_ACTIVATE_AFTER", "")
    if mode == "publish":
        require(os.getenv("GITHUB_EVENT_NAME") == "workflow_run" and os.getenv("GITHUB_RUN_ATTEMPT") == "1"
                and bool(cutoff) and os.getenv("FOLKLORE_TELEGRAM_ENABLED") == "true"
                and os.getenv("FOLKLORE_TELEGRAM_LEGACY_ISOLATED") == "true", "Live gate is closed.")
    headers = {"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"}
    base = f"https://api.github.com/repos/{REPO}"
    status, run = transport(f"{base}/actions/runs/{source_id}", headers=headers)
    require(status == 200 and isinstance(run, dict), "Cannot validate source run via GitHub.")
    validate_run(run, source_id, cutoff if mode == "publish" else "")
    if mode == "source":
        return "Trusted source."
    youtube_id = verify_publication(REPO, source_id, YOUTUBE_CHANNEL, os.environ["GH_TOKEN"])
    video, caption = read_episode(Path(folder))
    if mode == "dry-run":
        return "Validated trusted episode and public YouTube receipt; no Telegram access or claim."
    token = os.environ.get("FOLKLORE_TELEGRAM_BOT_TOKEN", "")
    require(re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token), "Exact bot credential is not configured.")

    def telegram(method, fields=None, movie=None):
        data = json.dumps(fields).encode()
        hdr = {"Content-Type": "application/json"}
        if movie is not None:
            b = secrets.token_hex(24)
            hdr = {"Content-Type": f"multipart/form-data; boundary={b}"}
            parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                     for k, v in fields.items()]
            parts += [f'--{b}\r\nContent-Disposition: form-data; name="video"; filename="episode.mp4"\r\n'
                      'Content-Type: video/mp4\r\n\r\n'.encode(), movie, f'\r\n--{b}--\r\n'.encode()]
            data = b"".join(parts)
        code, result = transport(f"https://api.telegram.org/bot{token}/{method}", data=data,
                                 headers=hdr, timeout=180 if movie else 30)
        require(code == 200 and isinstance(result, dict) and result.get("ok") is True
                and isinstance(result.get("result"), dict), f"Telegram {method} did not confirm success ({code}).")
        return result["result"]

    def claim(key, sha):
        ref = f"refs/tags/{key}"
        data = json.dumps({"ref": ref, "sha": sha}).encode()
        code, out = transport(f"{base}/git/refs", data=data, headers={**headers, "Content-Type": "application/json"})
        if code == 201:
            require(out.get("ref") == ref and out.get("object", {}).get("sha") == sha, "Invalid claim receipt.")
            return True
        if code in {409, 422}:
            exists, out = transport(f"{base}/git/ref/tags/{key}", headers=headers)
            if exists == 200 and isinstance(out, dict) and out.get("ref") == ref:
                return False
        raise Stop(f"Cannot atomically record publication state ({code}).")

    return publish(telegram, claim, claim, source_id, youtube_id, run["head_sha"], video, caption)


if __name__ == "__main__":
    try:
        print(main())
    except (Stop, PublicationUnconfirmed) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        # Keep unexpected tracebacks and any credential-bearing URL out of logs.
        print("Stopped: invalid system configuration or unexpected API data.", file=sys.stderr)
        raise SystemExit(1)
