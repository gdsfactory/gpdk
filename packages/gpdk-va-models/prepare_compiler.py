"""Fetch the exact compiler source and verify its Rust/Pixi toolchain inputs."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def verify_inputs(source, pin):
    """Reject toolchain inputs that differ from the approved pin."""
    for name, key in (
        ("Cargo.lock", "cargo_lock_sha256"),
        ("pixi.lock", "pixi_lock_sha256"),
        ("pixi.toml", "pixi_manifest_sha256"),
    ):
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != pin[key]:
            raise ValueError(f"compiler {name} checksum mismatch")


def prepare(source, pin):
    """Fetch the approved source revision with consistent line endings."""
    source.mkdir(parents=True, exist_ok=False)
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "core.autocrlf", "false"],
        ["git", "config", "core.eol", "lf"],
        ["git", "fetch", "--depth=1", pin["repository"], pin["commit"]],
        ["git", "checkout", "--detach", "FETCH_HEAD"],
    ):
        subprocess.run(command, cwd=source, check=True)
    actual = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=source, text=True
    ).strip()
    if actual != pin["commit"]:
        raise ValueError("compiler commit mismatch")
    verify_inputs(source, pin)


if __name__ == "__main__":
    pin = json.loads((ROOT / "compiler.json").read_text())
    prepare(Path(sys.argv[1]).resolve(), pin)
