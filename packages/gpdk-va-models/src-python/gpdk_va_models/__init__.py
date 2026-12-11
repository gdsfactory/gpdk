"""Installed GPDK model artifacts, independent of layout and simulation packages."""

import hashlib
from pathlib import Path


def manifest() -> tuple[Path, str]:
    """Return the installed manifest and its release-pinned SHA-256 identity."""
    try:
        from ._identity import MANIFEST_SHA256
    except ModuleNotFoundError as error:
        raise RuntimeError(
            "This editable GPDK checkout has model sources only. Install a qualified "
            "gpdk-va-models wheel to simulate; no model is compiled automatically."
        ) from error

    path = Path(__file__).parent / "data/manifest.json"
    if hashlib.sha256(path.read_bytes()).hexdigest() != MANIFEST_SHA256:
        raise ValueError("installed GPDK model manifest differs from its release pin")
    return path, MANIFEST_SHA256
