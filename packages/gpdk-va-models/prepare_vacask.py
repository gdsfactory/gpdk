"""Build a pinned VACASK verifier in the locked Linux verification environment."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    """Fetch only public source and build the simulator without extra parsers."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--openvaf", type=Path, required=True)
    args = parser.parse_args()
    pin = json.loads((ROOT / "vacask.json").read_text())
    source = args.source.resolve()
    source.mkdir(parents=True, exist_ok=False)
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "core.autocrlf", "false"],
        ["git", "fetch", "--depth=1", pin["repository"], pin["commit"]],
        ["git", "checkout", "--detach", "FETCH_HEAD"],
    ):
        subprocess.run(command, cwd=source, check=True)
    actual = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=source, text=True
    ).strip()
    if actual != pin["commit"]:
        raise ValueError("VACASK source commit mismatch")
    patch = ROOT / "verification/vacask-shared-boost.patch"
    if hashlib.sha256(patch.read_bytes()).hexdigest() != pin["build_patch_sha256"]:
        raise ValueError("VACASK build patch checksum mismatch")
    subprocess.run(["git", "apply", str(patch)], cwd=source, check=True)
    prefix = Path(os.environ["CONDA_PREFIX"])
    build = source / "build"
    command = [
        "cmake",
        "-S",
        str(source),
        "-B",
        str(build),
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCADNIP_PARSERS=OFF",
        "-DBoost_USE_STATIC_LIBS=OFF",
        f"-DOPENVAF_COMPILER={args.openvaf.resolve()}",
    ]
    command += [
        f"-D{name}={prefix}"
        for name in ("SuiteSparse_DIR", "TOMLPP_DIR", "Boost_ROOT", "FFTW3_DIR")
    ]
    subprocess.run(command, check=True)
    subprocess.run(
        ["cmake", "--build", str(build), "--target", "vacask", "-j", "2"], check=True
    )
    binary = build / "simulator/vacask"
    (binary.parent / "gpdk-provenance.json").write_text(
        json.dumps(
            {**pin, "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest()},
            indent=2,
        )
        + "\n"
    )
    print(binary)


if __name__ == "__main__":
    main()
