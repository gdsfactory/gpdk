"""Generate GPDK's source-owned quantity convention for VA and SAX consumers.

Run ``python packages/gpdk-va-models/generate_quantity_convention.py`` after
changing catalog terminals or photonic disciplines. No compiler is needed.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

PACK = Path(__file__).resolve().parent
ROOT = PACK.parents[1]
SOURCES = PACK / "src-python/gpdk_va_models"
OUTPUTS = (
    PACK / "quantity-convention.json",
    ROOT / "packages/gpdk-py-models/src/gpdk_py_models/quantity-convention.json",
)
SCHEMA = "gdsf-circuitsim.quantity-convention/1"
OWNER = "https://github.com/gdsfactory/gpdk"
CONVENTION = f"{OWNER}/quantity-conventions/optical/1"
VERSION = "1.0.0"
STANDARD_OWNER = "https://github.com/doplaydo/gdsf-circuitsim/model-libraries/standard"
STANDARD_CONVENTION = f"{STANDARD_OWNER}/quantity-conventions/electrical/1"
STANDARD_SHA256 = "201b95e42688d584062f6d9614f313cf798f99566bb4e581999f5a5ff8a2f731"


def canonical_bytes(value: dict) -> bytes:
    """Use a deterministic digest form independent of pretty printing."""
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def terminals(source: str, discipline: str) -> set[str]:
    """Read explicit terminal declarations, never infer from names or units."""
    declarations = re.findall(rf"(?m)^\s*{discipline}\s+([^;]+);", source)
    return {
        terminal.strip()
        for declaration in declarations
        for terminal in declaration.split(",")
    }


def build() -> dict:
    """Create the complete terminal mapping from published source declarations."""
    catalog = json.loads((PACK / "catalog.json").read_text())
    coordinates = []
    optical_ports = []
    python_ports = []
    for model in catalog["models"]:
        source = (SOURCES / model["source"]).read_text()
        optical = terminals(source, "optical")
        electrical = terminals(source, "electrical")
        if optical & electrical or not set(model["ports"]) <= optical | electrical:
            raise ValueError(
                f"{model['id']}: terminal discipline inventory differs from source"
            )
        for terminal in model["ports"]:
            discipline = "optical" if terminal in optical else "electrical"
            unknown, row = (
                ("optical_potential", "optical_flow")
                if discipline == "optical"
                else ("voltage", "current")
            )
            coordinates.append(
                {
                    "model": model["id"],
                    "terminal": terminal,
                    "discipline": discipline,
                    "unknown": {"nature": unknown, "member": "potential"},
                    "row": {"nature": row, "member": "flow"},
                    "layout": "real",
                }
            )
        if not optical:
            continue
        pairs = []
        for index in range(len(model["optical_port_references"])):
            real, imaginary = f"p{index}_re", f"p{index}_im"
            if {real, imaginary} - optical:
                raise ValueError(f"{model['id']}: incomplete optical quadrature pair")
            slot = f"port_references[{index}]"
            if model["optical_port_references"][index] != slot:
                raise ValueError(f"{model['id']}: reference slot order differs")
            pairs.append(
                {
                    "model": model["id"],
                    "port": f"p{index}",
                    "real": real,
                    "imaginary": imaginary,
                    "reference_slot": slot,
                }
            )
            if model["id"].startswith("sax_"):
                python_ports.append(
                    {
                        "model": model["id"][4:],
                        "port": (
                            ("in", "out", "tap_fwd", "tap_bwd")[index]
                            if model["id"] == "sax_ideal_probe"
                            else f"o{index + 1}"
                        ),
                        "va_model": model["id"],
                        "va_port": f"p{index}",
                    }
                )
        optical_ports.extend(pairs)

    body = {
        "schema": SCHEMA,
        "owner": OWNER,
        "convention": CONVENTION,
        "version": VERSION,
        "natures": [
            {
                "key": key,
                "name": name,
                "identity": identity,
                "identity_revision": 1,
                "unit": unit,
                **({"access": access, "abstol": abstol} if access else {}),
            }
            for key, name, identity, unit, access, abstol in (
                (
                    "optical_potential",
                    "optical_potential",
                    f"{OWNER}/quantities/optical-potential",
                    "sqrt(W*Ohm)",
                    "OpticalPotential",
                    1e-12,
                ),
                (
                    "optical_flow",
                    "optical_flow",
                    f"{OWNER}/quantities/optical-flow",
                    "sqrt(W/Ohm)",
                    "OpticalFlow",
                    1e-13,
                ),
                (
                    "voltage",
                    "Voltage",
                    f"{STANDARD_OWNER}/quantities/voltage",
                    "V",
                    None,
                    None,
                ),
                (
                    "current",
                    "Current",
                    f"{STANDARD_OWNER}/quantities/current",
                    "A",
                    None,
                    None,
                ),
            )
        ],
        "disciplines": [
            {
                "key": key,
                "name": key,
                "domain": "continuous",
                "potential": potential,
                "flow": flow,
                "connection_rule": "shared_value_summed_contribution",
            }
            for key, potential, flow in (
                ("optical", "optical_potential", "optical_flow"),
                ("electrical", "voltage", "current"),
            )
        ],
        "coordinates": coordinates,
        "imports": [
            {
                "owner": STANDARD_OWNER,
                "convention": STANDARD_CONVENTION,
                "version": "1.0.0",
                "sha256": STANDARD_SHA256,
            }
        ],
        "optical_ports": optical_ports,
        "python_sax_ports": python_ports,
        "electrical_terminal_role": {
            "schema": "gdsf-circuitsim.electrical-terminal-role/1",
            "discipline": "electrical",
            "potential_nature": "voltage",
            "flow_nature": "current",
            "terminal_role": "lumped_potential_flow",
            "potential_reference": "shared_circuit_node_reference",
            "flow_orientation": "positive_into_model",
            "connection_rule": "shared_value_summed_contribution",
        },
        "optical_wave_convention": {
            "schema": "gdsf-circuitsim.optical-wave-role/1",
            "discipline": "optical",
            "potential_nature": "optical_potential",
            "flow_nature": "optical_flow",
            "port_role": "bidirectional_single_mode",
            "quadrature_order": ["real", "imaginary"],
            "orientation": {
                "incident": "toward_model",
                "outgoing": "away_from_model",
            },
            "carrier": {
                "frame": "single_frequency_complex_envelope",
                "matching": "same_carrier_required",
                "binding": "model_or_analysis_context",
            },
            "reference_plane": "named_model_terminal",
            "wave_mapping": "real_reference_power_wave_v1",
            "power_observable": "complex_magnitude_squared_watts",
            "reference": {
                "source": "per_port_parameter",
                "slot_field": "optical_ports[].reference_slot",
                "unit": "Ohm",
                "domain": "finite_positive_real",
                "shared_by_quadratures": True,
                "meaning": "coordinate_normalization_not_modal_impedance",
            },
        },
        "wave_coordinates": {
            "potential": "U_i=sqrt(R_i)*(a_i+b_i)",
            "flow": "J_i=(a_i-b_i)/sqrt(R_i)",
            "quadratures": "independent real and imaginary coordinates",
            "reference_unit": "Ohm",
            "reference_domain": "finite positive real per complex optical port",
            "reference_meaning": "coordinate normalization, not physical modal impedance or S-data renormalization",
            "reference_plane": "at the named model terminal",
        },
    }
    return {
        **body,
        "provenance": {
            "descriptor_sha256": hashlib.sha256(canonical_bytes(body)).hexdigest(),
            "digest_scope": "canonical JSON excluding provenance",
            "source": "packages/gpdk-va-models/catalog.json and declared VA disciplines",
            "release": "source cohort gpdk 0.0.5; artifact release is separately qualified",
            "producer": "gdsfactory/gpdk",
            "compiler": "bound in the artifact manifest",
            "artifacts": [],
        },
    }


def main() -> None:
    """Write byte-identical copies for the two source distributions."""
    data = (json.dumps(build(), indent=2) + "\n").encode()
    for path in OUTPUTS:
        path.write_bytes(data)


if __name__ == "__main__":
    main()
