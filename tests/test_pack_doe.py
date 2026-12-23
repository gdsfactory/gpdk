"""Tests for the hand-written ``pack_doe`` cell (``gpdk/cells/pack_doe.py``).

gdsfactory 10's ``gf.pack`` is a shelf packer, not gdsfactory 9's rectpack, so the
packed positions are not the 9.51 ones for a DOE of more than one shape. These tests
therefore check what must hold on any packer: the children, their ports and settings,
no overlap and the spacing rule (docs/adr/0002-gdsfactory-10.md, item 25).
"""

from __future__ import annotations

import itertools
import pathlib

import gdsfactory as gf
import pytest

import gpdk

SPACING = 10.0
PERMUTATIONS = {"length": [5, 10, 20], "width": [0.5, 1.0]}
PAD = {"function": "extend_ports", "settings": {"length": 3}}


def _boxes(component: gf.Component) -> list[tuple[float, float, float, float]]:
    """Bounding box (left, bottom, right, top) of every placed child."""
    return [
        (inst.bbox[0][0], inst.bbox[0][1], inst.bbox[1][0], inst.bbox[1][1])
        for inst in component.insts
    ]


def _gap(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Distance between two boxes along the axis that separates them (< 0 overlap)."""
    return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])


def test_pack_doe_is_a_pdk_cell() -> None:
    """The cell is in ``PDK.cells`` and resolves by name."""
    assert "pack_doe" in gpdk.PDK.cells
    assert gf.get_component("pack_doe") is not None


def test_default_is_one_straight() -> None:
    """The default DOE is one 5 um straight, as in gdsfactory 9."""
    c = gf.get_component("pack_doe")
    assert len(c.insts) == 1
    assert sorted(p.name for p in c.ports) == ["0_o1", "0_o2"]
    assert len(c.info["doe_names"]) == 1
    assert c.info["doe_names"][0].startswith("straight_L5")
    assert c.info["doe_settings"] == [{"length": 5.0}]


def test_permutations_pack_every_combination_without_overlap() -> None:
    """3 lengths x 2 widths give 6 children, ports ``<index>_<name>``, spacing kept."""
    c = gpdk.cells.pack_doe(
        settings=PERMUTATIONS, do_permutations=True, function="extend_ports"
    )
    assert len(c.insts) == 6
    assert len(c.info["doe_names"]) == 6
    assert len(c.info["doe_settings"]) == 6
    assert sorted(p.name for p in c.ports) == sorted(
        f"{i}_o{j}" for i in range(6) for j in (1, 2)
    )
    for a, b in itertools.combinations(_boxes(c), 2):
        assert _gap(a, b) >= SPACING - 1e-3, (a, b)
    assert len(c.get_netlist()["instances"]) == 6


def test_children_are_the_doe_components() -> None:
    """The placed children are the DOE's components, once each."""
    c = gpdk.cells.pack_doe(settings={"length": [5, 10, 20]}, function=PAD)
    names = sorted(inst.cell.name for inst in c.insts)
    assert names == sorted(c.info["doe_names"])
    assert all(name.startswith("extend_ports") for name in names)


def test_zipped_settings_pair_up_by_position() -> None:
    """Without permutations the settings columns are zipped, not multiplied."""
    c = gpdk.cells.pack_doe(settings={"length": [5, 10], "width": [0.5, 1.0]})
    assert c.info["doe_settings"] == [
        {"length": 5, "width": 0.5},
        {"length": 10, "width": 1.0},
    ]
    assert len(c.insts) == 2


def test_text_adds_one_label_per_child() -> None:
    """``text`` places one label cell next to each child."""
    c = gpdk.cells.pack_doe(
        settings={"length": [5, 10]}, text="text_rectangular", text_prefix="A"
    )
    assert len(c.insts) == 4


def test_a_shape_larger_than_max_size_raises() -> None:
    """A child that cannot fit ``max_size`` is an error, as in gdsfactory 9."""
    with pytest.raises(ValueError, match="max_size"):
        gpdk.cells.pack_doe(settings={"length": [5, 10]}, max_size=(None, 1.0))


def test_more_than_one_bin_raises() -> None:
    """Shapes that fit ``max_size`` one by one but not together are an error."""
    with pytest.raises(ValueError, match="failed to pack in one Component"):
        gpdk.cells.pack_doe(
            settings={"length": [20, 20, 20, 20]},
            max_size=(None, 12.0),
            aspect_ratio=(1.0, 100.0),
        )


def test_pack_doe_builds_through_from_yaml(tmp_path: pathlib.Path) -> None:
    """A schematic can name ``pack_doe`` and pass a DOE to it, as the sample does.

    The shipped ``sample_pack_doe.pic.yml`` also names ``add_fiber_array``, which GPDK
    does not register (docs/adr/0002-gdsfactory-10.md, item 25); ``extend_ports`` stands
    in for it here.
    """
    path = tmp_path / "doe.pic.yml"
    path.write_text(
        "instances:\n"
        "  rings:\n"
        "    component: pack_doe\n"
        "    settings:\n"
        "      doe: straight\n"
        "      settings:\n"
        "        length: [5, 10]\n"
        "      function:\n"
        "        function: extend_ports\n"
        "        settings:\n"
        "          length: 3\n"
        "placements:\n"
        "  rings:\n"
        "    x: 0\n"
        "    'y': 0\n",
        encoding="utf-8",
    )
    top = gpdk.from_yaml(str(path))
    assert len(top.insts) == 1
