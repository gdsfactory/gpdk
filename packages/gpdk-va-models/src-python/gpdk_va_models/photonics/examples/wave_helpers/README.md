# Optical wave authoring examples

These are source examples for reusable optical Verilog-A authoring without CMOD.
The shared [wave helpers](../../optical_waves.vams) and
[module-local math functions](../../optical_math.vams) live beside GPDK's
[photonic disciplines](../../photonic_disciplines.vams). They are packaged with
the sources. The examples are outside the 35-model production artifact catalog;
their bounded local checks do not promote them into published binary inventory.

The helper names are PDK-neutral: `READ_WAVE`, `WAVE_PORT`, `SOURCE`,
`SROWN`, `SROW_TERM` and `SROW2`/`SROW3`/`SROW4`. `READ_WAVE(re, im, wave)` expands to reading
`OpticalAmplitude(wave[0])` and `OpticalAmplitude(wave[1])`; it does not perform
a solve or update history. Scalar math functions are `wave_power`,
`complex_mul_re` and `complex_mul_im`. Other PDKs can use the same headers;
GPDK owns their distribution, not a simulator-specific API. Optical disciplines are `optical` and `optical_amplitude`. Nature names and
compiled model descriptors retain their established identities.

| Source | Author writes | Verified native scope |
| --- | --- | --- |
| [waveguide.va](waveguide.va) | Reciprocal complex S rows, loss, carrier phase, envelope delay | Circulax DC/SP/AC/time |
| [attenuator.va](attenuator.va) | Reciprocal outgoing waves with gain depending on both incident powers | DC/OP, biased AC, smooth time; reflected nonlinear DC |
| [source.va](source.va) | Independent outgoing I/Q field and optional electrical modulation | Emission and return absorption |
| [matched_source.va](matched_source.va) | Narrower matched boundary with one electrical drive | Grounded three-terminal Circulax carrier-SP role |
| [rc_source.va](rc_source.va) | Private electrical node, named branch, `ddt(C*V)` and outgoing field | DC/OP, RC AC and smooth charge evolution |
| [reflector.va](reflector.va) | `b=rho*a` | Reflected nonlinear operating-point reference |
| [constant_waveguide.va](constant_waveguide.va) | Nondispersive, memoryless negative-phase transport | Independent OP zero-length/loss-to-zero limits |
| [asymmetric.va](asymmetric.va) | Complex row-major two-port S | Every I/Q basis and coherent input |
| [coupler.va](coupler.va) | Lossless four-port S | Every I/Q basis, coherent input and power balance |

## A source is an ordinary contribution law

There is no optical-source keyword. For each quadrature, the macro expands to:

```verilog
OpticalFlow(p) <+ OpticalPotential(p)/port_references[0] - 2*u/sqrt(port_references[0]);
```

With flow entering the device and positive real reference `port_references[0]`,
`U=sqrt(port_references[0])*(a+b)` and `J=(a-b)/sqrt(port_references[0])`. Substitution gives
**`b=u`**, independently of the returning wave `a`. The source emits `u_re+j*u_im` in `sqrt(W)` and absorbs
returns. Its emitted power is `u_re*u_re+u_im*u_im` watts, with no factor of one
half. Net power into any port is `Re(U*conj(J))=|a|^2-|b|^2`.
This matched outgoing-wave source differs from an ideal total-field source
fixing `U/sqrt(port_references[0])`.

The actual source's entire analog block is:

```verilog
analog begin
    `SOURCE(p,ur+V(drive_re),ui+V(drive_im),port_references[0])
end
```

Ground the drives for an independent CW source, or connect ordinary electrical
signals for controlled modulation. The example's fixed transduction is
`1 sqrt(W)/V`.

These unannotated VA parameters are model-scoped in the measured OpenVAF build.
Declaring a parameter as instance-scoped is a separate authoring choice, and
would require recompiling the artifact.

## Shared optical natures and disciplines

The definitions belong to GPDK's [photonic_disciplines.vams](../../photonic_disciplines.vams),
which `optical_waves.vams` includes. Both files are source package data. Models
should include that shared header rather than redeclaring the same names.

| Nature | Accessor | Units | Absolute tolerance |
| --- | --- | --- | --- |
| `cl_optical_potential` | `OpticalPotential` | `sqrt(W*Ohm)` | `1e-12` |
| `cl_optical_flow` | `OpticalFlow` | `sqrt(W/Ohm)` | `1e-13` |
| `cl_wave_amplitude` | `OpticalAmplitude` | `sqrt(W)` | `1e-12` |
| `cl_wave_residual` | `OpticalResidual` | `W^0.5` | `1e-12` |
| `cl_current_value` | `StateCurrent` | `A` | `1e-13` |
| `cl_current_residual` | `CurrentResidual` | `ampere` | `1e-13` |

The conservative port declaration is ordinary Verilog-A:

```verilog
nature cl_optical_potential;
    units = "sqrt(W*Ohm)";
    access = OpticalPotential;
    abstol = 1e-12;
endnature
nature cl_optical_flow;
    units = "sqrt(W/Ohm)";
    access = OpticalFlow;
    abstol = 1e-13;
endnature
discipline optical;
    potential cl_optical_potential;
    flow cl_optical_flow;
enddiscipline
```

`optical_amplitude` pairs the wave-amplitude potential with a wave-residual
flow for internal algebraic unknowns. `cl_current_state` pairs the current-valued
natures for physical detector state equations. Equivalent unit spellings
(`sqrt(W)`/`W^0.5`, `A`/`ampere`) are intentional: they avoid an accessor-resolution
ambiguity in the measured compiler. Do not normalize these strings mechanically.
The RC source demonstrates ordinary electrical charge using standard `electrical`
nodes; it does not turn a wave-amplitude unknown into accepted temporal storage.

The compiler emits nature/discipline metadata through OSDI. The same declarations
run in Circulax. Custom author-defined natures can
still require explicit host quantity/output support; changing names does not
automatically establish optical-result or analysis capabilities.

## Linear and nonlinear outgoing waves

`SROWN` describes a row with any fixed number of authored complex terms. Omitted
columns are zero; only listed terms are evaluated. For example, a row of a
nine-port model with nonzero entries in columns 0, 4 and 8 is:

```verilog
`SROWN(b_re[0], b_im[0],
    `SROW_TERM(b_re[0], b_im[0], s00r, s00i, a_re[0], a_im[0])
    `SROW_TERM(b_re[0], b_im[0], s04r, s04i, a_re[4], a_im[4])
    `SROW_TERM(b_re[0], b_im[0], s08r, s08i, a_re[8], a_im[8]))
```

This expands to ordinary assignments: zero both destinations, then accumulate
the complex products. It resets on every evaluation; repeated columns add.
Both destinations must be distinct from each other and from every coefficient
and incoming-wave input. Each term must name the same destinations as its row.
Include `optical_math.vams` inside the module for the scalar multiplication
functions. An all-zero row uses `SROWN(b_re[0], b_im[0], ;)`: this compiler rejects
a completely empty third macro argument.

`SROW2`, `SROW3` and `SROW4` are convenience wrappers over the same implementation
for two, three and four terms. Each takes `BR, BI`, followed by one
`SR, SI, AR, AI` group per term; the number counts supplied terms, not port labels.
The waveguide lists one transmission term per row and omits reflection; the
four-port coupler lists two terms per row. Dense rows can list every term, with
coefficients supplied as scalars or literal-index flattened array entries.
The zero default applies to omitted mathematical S entries, not to unassigned
Verilog-A array cells. There is no runtime sparse-index table or matrix loop;
the fixed term list is expanded by the preprocessor. Passing a macro name as a
row-generator callback was rejected by the measured compiler.

`WAVE_PORT` contributes the conservative port flow and the
algebraic incident-wave constraint. Its scalar core `WAVE_QUAD` works without
array syntax. Declare physical incident nodes separately from arithmetic scratch:

```verilog
optical_amplitude [1:0] ap, aq;
real [0:1] a_re, a_im, b_re, b_im;
real power_w, gain;
`include "optical_math.vams"
analog begin
    `READ_WAVE(a_re[0],a_im[0],ap)
    `READ_WAVE(a_re[1],a_im[1],aq)
    power_w=wave_power(a_re[0],a_im[0])+wave_power(a_re[1],a_im[1]);
    gain=exp(-2.302585092994046*loss_db/20-gamma*power_w/2);
    b_re[0]=gain*a_re[1]; b_im[0]=gain*a_im[1];
    b_re[1]=gain*a_re[0]; b_im[1]=gain*a_im[0];
    `WAVE_PORT(p,ap,b_re[0],b_im[0],port_references[0])
    `WAVE_PORT(q,aq,b_re[1],b_im[1],port_references[1])
end
```

The simulator solves both directions and nonlinear feedback simultaneously through
ordinary F/Q and compiler-generated unknown Jacobians. It does not evaluate an
optical chain in a directional order. Electrical branches and capacitor charge
remain ordinary Verilog-A; accepted integration/delay history belongs to the host.

## Compiler and analysis limits

The measured GPDK-pinned OpenVAF build accepts module variables using
`real [range] name` and literal indices. Includes cannot introduce a complex
`a[port]` type or an unadorned `smatrix` declaration. Multidimensional arrays,
variable/parameter/expression indices, the tested genvar loop and array-valued
function arguments reject. Scalar functions and macro-expanded contributions
compile. This is fork-specific syntax evidence, not a portability promise for
all VA compilers. `initial_step` is syntax-probed only; `cross` events reject.

Connect matching mode/frame/reference conventions. The waveguide has negative
carrier phase for `exp(+j*omega_c*t)` and delays each real envelope coordinate
once. Its constant index and separately specified group delay are a local carrier
approximation. The `port_references` parameter array is ordered per complex
port. Native host array binding and analysis require their own qualification.
Opaque OSDI provides unknown Jacobians, not parameter AD or generated batch SIMD.

Circulax's nonlinear carrier SP, positive optical-delay HB, and RC hard-event
cases reject explicitly. Constant-envelope memoryless H2 HB passes only a bounded
`1e-5` absolute check; driven nonlinear periodic behavior is unqualified here.
Browser and noise coverage remain open.

## Verify with Circulax

Circulax is the verification host for these examples. For a compiler invocation
on one example, pass the shared include directory:

```sh
openvaf-r -I packages/gpdk-va-models/src-python/gpdk_va_models/photonics \
  packages/gpdk-va-models/src-python/gpdk_va_models/photonics/examples/wave_helpers/source.va \
  -o source.osdi
```

References are analytic wave transport and normalization, nonlinear loss and
derivatives, a reflected-power root, and the RC initial-value solution. The
`matched_source.va` carrier-SP role is exercised through Circulax.

## Per-port references

These examples expose one model-scoped real `port_references` array. Ports
`p,q,r,s` correspond to elements 0,1,2,3 in that order. Every element defaults to
`GPDK_OPTICAL_REFERENCE` (`1.0` Ohm); there is no `r0` parameter. Catalog arrays
are instance-scoped.

See the [reference-array contract](../../../../../../../docs/verilog-a.md#per-port-coordinate-references)
for macro overrides, host validation, binding metadata and compiler/BOSDI/browser
release gates. These examples require a compiler with parameter-array support;
the package's current compiler pin predates that support.

`constant_waveguide.va` is the bounded nondispersive, memoryless negative-phase
law, derived from the existing public Apache-2.0 GPDK waveguide example. It does
not replace the catalog first-order-index/delay waveguide. `asymmetric.va` supplies
an explicit complex two-port matrix to expose transposition and quadrature errors.
`coupler.va` supplies a lossless four-port with literal indices and independent
references. All remain source examples outside the production binary catalog.

No production default, browser, noise, performance or general catalog numerical
qualification follows from these examples.
