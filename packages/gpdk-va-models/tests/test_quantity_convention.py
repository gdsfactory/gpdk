"""Exact source convention and old-release boundary tests."""

import copy
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
ROOT = PACK.parents[1]


def load(name, path):
    """Import a producer script from its source path."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load("quantity_builder", PACK / "build.py")
generator = load("quantity_generator", PACK / "generate_quantity_convention.py")
legacy = load("legacy_profile", PACK / "verify_legacy_profile.py")


class QuantityConventionTests(unittest.TestCase):
    """Exercise descriptor generation, pack binding, and legacy boundaries."""

    def test_va_and_python_publish_exact_generated_descriptor(self):
        """Both packages carry the exact descriptor generated from VA sources."""
        source = (PACK / "quantity-convention.json").read_bytes()
        python = (
            ROOT / "packages/gpdk-py-models/src/gpdk_py_models/quantity-convention.json"
        ).read_bytes()
        self.assertEqual(source, python)
        self.assertNotIn(b"\r\n", source)
        descriptor = json.loads(source)
        self.assertEqual(descriptor, generator.build())
        body = {key: value for key, value in descriptor.items() if key != "provenance"}
        self.assertEqual(
            descriptor["provenance"]["descriptor_sha256"],
            hashlib.sha256(generator.canonical_bytes(body)).hexdigest(),
        )
        self.assertEqual(
            builder.source_convention()[1], hashlib.sha256(source).hexdigest()
        )

    def test_every_terminal_and_optical_reference_has_one_declared_coordinate(self):
        """Map every catalog terminal and ordered optical reference once."""
        descriptor, _ = builder.source_convention()
        catalog = json.loads((PACK / "catalog.json").read_text())
        coordinates = descriptor["coordinates"]
        ports = descriptor["optical_ports"]
        self.assertEqual(
            len(coordinates), sum(len(m["ports"]) for m in catalog["models"])
        )
        self.assertEqual(
            len({(c["model"], c["terminal"]) for c in coordinates}), len(coordinates)
        )
        for model in catalog["models"]:
            with self.subTest(model=model["id"]):
                self.assertEqual(
                    [c["terminal"] for c in coordinates if c["model"] == model["id"]],
                    model["ports"],
                )
                self.assertEqual(
                    [p["reference_slot"] for p in ports if p["model"] == model["id"]],
                    model.get("optical_port_references", []),
                )
        self.assertEqual(
            len(descriptor["python_sax_ports"]),
            sum(
                len(m.get("optical_port_references", []))
                for m in catalog["models"]
                if m["id"].startswith("sax_")
            ),
        )

    def test_typed_optical_role_has_explicit_wave_and_reference_semantics(self):
        """Publish the optical role independently of nature names or units."""
        descriptor, _ = builder.source_convention()
        role = descriptor["optical_wave_convention"]
        self.assertEqual(role["schema"], "gdsf-circuitsim.optical-wave-role/1")
        self.assertEqual(role["quadrature_order"], ["real", "imaginary"])
        self.assertEqual(role["wave_mapping"], "real_reference_power_wave_v1")
        self.assertEqual(
            role["orientation"],
            {
                "incident": "toward_model",
                "outgoing": "away_from_model",
            },
        )
        self.assertEqual(role["carrier"]["matching"], "same_carrier_required")
        self.assertEqual(
            role["reference"],
            {
                "source": "per_port_parameter",
                "slot_field": "optical_ports[].reference_slot",
                "unit": "Ohm",
                "domain": "finite_positive_real",
                "shared_by_quadratures": True,
                "meaning": "coordinate_normalization_not_modal_impedance",
            },
        )
        coordinate_keys = {
            (coordinate["model"], coordinate["terminal"]): coordinate
            for coordinate in descriptor["coordinates"]
        }
        for port in descriptor["optical_ports"]:
            for terminal in (port["real"], port["imaginary"]):
                coordinate = coordinate_keys[(port["model"], terminal)]
                self.assertEqual(coordinate["discipline"], role["discipline"])
                self.assertEqual(
                    coordinate["unknown"]["nature"], role["potential_nature"]
                )
                self.assertEqual(coordinate["row"]["nature"], role["flow_nature"])

    def test_typed_electrical_role_uses_exact_imported_roots(self):
        """Ensure electrical identities and invariants match the pinned import."""
        descriptor, _ = builder.source_convention()
        imported = json.loads(
            (PACK / "quantity-imports/standard-electrical.json").read_text()
        )
        role = descriptor["electrical_terminal_role"]
        self.assertEqual(
            role,
            {
                "schema": "gdsf-circuitsim.electrical-terminal-role/1",
                "discipline": "electrical",
                "potential_nature": "voltage",
                "flow_nature": "current",
                "terminal_role": "lumped_potential_flow",
                "potential_reference": "shared_circuit_node_reference",
                "flow_orientation": "positive_into_model",
                "connection_rule": "shared_value_summed_contribution",
            },
        )
        discipline = next(
            d for d in descriptor["disciplines"] if d["key"] == role["discipline"]
        )
        self.assertEqual(discipline, imported["disciplines"][0])
        self.assertEqual(discipline["domain"], "continuous")
        roots = {n["key"]: n for n in imported["natures"]}
        for nature in descriptor["natures"]:
            if nature["key"] in (role["potential_nature"], role["flow_nature"]):
                for field in ("identity", "identity_revision", "unit"):
                    self.assertEqual(nature[field], roots[nature["key"]][field])
        electrical = [
            c
            for c in descriptor["coordinates"]
            if c["discipline"] == role["discipline"]
        ]
        self.assertTrue(electrical)
        for coordinate in electrical:
            self.assertEqual(coordinate["layout"], "real")
            self.assertEqual(
                coordinate["unknown"],
                {
                    "nature": role["potential_nature"],
                    "member": "potential",
                },
            )
            self.assertEqual(
                coordinate["row"],
                {
                    "nature": role["flow_nature"],
                    "member": "flow",
                },
            )

    def test_pack_rejects_descriptor_import_and_coordinate_changes(self):
        """Reject altered convention bytes and coordinate inventories."""
        descriptor, sha = builder.source_convention()
        catalog = json.loads((PACK / "catalog.json").read_text())
        with tempfile.TemporaryDirectory() as temporary:
            pack = Path(temporary)
            (pack / "quantity-imports").mkdir()
            (pack / "quantity-convention.json").write_bytes(
                (PACK / "quantity-convention.json").read_bytes()
            )
            (pack / "quantity-imports/standard-electrical.json").write_bytes(
                (PACK / "quantity-imports/standard-electrical.json").read_bytes()
            )
            (pack / "legacy").mkdir()
            (pack / "legacy/0.0.3-x86_64-linux.json").write_bytes(
                (PACK / "legacy/0.0.3-x86_64-linux.json").read_bytes()
            )
            metadata = {
                "quantity_convention": {
                    "path": "quantity-convention.json",
                    "sha256": sha,
                    "owner": descriptor["owner"],
                    "convention": descriptor["convention"],
                    "version": descriptor["version"],
                },
                "quantity_imports": [
                    {
                        "path": "quantity-imports/standard-electrical.json",
                        "sha256": descriptor["imports"][0]["sha256"],
                    }
                ],
                "models": [
                    {"id": model["id"], "quantity_coordinates": model["ports"]}
                    for model in catalog["models"]
                ],
            }
            path = pack / "manifest.json"
            builder.verify_pack_convention(path, metadata, catalog)
            changed = copy.deepcopy(metadata)
            changed["models"][0]["quantity_coordinates"] = []
            with self.assertRaisesRegex(ValueError, "coordinate inventory"):
                builder.verify_pack_convention(path, changed, catalog)
            changed = copy.deepcopy(metadata)
            changed["models"].append(copy.deepcopy(changed["models"][0]))
            with self.assertRaisesRegex(ValueError, "coordinate inventory"):
                builder.verify_pack_convention(path, changed, catalog)
            descriptor_path = pack / "quantity-convention.json"
            descriptor_path.write_bytes(descriptor_path.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "exact source identity"):
                builder.verify_pack_convention(path, metadata, catalog)
            descriptor_path.write_bytes(
                (PACK / "quantity-convention.json").read_bytes()
            )
            imported = pack / "quantity-imports/standard-electrical.json"
            imported.write_bytes(imported.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "exact source identity"):
                builder.verify_pack_convention(path, metadata, catalog)

    def test_legacy_profile_rejects_unknown_and_changed_artifacts(self):
        """Keep the old profile pinned to its complete artifact inventory."""
        profile = json.loads(legacy.PROFILE.read_text())
        self.assertEqual(profile["package_version"], "0.0.3")
        self.assertEqual(
            profile["legacy_optical"]["cross_release"],
            "reject; no old/new identity migration published",
        )
        artifacts = [
            {
                "id": key,
                "path": value["path"],
                "sha256": value["sha256"],
                "target": profile["target"],
                "abi": profile["abi"],
            }
            for key, value in profile["artifacts"].items()
        ]
        manifest = {
            "id": profile["pack_id"],
            "version": profile["pack_version"],
            "artifacts": artifacts,
            "models": [
                {
                    "id": key,
                    **(
                        {"optical_port_references": []}
                        if key in profile["legacy_optical"]["models"]
                        else {}
                    ),
                }
                for key in profile["artifacts"]
            ],
        }
        legacy.verify_inventory(profile, manifest)
        changed = copy.deepcopy(manifest)
        changed["artifacts"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "artifact inventory"):
            legacy.verify_inventory(profile, changed)
        changed = copy.deepcopy(manifest)
        changed["artifacts"].append({**artifacts[0], "id": "unknown"})
        with self.assertRaisesRegex(ValueError, "artifact inventory"):
            legacy.verify_inventory(profile, changed)

    @unittest.skipUnless(
        os.environ.get("GPDK_LEGACY_ARCHIVE"), "release archive not supplied"
    )
    def test_exact_published_legacy_archive(self):
        """Accept only the byte-identical published legacy archive."""
        archive = Path(os.environ["GPDK_LEGACY_ARCHIVE"])
        self.assertEqual(len(legacy.verify_archive(archive)["artifacts"]), 35)
        with tempfile.TemporaryDirectory() as temporary:
            changed = Path(temporary) / archive.name
            changed.write_bytes(archive.read_bytes() + b"changed")
            with self.assertRaisesRegex(ValueError, "archive differs"):
                legacy.verify_archive(changed)


if __name__ == "__main__":
    unittest.main()
