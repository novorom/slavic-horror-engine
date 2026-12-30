from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

from PIL import Image

from core.config import ProjectConfig
from core.providers.base import ImageProvider
from core.utils.image import cover_resize, is_usable_illustration

MODEL_ID = "stabilityai/sd-turbo"
MODEL_REVISION = "b261bac6fd2cf515557d5d0707481eafa0485ec2"
SCREEN_ID = "Falconsai/nsfw_image_detection"
SCREEN_REVISION = "96cb0d0342c7afb80cab76ecc58b265fa44da256"
NUM_STEPS = 2
# Near-vertical at a similar pixel count to the model's native 512×512.
WIDTH, HEIGHT = 384, 640
STYLE = (
    "illustrated Slavic woodland legend, cinematic oil painting, distinct clear subject, "
    "sharp detail, dramatic amber light and teal mist, family friendly, no gore, no typography"
)


class LocalImageProvider(ImageProvider):
    """Run a local CPU model, without a generation service, key, or metered API."""

    def __init__(self, config: ProjectConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self._pipe = None
        self._screen = None

    def _load_model(self):
        import torch
        from diffusers import AutoPipelineForText2Image

        threads = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else 4
        torch.set_num_threads(min(4, max(1, threads)))
        model_path = os.environ.get("FOLKLORE_IMAGE_MODEL_DIR", "").strip()
        if model_path:
            opts = {"local_files_only": True}
            source = model_path
        else:
            opts = {"revision": MODEL_REVISION, "token": False}
            source = MODEL_ID

        self.logger.info("Loading local SD-Turbo illustration model on CPU")
        pipe = AutoPipelineForText2Image.from_pretrained(
            source,
            variant="fp16",
            use_safetensors=True,
            # Use native FP32 on generic hosted CPUs. BF16 can fall back to slow kernels.
            torch_dtype=torch.float32,
            requires_safety_checker=False,
            **opts,
        )
        pipe.to("cpu")
        pipe.set_progress_bar_config(disable=True)
        return pipe

    def is_safe_image(self, image: Image.Image) -> bool:
        import torch
        from transformers import AutoImageProcessor, AutoModelForImageClassification

        if self._screen is None:
            local = os.environ.get("FOLKLORE_IMAGE_SCREEN_DIR", "").strip()
            source = local or SCREEN_ID
            opts = {"local_files_only": True} if local else {"revision": SCREEN_REVISION, "token": False}
            processor = AutoImageProcessor.from_pretrained(source, use_fast=False, **opts)
            classifier = AutoModelForImageClassification.from_pretrained(
                source, use_safetensors=True, torch_dtype=torch.float32, **opts
            ).eval()
            labels = [i for i, label in classifier.config.id2label.items() if label.lower() == "nsfw"]
            if len(labels) != 1:
                raise RuntimeError("The illustration safety filter did not load correctly")
            self._screen = processor, classifier, labels[0]
        processor, classifier, index = self._screen
        with torch.inference_mode():
            scores = classifier(**processor(images=image, return_tensors="pt")).logits.softmax(dim=-1)
        return float(scores[0, index]) < 0.30

    def generate_image(self, prompt: str, output_path: Path) -> Path:
        import torch

        if self._pipe is None:
            self._pipe = self._load_model()

        for attempt in range(2):
            seed = int.from_bytes(hashlib.sha256(f"{attempt}:{prompt}".encode()).digest()[:4], "big")
            self.logger.info("Rendering illustration %s (attempt %s/2)", output_path.name, attempt + 1)
            started = monotonic()
            result = self._pipe(
                f"{prompt}, {STYLE}",
                width=WIDTH,
                height=HEIGHT,
                num_inference_steps=NUM_STEPS,
                guidance_scale=0.0,
                generator=torch.Generator(device="cpu").manual_seed(seed),
            )
            self.logger.info("Illustration inference finished in %.1f seconds", monotonic() - started)
            if result.nsfw_content_detected and any(result.nsfw_content_detected):
                continue
            image: Image.Image = cover_resize(result.images[0], self.config.video.size)
            if not is_usable_illustration(image) or not self.is_safe_image(image):
                continue
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=output_path.parent, suffix=".jpg", delete=False) as tmp:
                temp_path = Path(tmp.name)
            try:
                image.save(temp_path, quality=95, optimize=True)
                temp_path.replace(output_path)
            finally:
                temp_path.unlink(missing_ok=True)
            return output_path

        raise RuntimeError(f"No usable illustration generated for {output_path.name}")
