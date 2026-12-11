"""Check physical active-model contracts when the optional dependency is present."""

import importlib.util
import math
import unittest

import numpy as np


@unittest.skipUnless(importlib.util.find_spec("circulax"), "requires the active extra")
class ActiveModels(unittest.TestCase):
    """Keep the moved active models' charge and state semantics intact."""

    def test_detector_current_and_junction_charge(self):
        """Optical power and reverse bias produce the expected current and charge."""
        from gpdk_py_models.active import ge_photodetector

        device = ge_photodetector()
        f, q = device(opt_in=0.1 + 0.2j, ele_P=-0.5, ele_N=0.0)
        diode = device.Is * math.expm1(-0.5 / (device.n * device.Vt))
        expected = diode - device.responsivity * 0.05 - device.dark_current
        np.testing.assert_allclose(f["ele_P"], expected, rtol=1e-6)
        np.testing.assert_allclose(f["ele_N"], -expected, rtol=1e-6)
        np.testing.assert_allclose(q["ele_P"], -0.5 * device.Cj)
        np.testing.assert_allclose(q["ele_N"], 0.5 * device.Cj)

    def test_thermal_state_and_heater_current(self):
        """A powered heater retains its physical thermal storage coordinate."""
        from gpdk_py_models.active import thermal_heater

        device = thermal_heater()
        f, q = device(opt_in=0j, opt_out=0j, ele_P=1.0, ele_N=0.0, dT=0.0)
        current = 1.0 / (device.resistivity_ohm_per_um * device.length_um)
        np.testing.assert_allclose(f["ele_P"], current, rtol=1e-6)
        np.testing.assert_allclose(f["dT"], -current / device.C_th, rtol=1e-6)
        self.assertEqual(q["dT"], 0.0)
        _, heated_q = device(dT=10.0)
        self.assertEqual(heated_q["dT"], 10.0)

    def test_ring_state_layouts_and_zero_equilibrium(self):
        """Both ring devices keep their optical, electrical and thermal states."""
        from gpdk_py_models.active import ring_modulator, ring_modulator_add_drop

        for factory, states in (
            (ring_modulator, ("a", "i_out")),
            (ring_modulator_add_drop, ("a", "dT", "i_thru", "i_drop")),
        ):
            with self.subTest(model=factory.__name__):
                device = factory()
                self.assertEqual(device.states, states)
                f, q = device()
                self.assertEqual(set(f), set(device.ports + device.states))
                self.assertEqual(set(q), set(f))
                for value in (*f.values(), *q.values()):
                    np.testing.assert_allclose(value, 0, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
