"""gflvs LVS rules for the generic PDK (gpdk).

Usage::

    import gflvs
    from gpdk.lvs.rules import DEFAULT_LVS_CONFIG

    library = gflvs.layout_component_to_gdstk_library(component, build_dir)
    ok, extracted, layout_to_netlist, report = gflvs.run_lvs(
        netlist, library, DEFAULT_LVS_CONFIG, topcell=component.name
    )

Keep gdsfactory's ``$$$CONTEXT_INFO$$$`` cell in the library (``layout_component_to_gdstk_library`` does): it
holds each cell's kfactory function name and ports, which the waveguide devices and passthroughs are read from.

What is recognised (gflvs 0.4.1):

* ``nch`` and ``pch``: the 3.3 V MOSFETs (SPICE D G S B), terminals ``Drain``/``Source`` (interchangeable),
  ``Gate`` and ``Bulk`` (the PCell pin names; LVS compares terminal names case-insensitively), parameters ``w``
  (total gate width, ``w_gate * nf``), ``l`` and ``nf``.
* ``pad``: an electrical device, its ``e1``..``e4`` ports being one terminal, as the pad is one polygon on
  ``M3``. A ``pad_array`` is not a device: it places ``pad`` cells, each one extracted as a ``pad``.
* ``coupler`` and ``mmi1x2``: waveguide black boxes, recognised by their kfactory ports. gflvs 0.4 has no PCell
  fit: they carry no parameters and LVS notes ``LVS/parameter_check_skipped`` instead of comparing them.
* Passthrough cells (``PASSTHROUGH_DEVICE_NAMES``): the routing cells of optical and electrical routes and the
  ``rectangle`` metal. gflvs names a cell's class by its ``kfactory:function_name`` (``straight``), so the
  devices that share a prefix (``straight_heater_metal``, ``bend_euler_s``, ``taper_strip_to_ridge``,
  ``rectangle_with_slits``) keep their own class.
* Top-level pins: a box on ``M1_PIN``/``M2_PIN``/``M3_PIN`` named by a label on that metal's layer number.

Scope caveat: every ``straight``/``bend_euler``/``taper``/``taper_electrical``/``wire_corner``/``rectangle`` cell
is a net whatever its layers, so a ``rectangle`` drawn on ``WG`` is a waveguide net element, not a device.

Decisions, from the Elvis corpus (``coupler_test``, ``elec``, ``wire_crossing_yaml(_shorted)``):

* ``pad_array``: no template. It draws no polygon of its own, so it is left to its ``pad`` children and the
  reference netlist lists its pads as ``pad`` devices, not one ``pad_array`` device.
* ``rectangle``: no template. A ``rectangle`` is plain metal on a drawing layer: a net shape the tracer follows,
  not a device (the pad template would otherwise extract it as a ``pad``).
* Routing components: the layout's routing cells (``straight``, ``wire_corner``, ``taper``, ...) are
  passthrough cells. A reference netlist must carry only devices: build it dropping the routing instances the
  way gdsfactoryplus does for Elvis (``check/lvs.py:_routing_component_names``, the cell names of the
  ``purpose == "routing"`` instances of the layout) and the schematic ``rectangle`` instances.
"""

from __future__ import annotations

import numpy as np
import shapely
from gflvs import (
    LVS_EQUIVALENT_TERMINALS_PROPERTY,
    ElectricalConnectivityPolicies,
    ElectricalDeviceExtractionConfig,
    LayerPurpose,
    LvsConfig,
    NetlistTracerConfig,
    PdkLayer,
    WaveguideConnectivityPolicies,
    passthrough_template_from_name,
    port_template_from_names,
)
from gflvs.geometry import geometry_computed_layer_leaf_layers
from gfschema import (
    ComputedLayer,
    DeviceParameterTemplate,
    DeviceTemplate,
    DeviceTerminalTemplate,
    DeviceTerminalType,
    LayerGds,
    LayerOffsetOperation,
    LayerRef,
)

from gpdk.tech import LAYER

LayerKey = tuple[int, int]
Region = LayerRef | ComputedLayer
PIN = DeviceTerminalType.DEVICE_TERMINAL_TYPE_PIN


def key(layer: LAYER) -> LayerKey:
    """(layer, datatype) of a gpdk LAYER member."""
    return (layer.layer, layer.datatype)


def ref(layer: LAYER) -> LayerRef:
    """LayerRef of a gpdk LAYER member."""
    return LayerRef(layer=LayerGds(layer=layer.layer, datatype=layer.datatype))


def computed(region: Region) -> ComputedLayer:
    """A bare LayerRef wrapped as a ComputedLayer."""
    return (
        region
        if isinstance(region, ComputedLayer)
        else ComputedLayer(layer_ref_left=region)
    )


def grow(region: Region, distance: float) -> ComputedLayer:
    """Isotropic sizing by *distance* µm: confines a region to one device's neighbourhood."""
    return ComputedLayer(
        computed_layer_left=computed(region),
        offset_op=LayerOffsetOperation(offset_x=distance, offset_y=distance),
    )


def on(anchor: Region, region: Region) -> ComputedLayer:
    """*region*'s geometry keyed on the *anchor* layer, so the terminal binds to routes on that layer."""
    return computed((anchor & region) | region)


def pin(name: str, region: Region, landing: str = "") -> DeviceTerminalTemplate:
    """Electrical terminal template; *landing* names the PEX layer its contacts land on (gpdk/pex/rules.py)."""
    return DeviceTerminalTemplate(
        terminal_name=name,
        terminal_type=PIN,
        computed_layer=computed(region),
        contact_landing_layer=landing,
    )


def par(name: str, region: Region, extractor: str) -> DeviceParameterTemplate:
    """Parameter template; *extractor* is a gflvs built-in or a PARAMETER_EXTRACTORS entry."""
    return DeviceParameterTemplate(
        name=name, computed_layer=computed(region), properties={"extractor": extractor}
    )


def sum_y_size(polygons: list[shapely.Polygon], dbu: float) -> float:
    """Summed y extent (µm) of the polygons: the total gate width w_gate * nf (fingers run along y)."""
    bounds = shapely.bounds(polygons)
    return float(np.sum(bounds[:, 3] - bounds[:, 1]) * dbu) if polygons else np.nan


# ── Electrical layers ───────────────────────────────────────────────
active, poly, contact, metal1 = map(
    ref, (LAYER.ACTIVE, LAYER.POLY, LAYER.VIAC, LAYER.M1)
)
n_implant, p_implant, nwell = map(ref, (LAYER.NPP, LAYER.PPP, LAYER.NWELL))
M3 = key(LAYER.M3)
WG = key(LAYER.WG)

# contact and vias up to the pad metal; active and poly stay untraced or they short S/D
LAYER_CONNECTIVITY: dict[LayerKey, list[LayerKey]] = {}
for first, second in (
    (LAYER.VIAC, LAYER.M1),
    (LAYER.M1, LAYER.VIA1),
    (LAYER.VIA1, LAYER.M2),
    (LAYER.M2, LAYER.VIA2),
    (LAYER.VIA2, LAYER.M3),
):
    LAYER_CONNECTIVITY.setdefault(key(first), []).append(key(second))
    LAYER_CONNECTIVITY.setdefault(key(second), []).append(key(first))

# a box on a metal's pin layer, named by a label on any datatype of its number, is a top-level pin on that metal
PIN_LAYERS: tuple[PdkLayer, ...] = tuple(
    PdkLayer(*key(layer), LayerPurpose.PIN)
    for layer in (LAYER.M1_PIN, LAYER.M2_PIN, LAYER.M3_PIN)
)

# ── MOSFETs ─────────────────────────────────────────────────────────
# Grow distances (µm). ponytail: tuned on the nch/pch PCells and the inverter tutorial; re-measure if they change
SD_REACH = 2.0  # gate → its S/D active
GATE_REACH = (
    1.0  # gate → its contacted poly pad (the tutorial's input contact sits 0.43 away)
)
TAP_REACH = 3.0  # gate → the bulk tap active
# gate → a separate bulk tap, for the glue: the tutorial's taps butt the transistor implant, 0.23 + 0.16 = 0.39
# beyond the channel (implant beyond active, tap implant enclosure of its active)
BULK_TAP_GLUE_REACH = 0.4


def mos(name: str, implant: LayerRef, tap_implant: LayerRef) -> DeviceTemplate:
    """MOSFET (SPICE D G S B): w = w_gate * nf; Drain/Source alternate along the fingers, left to right."""
    # an nch's gate, S/D and tap lie outside the n-well, a pch's inside: a compact layout never lets one
    # transistor take the other's diffusion
    is_nch = name == "nch"

    def in_well(region: Region) -> ComputedLayer:
        return computed(region - nwell if is_nch else region & nwell)

    gate = in_well((poly & active) & implant)
    source_drain = ((active & in_well(implant)) & grow(gate, SD_REACH)) - poly
    tap = (active & in_well(tap_implant)) & grow(gate, TAP_REACH)
    source_drain_landing, tap_landing = ("NPP", "PPP") if is_nch else ("PPP", "NPP")
    return DeviceTemplate(
        device_name=name,
        device_terminal_template=[
            pin("Drain/Source", on(metal1, source_drain), source_drain_landing),
            # contacted metal1 gate pads only: metal1 merely crossing poly must not join Gate
            pin("Gate", ((metal1 & contact) & poly) & grow(gate, GATE_REACH), "POLY"),
            pin("Bulk", on(metal1, tap), tap_landing),
        ],
        device_parameter_template=[
            # "length": the gap between neighbouring Drain/Source actives, i.e. the poly over the channel
            par("l", poly & grow(gate, GATE_REACH), "length"),
            par("w", gate, "sum_y_size"),
            par("nf", gate, "count"),
            # glue: reaches a separate tap, so Bulk joins the device (gflvs groups regions by bbox overlap)
            # TODO(gflvs#133): bbox grouping also merges same-type FETs whose gates are within
            # 2 * BULK_TAP_GLUE_REACH; drop the glue once grouping selects by interaction.
            par("glue", grow(gate, BULK_TAP_GLUE_REACH), "count"),
        ],
        # S/D are symmetric: LVS may swap them
        properties={LVS_EQUIVALENT_TERMINALS_PROPERTY: "Drain,Source"},
    )


MOSFET_TEMPLATES = [mos("nch", n_implant, p_implant), mos("pch", p_implant, n_implant)]
PARAMETER_EXTRACTORS = {
    (template.device_name, "w"): sum_y_size for template in MOSFET_TEMPLATES
}

# ── Photonic and pad devices ────────────────────────────────────────
# kfactory function names of the routing cells and the rectangle metal
PASSTHROUGH_DEVICE_NAMES: tuple[str, ...] = (
    "straight",
    "bend_euler",
    "taper",
    "taper_electrical",
    "wire_corner",
    "rectangle",
)

PAD_TEMPLATE = DeviceTemplate(
    device_name="pad",
    device_terminal_template=[pin("e1", ref(LAYER.M3))],
    # the pad ports e1..e4 are the one M3 polygon
    properties={LVS_EQUIVALENT_TERMINALS_PROPERTY: "e1,e2,e3,e4"},
)
COUPLER_TEMPLATE = port_template_from_names("coupler", "o1", "o2", "o3", "o4")
MMI1X2_TEMPLATE = port_template_from_names("mmi1x2", "o1", "o2", "o3")

DEVICE_TEMPLATES: tuple[DeviceTemplate, ...] = (
    *MOSFET_TEMPLATES,
    PAD_TEMPLATE,
    COUPLER_TEMPLATE,
    MMI1X2_TEMPLATE,
    *map(passthrough_template_from_name, PASSTHROUGH_DEVICE_NAMES),
)


def build_lvs_config() -> LvsConfig:
    """Build the gpdk LvsConfig."""
    # every layer the electrical templates read, implants and well included
    extraction_layers = frozenset(
        layer
        for template in DEVICE_TEMPLATES
        for region in (
            *template.device_terminal_template,
            *template.device_parameter_template,
        )
        if region.HasField("computed_layer")
        for layer in geometry_computed_layer_leaf_layers(region.computed_layer)
    )
    return LvsConfig(
        device_templates=DEVICE_TEMPLATES,
        netlist_tracer_config=NetlistTracerConfig(
            layer_connectivity=LAYER_CONNECTIVITY
        ),
        electrical_connectivity_policies=ElectricalConnectivityPolicies(
            galvanic_layers=frozenset(LAYER_CONNECTIVITY),
            layer_connectivity=LAYER_CONNECTIVITY,
            pin_layers=PIN_LAYERS,
        ),
        waveguide_connectivity_policies=WaveguideConnectivityPolicies(
            waveguide_layers=frozenset({WG})
        ),
        electrical_device_extraction_config=ElectricalDeviceExtractionConfig(
            galvanic_drawing_layers=extraction_layers,
            parameter_extractors=PARAMETER_EXTRACTORS,
        ),
    )


DEFAULT_LVS_CONFIG = build_lvs_config()
