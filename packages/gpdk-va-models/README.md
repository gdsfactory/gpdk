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

The reusable [optical wave includes and authoring examples](src-python/gpdk_va_models/photonics/examples/wave_helpers/README.md)
cover complex S rows, nonlinear outgoing waves, independent matched sources and
ordinary electrical branches/charge. Shared includes live in `photonics/`; the
nine examples live in `photonics/examples/wave_helpers/`. They are packaged as
source examples outside the production binary catalog. Circulax is the
verification host for them. Adding sources/includes changes the source-closure pin; published artifact wheels
still require fresh qualification against that closure.

The manifest describes each OSDI 0.5 binary, its descriptor, terminals,
parameters, target and checksum. A simulator can load these files directly.
Descriptor names remain stable; the pack identity is
`gpdk-generic-models@0.3.0`. The pack schema version is independent of the Python
package version. GPDK and both model packages use matching release versions.

## Published quantity convention

GPDK publishes `quantity-convention.json` in both the Verilog-A and Python
source packages. Its owner is `https://github.com/gdsfactory/gpdk`, its
convention is `https://github.com/gdsfactory/gpdk/quantity-conventions/optical/1`,
and its version is `1.0.0`. The optical potential and flow root identities are
`https://github.com/gdsfactory/gpdk/quantities/optical-potential` and
`https://github.com/gdsfactory/gpdk/quantities/optical-flow`, both at identity
revision 1. The source declares a continuous optical discipline, potential
`sqrt(W*Ohm)` with absolute tolerance `1e-12`, and flow `sqrt(W/Ohm)` with
absolute tolerance `1e-13`. The descriptor names every physical terminal's
potential unknown and flow row, including electrical terminals in mixed models.

The electrical roots explicitly import a versioned standard electrical
model-library descriptor. Its exact bytes are copied into
`quantity-imports/standard-electrical.json` and pinned by SHA-256. This is a
GPDK publisher choice, not a simulator name rule. Different providers connect
only when they declare the same root identities and physical invariants.
GPDK's `electrical_terminal_role` declares its external electrical terminals as
real lumped potential/flow coordinates: Voltage relative to the shared circuit
node reference, Current positive into the model, with shared potential and
summed flow at a connection. It names the imported voltage/current roots and
requires the continuous electrical discipline. The pinned compiler exports
`DOMAIN_NOT_GIVEN` for its built-in electrical discipline; the exact
source-owned, SHA-pinned companion supplies the continuous-domain assertion.
No unit or name heuristic supplies that assertion for another artifact.

Each optical complex port has real and imaginary terminal coordinates and one
ordered `port_references[i]` slot. The descriptor maps the 19 Python SAX model
ports to their Verilog-A counterparts and publishes the wave coordinates
`U_i=sqrt(R_i)*(a_i+b_i)` and `J_i=(a_i-b_i)/sqrt(R_i)`. `R_i` is a finite
positive real value in Ohms used for coordinate normalization. It is not a
physical modal impedance, and changing it does not renormalize authored S data.
The machine-readable `optical_wave_convention` role identifies the real/imaginary
pair order, incident wave directed toward the model, outgoing wave directed away,
the single-frequency complex-envelope carrier frame, a same-carrier connection
requirement, the named-terminal reference plane and a per-port parameter source
for the shared positive real reference. Its `real_reference_power_wave_v1`
mapping means the formulas above and complex wave magnitude squared in watts.
The role alone grants no particular analysis capability; a host still qualifies
each model and analysis separately.
Run `python packages/gpdk-va-models/generate_quantity_convention.py` after
changing source terminals or disciplines; producer checks require the generated
VA and Python descriptors to be byte-identical. Native pack qualification checks
the compiled terminal natures, units, continuous domain and reference slots
against the exact descriptor. The manifest binds descriptor, import, model
coordinates, compiler, sources and binary hashes; archive and wheel checks
preserve those bytes.

The source-owned `legacy/0.0.3-x86_64-linux.json` profile pins the published
0.0.3 Linux archive, manifest and all 35 artifact hashes. Its 22 optical
models used `cl_optical_potential` and `cl_optical_flow`. The profile permits
only qualified standalone connections within that exact old pack; it publishes
no identity equivalence or migration to the new convention. An old/new optical
connection must reject until a separately qualified GPDK migration is published.
Run `python packages/gpdk-va-models/verify_legacy_profile.py PATH_TO_ARCHIVE`
to verify the original release bytes. Other old platforms need their own exact
profile and qualification. These source changes have not released a new pack or
changed an installed consumer pin.

## Waveguide carrier dispersion

`cl_waveguide` takes `neff` at the fixed reference `center_wavelength_nm`
(default 1550 nm). `wavelength_nm` is the operating carrier and can be swept
independently. The first-order law is
`n(lambda) = neff + (neff - n_group) * (lambda - center) / center`.
It preserves the original phase at the reference and gives constant group index
`n - lambda * dn/dlambda = n_group`, so interferometer fringe spacing follows
`n_group`. This is a local dispersion approximation, not a broadband material fit.

The existing envelope delay remains `length_um * 1e-6 * n_group / c`;
AC modulation adds that delay to the carrier phase. Carrier and modulation
frequencies are distinct. Previously the carrier phase used constant `neff`,
so old artifacts give incorrect fringe spacing when `neff != n_group`.
Rebuild and approve a new manifest pin to use this correction. For a fitted
index at another reference, set `center_wavelength_nm` explicitly; do not bind
it to the swept carrier. Caller requirements include a positive reference
wavelength and nonnegative group delay; artifact domain enforcement is unqualified.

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

CI downloads the checksum-pinned portable compiler built in
[`cdaunt/OpenVAF` run 50505282785](https://github.com/cdaunt/OpenVAF/actions/runs/50505282785).
Permanent release bundles preserve those exact compiler archives after the run
artifacts expire. `compiler.json` pins each platform bundle's URL and SHA-256,
as well as the compiler source identity. Before executing the compiler, CI checks
the bundle checksum, source/target provenance and safe extraction. It then tests
compiler metadata and real-array support, compiles all 54 models for a generic
CPU, and loads every binary to check its
OSDI ABI, descriptor name and terminal count. Native binary architecture and
SHA-256 checks precede loading. Each wheel contains these exact verified files.

On Linux, CI checks every native descriptor and uses Circulax with its OSDI/BOSDI
integration to load resistor, diode and capacitor with the exact current ABI tag.
It checks a resistor divider, diode DC current, RC AC
transfer and RC transient decay against analytic values. The verification
versions and dependencies are pinned in `tools/model-verification/uv.lock`.
The numerical results must pass before publishing Linux artifacts. Circulax is
a verification dependency; the model wheel itself has no runtime dependencies.

macOS and Windows currently receive descriptor/load checks. `qualification.json`
describes the bounded coverage; broader photonic, delay, parameter-domain, noise
and nonlinear dynamic verification remains future work. This is basic producer
verification, not full qualification.

The native dependency audit rejects non-system libraries and checks the declared
minimum runtime versions (glibc 2.34, macOS 13, Windows x86_64). Distribution uses
platform wheels independent of Python's extension ABI. Native archives and
checksums are also attached to GPDK releases.

## Local reproduction

Download the pinned compiler for your platform, or pass `--archive` with a local
copy of that platform's release bundle. Targets are `x86_64-linux`,
`aarch64-macos`, `x86_64-macos` and `x86_64-windows` (use `openvaf-r.exe` on Windows).
The compiler is a build prerequisite, not an installed-package dependency.
Rust, Pixi and a compiler source checkout are unnecessary. Native runtime audits
still use `readelf`, `otool` or a Windows PE dependency inspector:

```sh
python packages/gpdk-va-models/prepare_compiler.py build/compiler --target x86_64-linux
```

Then build and qualify the model pack:

```sh
python packages/gpdk-va-models/build.py --openvaf build/compiler/bin/openvaf-r --output build/models
uv sync --locked --project tools/model-verification
uv run --locked --project tools/model-verification python packages/gpdk-va-models/qualify.py --pack build/models/manifest.json --evidence build/models/qualification.json --circulax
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

## Per-port coordinate references

Photonic catalog models expose one fixed-size real `port_references` array,
ordered by complex optical port. Every element defaults to
`GPDK_OPTICAL_REFERENCE` (`1.0` Ohm); there is no `r0` parameter. Catalog arrays
are instance-scoped. The catalog records complete default arrays and generated
manifest bindings identify their elements as `port_references[0]`, etc.

See the [reference-array contract](../../docs/verilog-a.md#per-port-coordinate-references)
for macro overrides, host validation, complete-array overrides and release gates.
The compiler pin includes fixed-size real parameter-array support and producer
checks for array defaults and overrides. Producer numerical verification pins the
BOSDI source revision making version-only 0.5 loading select the current layout.
Native manifests retain the canonical `osdi-0.5` tag. This intentionally breaks
compatibility with historical 0.5 layouts: the native builder checks the exported
400-byte descriptor size before reading metadata. Qualification, archiving and
wheel packaging require the canonical tag and verified artifact hashes; compiler
source identities remain separate provenance. Browser execution remains separately
qualified.
