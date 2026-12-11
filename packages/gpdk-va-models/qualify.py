"""Verify native model descriptors and optional basic VACASK numerical cases."""

import argparse
import json
import math
import runpy
import subprocess
from pathlib import Path

BUILDER = runpy.run_path(str(Path(__file__).with_name("build.py")))


def read_raw(path):
    """Read the real or complex ASCII raw format used by these small fixtures."""
    header, values = path.read_text().split("Values:\n", 1)
    variables = [
        line.split()[1]
        for line in header.split("Variables:\n", 1)[1].splitlines()
        if line.strip()
    ]
    tokens = values.split()
    count = int(header.split("No. Points:", 1)[1].split()[0])
    if len(tokens) != count * (len(variables) + 1):
        raise ValueError("unexpected raw point/variable count")
    result = {name: [] for name in variables}
    for i in range(count):
        offset = i * (len(variables) + 1)
        if int(tokens[offset]) != i:
            raise ValueError("unexpected raw point index")
        for name, value in zip(
            variables, tokens[offset + 1 : offset + 1 + len(variables)], strict=True
        ):
            parts = value.split(",")
            result[name].append(complex(*map(float, parts)))
    if not count or any(
        not math.isfinite(v.real) or not math.isfinite(v.imag)
        for values in result.values()
        for v in values
    ):
        raise ValueError("empty or non-finite simulator result")
    return result


def close(actual, expected, tolerance):
    """Reject incorrect simulator values, rather than only checking process exit."""
    error = abs(actual - expected)
    if error > tolerance:
        raise ValueError(f"numerical mismatch: {actual} vs {expected}, error {error}")
    return error


def vacask_checks(binary, manifest, metadata, work):
    """Load every shipped model, then check DC, AC and transient reference cases."""
    provenance = json.loads(binary.with_name("gpdk-provenance.json").read_text())
    pin = json.loads(Path(__file__).with_name("vacask.json").read_text())
    if any(provenance.get(k) != v for k, v in pin.items()) or provenance.get(
        "binary_sha256"
    ) != BUILDER["digest"](binary):
        raise ValueError("VACASK binary must match the pinned build provenance")
    for name in ("dc.raw", "ac.raw", "tran.raw"):
        (work / name).unlink(missing_ok=True)
    loads = "\n".join(
        f'load "{(manifest.parent / a["path"]).as_posix()}"'
        for a in metadata["artifacts"]
    )
    netlist = f"""GPDK producer verification

ground 0
{loads}
model r cl_resistor
model c cl_capacitor
model d cl_diode
model v vsource
vd (divider_in 0) v dc=2
r1 (divider_in divider_out) r resistance_ohm=1000
r2 (divider_out 0) r resistance_ohm=1000
vdiode (diode_in 0) v dc=0.1
d1 (diode_in 0) d
vs (rc_in 0) v dc=0 mag=1 type="pulse" val0=0 val1=1 delay=0 rise=1p
r3 (rc_in rc_out) r resistance_ohm=100000
c1 (rc_out 0) c
control
  abort always
  options rawfile="ascii" reltol=1e-6 vntol=1e-9 abstol=1e-14
  analysis dc op
  analysis ac ac from=1 to=10k mode="dec" points=5
  analysis tran tran stop=5m step=1u maxstep=10u icmode="op"
endc
"""
    (work / "verify.sim").write_text(netlist)
    command = [str(binary.resolve()), "-n", "1", "-b", "1", "verify.sim"]
    completed = subprocess.run(
        command, cwd=work, text=True, capture_output=True, timeout=120
    )
    (work / "vacask.log").write_text(completed.stdout + completed.stderr)
    completed.check_returncode()
    dc = read_raw(work / "dc.raw")
    divider = close(dc["divider_out"][0], 1, 1e-8)
    diode = close(-dc["vdiode:flow(br)"][0], 1e-14 * math.expm1(0.1 / 0.02585), 1e-15)
    ac = read_raw(work / "ac.raw")
    ac_error = max(
        close(v, 1 / (1 + 2j * math.pi * f.real * 1e-3), 1e-6)
        for f, v in zip(ac["frequency"], ac["rc_out"], strict=True)
    )
    tran = read_raw(work / "tran.raw")
    if len(tran["time"]) < 10 or tran["time"][-1].real < 0.005:
        raise ValueError("transient did not cover the expected interval")
    tran_error = max(
        close(v, 1 - math.exp(-t.real / 1e-3), 0.002)
        for t, v in zip(tran["time"], tran["rc_out"], strict=True)
    )
    return {
        "status": "pass",
        "binary_sha256": BUILDER["digest"](binary),
        "provenance": provenance,
        "errors": {
            "divider_dc": divider,
            "diode_dc": diode,
            "rc_ac": ac_error,
            "rc_transient": tran_error,
        },
    }


def qualify(manifest, evidence, vacask=None):
    """Write a passing receipt only after checking these exact native artifacts."""
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.unlink(missing_ok=True)
    manifest = manifest.resolve(strict=True)
    metadata = json.loads(manifest.read_text())
    catalog = json.loads((manifest.parent / "catalog.json").read_text())
    models = {m["id"]: m for m in catalog["models"]}
    artifacts = metadata["artifacts"]
    if len(artifacts) != len(models) or {a["id"] for a in artifacts} != set(models):
        raise ValueError("verification requires the complete catalog exactly once")
    checked = []
    for artifact in artifacts:
        path = manifest.parent / artifact["path"]
        if not path.resolve().is_relative_to(manifest.parent):
            raise ValueError("artifact escapes pack directory")
        if (
            artifact["target"] != BUILDER["native_target"]()
            or artifact["abi"] != "osdi-0.5"
        ):
            raise ValueError("verification requires native OSDI 0.5 artifacts")
        if BUILDER["digest"](path) != artifact["sha256"]:
            raise ValueError("artifact checksum mismatch")
        model = models[artifact["id"]]
        BUILDER["validate_binary"](path, artifact["target"])
        BUILDER["validate_artifact"](path, model["descriptor"], len(model["ports"]))
        checked.append(artifact["id"])
    receipt = {
        "schema_version": 1,
        "status": "pass",
        "manifest_sha256": BUILDER["digest"](manifest),
        "scope": "Basic producer verification; not full model qualification",
        "descriptors": checked,
        "vacask": {"status": "not_run"},
    }
    if vacask:
        work = evidence.parent / "vacask-check"
        work.mkdir(exist_ok=True)
        receipt["vacask"] = vacask_checks(vacask, manifest, metadata, work)
    evidence.write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


def main():
    """Verify an explicitly selected pack without downloading simulation tools."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--vacask", type=Path)
    args = parser.parse_args()
    qualify(args.pack, args.evidence, args.vacask)


if __name__ == "__main__":
    main()
