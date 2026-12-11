"""Check native runtime compatibility before advertising portable model wheels."""

import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

AUDIT = runpy.run_path(str(Path(__file__).resolve().parents[1] / "distribute.py"))[
    "audit"
]


class RuntimeAuditTests(unittest.TestCase):
    """Reject dependencies that exceed the declared Linux wheel baseline."""

    def test_linux_baseline_accepts_system_libraries(self):
        """A model requiring only the declared baseline remains distributable."""
        output = "Shared library: [libm.so.6]\nShared library: [libc.so.6]\nGLIBC_2.2.5 GLIBC_2.34\n"
        with patch("subprocess.check_output", return_value=output):
            result = AUDIT(Path("model.osdi"), "x86_64-linux")
        self.assertEqual(result["dependencies"], ["libm.so.6", "libc.so.6"])

    def test_newer_glibc_rejects(self):
        """A binary built on a newer host cannot mislabel its required runtime."""
        with patch("subprocess.check_output", return_value="GLIBC_2.35"):
            with self.assertRaisesRegex(ValueError, "newer than 2.34"):
                AUDIT(Path("model.osdi"), "x86_64-linux")

    def test_non_system_library_rejects(self):
        """Build-environment libraries cannot leak into installed model binaries."""
        with patch(
            "subprocess.check_output", return_value="Shared library: [libLLVM.so]"
        ):
            with self.assertRaisesRegex(ValueError, "non-system"):
                AUDIT(Path("model.osdi"), "x86_64-linux")


if __name__ == "__main__":
    unittest.main()
