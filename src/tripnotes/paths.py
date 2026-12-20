"""Default locations that do not depend on the current directory."""
import os
from pathlib import Path


def model_dir():
    return Path(os.environ.get("TRIPNOTES_MODELS") or Path.home() / ".cache" / "tripnotes" / "models")
