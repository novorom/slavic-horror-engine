"""Fetch a pinned draft by numeric ID, without archive extraction or external URLs."""
import json
import os
import re
import subprocess
from pathlib import Path

from contract import FILES, REPO, digest, require


def fetch(folder, release, pin):
    require(re.fullmatch("[1-9][0-9]*", release) and re.fullmatch("[0-9a-f]{64}", pin),
            "Expected numeric draft ID and lowercase manifest SHA-256")
    api = f"repos/{REPO}/releases"
    raw = subprocess.check_output([
        "gh", "api", "--paginate", f"{api}?per_page=100", "--jq",
        f".[] | select(.id == {release})"])
    require(raw.strip(), "Draft ID unavailable to this runner")
    draft = json.loads(raw)
    require(draft["draft"] is True and draft["tag_name"] == "dot-" + pin, "Wrong draft")
    assets = draft["assets"]
    require(sorted(a["name"] for a in assets) == sorted(FILES), "Expected exactly three assets")
    folder.mkdir()
    for asset in assets:
        name = asset["name"]
        limit = 300_000_000 if name == "video.mp4" else 128_000
        require(asset["state"] == "uploaded" and 0 < asset["size"] <= limit,
                f"{name} bytes={asset['size']} intake limit={limit} or incomplete upload")
        with (folder / name).open("xb") as target:
            subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                            f"{api}/assets/{int(asset['id'])}"], stdout=target, check=True)
    require(digest(folder / "manifest.json") == pin, "Manifest digest mismatch")


if __name__ == "__main__":
    fetch(Path("incoming"), os.environ["DRAFT_ID"], os.environ["MANIFEST_SHA"])
