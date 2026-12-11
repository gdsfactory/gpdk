"""Package exact qualified artifacts; never compile models during installation."""

import hashlib
import json
import os
import runpy
import shutil
import tomllib
from pathlib import Path, PurePosixPath

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_py import build_py
from setuptools.command.editable_wheel import editable_wheel

ROOT = Path(__file__).resolve().parent
BUILD = ROOT.parents[1] / "build/gpdk-va-models"
BUILD.mkdir(parents=True, exist_ok=True)
validate_binary = runpy.run_path(str(ROOT / "build.py"))["validate_binary"]
PLATFORMS = {
    "x86_64-linux": "manylinux_2_34_x86_64",
    "aarch64-macos": "macosx_13_0_arm64",
    "x86_64-macos": "macosx_13_0_x86_64",
    "x86_64-windows": "win_amd64",
}


def qualified_pack():
    """Check exact qualification, runtime audit, identity and safe artifact paths."""
    selected = os.environ.get("GPDK_VA_MODELS_PACK")
    if not selected:
        raise ValueError(
            "GPDK_VA_MODELS_PACK must select an audited, qualified pack directory. "
            "Install a published gpdk-va-models wheel; source installation does not compile models."
        )
    pack = Path(selected).resolve(strict=True)
    manifest = json.loads((pack / "manifest.json").read_text())
    pin = hashlib.sha256((pack / "manifest.json").read_bytes()).hexdigest()
    receipt = json.loads((pack / "qualification.json").read_text())
    if receipt.get("status") != "pass" or receipt.get("manifest_sha256") != pin:
        raise ValueError("qualification must pass for these exact manifest bytes")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    parent = tomllib.loads((ROOT.parents[1] / "pyproject.toml").read_text())["project"]
    if (
        parent["version"] != project["version"]
        or f"gpdk-va-models=={project['version']}"
        not in parent["optional-dependencies"]["verilog-a"]
    ):
        raise ValueError("GPDK and gpdk-va-models versions/dependency must match")
    source_catalog = json.loads((ROOT / "catalog.json").read_text())
    if (manifest["id"], manifest["version"]) != (
        source_catalog["id"],
        source_catalog["version"],
    ):
        raise ValueError("pack identity/version differs from the GPDK source catalog")
    provenance = manifest["provenance"]
    for name, key in [
        ("catalog.json", "catalog_sha256"),
        ("build.py", "builder_sha256"),
    ]:
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != provenance[key]:
            raise ValueError(f"qualified pack differs from current {name}")
    inputs = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in ROOT.rglob("*")
        if path.is_file() and path.suffix in {".va", ".vams"}
    }
    if inputs != json.loads(provenance["source_include_hashes_json"]):
        raise ValueError("qualified pack differs from current model sources/includes")
    if manifest["provenance"]["target_cpu"] != "generic":
        raise ValueError("distributed models require generic CPU instructions")
    artifacts = manifest["artifacts"]
    targets = {a["target"] for a in artifacts}
    if len(targets) != 1 or not targets <= PLATFORMS.keys():
        raise ValueError("exactly one supported native target is required")
    target = next(iter(targets))
    if sorted(receipt.get("descriptors", [])) != sorted(a["id"] for a in artifacts):
        raise ValueError("verification must cover every model descriptor exactly once")
    if target.endswith("linux") and receipt.get("vacask", {}).get("status") != "pass":
        raise ValueError("Linux wheels require basic VACASK numerical verification")
    catalog = json.loads((pack / "catalog.json").read_text())
    if len(artifacts) != len(catalog["models"]) or {a["id"] for a in artifacts} != {
        m["id"] for m in catalog["models"]
    }:
        raise ValueError("pack must contain the complete catalog")
    audits = json.loads((pack / "runtime-audit.json").read_text())
    if set(audits) != {a["id"] for a in artifacts}:
        raise ValueError("runtime audit must cover every model")
    files = [
        "manifest.json",
        "catalog.json",
        "LICENSE",
        "NOTICE",
        "photonic-NOTICE",
        "qualification.json",
        "runtime-audit.json",
    ]
    for artifact in artifacts:
        name = artifact["path"]
        relative = PurePosixPath(name)
        if (
            relative.is_absolute()
            or "\\" in name
            or ":" in name
            or any(p in {"", ".", ".."} for p in name.split("/"))
        ):
            raise ValueError("unsafe artifact path")
        path = pack / name
        if not path.resolve().is_relative_to(pack):
            raise ValueError("artifact escapes pack directory")
        if (
            artifact["abi"] != "osdi-0.5"
            or hashlib.sha256(path.read_bytes()).hexdigest() != artifact["sha256"]
        ):
            raise ValueError("artifact integrity/ABI mismatch")
        validate_binary(path, target)
        files.append(name)
    return pack, files, pin, PLATFORMS[target]


class ModelBuild(build_py):
    """Stage only qualified runtime files into the wheel build directory."""

    def run(self):
        """Copy the exact qualified files without changing the source tree."""
        if self.editable_mode:
            super().run()
            return
        pack, files, pin, _ = qualified_pack()
        super().run()
        package = Path(self.build_lib) / "gpdk_va_models"
        data = package / "data"
        if data.exists():
            shutil.rmtree(data)
        for name in files:
            destination = data / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pack / name, destination)
        sources = package / "sources"
        if sources.exists():
            shutil.rmtree(sources)
        for path in sorted(ROOT.rglob("*")):
            if path.is_file() and path.suffix in {".va", ".vams"}:
                destination = sources / path.relative_to(ROOT)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, destination)
        (package / "_identity.py").write_text(f'MANIFEST_SHA256 = "{pin}"\n')


class ModelWheel(bdist_wheel):
    """Mark artifact wheels as platform-specific and independent of Python ABI."""

    def finalize_options(self):
        """Select a platform installation layout for native model data."""
        super().finalize_options()
        self.root_is_pure = False

    def get_tag(self):
        """Use the audited model platform independently of Python ABI."""
        if getattr(self.distribution, "gpdk_source_editable", False):
            return "py3", "none", "any"
        return "py3", "none", qualified_pack()[3]


class SourceEditable(editable_wheel):
    """Allow explicit source development without manufacturing runtime artifacts."""

    def finalize_options(self):
        """Mark only the PEP 660 development build as source-only."""
        self.distribution.gpdk_source_editable = True
        super().finalize_options()


setup(
    options={
        "build": {"build_base": str(BUILD)},
        "egg_info": {"egg_base": str(BUILD)},
    },
    cmdclass={
        "build_py": ModelBuild,
        "bdist_wheel": ModelWheel,
        "editable_wheel": SourceEditable,
    },
)
