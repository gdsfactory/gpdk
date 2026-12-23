"""Tests for the sax circuit models."""

import gpdk_py_models
import jax
import numpy as np
import pytest

import gpdk


def test_get_models_returns_callables():
    """Every model is a callable keyed by name."""
    models = gpdk.models.get_models()
    assert models
    assert all(callable(m) for m in models.values())


def test_models_are_declared_with_gf_model():
    """Every model of gpdk_py_models is declared once, by name, with ``@gf.model``.

    gdsfactory 10 has no ``Pdk.models``; ``gf.models()`` lists the declarations.
    """
    from gpdk.models import declarations

    declared = declarations.declarations()
    assert declared
    assert {d.name for d in declared} == {
        f"{declarations.PREFIX}{name}" for name in gpdk_py_models.get_models()
    }
    assert set(declarations.MODELS) == set(gpdk_py_models.get_models())
    assert all(d.engine == declarations.ENGINE for d in declared)


def test_model_cell_links_name_existing_cells():
    """A model links to the GPDK cell of the same name, and only to cells that exist."""
    from gpdk.models import declarations

    linked = {
        d.name.removeprefix(declarations.PREFIX): d.cells
        for d in declarations.declarations()
        if d.cells
    }
    # the cells with a model of their own name (see gpdk._schematic for the SAX links)
    assert {
        "straight",
        "bend_euler",
        "bend_s",
        "coupler",
        "coupler_ring",
        "crossing",
        "mmi1x2",
        "mmi2x2",
        "taper",
        "taper_strip_to_ridge",
        "grating_coupler_elliptical",
        "grating_coupler_rectangular",
        "wire_corner",
        "straight_heater_metal_undercut",
    } <= set(linked)
    for name, cells in linked.items():
        assert cells == (f"{gpdk.PDK.cells[name].__module__}.{name}",), name
        # PDK.cells is keyed by leaf name; the link is the qualified name
        assert cells[0].rsplit(".", 1)[-1] in gpdk.PDK.cells, name


def test_declared_model_matches_the_direct_model():
    """A declared wrapper has the signature of its model and returns its S-dict."""
    import inspect

    from gpdk.models import declarations

    for name in ("straight", "coupler", "mmi1x2"):
        direct = gpdk_py_models.get_models()[name]
        wrapped = declarations.MODELS[name]
        assert inspect.signature(wrapped) == inspect.signature(direct)
        s_direct = direct(wl=1.55)
        s_wrapped = wrapped(wl=1.55)
        assert set(s_wrapped) == set(s_direct)
        for key, value in s_direct.items():
            np.testing.assert_array_equal(s_wrapped[key], value)


def test_straight_model_returns_an_sdict():
    """The straight model evaluates to an S-dict with the expected ports."""
    models = gpdk.models.get_models()
    s = models["straight"](wl=1.55)
    assert ("o1", "o2") in s or ("o2", "o1") in s


@pytest.mark.parametrize("name", ["coupler", "coupler_ring"])
def test_composite_models_evaluate_under_jax_tracing(name):
    """Composite models trace under jit.

    Circuit simulators that wrap SAX models (e.g. Circulax) evaluate them on
    traced arrays; a nested KLU-backed ``sax.circuit`` needs concrete values
    and fails there with older klujax.
    """
    model = gpdk.models.get_models()[name]
    eager = model(wl=1.55)
    traced = jax.jit(lambda wl: model(wl=wl))(1.55)
    assert set(traced) == set(eager)
    for key, value in eager.items():
        np.testing.assert_allclose(traced[key], value, rtol=1e-6, atol=1e-12)


@pytest.mark.parametrize("name", ["coupler", "coupler_ring"])
def test_composite_models_differentiate_in_gap(name):
    """Coupled power has a finite, non-zero gradient with respect to the gap."""
    model = gpdk.models.get_models()[name]
    gap = 0.2 if name == "coupler_ring" else 0.3

    def coupled_power(gap):
        return jax.numpy.abs(model(wl=1.55, gap=gap)["o1", "o3"]) ** 2

    gradient = jax.grad(coupled_power)(gap)
    assert np.isfinite(gradient)
    assert gradient != 0


def test_compatibility_exports_share_the_standalone_implementation():
    """Existing model paths refer to the standalone functions without copies."""
    from gpdk_py_models.gc import gc as standalone_gc

    from gpdk.models.couplers import directional_coupler
    from gpdk.models.gc import gc
    from gpdk.models.waveguides import straight_strip

    assert gpdk.models.get_models() == gpdk_py_models.get_models()
    assert directional_coupler is gpdk_py_models.directional_coupler
    assert straight_strip is gpdk_py_models.straight_strip
    assert gc is standalone_gc
