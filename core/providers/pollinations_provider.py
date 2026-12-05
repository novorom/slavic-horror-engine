from __future__ import annotations

import hashlib
import logging
import os
import random
import time
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

import requests
from PIL import Image

from core.config import ProjectConfig
from core.prompts.story import IMAGE_STYLE_SUFFIX
from core.providers.base import ImageProvider
from core.utils.image import cover_resize


class PollinationsImageProvider(ImageProvider):
    # Bind authentication to the official endpoint instead of sending a key
    # to an arbitrary host supplied in local configuration.
    endpoint = "https://gen.pollinations.ai/image"

    def __init__(self, config: ProjectConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger

    def generate_image(self, prompt: str, output_path: Path) -> Path:
        prompt = f"{prompt}, {IMAGE_STYLE_SUFFIX}"
        settings = self.config.pollinations
        endpoint = settings.base_url.rstrip("/")
        if endpoint != self.endpoint:
            raise RuntimeError("Set the Pollinations image URL to https://gen.pollinations.ai/image")
        width, height = self.config.video.size
        identity = repr((endpoint, settings.model, 576, 1024, width, height, prompt))
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        cache_path = self.config.paths.cache / "pollinations-v2" / f"{digest}.jpg"
        try:
            data = cache_path.read_bytes()
            with Image.open(BytesIO(data)) as cached:
                cached.load()
                if cached.format == "JPEG" and cached.size == (width, height):
                    self._write_atomic(output_path, data)
                    return output_path
        except (OSError, ValueError):
            pass

        key = os.getenv("POLLINATIONS_API_KEY", "").strip()
        if not key:
            raise RuntimeError("POLLINATIONS_API_KEY is missing; no video will be published")

        url = f"{endpoint}/{quote(prompt, safe='')}"
        params = {"model": settings.model, "width": 576, "height": 1024,
                  "seed": random.randint(1, 999_999_999)}
        for attempt in range(1, max(1, settings.max_retries) + 1):
            try:
                response = requests.get(
                    url, params=params, headers={"Authorization": f"Bearer {key}"},
                    timeout=settings.timeout_seconds, allow_redirects=False,
                )
                status = response.status_code
                if status in {400, 401, 402, 403, 404, 422} or 300 <= status < 400:
                    raise RuntimeError(f"Pollinations returned HTTP {status}; no video will be published")
                response.raise_for_status()
                if not response.headers.get("Content-Type", "").lower().startswith("image/"):
                    raise ValueError("Pollinations did not return an image")
                with Image.open(BytesIO(response.content)) as source:
                    source.load()
                    image = cover_resize(source, (width, height)).convert("RGB")
                data_file = BytesIO()
                image.save(data_file, format="JPEG", quality=95, optimize=True)
                data = data_file.getvalue()
                self._write_atomic(cache_path, data)
                self._write_atomic(output_path, data)
                return output_path
            except (requests.RequestException, OSError, ValueError) as exc:
                self.logger.warning("Pollinations attempt %s failed (%s)", attempt, type(exc).__name__)
                if attempt < settings.max_retries:
                    time.sleep(1.5 * attempt)

        raise RuntimeError("Pollinations did not produce a valid image; no video will be published")

    @staticmethod
    def _write_atomic(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            try:
                handle.write(data)
                handle.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
