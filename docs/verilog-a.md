# Verilog-A models

`gpdk[verilog-a]` installs the optional `gpdk-va-models` package. It contains
Verilog-A sources, shared includes and qualified OSDI binaries; installation does
not compile models. See the [package guide](https://github.com/gdsfactory/gpdk/tree/main/packages/gpdk-va-models).

The source package now also contains optical authoring examples under
`gpdk_va_models/photonics/examples/wave_helpers/`, with shared
`optical_waves.vams`, `optical_math.vams` and `photonic_disciplines.vams` alongside
the photonic catalog. These are source examples with bounded local verification;
they do not extend the binary inventory automatically. The 19 SAX optical ports
in the production catalog use the same power-wave helpers.

## SAX optical base-model ports

The production catalog adds `sax_*` Verilog-A ports for all 19 fixed-port
optical models exported by SAX 0.18.2. The public Python counterparts are in
`gpdk_py_models.sax_models`. Each Verilog-A module uses real and imaginary
optical terminals, one `port_references` array, and the shared `SROWN`,
`SROW_TERM` and `WAVE_QUAD` power-wave equations. SAX optical order maps `o1`
through `o4` to `p0` through `p3`; `sax_ideal_probe` maps `in`, `out`,
`tap_fwd`, `tap_bwd` in that order. The generator is
`packages/gpdk-va-models/generate_sax_models.py`.

The Verilog-A `wl` parameter is a local wavelength in micrometers; a caller
must set it for each carrier when sweeping. The dispersive MMI functions use
the independent Gaussian response from
[SAX main commit 4cd9c77](https://github.com/gdsfactory/sax/commit/4cd9c77),
so scalar evaluation and a wavelength sweep agree. VA parameters are real, and the documented
parameter domains describe the supported physical subset of SAX inputs.
Compilation and producer descriptor checks cover the new sources; optical
numerical qualification for each analysis and host remains a separate gate.

## Natures and disciplines

`photonic_disciplines.vams` is the shared source of optical quantity definitions:

| Discipline | Potential nature / accessor | Flow or residual nature / accessor |
| --- | --- | --- |
| `optical` | `optical_potential` / `OpticalPotential`, `sqrt(W*Ohm)` | `optical_flow` / `OpticalFlow`, `sqrt(W/Ohm)` |
| `optical_amplitude` | `cl_wave_amplitude` / `OpticalAmplitude`, `sqrt(W)` | `cl_wave_residual` / `OpticalResidual`, `W^0.5` |
| `cl_current_state` | `cl_current_value` / `StateCurrent`, `A` | `cl_current_residual` / `CurrentResidual`, `ampere` |

The file includes tolerances and an include guard. `optical_waves.vams` includes
it, so authored models share one definition. The equivalent unit spellings on
state/residual pairs are intentional compiler-compatibility choices. These
natures are source declarations compiled into OSDI metadata, not definitions
supplied by Circulax at simulation time.

GPDK also publishes the versioned [quantity convention](../packages/gpdk-va-models/README.md#published-quantity-convention)
beside both VA and Python sources. It declares stable optical root identities,
potential/flow placement, every catalog terminal coordinate, per-port reference
roles and the SAX-to-VA port mapping. The simulator validates those declarations
against compiled metadata and connects providers by declared identity and
physical invariants. The exact 0.0.3 legacy profile is standalone-only; it does
not equate its old `cl_optical_*` names with the new optical identities.
The descriptor also gives GPDK's electrical terminals an explicit typed role:
real Voltage potential relative to the shared circuit reference and Current
flow positive into the model. GPDK imports the standard electrical roots by
exact descriptor hash and declares a continuous shared-potential/summed-flow
discipline for those terminals.

## Authoring examples

| Example | Behavior |
| --- | --- |
| `waveguide.va` | Reciprocal complex S rows, carrier phase/loss and envelope delay |
| `attenuator.va` | Nonlinear outgoing waves depending on incident power from both directions |
| `source.va` | Independent matched I/Q source with optional electrical modulation |
| `matched_source.va` | Three-terminal form for the present Circulax carrier-SP source role |
| `rc_source.va` | Private electrical node, named branch and capacitor charge driving an optical field |
| `reflector.va` | Reflection used to verify simultaneous nonlinear feedback |
| `constant_waveguide.va` | Constant index, memoryless negative-phase transport |
| `asymmetric.va` | Explicit complex row-major two-port S |
| `coupler.va` | Lossless four-port S with independent port references |

For each quadrature, an independent matched source contributes:

```verilog
OpticalFlow(p) <+ OpticalPotential(p)/port_references[0] - 2*u/sqrt(port_references[0]);
```

With `U=sqrt(port_references[0])*(a+b)` and `J=(a-b)/sqrt(port_references[0])`, this enforces
`b=u` while absorbing returns. For complex `u=ur+j*ui`, emitted power is `ur*ur+ui*ui` watts. There is
no special optical-source runtime primitive. Ordinary VA produces F/Q and unknown
Jacobians, which OSDI hosts execute.

The full source guide explains the macro API, normalization, model-scoped
parameters, working syntax and unsupported constructs. Its location in a checkout
is `packages/gpdk-va-models/src-python/gpdk_va_models/photonics/examples/wave_helpers/README.md`.
The measured compiler requires separate real/imaginary planes and literal array
indices. Includes cannot introduce a complex `a[port]` type or new `smatrix`
grammar.

`SROWN(br, bi, terms)` expands a statically authored row of any length. Nested
`SROW_TERM(br, bi, sr, si, ar, ai)` calls list its nonzero complex products;
omitted columns are zero. The row resets both outputs on every evaluation.
`SROW2`, `SROW3` and `SROW4` are two-, three- and four-term convenience wrappers
over the same implementation. This gives sparse equation
generation without runtime matrix indexing or implicit array initialization.

Circulax is the verification host for these examples. Wider host/analysis
support, driven optical HB and arbitrary state initialization remain separate
qualification work. Reusable VA authoring is useful independently of adopting a
CMOD frontend.

The separate `photonics/examples/inline_table/` experiment retains direct
S-row authoring and adds optional inline 1D data tables. Hz/kHz/MHz/GHz and
RI/MA/DB rows convert to Hz/RI before linear interpolation. Data stays in the
authored VA source; no file I/O or runtime parser is needed. See its `README.md`
for explicit units, degrees, strict bounds and the fixed-carrier limitation.
The file-backed Touchstone prototype remains separate pending upstream compiler
support and host qualification. These examples do not extend the published
binary catalog or establish general Touchstone support.

## Per-port coordinate references

Optical models declare one fixed-size real `port_references[0:N-1]` parameter
array, with one element per ordered complex optical mode. Every element defaults
to the shared `GPDK_OPTICAL_REFERENCE` macro, defined as `1.0` Ohm in
`photonic_disciplines.vams`. Define the macro before inclusion to change the
common compile-time default, for example
`` `define GPDK_OPTICAL_REFERENCE 50.0 `` in a wrapper that includes the model.
There is no `r0` parameter or reference circuit input. Both I/Q coordinates use
the same element. Changing a coordinate reference does not renormalize authored
S data or insert a physical reflection.

For example, a two-port model declares:

```verilog
parameter real port_references[0:1] = '{`GPDK_OPTICAL_REFERENCE,`GPDK_OPTICAL_REFERENCE};
```

Native and browser manifest bindings retain `optical_port_references`, now an
ordered list of array-element paths such as
`["port_references[0]", "port_references[1]"]`. These paths identify elements of
one OSDI real descriptor with `len=N`; they are not separately exposed scalar
parameters. Controls and internal unknowns do not increase the array length.
Catalog `parameters.port_references` stores the complete default array; its units
and domain apply elementwise. Hosts must validate array cardinality, finite
positive values, conflicting inputs and connected-boundary compatibility.
Override the complete array: OSDI's given flag covers the whole parameter.

These sources require an OpenVAF-r build with fixed-size real parameter-array
support. Array `from (0:inf)` constraints are not yet supported by that compiler;
positive-reference validation belongs to the host. The `compiler.json` pin includes that support and producer checks
for model- and instance-scoped array defaults and overrides. BOSDI setup/rebinding and browser transport still require array
support and qualification. Source/manifest changes alone do not establish those
capabilities. Rebuild and qualify artifacts and refresh manifest pins before
release; custom macro defaults also require matching catalog defaults. The
catalog's `canonical_contract` remains a historical law comparison, while each
model entry's top level records the current parameter interface.

The source examples add a constant-index negative-phase waveguide, an asymmetric
complex two-port and a lossless four-port coupler. The catalog's first-order and delayed waveguide remains available. New source
and metadata need newly qualified artifacts; these edits do not publish wheels,
establish browser/performance qualification or change already published artifacts.
