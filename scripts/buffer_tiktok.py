"""Publish a generated folklore MP4 to its one approved TikTok channel."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

CHANNEL = "6b156ce55ead0a865d329984"
HANDLE = "cuentosterroreslavo"
GQL = "https://api.buffer.com"
UPLOAD = "https://uploads.buffer.com/uploads"
MAX_BYTES = 100 * 1024 * 1024

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def request(url, token, data, headers):
    req = urllib.request.Request(url, data=data, method="POST",
        headers={"Authorization": "Bearer " + token, **headers})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=120) as res:
            return res.status, json.load(res)
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"Buffer HTTP {err.code}; do not rerun an ambiguous send") from None
    except (OSError, ValueError):
        raise RuntimeError("Buffer response unavailable; review Buffer before retrying") from None

def gql(token, query, variables=None):
    _, data = request(GQL, token, json.dumps({"query": query, "variables": variables or {}}).encode(),
        {"Content-Type": "application/json"})
    if data.get("errors") or not data.get("data"):
        raise RuntimeError("Buffer rejected the GraphQL operation; review key permissions and schema")
    return data["data"]

def load_inputs(video, caption):
    if not video.is_file() or video.suffix.lower() != ".mp4" or not 1 <= video.stat().st_size <= MAX_BYTES:
        raise ValueError("Missing MP4 or file above Buffer single-upload limit (100 MiB)")
    with video.open("rb") as stream:
        if stream.read(8)[4:] != b"ftyp":
            raise ValueError("Not an MP4 container")
    text = caption.read_text(encoding="utf-8").strip()
    if not 1 <= len(text) <= 4000 or not re.search(r"#\w+", text):
        raise ValueError("Invalid generated TikTok caption or no hashtags")
    return text

def encode(value):
    return base64.b64encode(value.encode()).decode()

def publish(video, text, token):
    channel = gql(token, '''query Target {
      channel(input: {id: "''' + CHANNEL + '''"}) { id name service organizationId }
    }''')["channel"]
    if not channel or channel["id"] != CHANNEL or channel["name"].lstrip("@").lower() != HANDLE or channel["service"].lower() != "tiktok":
        raise RuntimeError("Buffer channel does not match the approved TikTok profile")
    media = video.read_bytes()
    status, asset = request(UPLOAD, token, media, {
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Upload-Length": str(len(media)),
        "Upload-Metadata": "filename " + encode(video.name) + ",organizationId " + encode(channel["organizationId"])
    })
    if status != 201 or asset.get("status") != "ready" or asset.get("type") != "video" or not asset.get("id"):
        raise RuntimeError("Buffer did not confirm a ready video; no post created")
    result = gql(token, '''mutation Publish($input: CreatePostInput!) {
        createPost(input: $input) {
          __typename
          ... on PostActionSuccess { post { id } }
        }
      }''', {"input": {"channelId": CHANNEL, "text": text,
        "mode": "shareNow", "schedulingType": "automatic",
        "metadata": {"tiktok": {"isAiGenerated": True}},
        "assets": [{"video": {"id": asset["id"]}}]}})["createPost"]
    if not result or result["__typename"] != "PostActionSuccess" or not result.get("post", {}).get("id"):
        raise RuntimeError("Buffer did not accept the post; check Buffer before retrying")
    return result["post"]["id"]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--caption", type=Path, required=True)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    text = load_inputs(args.video, args.caption)
    if not args.publish:
        print(f"Dry run: @{HANDLE}, {args.video.stat().st_size} bytes, caption and hashtags verified; no upload or post")
        return
    token = os.environ.get("BUFFER_API_KEY", "").strip()
    if not token:
        raise RuntimeError("Missing GitHub secret BUFFER_API_KEY; no upload or post")
    print("Buffer accepted post " + publish(args.video, text, token) + "; TikTok delivery is not yet verified")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, KeyError) as err:
        sys.exit(f"Buffer autoposter: {err}")
