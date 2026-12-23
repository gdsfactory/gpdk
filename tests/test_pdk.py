"""Regression tests for every cell in the PDK."""

from __future__ import annotations

import pathlib
import platform
import sys

import gdsfactory as gf
import pytest
import yaml
from conftest import assert_yaml_equal, difftest, requires_klayout
from pytest_regressions.data_regression import (
    DataRegressionFixture,
    RegressionYamlDumper,
)
from pytest_regressions.file_regression import FileRegressionFixture

from gpdk import PDK

dirpath = pathlib.Path(__file__).absolute().parent / "gds_ref"
dirpath.mkdir(exist_ok=True, parents=True)

skip_test: set[str] = {
    # Needs an argument the registry cannot supply (no usable default for a
    # required positional parameter).
    "add_electrical_pads_top",  # missing: component
    "add_electrical_pads_top_dc",  # missing: component
    "add_padding_to_size",  # missing: component
    "add_padding_to_size_container",  # missing: component
    "bbox",  # missing: component, layer
    "component_sequence",  # missing: sequence, symbol_to_component
    "extend_ports_list",  # missing: component_spec, extension
    "extract",  # missing: component, layers
    "move_port_to_zero",  # missing: component
    "rotate90",  # missing: component
    "rotate180",  # missing: component
    "rotate270",  # missing: component
    "straight_piecewise",  # missing: x, widths, layer
    "trim",  # missing: component, domain
}

# gdsfactory 10 keys `PDK.cells` by qualified name (`gpdk.cells.waveguides.straight`);
# the references and test ids are by leaf name, as they were on gdsfactory 9, so the
# leaf name must identify a cell. In a project folder `PDK.cells` also lists the sample
# cells (`gpdk.samples...`), which are not PDK cells: tests/test_samples.py covers them.
all_cells = {}
for _qualified, _factory in {**PDK.cells, **PDK.containers}.items():
    if "." in _qualified and not _qualified.startswith("gpdk.cells."):
        continue
    _leaf = _qualified.rsplit(".", 1)[-1]
    assert all_cells.get(_leaf, _factory) is _factory, (
        f"leaf name {_leaf!r} is ambiguous"
    )
    all_cells[_leaf] = _factory
cell_names = sorted(name for name in all_cells if not name.startswith("_"))
cell_names = [name for name in cell_names if name not in skip_test]

# Per-artifact skips: these cells instantiate fine (and are covered by
# test_cell_in_pdk / the other artifact tests) but one *specific* artifact is
# inherently non-reproducible or hits a pre-existing gdsfactory core bug.
# Kept separate from `skip_test` so we don't throw away valid coverage of the
# other three artifacts for the same cell.

skip_gds: set[str] = {
    # `version_stamp` burns `datetime.datetime.now()` into rendered text
    # geometry (gdsfactory core, gpdk/cells/pcms.py just forwards to it), so
    # every run produces a different GDS by design. Confirmed the timestamp
    # never reaches `to_dict()`/`get_netlist()`, so only the GDS artifact is
    # affected.
    "version_stamp",
    # Default settings produce a 1.68 MB reference GDS, which exceeds
    # pre-commit's check-added-large-files limit (--maxkb=1000). Settings and
    # netlist references for this cell are small and still checked.
    "spiral_inductor",
}

skip_settings: set[str] = {
    # Pre-existing gdsfactory core bug, unrelated to gpdk's wrapping: calling
    # `gf.components.grating_coupler_elliptical_lumerical()` directly (generic
    # PDK, zero gpdk) returns fewer `.info` fields when called on its own than
    # when `grating_coupler_elliptical_lumerical_etch70()` (which shares the
    # same underlying cached object) is built first in the same session --
    # confirmed by calling both, in each order, against gdsfactory core
    # directly. The settings reference is therefore construction-order
    # dependent.
    "grating_coupler_elliptical_lumerical",
}

skip_netlist: set[str] = {
    # Pre-existing gdsfactory core bug, unrelated to gpdk's wrapping:
    # `component.get_netlist()` raises
    # `ValueError: More than two ports overlapping at ...` for the default
    # arguments. Confirmed reproducing identically calling gdsfactory core
    # directly (generic PDK activated, zero gpdk involvement).
    "add_fiber_array_optical_south_electrical_north",
    "add_pads_bot",
    "coupler_ring_bend",
    "delay_snake",
    "delay_snake2",
    "straight_heater_metal_simple",
    "via_corner",
    # Pre-existing gdsfactory core instability, unrelated to gpdk's wrapping:
    # the netlist embeds an anonymous sub-component named "Unnamed_<N>", where
    # N comes from a session-global KLayout cell-index counter rather than a
    # deterministic hash. The exact number therefore depends on how many other
    # cells were built earlier in the same pytest session (order-dependent),
    # so the netlist reference cannot be made reproducible. Confirmed the GDS
    # and settings artifacts for this cell are unaffected (the XOR-based GDS
    # diff ignores internal cell-name differences, and `to_dict()` does not
    # reference this sub-component).
    "add_fiber_single",
    "add_pads_top",
}


@pytest.mark.parametrize("name", cell_names)
def test_cell_in_pdk(name: str) -> None:
    """Every listed cell resolves through the PDK registry."""
    assert gf.get_component(name) is not None


@requires_klayout
@pytest.mark.parametrize("name", [n for n in cell_names if n not in skip_gds])
def test_gds(name: str) -> None:
    """The generated GDS matches the committed reference (compared with klayout)."""
    component = gf.get_component(name)
    reference_dir = dirpath
    if name == "ring_double_pn" and (sys.platform, platform.machine()) == (
        "darwin",
        "arm64",
    ):
        # Preserve the original macOS/arm64 reference from e7c63a1. Commit
        # 7c874c4 replaced it with Linux/x86-64 output; the all-angle SLAB90
        # polygon differs across platforms. Both references remain strict XORs.
        reference_dir = dirpath / "macos-arm64"
    difftest(
        component,
        test_name=name,
        dirpath=reference_dir,
        dirpath_run=dirpath.parent / "gds_run",
    )


@pytest.mark.parametrize("name", [n for n in cell_names if n not in skip_settings])
def test_settings(name: str, data_regression: DataRegressionFixture) -> None:
    """Cell settings match the committed reference."""
    component = gf.get_component(name)
    data_regression.check(component.to_dict())


@pytest.mark.parametrize("name", [n for n in cell_names if n not in skip_netlist])
def test_netlists(name: str, file_regression: FileRegressionFixture) -> None:
    """Cell netlists match the committed values, independent of YAML float spelling."""
    component = gf.get_component(name)
    contents = yaml.dump(component.get_netlist(), Dumper=RegressionYamlDumper)
    file_regression.check(contents, extension=".yml", check_fn=assert_yaml_equal)
