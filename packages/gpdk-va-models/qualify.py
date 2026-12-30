"""Verify native model descriptors and optional basic Circulax numerical cases."""

import argparse
import json
import math
import runpy
from pathlib import Path

BUILDER = runpy.run_path(str(Path(__file__).with_name("build.py")))


def close(actual, expected, tolerance):
    """Reject non-finite or incorrect results, rather than only process failures."""
    error = abs(actual - expected)
    if not math.isfinite(error) or error > tolerance:
        raise ValueError(f"numerical mismatch: {actual} vs {expected}, error {error}")
    return error


def circulax_checks(manifest, catalog):
    """Verify shipped OSDI 0.5 models through Circulax against analytic cases."""
    from importlib.metadata import version

    import jax

    jax.config.update("jax_enable_x64", True)
    import jax.numpy as jnp
    from circulax import compile_circuit, osdi_component
    from circulax.components.electronic import CurrentSource, VoltageSource

    artifacts = {a["id"]: a for a in json.loads(manifest.read_text())["artifacts"]}
    numerical_models = {"resistor", "diode", "capacitor"}
    models = {
        m["id"]: osdi_component(
            str(manifest.parent / artifacts[m["id"]]["path"]),
            tuple(m["ports"]),
            version="0.5",
            default_params={"$mfactor": 1.0, **m["parameters"]},
        )
        for m in catalog["models"]
        if m["id"] in numerical_models
    }
    models.update(vsource=VoltageSource, isource=CurrentSource, ground=lambda: 0)

    def compile_net(instances, connections):
        return compile_circuit(
            {
                "instances": {**instances, "gnd": {"component": "ground"}},
                "connections": connections,
            },
            models,
            backend="dense",
            is_complex=False,
            g_leak=0.0,
            rtol=1e-9,
            atol=1e-12,
        )

    divider = compile_net(
        {
            "v": {"component": "vsource", "settings": {"V": 2.0}},
            "r1": {"component": "resistor", "settings": {"resistance_ohm": 1000.0}},
            "r2": {"component": "resistor", "settings": {"resistance_ohm": 1000.0}},
        },
        {"gnd,p1": ("v,p2", "r2,n"), "v,p1": "r1,p", "r1,n": "r2,p"},
    )
    divider_error = close(float(divider.dc()[divider.port_map["r2,p"]]), 1.0, 1e-8)
    diode = compile_net(
        {
            "v": {"component": "vsource", "settings": {"V": 0.1}},
            "d": {"component": "diode"},
        },
        {"gnd,p1": ("v,p2", "d,n"), "v,p1": "d,p"},
    )
    diode_error = close(
        -float(diode.dc()[diode.port_map["v,i_src"]]),
        1e-14 * math.expm1(0.1 / 0.02585),
        1e-15,
    )
    rc = compile_net(
        {
            "i": {"component": "isource", "settings": {"I": 0.0}},
            "r": {"component": "resistor", "settings": {"resistance_ohm": 100000.0}},
            "c": {"component": "capacitor"},
        },
        {"gnd,p1": ("i,p1", "r,n", "c,n"), "i,p2": ("r,p", "c,p")},
    )
    frequencies = jnp.logspace(0, 4, 21)
    response = rc.ac_response(freqs=frequencies, sources={"i": 1e-5})
    values = response["solution"][:, rc.port_map["r,p"]]
    ac_error = max(
        close(complex(v), 1 / (1 + 2j * math.pi * float(f) * 1e-3), 1e-6)
        for f, v in zip(frequencies, values, strict=True)
    )
    times = jnp.linspace(0.0, 0.005, 51)
    y0 = rc.dc().at[rc.port_map["r,p"]].set(1.0)
    solution = rc.transient(
        t0=0.0,
        t1=0.005,
        dt0=1e-6,
        y0=y0,
        saveat=times,
        max_steps=10000,
    )
    values = solution.ys[:, rc.port_map["r,p"]]
    if len(values) != len(times):
        raise ValueError("transient did not cover the expected interval")
    transient_error = max(
        close(float(v), math.exp(-float(t) / 1e-3), 0.002)
        for t, v in zip(times, values, strict=True)
    )
    return {
        "status": "pass",
        "versions": {name: version(name) for name in ("circulax", "bosdi", "jax")},
        "osdi_version": BUILDER["OSDI_ABI"],
        "loaded_models": sorted(numerical_models),
        "errors": {
            "divider_dc": divider_error,
            "diode_dc": diode_error,
            "rc_ac": ac_error,
            "rc_transient_decay": transient_error,
        },
    }


def qualify(manifest, evidence, circulax=False):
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
    if any(
        artifact["target"] != BUILDER["native_target"]()
        or artifact["abi"] != BUILDER["OSDI_ABI"]
        for artifact in artifacts
    ):
        raise ValueError("verification requires native OSDI 0.5 artifacts")
    convention = BUILDER["verify_pack_convention"](manifest, metadata, catalog)
    checked = []
    for artifact in artifacts:
        path = manifest.parent / artifact["path"]
        if not path.resolve().is_relative_to(manifest.parent):
            raise ValueError("artifact escapes pack directory")
        if BUILDER["digest"](path) != artifact["sha256"]:
            raise ValueError("artifact checksum mismatch")
        model = models[artifact["id"]]
        BUILDER["validate_binary"](path, artifact["target"])
        BUILDER["validate_artifact"](
            path,
            model["descriptor"],
            len(model["ports"]),
            model.get("optical_port_references"),
            model["id"],
            convention,
        )
        checked.append(artifact["id"])
    receipt = {
        "schema_version": 1,
        "status": "pass",
        "manifest_sha256": BUILDER["digest"](manifest),
        "scope": "Basic producer verification; not full model qualification",
        "descriptors": checked,
        "circulax": {"status": "not_run"},
    }
    if circulax:
        receipt["circulax"] = circulax_checks(manifest, catalog)
    evidence.write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


def main():
    """Verify an explicitly selected pack without downloading simulation tools."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument(
        "--circulax", action="store_true", help="run Circulax OSDI 0.5 numerical checks"
    )
    args = parser.parse_args()
    qualify(args.pack, args.evidence, args.circulax)


if __name__ == "__main__":
    main()
