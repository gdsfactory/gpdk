"""Standalone target-aware OpenVAF-r pack builder (Python standard library only)."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import platform
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent
SOURCES = PACK / "src-python/gpdk_va_models"


def digest(path: Path) -> str:
    """Hash exact artifact or source bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_artifact(path: Path, descriptor: str, terminals: int) -> None:
    """Inspect trusted compiler output only, after checking the ABI version."""
    library = ctypes.CDLL(str(path.resolve()))
    version = tuple(
        ctypes.c_uint32.in_dll(library, f"OSDI_VERSION_{v}").value
        for v in ("MAJOR", "MINOR")
    )
    if version != (0, 5):
        raise ValueError(f"{path}: OSDI 0.5 required, found {version}")
    if ctypes.c_uint32.in_dll(library, "OSDI_NUM_DESCRIPTORS").value != 1:
        raise ValueError(f"{path}: expected one independently compiled descriptor")

    class Prefix(ctypes.Structure):
        _fields_ = [
            ("name", ctypes.c_char_p),
            ("nodes", ctypes.c_uint32),
            ("terminals", ctypes.c_uint32),
        ]

    model = Prefix.in_dll(library, "OSDI_DESCRIPTORS")
    if model.name.decode() != descriptor or model.terminals != terminals:
        raise ValueError(f"{path}: descriptor or port count mismatch")


def native_target() -> str:
    """Return the runtime loader platform identity."""
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(machine, machine)
    system = {"darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform)
    return f"{arch}-{system}"


def validate_binary(path: Path, target: str) -> None:
    """Reject mislabeled native outputs before executing their callbacks."""
    data = path.read_bytes()
    if target == "x86_64-linux":
        valid = (
            len(data) >= 64
            and data[:6] == b"\x7fELF\x02\x01"
            and struct.unpack_from("<H", data, 18)[0] == 62
        )
    elif target in {"x86_64-macos", "aarch64-macos"}:
        cpu = 0x01000007 if target.startswith("x86_64") else 0x0100000C
        valid = (
            len(data) >= 32
            and data[:4] == b"\xcf\xfa\xed\xfe"
            and struct.unpack_from("<I", data, 4)[0] == cpu
        )
    elif target == "x86_64-windows":
        offset = struct.unpack_from("<I", data, 60)[0] if len(data) >= 64 else 0
        valid = (
            data[:2] == b"MZ"
            and offset >= 64
            and len(data) >= offset + 6
            and data[offset : offset + 4] == b"PE\x00\x00"
            and struct.unpack_from("<H", data, offset + 4)[0] == 0x8664
        )
    else:
        raise ValueError(f"unsupported native pack target: {target}")
    if not valid:
        raise ValueError(f"{path}: binary format/architecture does not match {target}")


def build(
    compiler: Path,
    output: Path,
    *,
    target: str = "native",
    target_cpu: str = "generic",
    wasm_ld: Path | None = None,
    compiler_provenance: str | None = None,
    compiler_runtime_provenance: str | None = None,
) -> Path:
    """Compile and atomically publish a complete source-owned pack."""
    if target not in {"native", "browser"}:
        raise ValueError("target must be native or browser")
    if target == "browser" and wasm_ld is None:
        raise ValueError("browser compilation requires an explicit Emscripten wasm-ld")
    env = os.environ.copy()
    if wasm_ld is not None:
        if not wasm_ld.is_file():
            raise ValueError(f"Emscripten linker does not exist: {wasm_ld}")
        # LLVM selects the linker flavor from argv[0]. Keep the wasm-ld
        # symlink name: resolving it to lld silently loses Wasm dispatch.
        env["OPENVAF_WASM_LD"] = str(wasm_ld.absolute())
    artifact_target = (
        native_target() if target == "native" else "wasm32-unknown-emscripten"
    )
    options = (
        ["--target_cpu", target_cpu]
        if target == "native"
        else ["--target", "wasm32-unknown-emscripten"]
    )
    compiler = compiler.resolve(strict=True)
    if output.exists():
        raise ValueError(
            "output must be a fresh directory; preserve installed/pinned artifacts"
        )
    catalog = json.loads((PACK / "catalog.json").read_text())
    declared = {m["source"] for m in catalog["models"]}
    actual = {s.relative_to(SOURCES).as_posix() for s in SOURCES.glob("*/*.va")}
    if declared != actual:
        raise ValueError("catalog must cover every source exactly")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Failed compilation/validation never publishes a manifest or partial pack.
    with tempfile.TemporaryDirectory(
        prefix=".base-va-", dir=output.parent
    ) as directory:
        stage = Path(directory) / "pack"
        stage.mkdir()
        artifacts, bindings, commands = [], [], []
        compiler_version = subprocess.check_output(
            [str(compiler), "--version"], text=True
        ).strip()
        for model in catalog["models"]:
            relative = Path(model["domain"]) / f"{model['id']}.osdi"
            artifact = stage / relative
            artifact.parent.mkdir(exist_ok=True)
            command = [
                str(compiler),
                *options,
                str(SOURCES / model["source"]),
                "-o",
                str(artifact),
            ]
            result = subprocess.run(
                command, text=True, capture_output=True, check=False, env=env
            )
            (stage / f"{model['id']}.log").write_text(result.stdout + result.stderr)
            if result.returncode:
                raise RuntimeError(f"{model['id']}: {result.stdout}{result.stderr}")
            if target == "native":
                validate_binary(artifact, artifact_target)
                # A child releases CDLL handles before Windows moves the pack directory.
                subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--inspect",
                        str(artifact),
                        "--descriptor",
                        model["descriptor"],
                        "--terminals",
                        str(len(model["ports"])),
                    ],
                    check=True,
                    env=env,
                )
            elif artifact.read_bytes()[:8] != b"\x00asm\x01\x00\x00\x00":
                raise ValueError(f"{artifact}: expected a WebAssembly module")
            artifacts.append(
                {
                    "id": model["id"],
                    "path": relative.as_posix(),
                    "target": artifact_target,
                    "abi": "osdi-0.5",
                    "sha256": digest(artifact),
                }
            )
            bindings.append(
                {
                    "id": model["id"],
                    "artifact": model["id"],
                    "descriptor": model["descriptor"],
                    "pure_recomputing_eval": False,
                    **(
                        {"optical_port_references": model["optical_port_references"]}
                        if "optical_port_references" in model
                        else {}
                    ),
                    **(
                        {"optical_role": model["optical_role"]}
                        if "optical_role" in model
                        else {}
                    ),
                }
            )
            commands.append(
                [str(compiler), *options, model["source"], "-o", relative.as_posix()]
            )
        inputs = {
            s.relative_to(SOURCES).as_posix(): digest(s)
            for s in sorted(SOURCES.rglob("*"))
            if s.is_file() and s.suffix in {".va", ".vams"}
        }
        manifest = {
            "schema_version": 1,
            "id": catalog["id"],
            "version": catalog["version"],
            "artifacts": artifacts,
            "models": bindings,
            "provenance": {
                "compiler": "OpenVAF-r",
                "compiler_version": compiler_version,
                "compiler_provenance": compiler_provenance
                or "explicit selected compiler; no source/package provenance supplied",
                "compiler_sha256": digest(compiler),
                "compiler_runtime_provenance": compiler_runtime_provenance
                or "not supplied",
                "catalog_sha256": digest(PACK / "catalog.json"),
                "builder_sha256": digest(Path(__file__)),
                "source_include_hashes_json": json.dumps(inputs, sort_keys=True),
                "commands_json": json.dumps(commands),
                "standard_includes": "compiler-bundled disciplines.vams; covered by compiler binary hash",
                "validation": (
                    "OSDI 0.5, single descriptor, exact descriptor name and terminal count"
                    if target == "native"
                    else "WebAssembly header only; OSDI ABI/descriptor admission requires the browser host"
                ),
                "target": artifact_target,
                "target_cpu": target_cpu if target == "native" else "wasm32",
                "source_baseline": "PR #89 cbc97b1e5c85daf8415889fe038a418053a8b4ac",
                "purity": "false; no qualification inferred from language or descriptors",
                "host": f"{target}; numerical/BOSDI/parameter AD qualification is separate",
            },
        }
        if target == "browser":
            manifest["provenance"]["wasm_ld"] = env["OPENVAF_WASM_LD"]
            manifest["provenance"]["wasm_ld_sha256"] = digest(wasm_ld)
        path = stage / "manifest.json"
        path.write_text(json.dumps(manifest, indent=2) + "\n")
        (stage / "manifest.sha256").write_text(digest(path) + "\n")
        for name in ["LICENSE", "NOTICE", "catalog.json"]:
            (stage / name).write_bytes((PACK / name).read_bytes())
        (stage / "photonic-NOTICE").write_bytes(
            (SOURCES / "photonics/NOTICE").read_bytes()
        )
        stage.rename(output)
    return output / "manifest.json"


def main() -> None:
    """Build with explicit tools or inspect one newly compiled artifact."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--descriptor", help=argparse.SUPPRESS)
    parser.add_argument("--terminals", type=int, help=argparse.SUPPRESS)
    parser.add_argument(
        "--openvaf",
        type=Path,
        help="explicit trusted OpenVAF-r executable",
    )
    parser.add_argument("--output", type=Path, help="fresh ignored build directory")
    parser.add_argument("--target", choices=["native", "browser"], default="native")
    parser.add_argument("--target-cpu", default="generic")
    parser.add_argument(
        "--wasm-ld", type=Path, help="matching Emscripten wasm-ld for browser artifacts"
    )
    parser.add_argument(
        "--compiler-provenance",
        help="explicit selected compiler source/package identity",
    )
    parser.add_argument(
        "--compiler-runtime-provenance",
        help="selected per-host compiler tool/runtime receipt",
    )
    args = parser.parse_args()
    if args.inspect:
        validate_artifact(args.inspect, args.descriptor, args.terminals)
        return
    if args.openvaf is None or args.output is None:
        parser.error("--openvaf and --output are required")
    output = args.output.resolve()
    if PACK == output or PACK in output.parents:
        parser.error("build outside the source distribution")
    print(
        build(
            args.openvaf,
            output,
            target=args.target,
            target_cpu=args.target_cpu,
            wasm_ld=args.wasm_ld,
            compiler_provenance=args.compiler_provenance,
            compiler_runtime_provenance=args.compiler_runtime_provenance,
        )
    )


if __name__ == "__main__":
    main()
