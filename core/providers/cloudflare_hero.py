"""Opt-in two-still experiment. No external files, no retries or account setup."""
from __future__ import annotations

import base64
import binascii
from datetime import date, datetime, timezone
from enum import Enum
from io import BytesIO
import json
import re
from typing import Mapping

from PIL import Image, UnidentifiedImageError
import requests

from core.providers.cf_daily_lane import DailyLane
from core.utils.image import cover_resize, is_usable_illustration

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
SIZE = (720, 1280)
MAX_JSON = 9_000_000


class HeroMotif(Enum):
    # Every outbound noun is authored here. A new story can select an entry, not extend it.
    BELL = "a suspended bronze bell"
    BOOT = "a single worn leather boot"
    LANTERN = "an old oil lantern"
    MIRROR = "a clouded hand mirror"
    KEY = "a large iron key"
    WELL = "a stone well"
    BOWL = "a wooden bowl"
    BIRDCAGE = "an empty birdcage"
    DOOR = "a weathered wooden door"


_CLUES = (
    (HeroMotif.BELL, r"\b(?:bells?|campanas?)\b"),
    (HeroMotif.BOOT, r"\b(?:boots?|shoes?|botas?|zapatos?)\b"),
    (HeroMotif.LANTERN, r"\b(?:lanterns?|farol(?:es)?)\b"),
    (HeroMotif.MIRROR, r"\b(?:mirrors?|espejos?)\b"),
    (HeroMotif.KEY, r"\b(?:keys?|llaves?)\b"),
    (HeroMotif.WELL, r"\b(?:stone well|water well|well shaft|pozos?)\b"),
    (HeroMotif.BOWL, r"\b(?:bowls?|cuencos?)\b"),
    (HeroMotif.BIRDCAGE, r"\b(?:birdcages?|jaulas?)\b"),
    (HeroMotif.DOOR, r"\b(?:doors?|puertas?)\b"),
)
_SHOTS = {"opening": "A wide establishing shot", "ending": "A tight detail shot"}


def motif_from_prompt(text):
    """Local-only decision; ambiguous or unrecognised scenes keep their original artwork."""
    if not isinstance(text, str) or not 0 < len(text) <= 1600:
        return None
    motifs = [motif for motif, pattern in _CLUES if re.search(pattern, text, re.I)]
    return motifs[0] if len(motifs) == 1 else None


def approved(env: Mapping[str, str], today: date) -> bool:
    # Scoped confirmation of existing Workers Free account. This is not a billing API.
    # Require re-check before use if account changes or the short confirmation expires.
    account = env.get("FOLKLORE_CF_ACCOUNT_ID", "")
    if not (env.get("FOLKLORE_CF_HERO") == "1"
            and re.fullmatch(r"[a-fA-F0-9]{32}", account)
            and env.get("FOLKLORE_CF_CONFIRMED_FREE_ACCOUNT") == account
            and env.get("FOLKLORE_CF_TOKEN", "").strip()
            and env.get("GITHUB_RUN_ATTEMPT", "1") == "1"):
        return False
    try:
        age = (today - date.fromisoformat(env.get("FOLKLORE_CF_FREE_CHECKED_UTC", ""))).days
        return 0 <= age < 7
    except ValueError:
        return False


class CloudflareHero:
    def __init__(self, account, token, local, size, logger, transport=None, lane=None):
        self._url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}"
        self._token = token
        self.local, self.size, self.logger = local, size, logger
        self._transport = transport or requests.post
        self._seen = set()
        self._closed = transport is None and lane is None
        self._lane = lane

    @classmethod
    def from_env(cls, env, local, size, logger):
        if not approved(env, datetime.now(timezone.utc).date()):
            return None
        lane=DailyLane(env,"folklore")
        if not lane.eligible():return None
        return cls(env["FOLKLORE_CF_ACCOUNT_ID"],env["FOLKLORE_CF_TOKEN"],local,size,logger,lane=lane)

    def try_frame(self, slot, motif):
        # The two fixed slots of this episode instance are the budget. Consume before network.
        if self._closed or slot not in ("opening", "ending") or slot in self._seen or len(self._seen) >= 2:
            return None
        if not isinstance(motif, HeroMotif):
            return None
        if self._lane is not None and not self._lane.claim(slot):return None
        self._seen.add(slot)
        # Text-only, closed vocabulary: not even a previously approved frame is uploaded.
        fields = {"prompt": (None, f"{_SHOTS[slot]} of {motif.value}. Illustrated Slavic folktale, "
                             "amber and teal oil painting. One clear subject; no words or lettering."),
                  "width": (None, str(SIZE[0])), "height": (None, str(SIZE[1]))}
        try:
            with self._transport(self._url, files=fields,
                    headers={"Authorization":"Bearer " + self._token},
                    timeout=(5, 65), allow_redirects=False, stream=True) as resp:
                if resp.status_code != 200:
                    raise ValueError("provider refused")
                body = bytearray()
                for part in resp.iter_content(64 * 1024):
                    if len(body) + len(part) > MAX_JSON:
                        raise ValueError("oversized response")
                    body.extend(part)
            data = json.loads(body)
            if not isinstance(data,dict) or data.get("success") is not True:
                raise ValueError("missing success")
            encoded = (data.get("result") or {}).get("image")
            if not isinstance(encoded, str):
                raise ValueError("missing image")
            raw = base64.b64decode(encoded, validate=True)
            with Image.open(BytesIO(raw)) as im:
                if im.size != SIZE or im.format not in ("PNG","JPEG","WEBP") or getattr(im,"n_frames",1) != 1:
                    raise ValueError("unexpected image")
                source=im.convert("RGB")
                source.info.clear()
            image=cover_resize(source,self.size)
            if not is_usable_illustration(image) or not self.local.is_safe_image(image):
                raise ValueError("failed local checks")
            return image
        except (ValueError,TypeError,AttributeError,OSError,KeyError,RuntimeError,ImportError,
                requests.RequestException,binascii.Error,UnidentifiedImageError,Image.DecompressionBombError):
            # Neither errors, response bodies, prompts, headers nor keys are logged.
            self._closed=True
            self.logger.warning("Optional hero provider unavailable; using local illustrations for this episode.")
            return None
