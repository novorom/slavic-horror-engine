from __future__ import annotations

import logging
import os
import re
import wave
from pathlib import Path
from tempfile import NamedTemporaryFile

from core.config import ProjectConfig
from core.providers.base import TTSProvider

PIPER_REPO = "rhasspy/piper-voices"
PIPER_REVISION = "b145f2ac26522d6a2ccde0164b7b0e48b1e3199c"
VOICE = "es_ES-davefx-medium.onnx"
PIPER_PREFIX = "es/es_ES/davefx/medium/"
SHARVARD_VOICE = "es_ES-sharvard-medium.onnx"
SHARVARD_PREFIX = "es/es_ES/sharvard/medium/"


def _scene_voice(path: Path) -> tuple[str, str, int | None, str]:
    """Keep the original narrator; use the other two voices at scene boundaries."""
    match = re.fullmatch(r"scene_(\d+)", path.stem)
    index = int(match[1]) if match else 0
    if index in (1, 10):  # Opening and closing, not a spoken dialogue role.
        return SHARVARD_VOICE, SHARVARD_PREFIX, 1, "sharvard-female"
    if 5 <= index <= 7:
        return SHARVARD_VOICE, SHARVARD_PREFIX, 0, "sharvard-male"
    return VOICE, PIPER_PREFIX, None, "davefx"



class PiperTTSProvider(TTSProvider):
    """Synthesize Spanish narration on the local runner; no text is uploaded."""

    def __init__(self, config: ProjectConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self._voices = {}

    def _load_voice(self, filename: str, prefix: str):
        from piper import PiperVoice

        model_dir = os.environ.get("FOLKLORE_PIPER_MODEL_DIR", "").strip()
        if model_dir:
            model, config = Path(model_dir) / filename, Path(model_dir) / f"{filename}.json"
        else:
            from huggingface_hub import hf_hub_download

            def download(name):
                return hf_hub_download(PIPER_REPO, prefix + name, revision=PIPER_REVISION, token=False)
            model, config = download(filename), download(f"{filename}.json")

        return PiperVoice.load(model, config_path=config)

    async def synthesize(self, text: str, output_path: Path) -> Path:
        if not text.strip():
            raise ValueError(f"Narration is empty: {output_path.name}")
        from piper import SynthesisConfig

        filename, prefix, speaker, label = _scene_voice(output_path)
        if filename not in self._voices:
            self._voices[filename] = self._load_voice(filename, prefix)
        output_path = output_path.with_suffix(".wav")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=output_path.parent, suffix=".wav", delete=False) as tmp:
            temp_path = Path(tmp.name)
        try:
            with wave.open(str(temp_path), "wb") as target:
                self._voices[filename].synthesize_wav(
                    text, target, SynthesisConfig(speaker_id=speaker)
                )
            with wave.open(str(temp_path), "rb") as rendered:
                if rendered.getnframes() < rendered.getframerate() / 4:
                    raise RuntimeError(f"No usable narration: {output_path.name}")
            temp_path.replace(output_path)
        finally:
            temp_path.unlink(missing_ok=True)
        self.logger.info("Narration %s: %s", output_path.name, label)
        return output_path
