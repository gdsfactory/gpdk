"""Consistency checks for the gfpex default PEX rules of gpdk."""

from __future__ import annotations

import gfpex
import gfschema

from gpdk.layer_map import LAYER
from gpdk.pex.rules import DEFAULT_PEX_RULES_CONFIG as CFG


def _names() -> set[str]:
    """Drawn layer names plus the LVS computed names gpdk uses for stack layers and contacts."""
    return {layer.name for layer in CFG.layers} | {
        computed.name for computed in CFG.computed_layers
    }


def _contacts():
    return gfpex.techfile_get_stack_contacts(CFG)


def test_round_trip(tmp_path) -> None:
    """The config is a gfschema.Technology and survives a JSON round trip."""
    assert isinstance(CFG, gfschema.Technology)
    path = tmp_path / "gpdk_pex.json"
    gfpex.techfile_save_json(CFG, path)
    assert gfpex.techfile_load_json(path) == CFG


def test_names_resolve() -> None:
    """Every stack, contact and parasitic-table name is a drawn or LVS computed layer."""
    names = _names()
    used = [
        s.name
        for s in CFG.process_stack.layers
        if s.HasField("metal_layer") or s.HasField("diffusion_layer")
    ]
    for contact in _contacts():
        used += [contact.name, contact.layer_below, contact.metal_above]
    resistance = CFG.process_parasitics.resistance
    capacitance = CFG.process_parasitics.capacitance
    used += [r.layer_name for r in resistance.layers]
    used += [
        n
        for r in resistance.contacts
        for n in (r.contact_name, r.device_layer_name, r.layer_above)
    ]
    used += [r.via_name for r in resistance.vias]
    used += [c.layer_name for c in [*capacitance.substrates, *capacitance.sidewalls]]
    used += [
        n for c in capacitance.overlaps for n in (c.top_layer_name, c.bottom_layer_name)
    ]
    used += [
        n for c in capacitance.sideoverlaps for n in (c.in_layer_name, c.out_layer_name)
    ]
    assert set(used) - names == set()


def test_gds_pairs_match_layer() -> None:
    """Drawn GDS pairs equal gpdk LAYER."""
    for layer in CFG.layers:
        pair = layer.drawing_gds_pair
        assert (pair.layer, pair.datatype) == tuple(getattr(LAYER, layer.name)), (
            layer.name
        )


def test_metal_z_increases() -> None:
    """Metal z increases with stack order."""
    metals = [
        s.metal_layer for s in CFG.process_stack.layers if s.HasField("metal_layer")
    ]
    z = [m.z for m in metals]
    assert len(z) > 1
    assert z == sorted(z)
    # M1 and HEATER share a level by design; any metals on different levels must not overlap.
    for below, above in zip(metals, metals[1:]):
        if above.z != below.z:
            assert below.z + below.thickness <= above.z


def test_z_lookup_has_contacts() -> None:
    """The z lookup covers every contact."""
    lookup = gfpex.techfile_build_layer_z_lookup(CFG)
    names = {c.name for c in _contacts()}
    assert names
    assert names <= lookup.keys()


# gf180mcu DEFAULT_PEX_RULES_CONFIG numbers (gdsfactory/gf180mcu gf180mcu/pex/rules.py, `_build_parasitics`,
# branch dev/gfpex-fitted-capacitance), keyed by the gpdk layer each one applies to.
GF180_SHEET_RESISTANCE = {"POLY": 7300, "M1": 90, "M2": 90, "M3": 90}  # mΩ/sq
GF180_CONTACT_RESISTANCE = {"NPP": 6300, "PPP": 5200, "POLY": 5900}  # mΩ/cut
GF180_VIA_RESISTANCE = {"VIA1": 4500, "VIA2": 4500}  # mΩ/cut
GF180_SUBSTRATE_CAPACITANCE = {  # aF/µm², aF/µm
    "POLY": (110.67, 50.72),
    "M1": (29.304, 39.431),
    "M2": (15.016, 33.298),
    "M3": (10.094, 30.021),
}
GF180_OVERLAP_CAPACITANCE = {  # aF/µm², (top, bottom); NPP and PPP are gf180's COMP
    **{
        (metal, diffusion): value
        for metal, value in (("M1", 30.502), ("M2", 17.305), ("M3", 11.079))
        for diffusion in ("NPP", "PPP")
    },
    ("M1", "POLY"): 51.434,
    ("M2", "POLY"): 19.263,
    ("M2", "M1"): 59.027,
    ("M3", "POLY"): 11.85,
    ("M3", "M1"): 20.238,
    ("M3", "M2"): 59.027,
}
GF180_SIDEWALL_CAPACITANCE = {  # aF/µm, offset µm
    "POLY": (11.098, -0.082),
    "M1": (40.512, -0.053),
    "M2": (46.736, 0.289),
    "M3": (70.675, 0.534),
}
GF180_SIDEOVERLAP_CAPACITANCE = {  # aF/µm, (in, out)
    **{
        (metal, diffusion): value
        for metal, value in (("M1", 43.406), ("M2", 35.189), ("M3", 31.40))
        for diffusion in ("NPP", "PPP")
    },
    ("M1", "POLY"): 46.700,
    ("POLY", "M1"): 17.946,
    ("M2", "POLY"): 36.169,
    ("POLY", "M2"): 8.706,
    ("M2", "M1"): 47.566,
    ("M1", "M2"): 32.048,
    ("M3", "POLY"): 31.927,
    ("POLY", "M3"): 5.895,
    ("M3", "M1"): 36.609,
    ("M1", "M3"): 18.135,
    ("M3", "M2"): 49.011,
    ("M2", "M3"): 36.626,
}
GF180_FITTING_FACTORS = {  # FasterCap-fitted capacitance factors
    "sidewall_scaling_factor": 0.973231,
    "sidewall_fringing_exponent": 1.06386,
    "fringe_shielding_factor": 3.19661,
    "substrate_fringe_shielding_factor": 3.91908,
    "sidewall_total_factor": 0.998901,
    "sidewall_total_exponent": 0.810027,
    "sidewall_shielded_factor": -4.99999,
    "sidewall_shielded_exponent": 0.950606,
    "sidewall_offset": -0.148786,
    "overlap_total_factor": 1.16331,
    "overlap_total_exponent": 0.932547,
    "overlap_shielded_factor": 4.32467,
    "overlap_shielded_exponent": 0.553485,
    "overlap_offset": 0.00535719,
    "halo_total_factor": 0.254494,
    "halo_total_exponent": 1.41874,
    "halo_shielded_factor": 0.355409,
    "halo_shielded_exponent": 1.32313,
    "halo_offset": 0.757798,
    "halo_length_total_factor": 1.46887,
    "halo_length_total_exponent": 1.18906,
    "halo_length_shielded_factor": 1.47858,
    "halo_length_shielded_exponent": 1.17835,
    "halo_length_offset": -0.0712358,
    "substrate_overlap_total_factor": 0.962786,
    "substrate_overlap_total_exponent": 0.669273,
    "substrate_overlap_shielded_factor": 1.76135,
    "substrate_overlap_shielded_exponent": 0.960142,
    "substrate_overlap_offset": -0.0282792,
    "substrate_halo_total_factor": 0.707352,
    "substrate_halo_total_exponent": 0.766878,
    "substrate_halo_shielded_factor": 0.575025,
    "substrate_halo_shielded_exponent": 0.800372,
    "substrate_halo_offset": -0.0343171,
    "substrate_halo_length_total_factor": 0.857299,
    "substrate_halo_length_total_exponent": 0.947619,
    "substrate_halo_length_shielded_factor": 0.686339,
    "substrate_halo_length_shielded_exponent": 0.963662,
    "substrate_halo_length_offset": -0.0138621,
}


def test_pex_rules_match_gf180() -> None:
    """Resistance and capacitance numbers equal gf180mcu's on the gpdk layers that have a gf180 counterpart."""
    resistance = CFG.process_parasitics.resistance
    capacitance = CFG.process_parasitics.capacitance
    sheet = {r.layer_name: r.resistance for r in resistance.layers}
    contacts = {r.device_layer_name: r.resistance for r in resistance.contacts}
    vias = {r.via_name: r.resistance for r in resistance.vias}
    substrate = {
        c.layer_name: (c.area_capacitance, c.perimeter_capacitance)
        for c in capacitance.substrates
    }
    overlap = {
        (c.top_layer_name, c.bottom_layer_name): c.capacitance
        for c in capacitance.overlaps
    }
    sidewall = {c.layer_name: (c.capacitance, c.offset) for c in capacitance.sidewalls}
    sideoverlap = {
        (c.in_layer_name, c.out_layer_name): c.capacitance
        for c in capacitance.sideoverlaps
    }
    for actual, expected in (
        (sheet, GF180_SHEET_RESISTANCE),
        (contacts, GF180_CONTACT_RESISTANCE),
        (vias, GF180_VIA_RESISTANCE),
        (substrate, GF180_SUBSTRATE_CAPACITANCE),
        (overlap, GF180_OVERLAP_CAPACITANCE),
        (sidewall, GF180_SIDEWALL_CAPACITANCE),
        (sideoverlap, GF180_SIDEOVERLAP_CAPACITANCE),
    ):
        assert {name: actual.get(name) for name in expected} == expected
    factors = capacitance.fitting_factors
    assert {name: getattr(factors, name) for name in GF180_FITTING_FACTORS} == (
        GF180_FITTING_FACTORS
    )
    assert CFG.process_parasitics.side_halo == 8.0


def test_metals_map_their_pins_to_the_metal() -> None:
    """The pins LVS reads on M1_PIN / M2_PIN / M3_PIN belong to those metals."""
    layers = {layer.name: layer for layer in CFG.layers}
    for metal in ("M1", "M2", "M3"):
        pair = layers[metal].pin_gds_pair
        assert (pair.layer, pair.datatype) == tuple(getattr(LAYER, f"{metal}_PIN")), (
            metal
        )
