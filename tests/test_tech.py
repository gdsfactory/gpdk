"""Tests for PDK technology parity with gdsfactory core's generic PDK."""

import dataclasses

import gdsfactory as gf
import pytest
from gdsfactory._gdsf import Material
from pydantic import ValidationError

import gpdk


def test_tech_is_a_gdsfactory_technology() -> None:
    """``gpdk.TECH`` is the process data of the generic PDK, a ``gf.Technology``."""
    assert isinstance(gpdk.TECH, gf.Technology)
    assert gpdk.PDK.tech is gpdk.TECH
    assert gpdk.TECH.name == "gpdk"
    assert gpdk.TECH.get_layer("WG") == (1, 0)
    assert gpdk.TECH.get_constant("wavelength") == 1.55


def test_tech_copy_is_independent() -> None:
    """A derived technology changes the named field only; the original is unchanged."""
    derived = gpdk.TECH.copy(dbu=0.0005)
    assert derived.dbu == 0.0005
    assert gpdk.TECH.dbu == 0.001
    assert derived.name == gpdk.TECH.name


def test_pdk_exposes_materials_index():
    """The PDK passes the callable ``materials_index`` through (gplugins consumers)."""
    assert gpdk.PDK.materials_index
    assert "Si" in gpdk.PDK.materials_index


def test_tech_materials_match_materials_index() -> None:
    """``TECH.materials`` carries the same names as ``materials_index``, as data."""
    assert set(gpdk.TECH.materials) == set(gpdk.PDK.materials_index)
    material = gpdk.TECH.get_material_index("si")
    assert isinstance(material, Material)
    assert gpdk.TECH.materials["Si"] is gpdk.TECH.materials["si"]


def test_pdk_containers_are_the_container_module_cells():
    """``containers`` holds the cells of ``gpdk.cells.containers``, by leaf name.

    ``PDK.cells`` holds every cell of ``gpdk.cells``, also by leaf name (``get_cells``),
    so the containers are in it too, as the same factories. ``pack_doe`` of
    gdsfactory 9 is a review stub in gdsfactory 10 (which has ``pack_doe_grid``;
    docs/adr/0002-gdsfactory-10.md, item 4): GPDK carries its own hand-written
    ``pack_doe`` (``gpdk/cells/pack_doe.py``, item 25), which is a cell but not one
    of the generated container cells.
    """
    assert gpdk.PDK.containers
    assert "pack_doe_grid" in gpdk.PDK.containers
    assert "pack_doe" not in gpdk.PDK.containers
    assert "pack_doe" in gpdk.PDK.cells
    assert gpdk.PDK.cells["pack_doe"].__module__ == "gpdk.cells.pack_doe"
    for name, factory in gpdk.PDK.containers.items():
        assert factory.__module__ == "gpdk.cells.containers", name
        assert gpdk.PDK.cells[name] is factory, name
    assert "straight" not in gpdk.PDK.containers
    assert "straight" in gpdk.PDK.cells


def test_pdk_exposes_material_cards() -> None:
    """The PDK carries its project material cards for gsim."""
    assert gpdk.PDK.material_cards == gpdk.MATERIAL_CARDS


def test_pdk_material_cards_survive_copy_and_dump() -> None:
    """Cards are declared data, not an unserialized runtime attribute.

    ``gpdk.PDK`` (a ``GpdkKit``) is a frozen dataclass, not a pydantic model: a copy is
    ``dataclasses.replace`` and the cards are dumped one by one.
    """
    card = gpdk.MATERIAL_CARDS["Si"]
    copy = dataclasses.replace(gpdk.PDK)
    assert copy is not gpdk.PDK
    assert type(copy) is type(gpdk.PDK)
    for pdk in (gpdk.PDK, copy):
        assert pdk.material_cards["Si"] == card
        dumped = {
            name: value.model_dump() for name, value in pdk.material_cards.items()
        }
        assert dumped["Si"] == card.model_dump()
        assert dumped.keys() == gpdk.MATERIAL_CARDS.keys()


def test_pdk_rejects_invalid_material_card() -> None:
    """Reject invalid cards before publishing the PDK to a simulator."""
    with pytest.raises(ValidationError):
        type(gpdk.PDK)(
            tech=gpdk.TECH,
            cells={},
            containers={},
            cross_sections={},
            routing_strategies={},
            material_cards={"Si": {"name": "Si"}},
        )
    with pytest.raises(ValidationError):
        dataclasses.replace(gpdk.PDK, material_cards={"Si": {"name": "Si"}})
