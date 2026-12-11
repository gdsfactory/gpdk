"""Check verifier result parsing and failure boundaries without a simulator."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path

VERIFY = runpy.run_path(str(Path(__file__).resolve().parents[1] / "qualify.py"))


class VerificationTests(unittest.TestCase):
    """Reject incorrect or incomplete numerical evidence."""

    def test_complex_raw_values_and_point_indices(self):
        """Read complex transfer data in the simulator's ASCII raw format."""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ac.raw"
            path.write_text(
                "No. Points: 2\nVariables:\n0 frequency frequency\n1 out voltage\nValues:\n0 1,0 0.5,-0.5\n1 10,0 0.1,-0.3\n"
            )
            values = VERIFY["read_raw"](path)
            self.assertEqual(values["out"], [0.5 - 0.5j, 0.1 - 0.3j])
            path.write_text(path.read_text().replace("1 10,0", "2 10,0"))
            with self.assertRaisesRegex(ValueError, "point index"):
                VERIFY["read_raw"](path)

    def test_nonfinite_and_truncated_results_reject(self):
        """An incomplete or non-finite simulator result cannot count as passing."""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "dc.raw"
            prefix = "No. Points: 1\nVariables:\n0 out voltage\nValues:\n"
            for values in ("0 nan\n", "0\n"):
                path.write_text(prefix + values)
                with self.assertRaises(ValueError):
                    VERIFY["read_raw"](path)

    def test_wrong_physical_result_rejects(self):
        """Successful simulation alone cannot authorize an incorrect result."""
        with self.assertRaisesRegex(ValueError, "numerical mismatch"):
            VERIFY["close"](0.9, 1, 1e-6)

    def test_failed_attempt_removes_stale_receipt(self):
        """A failed verification attempt cannot leave an older passing receipt."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = root / "qualification.json"
            evidence.write_text(json.dumps({"status": "pass"}))
            with self.assertRaises(FileNotFoundError):
                VERIFY["qualify"](root / "missing.json", evidence)
            self.assertFalse(evidence.exists())


if __name__ == "__main__":
    unittest.main()
