"""Source inventory and transactional standalone-pack build checks."""

import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PACK = Path(__file__).resolve().parents[1]
SOURCES = PACK / "src-python/gpdk_va_models"
SPEC = importlib.util.spec_from_file_location("base_va_build", PACK / "build.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)
GENERATOR_SPEC = importlib.util.spec_from_file_location(
    "sax_va_generator", PACK / "generate_sax_models.py"
)
generator = importlib.util.module_from_spec(GENERATOR_SPEC)
GENERATOR_SPEC.loader.exec_module(generator)


class BaseModelsVa(unittest.TestCase):
    """Verify source inventory and transactional target-aware builds."""

    def test_optical_discipline_keeps_circuitsim_base_natures(self):
        """Pin the shared optical nature names used by CircuitSim."""
        source = (SOURCES / "photonics/photonic_disciplines.vams").read_text()
        for nature in ("optical_potential", "optical_flow"):
            self.assertRegex(source, rf"(?m)^nature {nature};$")
        discipline = re.search(r"(?ms)^discipline optical;(.*?)^enddiscipline$", source)
        self.assertIsNotNone(discipline)
        self.assertEqual(
            re.findall(r"^\s*(potential|flow)\s+(\w+);$", discipline.group(1), re.M),
            [("potential", "optical_potential"), ("flow", "optical_flow")],
        )

    def test_complete_declared_inventory_and_unit_defaults(self):
        """Preserve every source, parameter default and physical declaration."""
        catalog = json.loads((PACK / "catalog.json").read_text())
        models = catalog["models"]
        self.assertEqual(len(models), 54)
        self.assertEqual(len(catalog["former_catalog_disposition"]), 26)
        self.assertEqual(
            {m["source"] for m in models},
            {p.relative_to(SOURCES).as_posix() for p in SOURCES.glob("*/*.va")},
        )
        defines = dict(
            re.findall(
                r"`define (GPDK_OPTICAL_REFERENCE) ([0-9.]+)",
                (SOURCES / "photonics/photonic_disciplines.vams").read_text(),
            )
        )
        for model in models:
            source = (SOURCES / model["source"]).read_text()
            declared = {}
            for name, bounds, value in re.findall(
                r"parameter real (\w+)(\[0:\d+\])?\s*=([^;]+);", source
            ):
                value = value.split(" from ")[0].strip()
                values = value[2:-1].split(",") if bounds else [value]
                parsed = [
                    float(defines[v.strip()[1:]] if v.strip().startswith("`") else v)
                    for v in values
                ]
                if bounds:
                    self.assertEqual(len(parsed), int(bounds[3:-1]) + 1)
                declared[name] = parsed if bounds else parsed[0]
            if model["domain"] == "photonics":
                self.assertNotIn("r0", declared)
                self.assertNotIn("parameter_default_bindings", model)
                count = sum(bool(re.fullmatch(r"p\d+_re", p)) for p in model["ports"])
                self.assertEqual(
                    model["optical_port_references"],
                    [f"port_references[{i}]" for i in range(count)],
                )
            self.assertEqual(model["parameters"], declared, model["id"])
            self.assertEqual(set(declared), set(model["parameter_units"]))
            self.assertEqual(set(declared), set(model["parameter_domains"]))
            self.assertFalse(model["pure_recomputing_eval"])
        self.assertEqual(
            sum(m["origin"] == "maintained_verilog_a_source" for m in models), 24
        )

    def test_optical_catalog_and_examples_use_one_reference_array(self):
        """Keep the shared default and one real array across all optical sources."""
        sources = list((SOURCES / "photonics").rglob("*.va"))
        self.assertEqual(len(sources), 51)
        for path in sources:
            with self.subTest(source=path.relative_to(SOURCES)):
                source = path.read_text()
                arrays = re.findall(
                    r"parameter real port_references\[0:(\d+)\]\s*=\s*'\{([^}]+)\};",
                    source,
                )
                self.assertEqual(len(arrays), 1)
                upper, defaults = arrays[0]
                self.assertEqual(
                    [value.strip() for value in defaults.split(",")],
                    ["`GPDK_OPTICAL_REFERENCE"] * (int(upper) + 1),
                )
                self.assertNotRegex(
                    source, r"parameter real (?:r0|reference_(?:p\d+|[pqrs]))\b"
                )
                self.assertNotRegex(source, r"port_references\[\d+\].*from ")

    def test_sax_ports_use_shared_power_wave_equations(self):
        """Keep generated SAX terminals and sparse rows aligned with the catalog."""
        catalog = json.loads((PACK / "catalog.json").read_text())
        sax_models = [m for m in catalog["models"] if m["id"].startswith("sax_")]
        self.assertEqual(len(sax_models), 19)
        for model in sax_models:
            with self.subTest(model=model["id"]):
                source = (SOURCES / model["source"]).read_text()
                self.assertIn('`include "optical_waves.vams"', source)
                self.assertIn("`SROW_TERM(", source)
                self.assertEqual(source.count("`WAVE_QUAD("), len(model["ports"]))
                self.assertEqual(source.count("`READ_WAVE("), len(model["ports"]) // 2)
                module = re.search(r"module \w+\(([^)]+)\);", source)
                self.assertIsNotNone(module)
                self.assertEqual(
                    [port.strip() for port in module.group(1).split(",")],
                    model["ports"],
                )

    def test_sax_generated_sources_and_catalog_are_current(self):
        """Regeneration must reproduce every committed SAX source and catalog entry."""
        with tempfile.TemporaryDirectory() as directory:
            generated = Path(directory)
            generated_catalog = generated / "catalog.json"
            generated_catalog.write_bytes((PACK / "catalog.json").read_bytes())
            generated_sources = generated / "photonics"
            generated_sources.mkdir()
            with (
                mock.patch.object(generator, "CATALOG", generated_catalog),
                mock.patch.object(generator, "SOURCES", generated_sources),
            ):
                generator.main()
            self.assertEqual(
                generated_catalog.read_bytes(), (PACK / "catalog.json").read_bytes()
            )
            self.assertNotIn(b"\r\n", generated_catalog.read_bytes())
            for name in generator.MODELS:
                with self.subTest(model=name):
                    self.assertEqual(
                        (generated_sources / f"sax_{name}.va").read_bytes(),
                        (SOURCES / "photonics" / f"sax_{name}.va").read_bytes(),
                    )
                    self.assertNotIn(
                        b"\r\n", (generated_sources / f"sax_{name}.va").read_bytes()
                    )

    @unittest.skipIf(os.name == "nt", "fixture executable uses a POSIX shebang")
    def test_browser_linker_keeps_its_dispatch_name(self):
        """Keep the explicit Wasm linker identity and reject malformed output."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            linker = root / "lld"
            linker.write_text("fixture")
            wasm_ld = root / "wasm-ld"
            wasm_ld.symlink_to(linker)
            compiler = root / "compiler"
            compiler.write_text(
                f"#!{sys.executable}\n"
                "import os,sys\nfrom pathlib import Path\n"
                "if '--version' in sys.argv: print('fixture compiler')\n"
                "else:\n"
                " assert Path(os.environ['OPENVAF_WASM_LD']).name == 'wasm-ld'\n"
                " assert sys.argv[1:3] == ['--target','wasm32-unknown-emscripten']\n"
                " Path(sys.argv[-1]).write_bytes(bytes([0,97,115,109,1,0,0,0]))\n"
            )
            compiler.chmod(0o755)
            manifest = builder.build(
                compiler,
                root / "pack",
                target="browser",
                wasm_ld=wasm_ld,
                compiler_provenance="source+patch-sha256",
                compiler_runtime_provenance='{"runtime":"sha256"}',
            )
            data = json.loads(manifest.read_text())
            self.assertEqual(len(data["artifacts"]), 54)
            self.assertEqual(
                {artifact["abi"] for artifact in data["artifacts"]},
                {"osdi-0.5"},
            )
            self.assertEqual(
                data["provenance"]["compiler_provenance"], "source+patch-sha256"
            )
            self.assertEqual(
                data["provenance"]["compiler_runtime_provenance"],
                '{"runtime":"sha256"}',
            )
            source = next(model for model in data["models"] if model["id"] == "source")
            self.assertEqual(source["optical_role"], "matched_source")
            self.assertEqual(source["optical_port_references"], ["port_references[0]"])
            catalog = json.loads((PACK / "catalog.json").read_text())
            expected_references = {
                model["id"]: model.get("optical_port_references")
                for model in catalog["models"]
            }
            for model in data["models"]:
                self.assertEqual(
                    model.get("optical_port_references"),
                    expected_references[model["id"]],
                )
            self.assertEqual(
                {a["target"] for a in data["artifacts"]}, {"wasm32-unknown-emscripten"}
            )
            self.assertIn("header only", data["provenance"]["validation"])
            self.assertEqual(data["provenance"]["wasm_ld"], str(wasm_ld.absolute()))
            self.assertEqual(
                data["provenance"]["wasm_ld_sha256"], builder.digest(linker)
            )
            # Compiler success alone must not publish a malformed browser pack.
            compiler.write_text(
                compiler.read_text().replace(
                    "bytes([0,97,115,109,1,0,0,0])", "b'not wasm'"
                )
            )
            with self.assertRaisesRegex(ValueError, "WebAssembly module"):
                builder.build(
                    compiler, root / "bad-pack", target="browser", wasm_ld=wasm_ld
                )
            self.assertFalse((root / "bad-pack").exists())

    def test_browser_requires_an_explicit_existing_linker(self):
        """Reject missing browser toolchains before compiling."""
        with self.assertRaisesRegex(ValueError, "explicit Emscripten"):
            builder.build(Path("missing"), Path("missing-output"), target="browser")
        with self.assertRaisesRegex(ValueError, "linker does not exist"):
            builder.build(
                Path("missing"),
                Path("missing-output"),
                target="browser",
                wasm_ld=Path("missing-linker"),
            )

    def test_native_loader_rejects_other_descriptor_layouts_before_reading(self):
        """Version 0.5 alone must not authorize reading an incompatible descriptor."""
        import ctypes

        for size in (0, 392, 408):
            values = {
                "OSDI_VERSION_MAJOR": 0,
                "OSDI_VERSION_MINOR": 5,
                "OSDI_DESCRIPTOR_SIZE": size,
            }
            with (
                self.subTest(size=size),
                mock.patch.object(ctypes, "CDLL"),
                mock.patch.object(
                    ctypes.c_uint32,
                    "in_dll",
                    side_effect=lambda library, name, values=values: ctypes.c_uint32(
                        values[name]
                    ),
                ),
                self.assertRaisesRegex(
                    ValueError, "incompatible OSDI descriptor layout"
                ),
            ):
                builder.validate_artifact(Path("model.osdi"), "not_read", 2)

    def test_native_target_matches_rust_platform_names(self):
        """Normalize platform names to the public loader contract."""
        for machine, system, expected in [
            ("AMD64", "win32", "x86_64-windows"),
            ("arm64", "darwin", "aarch64-macos"),
            ("x86_64", "darwin", "x86_64-macos"),
            ("x86_64", "linux", "x86_64-linux"),
        ]:
            with (
                mock.patch.object(builder.platform, "machine", return_value=machine),
                mock.patch.object(builder.sys, "platform", system),
            ):
                self.assertEqual(builder.native_target(), expected)

    def test_mislabeled_binary_rejected_before_loading(self):
        """Reject the wrong binary format before executing its callbacks."""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "model.osdi"
            elf = bytearray(64)
            elf[:6] = b"\x7fELF\x02\x01"
            elf[18:20] = (62).to_bytes(2, "little")
            path.write_bytes(elf)
            builder.validate_binary(path, "x86_64-linux")
            with self.assertRaisesRegex(ValueError, "architecture"):
                builder.validate_binary(path, "x86_64-windows")
            with self.assertRaisesRegex(ValueError, "unsupported"):
                builder.validate_binary(path, "aarch64-windows")

    def test_macos_architectures_cannot_be_interchanged(self):
        """Distinguish native macOS architectures."""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "model.osdi"
            for target, cpu, other in (
                ("x86_64-macos", 0x01000007, "aarch64-macos"),
                ("aarch64-macos", 0x0100000C, "x86_64-macos"),
            ):
                macho = bytearray(32)
                macho[:4] = b"\xcf\xfa\xed\xfe"
                macho[4:8] = cpu.to_bytes(4, "little")
                path.write_bytes(macho)
                builder.validate_binary(path, target)
                with self.assertRaisesRegex(ValueError, "architecture"):
                    builder.validate_binary(path, other)

    @unittest.skipIf(os.name == "nt", "fixture executable uses a POSIX shebang")
    def test_failed_compilation_does_not_publish_manifest_or_partial_pack(self):
        """Preserve installed artifacts when a new build fails."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            compiler = root / "compiler"
            compiler.write_text(
                f'#!{sys.executable}\nimport sys\nif "--version" in sys.argv: print("fixture compiler")\nelse: sys.exit(7)\n'
            )
            compiler.chmod(0o755)
            with self.assertRaises(RuntimeError):
                builder.build(compiler, root / "output")
            self.assertFalse((root / "output").exists())
            self.assertEqual([p.name for p in root.iterdir()], ["compiler"])
            existing = root / "output"
            existing.mkdir()
            (existing / "manifest.json").write_text("preserve installed manifest")
            with self.assertRaises(ValueError):
                builder.build(compiler, existing)
            self.assertEqual(
                (existing / "manifest.json").read_text(), "preserve installed manifest"
            )


if __name__ == "__main__":
    unittest.main()
