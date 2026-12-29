"""Compare GPDK-owned laws against SAX and the generated Verilog-A S rows."""

import importlib.util
import unittest
from functools import partial
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import sax
import sax.models
from gpdk_py_models import _sax_models as models
from gpdk_py_models import sax_models

GENERATOR_PATH = (
    Path(__file__).resolve().parents[2] / "gpdk-va-models/generate_sax_models.py"
)
GENERATOR_SPEC = importlib.util.spec_from_file_location(
    "sax_va_generator", GENERATOR_PATH
)
generator = importlib.util.module_from_spec(GENERATOR_SPEC)
GENERATOR_SPEC.loader.exec_module(generator)


def _coefficient(model, parameter, ports, value):
    return jnp.real(model(wl=1.55, **{parameter: value})[ports])


def _generated_matrix(name, **overrides):
    """Evaluate trusted generated scalar calculations and their sparse S rows."""
    count, defaults, calculations, rows = generator.MODELS[name]
    values = {**defaults, **overrides}
    functions = {
        "abs": abs,
        "cos": np.cos,
        "exp": np.exp,
        "ln": np.log,
        "pow": pow,
        "sin": np.sin,
        "sqrt": np.sqrt,
    }

    def evaluate(expression):
        return eval(expression, {"__builtins__": {}}, {**functions, **values})

    for calculation in calculations:
        variable, expression = calculation.removesuffix(";").split("=", 1)
        if "?" in expression:
            condition, alternatives = expression.split("?", 1)
            when_true, when_false = alternatives.split(":", 1)
            expression = when_true if evaluate(condition) else when_false
        values[variable] = evaluate(expression)

    matrix = np.zeros((count, count), dtype=complex)
    for destination, terms in enumerate(rows):
        for source, real, imaginary in terms:
            matrix[destination, source] += evaluate(real) + 1j * evaluate(imaginary)
    return matrix


class PortedModels(unittest.TestCase):
    """Preserve complex coefficients, port pairs and differentiability."""

    def test_generated_s_rows_match_python_models(self):
        """Check every directed port and complex coefficient at default settings."""
        with jax.enable_x64():
            for name in generator.MODELS:
                with self.subTest(model=name):
                    matrix = _generated_matrix(name)
                    scattering = getattr(models, name)()
                    ports = (
                        ("in", "out", "tap_fwd", "tap_bwd")
                        if name == "ideal_probe"
                        else tuple(f"o{i + 1}" for i in range(len(matrix)))
                    )
                    for destination, outgoing in enumerate(ports):
                        for source, incoming in enumerate(ports):
                            np.testing.assert_allclose(
                                matrix[destination, source],
                                scattering.get((incoming, outgoing), 0.0),
                                rtol=2e-12,
                                atol=2e-12,
                            )

    def test_mmi_zero_loss_overrides_and_jit(self):
        """Zero is an explicit override and traced overrides remain JIT-safe."""
        with jax.enable_x64():
            for parameter, ports in (
                ("loss_dB_thru", ("o1", "o3")),
                ("loss_dB_cross", ("o1", "o4")),
            ):
                with self.subTest(parameter=parameter):
                    settings = {"loss_dB": 3.0, parameter: 0.0}
                    matrix = _generated_matrix("mmi2x2", **settings)
                    actual = models.mmi2x2(**settings)[ports]
                    source = int(ports[0][1:]) - 1
                    destination = int(ports[1][1:]) - 1
                    np.testing.assert_allclose(
                        matrix[destination, source], actual, rtol=2e-12, atol=2e-12
                    )
                    inherited = models.mmi2x2(loss_dB=3.0)[ports]
                    self.assertGreater(abs(actual - inherited), 0.01)

                    def coefficient(value, parameter=parameter, ports=ports):
                        return jnp.abs(
                            models.mmi2x2(loss_dB=3.0, **{parameter: value})[ports]
                        )

                    np.testing.assert_allclose(
                        jax.jit(coefficient)(0.0), coefficient(0.0)
                    )
                    self.assertTrue(np.isfinite(jax.grad(coefficient)(0.5)))

    def test_sax_parity(self):
        """Keep default/nondefault scalar and vector behavior for the first ports."""
        sax.set_port_naming_strategy("optical")
        cases = {
            "straight": {"neff": 2.4, "ng": 4.1, "length": 43.0, "loss_dB_cm": 4.0},
            "grating_coupler": {
                "wl0": 1.54,
                "loss": 4.0,
                "reflection": 0.12,
                "reflection_fiber": 0.08,
                "bandwidth": 0.035,
            },
            "crossing_ideal": {},
        }
        with jax.enable_x64():
            for name, settings in cases.items():
                for parameters in ({}, settings):
                    for wavelength in (1.55, 1.57, jnp.linspace(1.50, 1.60, 11)):
                        with self.subTest(
                            model=name, settings=parameters, wl=wavelength
                        ):
                            actual = getattr(models, name)(wl=wavelength, **parameters)
                            # SAX's optional MMI loss overrides use Python
                            # truthiness; compare their eager numerical law.
                            with jax.disable_jit():
                                expected = getattr(sax.models, name)(
                                    wl=wavelength, **parameters
                                )
                            self.assertEqual(set(actual), set(expected))
                            for ports in expected:
                                np.testing.assert_allclose(
                                    actual[ports],
                                    expected[ports],
                                    rtol=2e-12,
                                    atol=2e-12,
                                )

    def test_mmi_main_spectrum_is_independent_of_batch(self):
        """Follow SAX main 4cd9c77 rather than SAX 0.18.2's array maximum."""
        wl = np.array([1.50, 1.55, 1.60])

        def amp(wavelength, center, fwhm, loss):
            width = 1 / (center - fwhm / 2) - 1 / (center + fwhm / 2)
            sigma = width / (2 * np.sqrt(2 * np.log(2)))
            return 10 ** (-abs(loss) / 20) * np.exp(
                -((1 / wavelength - 1 / center) ** 2) / (2 * sigma**2)
            )

        cases = (
            (
                models.mmi1x2,
                {"wl0": 1.54, "fwhm": 0.18, "loss_dB": 0.8},
                {("o1", "o2"): amp(wl, 1.54, 0.18, 0.8) / np.sqrt(2)},
            ),
            (
                models.mmi2x2,
                {
                    "wl0": 1.54,
                    "fwhm": 0.18,
                    "loss_dB": 0.8,
                    "shift": 0.005,
                    "loss_dB_cross": 1.2,
                    "splitting_ratio_cross": 0.4,
                    "splitting_ratio_thru": 0.6,
                },
                {
                    ("o1", "o3"): amp(wl, 1.54, 0.18, 0.8) * np.sqrt(0.6),
                    ("o1", "o4"): 1j * amp(wl, 1.545, 0.18, 1.2) * np.sqrt(0.4),
                },
            ),
        )
        with jax.enable_x64():
            for model, parameters, expected in cases:
                batch = model(wl=wl, **parameters)
                for ports, reference in expected.items():
                    np.testing.assert_allclose(batch[ports], reference, rtol=2e-12)
                    for index, wavelength in enumerate(wl):
                        scalar = model(wl=float(wavelength), **parameters)[ports]
                        np.testing.assert_allclose(scalar, reference[index], rtol=2e-12)

    def test_complete_optical_inventory(self):
        """Every fixed-port optical SAX base model has a public GPDK port."""
        expected = {
            "attenuator",
            "bend",
            "circulator",
            "coupler",
            "coupler_ideal",
            "crossing_ideal",
            "grating_coupler",
            "ideal_probe",
            "isolator",
            "mirror",
            "mmi1x2",
            "mmi1x2_ideal",
            "mmi2x2",
            "mmi2x2_ideal",
            "phase_shifter",
            "reflector",
            "splitter_ideal",
            "straight",
            "terminator",
        }
        self.assertEqual(set(sax_models.__all__), expected)
        self.assertTrue(expected <= set(sax.models.__all__))

    def test_remaining_sax_parity(self):
        """Compare every newly ported law at scalar and vector wavelengths."""
        sax.set_port_naming_strategy("optical")
        cases = {
            "attenuator": {"loss": 2.7},
            "bend": {"wl0": 1.53, "neff": 2.41, "ng": 4.2, "length": 31.0},
            "circulator": {"insertion_loss_dB": 1.2, "isolation_dB": 37.0},
            "coupler": {"wl0": 1.54, "length": 24.0, "coupling0": 0.3},
            "coupler_ideal": {"coupling": 0.37},
            "ideal_probe": {},
            "isolator": {"insertion_loss_dB": 1.2, "isolation_dB": 37.0},
            "mirror": {"reflection": 0.81, "loss_dB": 1.3},
            "mmi1x2_ideal": {},
            "mmi2x2_ideal": {},
            "phase_shifter": {
                "neff": 2.4,
                "voltage": 0.3,
                "length": 27.0,
                "loss": 0.02,
            },
            "reflector": {"reflection": 0.31, "loss_dB": 1.3},
            "splitter_ideal": {"coupling": 0.37},
            "terminator": {"reflection": 0.31},
        }
        with jax.enable_x64():
            for name, settings in cases.items():
                for parameters in ({}, settings):
                    for wavelength in (1.55, jnp.linspace(1.50, 1.60, 11)):
                        with self.subTest(
                            model=name, settings=parameters, wl=wavelength
                        ):
                            actual = getattr(sax_models, name)(
                                wl=wavelength, **parameters
                            )
                            expected = getattr(sax.models, name)(
                                wl=wavelength, **parameters
                            )
                            self.assertEqual(set(actual), set(expected))
                            for ports in expected:
                                np.testing.assert_allclose(
                                    actual[ports],
                                    expected[ports],
                                    rtol=2e-12,
                                    atol=2e-12,
                                )

    def test_jit_and_derivatives(self):
        """Porting removes helper imports without losing ordinary JAX execution."""
        sax.set_port_naming_strategy("optical")
        cases = (
            ("straight", "length", 25.0, ("o1", "o2")),
            ("mmi1x2", "loss_dB", 0.8, ("o1", "o2")),
            ("mmi2x2", "loss_dB", 0.8, ("o1", "o3")),
            ("grating_coupler", "loss", 4.0, ("o1", "o2")),
            ("attenuator", "loss", 2.0, ("o1", "o2")),
            ("coupler", "coupling0", 0.3, ("o1", "o4")),
            ("coupler_ideal", "coupling", 0.4, ("o1", "o4")),
            ("phase_shifter", "voltage", 0.2, ("o1", "o2")),
            ("reflector", "reflection", 0.3, ("o1", "o2")),
        )
        with jax.enable_x64():
            for name, parameter, value, ports in cases:
                with self.subTest(model=name):
                    actual = partial(
                        _coefficient, getattr(models, name), parameter, ports
                    )
                    reference = partial(
                        _coefficient, getattr(sax.models, name), parameter, ports
                    )

                    np.testing.assert_allclose(
                        jax.jit(actual)(value), reference(value), rtol=2e-12
                    )
                    np.testing.assert_allclose(
                        jax.grad(actual)(value),
                        jax.grad(reference)(value),
                        rtol=2e-12,
                        atol=2e-12,
                    )


if __name__ == "__main__":
    unittest.main()
