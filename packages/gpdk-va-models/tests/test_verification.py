"""Check verifier result parsing and failure boundaries without a simulator."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path

VERIFY = runpy.run_path(str(Path(__file__).resolve().parents[1] / "qualify.py"))


class VerificationTests(unittest.TestCase):
    """Reject incorrect or incomplete numerical evidence."""

    def test_complex_reference_values(self):
        """AC verification compares physical complex values, including phase."""
        self.assertEqual(VERIFY["close"](0.5 - 0.5j, 0.5 - 0.5j, 1e-8), 0)
        with self.assertRaisesRegex(ValueError, "numerical mismatch"):
            VERIFY["close"](0.5 + 0.5j, 0.5 - 0.5j, 1e-8)

    def test_nonfinite_results_reject(self):
        """NaN and infinity cannot become passing numerical evidence."""
        for value in (float("nan"), float("inf"), complex(1, float("nan"))):
            with self.subTest(value=value), self.assertRaises(ValueError):
                VERIFY["close"](value, 1.0, 1e-6)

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
