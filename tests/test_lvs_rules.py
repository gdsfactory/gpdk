"""gflvs LVS rules for gpdk: each corpus layout extracts the expected devices.

The layouts are the Elvis LVS corpus schematics in ``tests/lvs_corpus`` built with gpdk.
"""

from __future__ import annotations

from dataclasses import replace
from functools import cache
from pathlib import Path

import gdsfactory as gf
import gdstk
import gflvs
import oxymorph
import pytest

from gpdk import PDK, cells
from gpdk.lvs.rules import DEFAULT_LVS_CONFIG
from gpdk.tech import LAYER

CORPUS = Path(__file__).parent / "lvs_corpus"
# extracted lengths land on the 1 nm grid (um)
GRID_TOLERANCE = 1e-3


def one_device_reference(
    name: str, instance: str, device: str, parameters: list[tuple[str, float]]
) -> oxymorph.Circuit:
    """A schematic of one ``device`` instance with ``parameters``, its ports unconnected."""
    module = oxymorph.module(name)
    module.add(oxymorph.module_reference(instance, device, parameters=parameters))
    return oxymorph.Circuit(name=name, top_module=name).add(module)


@pytest.fixture(autouse=True)
def activate_pdk() -> None:
    """Activate gpdk: building its cells needs its cross-sections and layers."""
    PDK.activate()


def library_of(component: gf.Component, directory: Path) -> gdstk.Library:
    """*component* written to GDS and read back with gdsfactory's ``$$$CONTEXT_INFO$$$`` cell.

    The context cell holds each cell's kfactory function name and ports: without it a waveguide device has no
    ports, which gflvs reports as ``LVS/device_extraction``.
    """
    return gflvs.layout_component_to_gdstk_library(component, directory)


def extracted_layout(component: gf.Component, directory: Path):
    """The gflvs LayoutToNetlist of *component*'s layout."""
    _, layout_to_netlist, _ = gflvs.layout_to_netlist(
        library_of(component, directory),
        replace(DEFAULT_LVS_CONFIG, topcell=component.name),
    )
    return layout_to_netlist


def extracted_devices(
    component: gf.Component, directory: Path
) -> dict[str, list[dict[str, float]]]:
    """The devices gflvs extracts from *component*'s layout: class name -> one parameter dict per device."""
    devices: dict[str, list[dict[str, float]]] = {}
    for device in extracted_layout(component, directory).devices:
        if device.class_name:  # the top Device (the top cell's pins) has no class
            devices.setdefault(device.class_name, []).append(
                {parameter.name: parameter.value for parameter in device.parameters}
            )
    return devices


@cache
def corpus_component(name: str) -> gf.Component:
    """The gpdk layout of the corpus schematic *name*."""
    PDK.activate()
    return gf.read.from_yaml(CORPUS / f"{name}.pic.yml")


# corpus layout -> extracted device classes and counts. The routes (straight, wire_corner, taper cells) and
# the rectangle are passthrough nets, the pad_array is its pads
CORPUS_DEVICE_COUNTS = [
    ("coupler_test", {"coupler": 1}),
    ("elec", {"pad": 4}),
    ("wire_crossing_yaml", {"pad": 6}),
    ("wire_crossing_yaml_shorted", {"pad": 7}),
]


@pytest.mark.parametrize(("name", "expected_counts"), CORPUS_DEVICE_COUNTS)
def test_corpus_layout_extracts_its_devices(
    name: str, expected_counts: dict[str, int], tmp_path: Path
) -> None:
    """Routes and rectangles are nets, a pad_array is its pads: only devices are extracted."""
    devices = extracted_devices(corpus_component(name), tmp_path)
    assert {
        class_name: len(found) for class_name, found in devices.items()
    } == expected_counts


@pytest.mark.parametrize(
    ("device_cell", "ports", "drawn", "other"),
    [
        (
            lambda: cells.mmi1x2(length_mmi=8.0, width_mmi=3.0),
            ["o1", "o2", "o3"],
            [("length_mmi", 8.0), ("width_mmi", 3.0)],
            [("length_mmi", 12.0), ("width_mmi", 3.0)],
        ),
        (
            lambda: cells.coupler(gap=0.2, length=10.0),
            ["o1", "o2", "o3", "o4"],
            [("gap", 0.2), ("length", 10.0)],
            [("gap", 0.25), ("length", 10.0)],
        ),
    ],
    ids=["mmi1x2", "coupler"],
)
def test_waveguide_devices_are_black_boxes(
    device_cell, ports, drawn, other, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    """Gflvs 0.4 has no waveguide PCell fit: a waveguide device exposes its kfactory ports and no parameters.

    So LVS passes the drawn and another size alike, noting each skipped parameter check.
    """
    top = gf.Component(f"{request.node.callspec.id}_black_box_top")
    top.add_ref(device_cell())
    device_name = request.node.callspec.id
    (device,) = [
        device
        for device in extracted_layout(top, tmp_path).devices
        if device.class_name == device_name
    ]
    assert [terminal.name for terminal in device.terminals] == ports
    assert not device.parameters
    for parameters in (drawn, other):
        ok, _, _, report = gflvs.run_lvs(
            one_device_reference(top.name, "device", device_name, parameters),
            library_of(top, tmp_path),
            DEFAULT_LVS_CONFIG,
            topcell=top.name,
        )
        categories = {item.category for item in report.items}
        assert ok, categories
        assert "LVS/parameter_check_skipped" in categories


def test_routing_cells_are_passthrough(tmp_path: Path) -> None:
    """Routing cells are nets: none of them is extracted as a device."""
    top = gf.Component("routing_cells_top")
    for index, cell in enumerate(
        (
            cells.straight(length=10),
            cells.bend_euler(),
            cells.taper(),
            cells.taper_electrical(),
            cells.rectangle(layer="M3"),
            cells.wire_corner(),
        )
    ):
        top.add_ref(cell).move((index * 1000, 0))
    assert extracted_devices(top, tmp_path) == {}


@pytest.mark.parametrize(
    "device_cell",
    [
        lambda: cells.straight_heater_metal(length=100),
        lambda: cells.straight_heater_meander(),
        lambda: cells.straight_heater_metal_undercut(),
    ],
    ids=[
        "straight_heater_metal",
        "straight_heater_meander",
        "straight_heater_metal_undercut",
    ],
)
def test_devices_named_like_routing_cells_are_not_passthrough(
    device_cell, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    """A heater sharing the ``straight`` name prefix is searched for devices, not skipped."""
    top = gf.Component(f"{request.node.callspec.id}_top")
    top.add_ref(device_cell())
    assert extracted_devices(top, tmp_path)


@pytest.mark.parametrize("device", ["nch", "pch"])
@pytest.mark.parametrize(
    ("w_gate", "l_gate", "nf"),
    [(0.22, 0.28, 1), (1.0, 0.5, 1), (2.0, 0.28, 2), (0.56, 1.0, 3)],
)
def test_mos_templates_extract_the_inverter_devices(
    device: str, w_gate: float, l_gate: float, nf: int, tmp_path: Path
) -> None:
    """A gpdk nch/pch extracts as one device: w is the total gate width, l the gate length, nf the fingers."""
    top = gf.Component(f"{device}_w{w_gate}_l{l_gate}_nf{nf}_top")
    top.add_ref(getattr(cells, device)(w_gate=w_gate, l_gate=l_gate, nf=nf))
    (extracted,) = [
        extracted
        for extracted in extracted_layout(top, tmp_path).devices
        if extracted.class_name
    ]
    assert extracted.class_name == device
    parameters = {parameter.name: parameter.value for parameter in extracted.parameters}
    assert parameters["w"] == pytest.approx(w_gate * nf, abs=GRID_TOLERANCE)
    assert parameters["l"] == pytest.approx(l_gate, abs=GRID_TOLERANCE)
    assert parameters["nf"] == nf
    assert {terminal.name for terminal in extracted.terminals} == {
        "Drain",
        "Source",
        "Gate",
        "Bulk",
    }


def test_pin_rows_land_on_the_metals(tmp_path: Path) -> None:
    """Each routing metal has a PIN row on its own layer number; a labelled pin box there is a top-level pin."""
    policies = DEFAULT_LVS_CONFIG.electrical_connectivity_policies
    assert policies.pin_layers == tuple(
        gflvs.PdkLayer(layer.layer, layer.datatype, gflvs.LayerPurpose.PIN)
        for layer in (LAYER.M1_PIN, LAYER.M2_PIN, LAYER.M3_PIN)
    )
    top = gf.Component("m1_pin_top")
    top.add_polygon([(0, 0), (4, 0), (4, 1), (0, 1)], layer=LAYER.M1)
    top.add_polygon([(0, 0), (1, 0), (1, 1), (0, 1)], layer=LAYER.M1_PIN)
    top.add_label("a", position=(0.5, 0.5), layer=LAYER.M1_PIN)
    (top_device,) = [
        device
        for device in extracted_layout(top, tmp_path).devices
        if not device.class_name
    ]
    assert [terminal.name for terminal in top_device.terminals] == ["a"]
