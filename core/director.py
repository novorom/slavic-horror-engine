"""Editorial changes are an explicit preview, never a deployment side effect."""
import os


def director_enabled() -> bool:
    return os.environ.get("FOLKLORE_DIRECTOR_V2") == "1"
