"""Exercise the installed model library without importing layout tools."""

import importlib.metadata
import re
import sys
import unittest
from functools import partial
from importlib.resources import files

import gpdk_py_models as models
import jax
import numpy as np
import sax


class StandaloneModels(unittest.TestCase):
    """Keep the numerical model API usable independently of the layout PDK."""

    def test_registry_and_waveguide(self):
        """The public registry supplies callable models with their original ports."""
        registry = models.get_models()
        self.assertTrue(registry)
        self.assertTrue(all(callable(value) for value in registry.values()))
        self.assertIs(registry["straight"], models.straight)
        scattering = registry["straight"](wl=1.55, length=100.0)
        self.assertEqual(set(scattering), {("o1", "o2"), ("o2", "o1")})

    def test_series_waveguide_circuit(self):
        """Solve a two-device circuit using only the standalone model library."""
        circuit, _ = sax.circuit(
            netlist={
                "instances": {
                    "a": {"component": "straight", "settings": {"length": 40.0}},
                    "b": {"component": "straight", "settings": {"length": 60.0}},
                },
                "connections": {"a,o2": "b,o1"},
                "ports": {"o1": "a,o1", "o2": "b,o2"},
            },
            models=models.get_models(),
        )
        actual = circuit(wl=1.55)
        expected = models.straight(wl=1.55, length=100.0)
        for ports, value in expected.items():
            np.testing.assert_allclose(actual[ports], value, rtol=1e-4, atol=1e-6)

    def test_lookup_data_in_installed_package(self):
        """Coupler interpolation data travels with the model implementation."""
        for name in ("coupler_racetrack_strip.nc", "directional_coupler_strip.nc"):
            self.assertTrue(files(models).joinpath(name).is_file())
        for name, gap in (("coupler", 0.3), ("coupler_ring", 0.2)):
            with self.subTest(model=name):
                model = models.get_models()[name]
                eager = model(wl=1.55, gap=gap)
                traced = jax.jit(partial(model, gap=gap))(wl=1.55)
                self.assertEqual(set(eager), set(traced))
                for key in eager:
                    np.testing.assert_allclose(
                        eager[key], traced[key], rtol=1e-6, atol=1e-12
                    )
                gradient = jax.grad(
                    lambda g, model=model: (
                        jax.numpy.abs(model(wl=1.55, gap=g)["o1", "o3"]) ** 2
                    )
                )(gap)
                self.assertTrue(np.isfinite(gradient))
                self.assertNotEqual(float(gradient), 0)

    def test_no_layout_imports_or_package_requirements(self):
        """Neither imports nor distribution metadata introduce a layout dependency."""
        forbidden = {"gpdk", "gdsfactory", "gplugins", "gdsfactoryplus", "gdsf"}
        self.assertFalse(forbidden.intersection(sys.modules))
        requirements = importlib.metadata.requires("gpdk-py-models") or []
        names = {
            re.match(r"[\w.-]+", requirement)[0].lower().replace("_", "-")
            for requirement in requirements
        }
        self.assertFalse(forbidden.intersection(names))


if __name__ == "__main__":
    unittest.main()
