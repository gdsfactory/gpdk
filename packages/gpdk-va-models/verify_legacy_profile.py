"""Verify the exact published 0.0.3 Linux pack against GPDK's legacy profile.

This profile admits only the pinned pack's local connections. It grants no
identity equivalence with the new quantity convention.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
from pathlib import Path

PROFILE = Path(__file__).with_name("legacy") / "0.0.3-x86_64-linux.json"


def sha256(data: bytes) -> str:
    """Return the SHA-256 digest of exact archive or artifact bytes."""
    return hashlib.sha256(data).hexdigest()


def verify_inventory(profile: dict, manifest: dict) -> None:
    """Reject an unknown, omitted, or substituted artifact before admission."""
    if (
        (manifest["id"], manifest["version"])
        != (profile["pack_id"], profile["pack_version"])
        or {a["target"] for a in manifest["artifacts"]} != {profile["target"]}
        or {a["abi"] for a in manifest["artifacts"]} != {profile["abi"]}
    ):
        raise ValueError("legacy pack identity, target, or ABI differs")
    actual = {
        a["id"]: {"path": a["path"], "sha256": a["sha256"]}
        for a in manifest["artifacts"]
    }
    if len(actual) != len(manifest["artifacts"]) or actual != profile["artifacts"]:
        raise ValueError("legacy artifact inventory differs from exact profile")
    models = {m["id"] for m in manifest["models"] if "optical_port_references" in m}
    if models != set(profile["legacy_optical"]["models"]):
        raise ValueError("legacy optical model inventory differs from profile")
    if profile["legacy_optical"]["cross_release"] != (
        "reject; no old/new identity migration published"
    ):
        raise ValueError("legacy profile cannot authorize cross-release binding")


def verify_archive(archive: Path, profile_path: Path = PROFILE) -> dict:
    """Verify the original release bytes and every artifact inside the archive."""
    profile = json.loads(profile_path.read_text())
    if (
        archive.name != profile["archive"]["name"]
        or sha256(archive.read_bytes()) != (profile["archive"]["sha256"])
    ):
        raise ValueError("legacy release archive differs from exact profile")
    with tarfile.open(archive, "r:gz") as bundle:
        members = {member.name: member for member in bundle if member.isfile()}
        if "manifest.json" not in members:
            raise ValueError("legacy release archive has no manifest")

        def contents(name: str) -> bytes:
            if name not in members or name.startswith("/") or ".." in name.split("/"):
                raise ValueError(f"missing or unsafe legacy archive entry: {name}")
            stream = bundle.extractfile(members[name])
            if stream is None:
                raise ValueError(f"legacy archive entry cannot be read: {name}")
            return stream.read()

        manifest_bytes = contents("manifest.json")
        if sha256(manifest_bytes) != profile["manifest_sha256"]:
            raise ValueError("legacy manifest differs from exact profile")
        manifest = json.loads(manifest_bytes)
        verify_inventory(profile, manifest)
        for artifact in profile["artifacts"].values():
            if sha256(contents(artifact["path"])) != artifact["sha256"]:
                raise ValueError(f"legacy artifact differs: {artifact['path']}")
    return profile


def main() -> None:
    """Verify a legacy archive against its source-owned qualification profile."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    profile = verify_archive(args.archive)
    print(f"verified {len(profile['artifacts'])} exact legacy artifacts")


if __name__ == "__main__":
    main()
