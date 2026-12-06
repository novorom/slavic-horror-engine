from __future__ import annotations

import logging
from pathlib import Path
from subprocess import CompletedProcess

from core.config import ProjectConfig
from core.providers import edge_tts_provider


def test_voice_profile_defaults_to_local_spanish_piper():
    config = ProjectConfig.load("settings.yaml", load_env=False)
    assert config.audio.voice_profile == "natural"
    assert config.providers.tts == "piper"


def test_voice_profile_applies_when_audio_exists(monkeypatch, tmp_path):
    config = ProjectConfig.load("settings.yaml", load_env=False)
    config.audio.voice_profile = "witch_slow"
    provider = edge_tts_provider.EdgeTTSProvider(config, logging.getLogger("test"))
    audio = tmp_path / "voice.mp3"
    audio.write_bytes(b"original")
    processed = audio.with_suffix(".witch.mp3")
    ffmpeg = "/mock/bin/ffmpeg"
    commands = []

    def fake_run(command, **kwargs):
        commands.append(command)
        Path(command[-1]).write_bytes(b"processed")
        return CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(edge_tts_provider.shutil, "which", lambda name: ffmpeg if name == "ffmpeg" else None)
    monkeypatch.setattr(edge_tts_provider.subprocess, "run", fake_run)

    provider._apply_voice_profile(audio)

    assert len(commands) == 1
    command = commands[0]
    assert command[0] == ffmpeg
    assert command[command.index("-i") + 1] == str(audio)
    assert "acompressor=" in command[command.index("-af") + 1]
    assert command[-1] == str(processed)
    assert audio.read_bytes() == b"processed"
    assert not processed.exists()


def test_voice_profile_preserves_audio_without_ffmpeg(monkeypatch, tmp_path):
    config = ProjectConfig.load("settings.yaml", load_env=False)
    config.audio.voice_profile = "witch_slow"
    provider = edge_tts_provider.EdgeTTSProvider(config, logging.getLogger("test"))
    audio = tmp_path / "voice.mp3"
    audio.write_bytes(b"original")

    def unexpected_run(*args, **kwargs):
        raise AssertionError("ffmpeg must not be invoked when it cannot be located")

    monkeypatch.setattr(edge_tts_provider.shutil, "which", lambda name: None)
    monkeypatch.setattr(edge_tts_provider.subprocess, "run", unexpected_run)

    provider._apply_voice_profile(audio)

    assert audio.read_bytes() == b"original"
    assert not audio.with_suffix(".witch.mp3").exists()
