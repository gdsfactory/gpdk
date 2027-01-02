"""Generate fixed-port SAX optical power-wave models and catalog entries.

Run from any directory with ``python packages/gpdk-va-models/generate_sax_models.py``.
The generated sources use optical_waves.vams and the optical nature names from
GPDK PR #63. MMI spectral response follows SAX main commit 4cd9c77; each
wavelength is evaluated independently.
"""

from __future__ import annotations

import json
from pathlib import Path

PACK = Path(__file__).resolve().parent
SOURCES = PACK / "src-python/gpdk_va_models/photonics"
CATALOG = PACK / "catalog.json"
LN10 = "2.302585092994046"
PI = "3.141592653589793"


def spec(n, params, calc, pairs=(), directed=()):
    """Record real parameters, scalar preparation and sparse outgoing rows."""
    rows = [[] for _ in range(n)]
    for a, b, re, im in pairs:
        rows[a].append((b, re, im))
        if a != b:
            rows[b].append((a, re, im))
    for src, dst, re, im in directed:
        rows[dst].append((src, re, im))
    return n, params, calc, rows


def propagation(loss="loss_dB_cm", length="length", dispersive=True):
    """Return the straight or phase-shifter transmission calculations."""
    phase = (
        f"2.0*{PI}*(neff-(wl-wl0)*(ng-neff)/wl0)*{length}/wl"
        if dispersive
        else f"2.0*{PI}*neff*{length}/wl+voltage*{PI}"
    )
    amplitude = (
        f"exp(-{LN10}*1e-4*{loss}*{length}/20.0)"
        if dispersive
        else f"exp(-{LN10}*{loss}*{length}/20.0)"
    )
    return [
        f"gain={amplitude};",
        f"phase={phase};",
        "tr=gain*cos(phase);",
        "ti=gain*sin(phase);",
    ]


straight_params = {
    "wl": 1.55,
    "wl0": 1.55,
    "neff": 2.34,
    "ng": 3.4,
    "length": 10.0,
    "loss_dB_cm": 0.0,
}
coupler_pairs = (
    (0, 2, "0.0", "k"),
    (0, 3, "t", "0.0"),
    (1, 2, "t", "0.0"),
    (1, 3, "0.0", "k"),
)
mmi_pairs = (
    (0, 2, "t", "0.0"),
    (0, 3, "0.0", "k"),
    (1, 2, "0.0", "k"),
    (1, 3, "t", "0.0"),
)
coupler_params = {
    "wl": 1.55,
    "wl0": 1.55,
    "length": 0.0,
    "coupling0": 0.2,
    "dk1": 1.2435,
    "dk2": 5.3022,
    "dn": 0.02,
    "dn1": 0.1169,
    "dn2": 0.4821,
}
mmi_params = {"wl": 1.55, "wl0": 1.55, "fwhm": 0.2, "loss_dB": 0.3}


def mmi_response(center="wl0"):
    """Return SAX's local Gaussian response in inverse wavelength."""
    return [
        f"sigma=(1.0/({center}-fwhm/2.0)-1.0/({center}+fwhm/2.0))"
        "/(2.0*sqrt(2.0*ln(2.0)));",
        f"gain=exp(-pow(1.0/wl-1.0/({center}),2.0)/(2.0*sigma*sigma));",
    ]


MODELS = {
    "straight": spec(2, straight_params, propagation(), [(0, 1, "tr", "ti")]),
    "bend": spec(
        2, {**straight_params, "loss_dB_cm": 0.1}, propagation(), [(0, 1, "tr", "ti")]
    ),
    "attenuator": spec(
        2,
        {"wl": 1.55, "loss": 0.0},
        [f"t=exp(-{LN10}*loss/20.0);"],
        [(0, 1, "t", "0.0")],
    ),
    "phase_shifter": spec(
        2,
        {"wl": 1.55, "neff": 2.34, "voltage": 0.0, "length": 10.0, "loss": 0.0},
        propagation("loss", dispersive=False),
        [(0, 1, "tr", "ti")],
    ),
    "splitter_ideal": spec(
        3,
        {"wl": 1.55, "coupling": 0.5},
        ["k=sqrt(coupling);", "t=sqrt(1.0-coupling);"],
        [(0, 1, "k", "0.0"), (0, 2, "t", "0.0")],
    ),
    "mmi1x2_ideal": spec(
        3,
        {"wl": 1.55},
        [],
        [(0, 1, "0.7071067811865476", "0.0"), (0, 2, "0.7071067811865476", "0.0")],
    ),
    "mmi1x2": spec(
        3,
        mmi_params,
        [
            *mmi_response(),
            f"t=exp(-{LN10}*abs(loss_dB)/20.0)*gain/sqrt(2.0);",
        ],
        [(0, 1, "t", "0.0"), (0, 2, "t", "0.0")],
    ),
    "coupler_ideal": spec(
        4,
        {"wl": 1.55, "coupling": 0.5},
        ["k=sqrt(coupling);", "t=sqrt(1.0-coupling);"],
        coupler_pairs,
    ),
    "mmi2x2_ideal": spec(
        4, {"wl": 1.55}, ["k=0.7071067811865476;", "t=k;"], coupler_pairs
    ),
    "coupler": spec(
        4,
        coupler_params,
        [
            "dwl=wl-wl0;",
            "delta_n=dn+dn1*dwl+0.5*dn2*dwl*dwl;",
            f"angle=coupling0+dk1*dwl+0.5*dk2*dwl*dwl+{PI}*delta_n*length/wl;",
            "t=cos(angle);",
            "k=-sin(angle);",
        ],
        coupler_pairs,
    ),
    "mmi2x2": spec(
        4,
        {
            **mmi_params,
            "shift": 0.0,
            "loss_dB_cross": -1.0,
            "loss_dB_thru": -1.0,
            "splitting_ratio_cross": 0.5,
            "splitting_ratio_thru": 0.5,
        },
        [
            "cross_loss=(loss_dB_cross>=0.0) ? loss_dB_cross : loss_dB;",
            "thru_loss=(loss_dB_thru>=0.0) ? loss_dB_thru : loss_dB;",
            *mmi_response(),
            f"t=exp(-{LN10}*abs(thru_loss)/20.0)*gain*sqrt(splitting_ratio_thru);",
            "sigma=(1.0/(wl0+shift-fwhm/2.0)-1.0/(wl0+shift+fwhm/2.0))"
            "/(2.0*sqrt(2.0*ln(2.0)));",
            "gain=exp(-pow(1.0/wl-1.0/(wl0+shift),2.0)/(2.0*sigma*sigma));",
            f"k=exp(-{LN10}*abs(cross_loss)/20.0)*gain*sqrt(splitting_ratio_cross);",
        ],
        mmi_pairs,
    ),
    "crossing_ideal": spec(
        4, {"wl": 1.55}, [], [(0, 2, "1.0", "0.0"), (1, 3, "1.0", "0.0")]
    ),
    "grating_coupler": spec(
        2,
        {
            "wl": 1.55,
            "wl0": 1.55,
            "loss": 0.0,
            "reflection": 0.0,
            "reflection_fiber": 0.0,
            "bandwidth": 0.04,
        },
        [
            "sigma=bandwidth/(2.0*sqrt(2.0*ln(2.0)));",
            f"t=exp(-{LN10}*loss/20.0)*exp(-(wl-wl0)*(wl-wl0)/(4.0*sigma*sigma));",
        ],
        [
            (0, 0, "reflection", "0.0"),
            (0, 1, "t", "0.0"),
            (1, 1, "reflection_fiber", "0.0"),
        ],
    ),
    "isolator": spec(
        2,
        {"wl": 1.55, "insertion_loss_dB": 0.0, "isolation_dB": 40.0},
        [
            f"forward=exp(-{LN10}*insertion_loss_dB/20.0);",
            f"backward=exp(-{LN10}*isolation_dB/20.0);",
        ],
        directed=[(0, 1, "forward", "0.0"), (1, 0, "backward", "0.0")],
    ),
    "circulator": spec(
        3,
        {"wl": 1.55, "insertion_loss_dB": 0.0, "isolation_dB": 40.0},
        [
            f"forward=exp(-{LN10}*insertion_loss_dB/20.0);",
            f"backward=exp(-{LN10}*isolation_dB/20.0);",
        ],
        directed=[
            (0, 1, "forward", "0.0"),
            (1, 2, "forward", "0.0"),
            (2, 0, "forward", "0.0"),
            (1, 0, "backward", "0.0"),
            (2, 1, "backward", "0.0"),
            (0, 2, "backward", "0.0"),
        ],
    ),
    "reflector": spec(
        2,
        {"wl": 1.55, "reflection": 0.5, "loss_dB": 0.0},
        [
            f"gain=exp(-{LN10}*loss_dB/20.0);",
            "r=sqrt(reflection)*gain;",
            "t=sqrt(1.0-reflection)*gain;",
        ],
        [(0, 0, "r", "0.0"), (0, 1, "t", "0.0"), (1, 1, "r", "0.0")],
    ),
    "mirror": spec(
        2,
        {"wl": 1.55, "reflection": 1.0, "loss_dB": 0.0},
        [
            f"gain=exp(-{LN10}*loss_dB/20.0);",
            "r=sqrt(reflection)*gain;",
            "t=sqrt(1.0-reflection)*gain;",
        ],
        [(0, 0, "r", "0.0"), (0, 1, "t", "0.0"), (1, 1, "r", "0.0")],
    ),
    "terminator": spec(
        1,
        {"wl": 1.55, "reflection": 0.0},
        ["r=sqrt(reflection);"],
        [(0, 0, "r", "0.0")],
    ),
    "ideal_probe": spec(
        4,
        {"wl": 1.55},
        [],
        [(0, 1, "1.0", "0.0"), (0, 2, "1.0", "0.0"), (1, 3, "1.0", "0.0")],
    ),
}


def source(name, model):
    """Emit one Verilog-A source using GPDK's power-wave helpers."""
    n, params, calc, rows = model
    pins = ", ".join(f"p{i}_{q}" for i in range(n) for q in ("re", "im"))
    refs = ",".join("`GPDK_OPTICAL_REFERENCE" for _ in range(n))
    lines = [
        "// SPDX-License-Identifier: Apache-2.0",
        f"// SAX {('main 4cd9c77' if name in {'mmi1x2', 'mmi2x2'} else '0.18.2')} {name} power-wave port; see NOTICE and LICENSE.",
        "// S[outgoing, incoming] uses SAX optical port order unless noted.",
        '`include "optical_waves.vams"',
        f"module cl_sax_{name}({pins});",
        f"    inout {pins};",
        f"    optical {pins};",
        f"    optical_amplitude [1:0] {', '.join(f'a{i}' for i in range(n))};",
        f'    (* type="instance" *) parameter real port_references[0:{n - 1}] = \'{{{refs}}};',
    ]
    for key, value in params.items():
        lines.append(f'    (* type="instance" *) parameter real {key}={value};')
    variables = [
        "t",
        "k",
        "r",
        "gain",
        "phase",
        "tr",
        "ti",
        "sigma",
        "dwl",
        "delta_n",
        "angle",
        "forward",
        "backward",
        "cross_loss",
        "thru_loss",
    ]
    lines.append("    real " + ", ".join(variables) + ";")
    for i in range(n):
        lines.append(f"    real ar{i}, ai{i}, br{i}, bi{i};")
    lines.extend(['    `include "optical_math.vams"', "    analog begin"])
    for i in range(n):
        lines.append(f"        `READ_WAVE(ar{i},ai{i},a{i})")
    for step in calc:
        lines.append(f"        {step}")
    for dst, terms in enumerate(rows):
        if terms:
            lines.append(f"        `SROWN(br{dst},bi{dst},")
            for src, re, im in terms:
                lines.append(
                    f"            `SROW_TERM(br{dst},bi{dst},{re},{im},ar{src},ai{src})"
                )
            lines.append("        )")
        else:
            lines.extend([f"        br{dst}=0.0;", f"        bi{dst}=0.0;"])
        lines.append(
            f"        `WAVE_QUAD(p{dst}_re,a{dst}[0],br{dst},port_references[{dst}])"
        )
        lines.append(
            f"        `WAVE_QUAD(p{dst}_im,a{dst}[1],bi{dst},port_references[{dst}])"
        )
    lines.extend(["    end", "endmodule", ""])
    return "\n".join(lines)


def catalog_entry(name, model, template):
    """Describe one generated source for the ordinary model pack."""
    n, params, _, _ = model

    def unit(key):
        """Return the physical unit for one SAX parameter."""
        if key in {"wl", "wl0", "length", "fwhm", "shift", "bandwidth"}:
            return "um"
        if key == "loss_dB_cm":
            return "dB/cm"
        if key == "loss" and name == "phase_shifter":
            return "dB/um"
        if "loss" in key:
            return "dB"
        if key == "voltage":
            return "V"
        if key in {"dk1", "dn1"}:
            return "1/um"
        if key in {"dk2", "dn2"}:
            return "1/um^2"
        return "1"

    sax_version = "SAX main 4cd9c77" if name in {"mmi1x2", "mmi2x2"} else "SAX 0.18.2"
    contract = (
        f"{sax_version} fixed-port optical law at one wavelength; wl/wl0 and "
        "geometric lengths are in um. Parameters and scattering coefficients "
        "are real or split into real/imaginary quadratures. "
        "port_references is one positive real array in Ohm."
    )
    if name in {"mmi1x2", "mmi2x2"}:
        contract += (
            " MMI response follows SAX main 4cd9c77; wavelengths are independent."
        )
    if name == "mmi2x2":
        contract += (
            " loss_dB_cross and loss_dB_thru default to -1, which uses loss_dB;"
            " nonnegative values, including zero, override it."
        )
    entry = {
        "id": f"sax_{name}",
        "descriptor": f"cl_sax_{name}",
        "source": f"photonics/sax_{name}.va",
        "domain": "photonics",
        "ports": [f"p{i}_{q}" for i in range(n) for q in ("re", "im")],
        "parameters": {**params, "port_references": [1.0] * n},
        "parameter_contract": contract,
        "parameter_units": {
            **{key: unit(key) for key in params},
            "port_references": "Ohm",
        },
        "canonical_contract": {},
        "pure_recomputing_eval": False,
        "delay": False,
        "storage": False,
        "absolute_time": False,
        "provenance": (
            "Port of SAX main 4cd9c77 Apache-2.0 MMI law; see NOTICE."
            if name in {"mmi1x2", "mmi2x2"}
            else "Port of SAX 0.18.2 Apache-2.0 optical base law; see NOTICE."
        ),
        "reference_parameter_names": {},
        "origin": (
            "sax_main_4cd9c77_power_wave_port"
            if name in {"mmi1x2", "mmi2x2"}
            else "sax_0_18_2_power_wave_port"
        ),
        "parameter_domains": {
            **{
                key: (
                    "positive"
                    if key in {"wl", "wl0", "fwhm", "bandwidth"}
                    else "unit interval"
                    if key
                    in {
                        "coupling",
                        "reflection",
                        "splitting_ratio_cross",
                        "splitting_ratio_thru",
                    }
                    else "finite"
                )
                for key in params
            },
            "port_references": "positive elements",
        },
        "optical_port_references": [f"port_references[{i}]" for i in range(n)],
        "optical_coordinate_convention": template["optical_coordinate_convention"],
    }
    if name == "ideal_probe":
        entry["parameter_contract"] += (
            " Ports p0,p1,p2,p3 map to in,out,tap_fwd,tap_bwd."
        )
    return entry


def main():
    """Refresh generated sources and matching catalog entries."""
    catalog = json.loads(CATALOG.read_text())
    template = next(m for m in catalog["models"] if m["id"] == "attenuator")
    catalog["models"] = [m for m in catalog["models"] if not m["id"].startswith("sax_")]
    for name, model in MODELS.items():
        (SOURCES / f"sax_{name}.va").write_text(source(name, model), newline="\n")
        catalog["models"].append(catalog_entry(name, model, template))
    catalog["version"] = "0.3.0"
    CATALOG.write_text(json.dumps(catalog, indent=2) + "\n", newline="\n")


if __name__ == "__main__":
    main()
