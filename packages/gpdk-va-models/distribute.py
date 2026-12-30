"""Audit and archive a qualified native VA pack; never publish or rebuild it."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

BUILDER = runpy.run_path(str(Path(__file__).with_name("build.py")))

TARGETS = ("x86_64-linux", "aarch64-macos", "x86_64-macos", "x86_64-windows")


def digest(path):
    """Hash the exact input or archive bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(path: Path, target: str, windows_objdump: str = "objdump") -> dict:
    """Check system-only dependencies and supported minimum runtime versions."""
    if target.endswith("linux"):
        command = ["readelf", "-d", "-V", str(path)]
    elif target.endswith("macos"):
        command = ["otool", "-l", str(path)]
    else:
        command = [windows_objdump, "-p", str(path)]
    output = subprocess.check_output(command, text=True)
    if target.endswith("linux"):
        dependencies = re.findall(r"Shared library: \[(.*?)\]", output)
        allowed = {"libm.so.6", "libc.so.6", "libdl.so.2", "libpthread.so.0"}
        versions = re.findall(r"GLIBC_(\d+)\.(\d+)(?:\.(\d+))?", output)
        if any(tuple(int(n or 0) for n in v) > (2, 34, 0) for v in versions):
            raise ValueError(f"{path}: requires glibc newer than 2.34")
        if set(dependencies) - allowed:
            raise ValueError(f"{path}: non-system runtime dependencies: {dependencies}")
    elif target.endswith("macos"):
        # otool -L includes LC_ID_DYLIB (this artifact's own install name).
        # Only load commands declare dependencies; an absolute build-time ID
        # must not be mistaken for a linked library.
        load_commands = re.split(r"(?m)^Load command \d+", output)
        dependencies = []
        minimum = []
        for load in load_commands:
            kind = re.search(r"(?m)^\s*cmd (LC_\w+)$", load)
            if kind is None:
                continue
            if kind[1] in {
                "LC_LOAD_DYLIB",
                "LC_LOAD_WEAK_DYLIB",
                "LC_REEXPORT_DYLIB",
                "LC_LOAD_UPWARD_DYLIB",
                "LC_LAZY_LOAD_DYLIB",
            }:
                name = re.search(r"(?m)^\s*name (.+?) \(offset \d+\)$", load)
                if name is None:
                    raise ValueError(f"{path}: dylib load command has no library name")
                dependencies.append(name[1])
            elif kind[1] == "LC_BUILD_VERSION":
                minimum.extend(re.findall(r"(?m)^\s*minos (\d+)\.(\d+)", load))
            elif kind[1] == "LC_VERSION_MIN_MACOSX":
                minimum.extend(re.findall(r"(?m)^\s*version (\d+)\.(\d+)", load))
        if any(
            not d.startswith(("/usr/lib/", "/System/Library/")) for d in dependencies
        ):
            raise ValueError(f"{path}: non-system runtime dependencies: {dependencies}")
        if any(tuple(map(int, v)) > (13, 0) for v in minimum):
            raise ValueError(f"{path}: minimum OS newer than macOS 13")
    else:
        dependencies = re.findall(r"DLL Name:\s*(\S+)", output)
        allowed = {
            "kernel32.dll",
            "kernelbase.dll",
            "ntdll.dll",
            "msvcrt.dll",
            "ucrtbase.dll",
        }
        if any(
            d.lower() not in allowed and not d.lower().startswith("api-ms-win-")
            for d in dependencies
        ):
            raise ValueError(f"{path}: non-system runtime dependencies: {dependencies}")
    return {"command": command[:-1], "dependencies": dependencies, "inspection": output}


def package(
    manifest: Path,
    qualification: Path,
    output: Path,
    release_tag: str,
    windows_objdump: str = "objdump",
) -> Path:
    """Audit and archive exact verified binaries with their receipt and notices."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", release_tag):
        raise ValueError("release tag must be a portable asset identifier")
    metadata = json.loads(manifest.read_text())
    receipt = json.loads(qualification.read_text())
    pin = digest(manifest)
    if receipt.get("status") != "pass" or receipt.get("manifest_sha256") != pin:
        raise ValueError(
            "passing qualification must refer to these exact manifest bytes"
        )
    artifacts = metadata["artifacts"]
    targets = {a["target"] for a in artifacts}
    if len(targets) != 1 or next(iter(targets)) not in TARGETS:
        raise ValueError("expected exactly one supported native target")
    target = next(iter(targets))
    if sorted(receipt.get("descriptors", [])) != sorted(a["id"] for a in artifacts):
        raise ValueError("verification must cover every model descriptor exactly once")
    if target.endswith("linux") and receipt.get("circulax", {}).get("status") != "pass":
        raise ValueError(
            "Linux artifacts require basic Circulax numerical verification"
        )
    catalog = json.loads((manifest.parent / "catalog.json").read_text())
    BUILDER["verify_pack_convention"](manifest, metadata, catalog)
    if {a["id"] for a in artifacts} != {m["id"] for m in catalog["models"]} or len(
        artifacts
    ) != len(catalog["models"]):
        raise ValueError("archive must contain the complete declared model catalog")
    if metadata["provenance"].get("target_cpu") != "generic":
        raise ValueError("distributed packs require the generic CPU baseline")
    audits = {}
    output.mkdir(parents=True, exist_ok=True)
    version = metadata["version"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", version):
        raise ValueError("pack version must be a portable asset identifier")
    archive_name = f"gpdk-va-models-{version}-{target}.tar.gz"
    archive_path = output / archive_name
    if archive_path.exists():
        raise ValueError(f"preserve existing archive: {archive_path}")
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        stage = Path(temporary) / "pack"
        stage.mkdir()
        for name in (
            "manifest.json",
            "manifest.sha256",
            "catalog.json",
            "quantity-convention.json",
            "legacy/0.0.3-x86_64-linux.json",
            "LICENSE",
            "NOTICE",
            "photonic-NOTICE",
        ):
            destination = stage / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(manifest.parent / name, destination)
        imported = metadata["quantity_imports"][0]["path"]
        (stage / "quantity-imports").mkdir()
        shutil.copy2(manifest.parent / imported, stage / imported)
        for artifact in artifacts:
            relative = artifact["path"]
            if (
                "\\" in relative
                or ":" in relative
                or any(p in {"", ".", ".."} for p in relative.split("/"))
            ):
                raise ValueError("unsafe artifact path")
            source = manifest.parent / relative
            if not source.resolve().is_relative_to(manifest.parent.resolve()):
                raise ValueError("artifact escapes pack directory")
            if (
                artifact["abi"] != BUILDER["OSDI_ABI"]
                or digest(source) != artifact["sha256"]
            ):
                raise ValueError(f"artifact integrity/ABI mismatch: {relative}")
            BUILDER["validate_binary"](source, target)
            audits[artifact["id"]] = audit(source, target, windows_objdump)
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        approval = {
            "schema_version": 1,
            "manifest_sha256": pin,
            "build_identity": pin,
            "artifact_sha256": {a["id"]: a["sha256"] for a in artifacts},
        }
        (stage / "approval.json").write_text(json.dumps(approval, indent=2) + "\n")
        shutil.copy2(qualification, stage / "qualification.json")
        (stage / "runtime-audit.json").write_text(json.dumps(audits, indent=2) + "\n")
        temporary_archive = Path(temporary) / archive_name
        with tarfile.open(temporary_archive, "w:gz") as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    archive.add(path, arcname=path.relative_to(stage).as_posix())
        temporary_archive.rename(archive_path)
    entry = {
        "url": f"https://github.com/gdsfactory/gpdk/releases/download/{release_tag}/{archive_name}",
        "archive_sha256": digest(archive_path),
        "manifest_sha256": pin,
    }
    (output / f"{target}.json").write_text(
        json.dumps({"schema_version": 1, "targets": {target: entry}}, indent=2) + "\n"
    )
    (output / f"{archive_name}.sha256").write_text(
        f"{digest(archive_path)}  {archive_name}\n"
    )
    return archive_path


def main():
    """Package an explicitly selected verified pack without rebuilding it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--qualification", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--windows-objdump", default="objdump")
    args = parser.parse_args()
    print(
        package(
            args.manifest,
            args.qualification,
            args.output,
            args.release_tag,
            args.windows_objdump,
        )
    )


if __name__ == "__main__":
    main()
