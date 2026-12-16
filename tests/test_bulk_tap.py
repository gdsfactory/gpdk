"""Tests for the bulk_tap PCell: geometry follows the DRC rules it is built from."""

import gdsfactory as gf
import klayout.db as kdb
import pytest

from gpdk import PDK
from gpdk.cells.mos import GF180_BULK_TAP_RULES, bulk_tap
from gpdk.layer_map import LAYER


@pytest.fixture(autouse=True)
def activate_pdk() -> None:
    """Other test modules may activate gdsfactory's own generic PDK."""
    PDK.activate()


def region(c: gf.Component, layer: LAYER) -> kdb.Region:
    """Merged shapes of one layer."""
    return kdb.Region(c.begin_shapes_rec(c.kcl.layer(*layer))).merged()


def enclosed(inner: kdb.Region, outer: kdb.Region, enclosure_um: float) -> bool:
    """Whether `outer` covers `inner` grown by `enclosure_um`."""
    return (inner.sized(round(enclosure_um * 1000)) - outer).is_empty()


def test_bulk_tap_has_bulk_port() -> None:
    """The tap exposes an electrical BULK port on metal1."""
    port = bulk_tap()["BULK"]
    assert port.port_type == "electrical"
    assert port.layer == gf.get_layer(LAYER.M1)


@pytest.mark.parametrize("doping", ["n", "p"])
def test_bulk_tap_enclosures(doping: str) -> None:
    """Contacts, active, implant and n-well follow the enclosure rules."""
    rules = GF180_BULK_TAP_RULES
    c = bulk_tap(doping=doping, width=1.0)
    contacts, active, metal1 = (
        region(c, LAYER.VIAC),
        region(c, LAYER.ACTIVE),
        region(c, LAYER.M1),
    )
    implant = region(c, LAYER.NPP if doping == "n" else LAYER.PPP)

    assert contacts.count() >= 1
    assert all(
        p.bbox().width() == p.bbox().height() == round(rules["contact_size"] * 1000)
        for p in contacts.each()
    )
    assert enclosed(contacts, active, rules["active_enclosure_of_contact"])
    assert enclosed(contacts, metal1, rules["metal1_enclosure_of_contact"])
    assert enclosed(active, implant, rules["implant_enclosure_of_active"])
    if doping == "n":
        nwell = region(c, LAYER.NWELL)
        assert enclosed(active, nwell, rules["nwell_enclosure_of_active"])
        assert min(nwell.bbox().width(), nwell.bbox().height()) >= round(
            rules["nwell_min_width"] * 1000
        )
    else:
        assert region(c, LAYER.NWELL).is_empty()


def test_bulk_tap_registered() -> None:
    """bulk_tap is a PDK cell."""
    assert "bulk_tap" in PDK.cells
