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


def test_models_are_registered_on_the_pdk():
    """The PDK exposes the models."""
    assert gpdk.PDK.models
    assert set(gpdk.PDK.models) == set(gpdk.models.get_models())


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
