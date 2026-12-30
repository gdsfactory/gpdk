"""Standalone target-aware OpenVAF-r pack builder (Python standard library only)."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import platform
import runpy
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent
SOURCES = PACK / "src-python/gpdk_va_models"
OSDI_ABI = "osdi-0.5"
OSDI_DESCRIPTOR_SIZE_64 = 400


class Node(ctypes.Structure):
    """OSDI node metadata for terminal units and residual rows."""

    _fields_ = [(name, ctypes.c_char_p) for name in ("name", "units", "residual_units")]
    _fields_ += [
        (name, ctypes.c_uint32)
        for name in (
            "resist_residual_off",
            "react_residual_off",
            "resist_limit_rhs_off",
            "react_limit_rhs_off",
        )
    ] + [("is_flow", ctypes.c_bool)]


class Parameter(ctypes.Structure):
    """OSDI model parameter metadata."""

    _fields_ = [
        ("names", ctypes.POINTER(ctypes.c_char_p)),
        ("aliases", ctypes.c_uint32),
        ("description", ctypes.c_char_p),
        ("units", ctypes.c_char_p),
        ("flags", ctypes.c_uint32),
        ("length", ctypes.c_uint32),
    ]


# OSDI 0.5 layout of the checksum-pinned GPDK compiler on 64-bit hosts.
class Descriptor(ctypes.Structure):
    """Complete OSDI 0.5 descriptor used by the native pack inspector."""

    _fields_ = (
        [
            ("name", ctypes.c_char_p),
            ("nodes", ctypes.c_uint32),
            ("terminals", ctypes.c_uint32),
            ("node_ptr", ctypes.POINTER(Node)),
            ("jacobian_entries", ctypes.c_uint32),
            ("jacobian_ptr", ctypes.c_void_p),
            ("collapsible", ctypes.c_uint32),
            ("collapsible_ptr", ctypes.c_void_p),
            ("collapsed_offset", ctypes.c_uint32),
            ("noise_ptr", ctypes.c_void_p),
            ("noise_sources", ctypes.c_uint32),
            ("parameters", ctypes.c_uint32),
            ("instance_parameters", ctypes.c_uint32),
            ("opvars", ctypes.c_uint32),
            ("parameter_ptr", ctypes.POINTER(Parameter)),
        ]
        + [
            (name, ctypes.c_uint32)
            for name in (
                "node_mapping_offset",
                "jacobian_ptr_resist_offset",
                "num_states",
                "state_idx_off",
                "bound_step_offset",
                "instance_size",
                "model_size",
            )
        ]
        + [
            (name, ctypes.c_void_p)
            for name in (
                "access",
                "setup_model",
                "setup_instance",
                "eval",
                "load_noise",
                "load_residual_resist",
                "load_residual_react",
                "load_limit_rhs_resist",
                "load_limit_rhs_react",
                "load_spice_rhs_dc",
                "load_spice_rhs_tran",
                "load_jacobian_resist",
                "load_jacobian_react",
                "load_jacobian_tran",
                "given_flag_model",
                "given_flag_instance",
            )
        ]
        + [
            ("num_resistive_jacobian_entries", ctypes.c_uint32),
            ("num_reactive_jacobian_entries", ctypes.c_uint32),
        ]
        + [
            (name, ctypes.c_void_p)
            for name in (
                "write_jacobian_array_resist",
                "write_jacobian_array_react",
            )
        ]
        + [
            ("num_inputs", ctypes.c_uint32),
            ("inputs", ctypes.c_void_p),
            ("load_jacobian_with_offset_resist", ctypes.c_void_p),
            ("load_jacobian_with_offset_react", ctypes.c_void_p),
            ("unknown_nature", ctypes.POINTER(ctypes.c_uint32)),
            ("residual_nature", ctypes.POINTER(ctypes.c_uint32)),
            ("noise_source_type", ctypes.c_void_p),
            ("load_noise_params", ctypes.c_void_p),
            ("module_flags", ctypes.c_uint32),
            ("absdelay_count", ctypes.c_uint32),
            ("absdelays", ctypes.c_void_p),
            ("jacobian_values", ctypes.c_void_p),
            ("accept", ctypes.c_void_p),
            ("transition_count", ctypes.c_uint32),
            ("transitions", ctypes.c_void_p),
            ("discontinuity_offset", ctypes.c_uint32),
        ]
    )


class Nature(ctypes.Structure):
    """OSDI nature identity and attribute indices."""

    _fields_ = [("name", ctypes.c_char_p)] + [
        (name, ctypes.c_uint32)
        for name in ("parent", "ddt", "idt", "attr_start", "num_attr")
    ]


class Discipline(ctypes.Structure):
    """OSDI discipline nature indices and domain."""

    _fields_ = [("name", ctypes.c_char_p)] + [
        (name, ctypes.c_uint32)
        for name in (
            "flow",
            "potential",
            "domain",
            "attr_start",
            "num_flow_attr",
            "num_potential_attr",
            "num_user_attr",
        )
    ]


class Value(ctypes.Union):
    """OSDI attribute value storage."""

    _fields_ = [
        ("string", ctypes.c_char_p),
        ("integer", ctypes.c_int32),
        ("real", ctypes.c_double),
    ]


class Attribute(ctypes.Structure):
    """OSDI nature attribute metadata."""

    _fields_ = [
        ("name", ctypes.c_char_p),
        ("value_type", ctypes.c_uint32),
        ("value", Value),
    ]


def digest(path: Path) -> str:
    """Hash exact artifact or source bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_convention() -> tuple[dict, str]:
    """Require the published descriptor to match both model source packages."""
    path = PACK / "quantity-convention.json"
    data = path.read_bytes()
    python_copy = (
        PACK.parents[1]
        / "packages/gpdk-py-models/src/gpdk_py_models/quantity-convention.json"
    )
    if python_copy.read_bytes() != data:
        raise ValueError("VA and Python quantity conventions differ")
    convention = json.loads(data)
    expected = runpy.run_path(str(PACK / "generate_quantity_convention.py"))["build"]()
    if convention != expected:
        raise ValueError("quantity convention differs from source declarations")
    imported_path = PACK / "quantity-imports/standard-electrical.json"
    imported = json.loads(imported_path.read_text())
    assertion = convention["imports"][0]
    if hashlib.sha256(imported_path.read_bytes()).hexdigest() != assertion[
        "sha256"
    ] or any(
        imported[field] != assertion[field]
        for field in ("owner", "convention", "version")
    ):
        raise ValueError("standard electrical import differs from its pinned source")
    roots = {nature["key"]: nature for nature in imported["natures"]}
    for nature in convention["natures"]:
        if nature["key"] in {"voltage", "current"} and any(
            nature[field] != roots[nature["key"]][field]
            for field in ("name", "identity", "identity_revision", "unit")
        ):
            raise ValueError("GPDK electrical import differs from published roots")
    electrical_role = convention["electrical_terminal_role"]
    local_discipline = next(
        d
        for d in convention["disciplines"]
        if d["key"] == electrical_role["discipline"]
    )
    imported_discipline = next(
        d for d in imported["disciplines"] if d["key"] == electrical_role["discipline"]
    )
    if (
        local_discipline != imported_discipline
        or any(
            electrical_role[field] != local_discipline[key]
            for field, key in (
                ("potential_nature", "potential"),
                ("flow_nature", "flow"),
                ("connection_rule", "connection_rule"),
            )
        )
        or local_discipline["domain"] != "continuous"
    ):
        raise ValueError("GPDK electrical role differs from imported discipline")
    return convention, hashlib.sha256(data).hexdigest()


def verify_pack_convention(manifest: Path, metadata: dict, catalog: dict) -> dict:
    """Check exact source/pack bytes and every model's coordinate keys."""
    convention, sha256 = source_convention()
    entry = metadata["quantity_convention"]
    if (
        entry
        != {
            "path": "quantity-convention.json",
            "sha256": sha256,
            "owner": convention["owner"],
            "convention": convention["convention"],
            "version": convention["version"],
        }
        or (manifest.parent / entry["path"]).read_bytes()
        != (PACK / "quantity-convention.json").read_bytes()
    ):
        raise ValueError("pack quantity convention differs from exact source identity")
    imported = metadata["quantity_imports"]
    if (
        imported
        != [
            {
                "path": "quantity-imports/standard-electrical.json",
                "sha256": convention["imports"][0]["sha256"],
            }
        ]
        or (manifest.parent / imported[0]["path"]).read_bytes()
        != (PACK / imported[0]["path"]).read_bytes()
    ):
        raise ValueError("pack quantity import differs from exact source identity")
    legacy = "legacy/0.0.3-x86_64-linux.json"
    if (manifest.parent / legacy).read_bytes() != (PACK / legacy).read_bytes():
        raise ValueError("pack legacy profile differs from exact source identity")
    keys = {model["id"]: [] for model in catalog["models"]}
    for coordinate in convention["coordinates"]:
        keys[coordinate["model"]].append(coordinate["terminal"])
    bindings = {model["id"]: model for model in metadata["models"]}
    if (
        len(bindings) != len(metadata["models"])
        or set(bindings) != set(keys)
        or any(
            keys[model["id"]] != model["ports"]
            or bindings[model["id"]]["quantity_coordinates"] != model["ports"]
            for model in catalog["models"]
        )
    ):
        raise ValueError("pack quantity coordinate inventory differs from source")
    return convention


def validate_quantity_metadata(
    library: ctypes.CDLL, model: Descriptor, model_id: str, convention: dict
) -> None:
    """Check compiled terminal natures and typed discipline declarations."""
    nature_count = ctypes.c_uint32.in_dll(library, "OSDI_NATURES_LEN").value
    discipline_count = ctypes.c_uint32.in_dll(library, "OSDI_DISCIPLINES_LEN").value
    attribute_count = ctypes.c_uint32.in_dll(library, "OSDI_ATTRIBUTES_LEN").value
    natures = (Nature * nature_count).in_dll(library, "OSDI_NATURES")
    disciplines = (Discipline * discipline_count).in_dll(library, "OSDI_DISCIPLINES")
    attributes = (Attribute * attribute_count).in_dll(library, "OSDI_ATTRIBUTES")
    declared = [
        coordinate
        for coordinate in convention["coordinates"]
        if coordinate["model"] == model_id
    ]
    if (
        model.terminals != len(declared)
        or not model.node_ptr
        or not model.unknown_nature
        or not model.residual_nature
    ):
        raise ValueError(
            f"{model_id}: compiled terminal nature inventory is incomplete"
        )

    def base(index: int) -> Nature:
        seen = set()
        while index != 0xFFFFFFFF:
            if index >= nature_count or index in seen:
                raise ValueError(f"{model_id}: invalid compiled nature inheritance")
            seen.add(index)
            nature = natures[index]
            if nature.parent == 0xFFFFFFFF:
                return nature
            index = nature.parent
        raise ValueError(f"{model_id}: missing compiled base nature")

    declared_natures = {nature["key"]: nature for nature in convention["natures"]}
    for index, coordinate in enumerate(declared):
        node = model.node_ptr[index]
        expected_unknown = declared_natures[coordinate["unknown"]["nature"]]
        expected_row = declared_natures[coordinate["row"]["nature"]]
        actual = (
            node.name.decode(),
            base(model.unknown_nature[index]).name.decode(),
            base(model.residual_nature[index]).name.decode(),
            node.units.decode(),
            node.residual_units.decode(),
        )
        wanted = (
            coordinate["terminal"],
            expected_unknown["name"],
            expected_row["name"],
            expected_unknown["unit"],
            expected_row["unit"],
        )
        if actual != wanted:
            raise ValueError(
                f"{model_id}: compiled terminal {index} differs from convention: {actual} != {wanted}"
            )

    electrical_role = convention["electrical_terminal_role"]
    if any(c["discipline"] == electrical_role["discipline"] for c in declared):
        electrical = [
            discipline
            for discipline in disciplines
            if discipline.name.decode() == electrical_role["discipline"]
        ]
        if len(electrical) != 1 or electrical[0].domain not in (0, 2):
            raise ValueError(f"{model_id}: compiled electrical domain differs")
        for key, index in (
            (electrical_role["potential_nature"], electrical[0].potential),
            (electrical_role["flow_nature"], electrical[0].flow),
        ):
            if base(index).name.decode() != declared_natures[key]["name"]:
                raise ValueError(
                    f"{model_id}: compiled electrical nature {key} differs"
                )
        # The pinned OpenVAF-r builtin electrical discipline exports domain 0
        # (not given). The exact imported descriptor asserts continuous and is
        # bound to this artifact by the manifest; domain 0 grants no identity
        # without that companion declaration.

    role = convention["optical_wave_convention"]
    if any(c["discipline"] == role["discipline"] for c in declared):
        optical = [
            discipline
            for discipline in disciplines
            if discipline.name.decode() == role["discipline"]
        ]
        if len(optical) != 1 or optical[0].domain != 2:
            raise ValueError(
                f"{model_id}: compiled optical discipline must be continuous"
            )
        for key, index in (
            (role["potential_nature"], optical[0].potential),
            (role["flow_nature"], optical[0].flow),
        ):
            nature = base(index)
            declared_nature = declared_natures[key]
            observed = {}
            for attribute in attributes[
                nature.attr_start : nature.attr_start + nature.num_attr
            ]:
                observed[attribute.name.decode()] = (
                    attribute.value.string.decode()
                    if attribute.value_type == 0
                    else attribute.value.real
                    if attribute.value_type == 2
                    else attribute.value.integer
                )
            if nature.name.decode() != declared_nature["name"] or (
                observed.get("units") != declared_nature["unit"]
                or observed.get("access") != declared_nature["access"]
                or observed.get("abstol") != declared_nature["abstol"]
            ):
                raise ValueError(
                    f"{model_id}: compiled optical nature {key} differs from convention"
                )


def validate_artifact(
    path: Path,
    descriptor: str,
    terminals: int,
    optical_references: list[str] | None = None,
    model_id: str | None = None,
    convention: dict | None = None,
) -> None:
    """Inspect trusted compiler output only, after checking the ABI version."""
    library = ctypes.CDLL(str(path.resolve()))
    version = tuple(
        ctypes.c_uint32.in_dll(library, f"OSDI_VERSION_{v}").value
        for v in ("MAJOR", "MINOR")
    )
    if version != (0, 5):
        raise ValueError(f"{path}: OSDI 0.5 required, found {version}")
    size = ctypes.c_uint32.in_dll(library, "OSDI_DESCRIPTOR_SIZE").value
    if (
        ctypes.sizeof(ctypes.c_void_p) != 8
        or size != OSDI_DESCRIPTOR_SIZE_64
        or ctypes.sizeof(Descriptor) != size
    ):
        raise ValueError(f"{path}: incompatible OSDI descriptor layout: {size}")
    if ctypes.c_uint32.in_dll(library, "OSDI_NUM_DESCRIPTORS").value != 1:
        raise ValueError(f"{path}: expected one independently compiled descriptor")

    model = Descriptor.in_dll(library, "OSDI_DESCRIPTORS")
    if model.name.decode() != descriptor or model.terminals != terminals:
        raise ValueError(f"{path}: descriptor or port count mismatch")
    if model_id is None or convention is None:
        if (
            optical_references is not None
            or model_id is not None
            or convention is not None
        ):
            raise ValueError("quantity convention and model ID are required together")
    else:
        validate_quantity_metadata(library, model, model_id, convention)
    if optical_references is None:
        return

    references = [
        model.parameter_ptr[i]
        for i in range(model.parameters)
        if model.parameter_ptr[i].names[0] == b"port_references"
    ]
    if (
        len(references) != 1
        or references[0].length != len(optical_references)
        or references[0].flags & 3 != 0  # OSDI parameter type: real
    ):
        raise ValueError(
            f"{path}: compiled optical reference array differs from catalog"
        )
    if optical_references != [
        f"port_references[{i}]" for i in range(references[0].length)
    ]:
        raise ValueError(f"{path}: optical reference slot order differs from catalog")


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
    convention, convention_sha256 = source_convention()
    coordinate_keys = {model["id"]: [] for model in catalog["models"]}
    for coordinate in convention["coordinates"]:
        coordinate_keys[coordinate["model"]].append(coordinate["terminal"])
    if any(coordinate_keys[m["id"]] != m["ports"] for m in catalog["models"]):
        raise ValueError("quantity convention must cover every catalog terminal")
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
                        *(
                            [
                                "--optical-references",
                                json.dumps(model["optical_port_references"]),
                            ]
                            if "optical_port_references" in model
                            else []
                        ),
                        "--model-id",
                        model["id"],
                        "--quantity-convention",
                        str(PACK / "quantity-convention.json"),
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
                    "abi": OSDI_ABI,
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
                    "quantity_coordinates": coordinate_keys[model["id"]],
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
            "quantity_convention": {
                "path": "quantity-convention.json",
                "sha256": convention_sha256,
                "owner": convention["owner"],
                "convention": convention["convention"],
                "version": convention["version"],
            },
            "quantity_imports": [
                {
                    "path": "quantity-imports/standard-electrical.json",
                    "sha256": convention["imports"][0]["sha256"],
                }
            ],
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
                    f"{OSDI_ABI}, single descriptor, exact descriptor name and terminal count"
                    if target == "native"
                    else "WebAssembly header only; OSDI ABI/descriptor admission requires the browser host"
                ),
                "target": artifact_target,
                "target_cpu": target_cpu if target == "native" else "wasm32",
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
        for name in ["LICENSE", "NOTICE", "catalog.json", "quantity-convention.json"]:
            (stage / name).write_bytes((PACK / name).read_bytes())
        imports_dir = stage / "quantity-imports"
        imports_dir.mkdir()
        (imports_dir / "standard-electrical.json").write_bytes(
            (PACK / "quantity-imports/standard-electrical.json").read_bytes()
        )
        legacy_dir = stage / "legacy"
        legacy_dir.mkdir()
        (legacy_dir / "0.0.3-x86_64-linux.json").write_bytes(
            (PACK / "legacy/0.0.3-x86_64-linux.json").read_bytes()
        )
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
    parser.add_argument("--optical-references", help=argparse.SUPPRESS)
    parser.add_argument("--model-id", help=argparse.SUPPRESS)
    parser.add_argument("--quantity-convention", type=Path, help=argparse.SUPPRESS)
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
        validate_artifact(
            args.inspect,
            args.descriptor,
            args.terminals,
            json.loads(args.optical_references) if args.optical_references else None,
            args.model_id,
            json.loads(args.quantity_convention.read_text())
            if args.quantity_convention
            else None,
        )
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
