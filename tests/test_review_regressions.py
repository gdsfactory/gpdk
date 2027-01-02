"""Regression checks for the sample-to-PDK integration boundary."""

import importlib
import importlib.util
import pathlib
import subprocess
import sys

import gdsfactory as gf
import pytest

import gpdk
from gpdk import tech


def test_routing_preserves_existing_keys():
    """Extending demo routing must retain every existing strategy."""
    assert set(tech.ROUTING_STRATEGY_NAMES) <= set(gpdk.PDK.routing_strategies)
    # the technology names exactly the callables the kit carries, by dotted name
    assert set(gpdk.TECH.routing_strategies) == set(gpdk.PDK.routing_strategies)
    for key, dotted in gpdk.TECH.routing_strategies.items():
        module, _, leaf = dotted.rpartition(".")
        resolved = getattr(importlib.import_module(module), leaf)
        assert resolved is gpdk.PDK.routing_strategies[key], key


def test_route_bundle_accepts_schematic_nets():
    """The registered router accepts positional schematic nets.

    ``routes[0].length`` is a ``Spine`` length in um in gdsfactory 10, so only its sign
    is asserted. No PDK activation is needed: ``gpdk.PDK`` is a value.
    """
    c = gf.Component()
    a = c << gpdk.cells.straight()
    b = c << gpdk.cells.straight()
    b.dmove((100, 60))
    routes = gpdk.PDK.routing_strategies["route_bundle"](
        c,
        [(a.ports["o2"], b.ports["o1"])],
    )
    assert len(routes) == 1
    assert routes[0].length > 0


@pytest.mark.parametrize("form", ["positional_ports", "keyword_ports"])
def test_route_bundle_accepts_the_yaml_readers_forms(form):
    """The router takes ``(component, ports1, ports2)``, as ``from_yaml`` calls it.

    gdsfactory 10's own ``support_nets`` rejects that form, and ``from_yaml`` then
    skips the route with a warning (docs/adr/0002-gdsfactory-10.md, item 8).
    """
    c = gf.Component()
    a = c << gpdk.cells.straight()
    b = c << gpdk.cells.straight()
    b.dmove((100, 60))
    strategy = gpdk.PDK.routing_strategies["route_bundle"]
    ports1, ports2 = [a.ports["o2"]], [b.ports["o1"]]
    if form == "positional_ports":
        routes = strategy(c, ports1, ports2)
    else:
        routes = strategy(c, ports1=ports1, ports2=ports2)
    assert len(routes) == 1
    assert routes[0].length > 0


def test_route_bundle_rejects_ambiguous_arguments():
    """Positional ports together with keyword ports are an error, not a guess."""
    c = gf.Component()
    a = c << gpdk.cells.straight()
    strategy = gpdk.PDK.routing_strategies["route_bundle"]
    with pytest.raises(TypeError, match="positional arguments"):
        strategy(c, [a.ports["o1"]], [a.ports["o2"]], ports1=[a.ports["o1"]])


def test_cross_section_exports_match_registration():
    """The public re-export and registered factories have identical entries.

    Compared by name set: gdsfactory 10 may hand ``PDK.cross_sections`` back as a view
    over the store, which need not be equal to a dict.
    """
    from gpdk.cross_section import cross_sections

    assert cross_sections is tech.cross_sections
    registered = set(gpdk.PDK.cross_sections)
    assert registered, "the PDK registers no cross-section"
    assert set(cross_sections) == registered


def _installer():
    path = pathlib.Path(__file__).parents[1] / "install_tech.py"
    spec = importlib.util.spec_from_file_location("install_tech", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("kind", ["directory", "file", "symlink", "broken_symlink"])
def test_technology_cleanup(tmp_path, kind):
    """Reinstallation handles copied trees and links without deleting targets."""
    target = tmp_path / "target"
    target.mkdir()
    dest = tmp_path / "dest"
    if kind == "directory":
        dest.mkdir()
        (dest / "old.lyt").write_text("old")
    elif kind == "file":
        dest.write_text("old")
    else:
        try:
            dest.symlink_to(target if kind == "symlink" else tmp_path / "missing")
        except OSError as exc:  # Windows without the symlink privilege (WinError 1314)
            pytest.skip(f"cannot create symlinks on this account: {exc}")
    _installer().remove_path_or_dir(dest)
    assert not dest.exists() and not dest.is_symlink()
    assert target.is_dir()


def test_technology_installer_cli(tmp_path):
    """The script installs the bundled technology to an explicit destination."""
    installer = pathlib.Path(__file__).parents[1] / "install_tech.py"
    dest = tmp_path / "tech" / "gpdk"
    subprocess.run([sys.executable, str(installer), "--dest", str(dest)], check=True)
    assert (dest / "tech.lyt").is_file()


def test_playdough_adapter_owned_by_library():
    """The production strategy does not depend on the removable demo module."""
    from gpdk.routing_strategies import route_bundle_playdough

    assert route_bundle_playdough.__module__ == "gpdk.routing_strategies"
