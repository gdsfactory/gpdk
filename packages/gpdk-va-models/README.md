# Generic Verilog-A models

GPDK owns the Verilog-A sources, catalog, licenses, compiler pins and model
wheel build. The sources live in `src-python/gpdk_va_models/electronics/` and
`src-python/gpdk_va_models/photonics/`. The installed package preserves that
same `electronics/` and `photonics/` layout.

Installing `gpdk[verilog-a]` adds the matching `gpdk-va-models` platform wheel.
Simulator users can install `gpdk-va-models` alone, without layout dependencies.
The companion has no Python runtime dependencies and never compiles or downloads
models during installation. Its `manifest()` function returns the installed
manifest path and the SHA-256 identity pinned when the wheel was built:

```python
import gpdk_va_models

path, sha256 = gpdk_va_models.manifest()
```

The installed sources are accessible with Python's resource API:

```python
from importlib.resources import files

resistor = files("gpdk_va_models") / "electronics" / "resistor.va"
waveguide = files("gpdk_va_models") / "photonics" / "waveguide.va"
```

The manifest describes each OSDI 0.5 binary, its descriptor, terminals,
parameters, target and checksum. A simulator can load these files directly.
Descriptor names and physical equations are unchanged; the pack identity is
`gpdk-generic-models@0.2.0`. The pack schema version is independent of the Python
package version. GPDK and both model packages use matching release versions.

## Supported artifact platforms

| Platform | Model-wheel requirement |
| --- | --- |
| Linux | x86_64 with glibc 2.34 or newer |
| macOS | arm64 or x86_64, macOS 13 or newer |
| Windows | x86_64, Windows 10 / Server 2022 or newer |

Linux ARM, Alpine/musl, Windows ARM and older runtimes do not currently have
model wheels. Python dependency markers cannot distinguish glibc versions or
musl, so marking only an operating system and CPU would not solve that limit.
The audit checks actual GLIBC symbol versions before assigning the Linux wheel
tag. Source builds never silently fall back to compiling models at install time.
Use `uv sync` for development before the matching companion has been published;
a plain `pip install -e .` needs the matching Python model wheel. Installing
`gpdk[verilog-a]` additionally requires a supported VA wheel.

Users on other hosts can download the Verilog-A sources and compile them
explicitly with an OpenVAF-r build for their platform, then load the resulting
OSDI files in their simulator. For example, from a source checkout:

```sh
openvaf-r --target_cpu generic packages/gpdk-va-models/src-python/gpdk_va_models/electronics/resistor.va -o resistor.osdi
```

Keep the shared `.vams` includes alongside the photonic sources. The supplied
pack builder and wheel verification cover only the supported targets above;
other builds require their own toolchain and verification. The companion is an optional dependency within the supported distribution scope.

## Producer verification

CI builds the pinned `cdaunt/OpenVAF` fork with its locked compiler toolchain,
compiles all 35 models for a generic CPU, and loads every binary to check its
OSDI ABI, descriptor name and terminal count. Native binary architecture and
SHA-256 checks precede loading. Each wheel contains these exact verified files.

On Linux, CI additionally builds the public VACASK revision pinned in
`vacask.json`, using the locked `tools/model-verification/pixi.lock` environment. A pinned
build-only patch selects shared Boost libraries for that environment; it changes
no simulator equations. VACASK loads every model and checks a resistor divider,
diode DC current, RC AC transfer and RC transient step response against analytic
values. The numerical results must pass before publishing Linux artifacts.
macOS and Windows currently receive descriptor/load checks, without VACASK
numerical checks. `qualification.json` describes the bounded coverage; broader
photonic, delay, parameter-domain, noise and nonlinear dynamic verification
remains future work. This is basic producer verification, not full qualification.

The native dependency audit rejects non-system libraries and checks the declared
minimum runtime versions (glibc 2.34, macOS 13, Windows x86_64). Distribution uses
platform wheels independent of Python's extension ABI. Native archives and
checksums are also attached to GPDK releases.

## Local reproduction

Select an explicit OpenVAF-r executable built from `compiler.json`. It is a
build prerequisite, not an installed-package dependency:

```sh
python packages/gpdk-va-models/build.py --openvaf /path/to/openvaf-r --output build/models
pixi install --locked --manifest-path tools/model-verification/pixi.toml
pixi run --manifest-path tools/model-verification/pixi.toml python packages/gpdk-va-models/prepare_vacask.py --source build/vacask-verifier --openvaf /path/to/openvaf-r
pixi run --manifest-path tools/model-verification/pixi.toml python packages/gpdk-va-models/qualify.py --pack build/models/manifest.json --evidence build/models/qualification.json --vacask build/vacask-verifier/build/simulator/vacask
python packages/gpdk-va-models/distribute.py --manifest build/models/manifest.json --qualification build/models/qualification.json --release-tag gpdk-candidate --output build/audited
```

Extract the audited archive into a fresh directory, set `GPDK_VA_MODELS_PACK` to
that directory, then run `python -m build --wheel packages/gpdk-va-models`.
The wheel builder rejects absent verification, mismatched source/catalog/builder
hashes, incomplete inventories, wrong architectures and changed binaries.
Companion build output is stored outside the GPDK package tree.

For source development, `uv` explicitly selects the local editable companion
through GPDK's source override. This contains sources only; calling `manifest()`
requires an installed artifact wheel and gives a clear error otherwise.
Tag release workflows publish companion wheels before the main package and
support retrying an existing tag. Package publication follows the repository's
normal version-bump and release process.
