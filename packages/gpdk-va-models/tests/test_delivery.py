"""Check packaging rejection and installed-manifest identity boundaries."""

import hashlib
import importlib.util
import json
import os
import runpy
import tempfile
import tomllib
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class DeliveryTests(unittest.TestCase):
    """Use synthetic artifacts only to test packaging, never physical admission."""

    @classmethod
    def setUpClass(cls):
        """Load packaging helpers without executing setuptools commands."""
        with patch("setuptools.setup"):
            cls.packaging = runpy.run_path(str(ROOT / "setup.py"))

    def test_source_install_cannot_produce_an_empty_wheel(self):
        """A source-only checkout must not silently install unusable models."""
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "GPDK_VA_MODELS_PACK"):
                self.packaging["qualified_pack"]()

    def test_package_data_covers_maintained_verilog_a_sources(self):
        """Keep every maintained VA include available in an installed wheel."""
        source = ROOT / "src-python/gpdk_va_models"
        settings = tomllib.loads((ROOT / "pyproject.toml").read_text())
        patterns = settings["tool"]["setuptools"]["package-data"]["gpdk_va_models"]
        for path in source.rglob("*"):
            if path.suffix not in {".va", ".vams"}:
                continue
            relative = PurePosixPath(path.relative_to(source).as_posix())
            with self.subTest(source=relative):
                self.assertTrue(any(relative.match(pattern) for pattern in patterns))

    def test_passing_receipt_must_match_exact_manifest(self):
        """A passing result for a different build cannot authorize packaging."""
        with tempfile.TemporaryDirectory() as temporary:
            pack = Path(temporary)
            (pack / "manifest.json").write_text("{}")
            (pack / "qualification.json").write_text(
                json.dumps({"status": "pass", "manifest_sha256": "0" * 64})
            )
            with patch.dict(os.environ, {"GPDK_VA_MODELS_PACK": str(pack)}):
                with self.assertRaisesRegex(ValueError, "exact manifest"):
                    self.packaging["qualified_pack"]()

    def test_installed_manifest_uses_embedded_pin(self):
        """Changing package data does not silently generate a new trusted identity."""
        spec = importlib.util.spec_from_file_location(
            "gpdk_va_models", ROOT / "src-python/gpdk_va_models/__init__.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "data").mkdir()
            manifest = root / "data/manifest.json"
            manifest.write_bytes(b"original")
            pin = hashlib.sha256(manifest.read_bytes()).hexdigest()
            import types

            identity = types.ModuleType("gpdk_va_models._identity")
            identity.MANIFEST_SHA256 = pin
            with (
                patch.object(module, "__file__", str(root / "__init__.py")),
                patch.dict("sys.modules", {"gpdk_va_models._identity": identity}),
            ):
                self.assertEqual(module.manifest(), (manifest, pin))
                manifest.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "release pin"):
                    module.manifest()


if __name__ == "__main__":
    unittest.main()
