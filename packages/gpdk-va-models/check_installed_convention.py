"""Check exact GPDK VA/Python wheel and pack convention bytes after installation."""

from __future__ import annotations

import hashlib
import json
from importlib.metadata import distribution
from pathlib import Path

import gpdk_va_models

PACK = Path(__file__).resolve().parent
PY_SOURCE = (
    PACK.parents[1]
    / "packages/gpdk-py-models/src/gpdk_py_models/quantity-convention.json"
)


def sha256(path: Path) -> str:
    """Return the SHA-256 digest of a file's exact bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    """Verify installed package convention files against their manifest pin."""
    manifest_path, pin = gpdk_va_models.manifest()
    if sha256(manifest_path) != pin:
        raise ValueError("installed manifest differs from wheel release pin")
    metadata = json.loads(manifest_path.read_text())
    source = PACK / "quantity-convention.json"
    installed = manifest_path.parent / metadata["quantity_convention"]["path"]
    python_installed = distribution("gpdk-py-models").locate_file(
        "gpdk_py_models/quantity-convention.json"
    )
    if not (
        source.read_bytes()
        == PY_SOURCE.read_bytes()
        == installed.read_bytes()
        == python_installed.read_bytes()
        and sha256(installed) == metadata["quantity_convention"]["sha256"]
    ):
        raise ValueError("installed VA/Python convention differs from exact source")
    for entry in metadata["quantity_imports"]:
        path = manifest_path.parent / entry["path"]
        if (
            sha256(path) != entry["sha256"]
            or path.read_bytes() != (PACK / entry["path"]).read_bytes()
        ):
            raise ValueError("installed imported convention differs from source")
    legacy = "legacy/0.0.3-x86_64-linux.json"
    if (manifest_path.parent / legacy).read_bytes() != (PACK / legacy).read_bytes():
        raise ValueError("installed legacy profile differs from source")
    for artifact in metadata["artifacts"]:
        if sha256(manifest_path.parent / artifact["path"]) != artifact["sha256"]:
            raise ValueError(f"installed artifact differs: {artifact['id']}")
    print(
        f"verified installed convention and {len(metadata['artifacts'])} artifacts: {pin}"
    )


if __name__ == "__main__":
    main()
