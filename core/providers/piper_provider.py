from __future__ import annotations

import logging
import os
import wave
from pathlib import Path
from tempfile import NamedTemporaryFile

from core.config import ProjectConfig
from core.providers.base import TTSProvider

PIPER_REPO = "rhasspy/piper-voices"
PIPER_REVISION = "b145f2ac26522d6a2ccde0164b7b0e48b1e3199c"
VOICE = "es_ES-davefx-medium.onnx"
PIPER_PREFIX = "es/es_ES/davefx/medium/"


class PiperTTSProvider(TTSProvider):
    """Synthesize Spanish narration on the local runner; no text is uploaded."""

    def __init__(self, config: ProjectConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self._voice = None

    def _load_voice(self):
        from piper import PiperVoice

        model_dir = os.environ.get("FOLKLORE_PIPER_MODEL_DIR", "").strip()
        if model_dir:
            model, config = Path(model_dir) / VOICE, Path(model_dir) / f"{VOICE}.json"
        else:
            from huggingface_hub import hf_hub_download

            def download(name):
                return hf_hub_download(PIPER_REPO, PIPER_PREFIX + name, revision=PIPER_REVISION, token=False)
            model, config = download(VOICE), download(f"{VOICE}.json")

        return PiperVoice.load(model, config_path=config)

    async def synthesize(self, text: str, output_path: Path) -> Path:
        if not text.strip():
            raise ValueError(f"Narration is empty: {output_path.name}")
        if self._voice is None:
            self._voice = self._load_voice()
        output_path = output_path.with_suffix(".wav")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=output_path.parent, suffix=".wav", delete=False) as tmp:
            temp_path = Path(tmp.name)
        try:
            with wave.open(str(temp_path), "wb") as target:
                self._voice.synthesize_wav(text, target)
            with wave.open(str(temp_path), "rb") as rendered:
                if rendered.getnframes() < rendered.getframerate() / 4:
                    raise RuntimeError(f"No usable narration: {output_path.name}")
            temp_path.replace(output_path)
        finally:
            temp_path.unlink(missing_ok=True)
        return output_path
