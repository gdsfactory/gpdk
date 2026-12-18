# Inline optical table experiment

This is an authoring experiment, outside the production catalog and
the package-data inventory. It proposes no public GPDK API or publication.

`device.va` contains its own synthetic optical S data at the top. It includes the
reusable `s2p_table.vams` and existing power-wave helpers, then expands the data
into ordinary Verilog-A. There is no `.s2p` parser, table generator, runtime file
access, SAX dependency or custom language syntax.

Direct static equations with `SROWN`/`SROW_TERM` (and `SROW2/3/4`) remain a
separate authoring option; see the adjacent `wave_helpers` examples. The inline
1D table is optional. File-backed Touchstone helpers remain separate experimental
work, deferred here until the required compiler file I/O is merged upstream and
the selected host is compatible. Neither of the current authoring options needs
that compiler extension or the original `.sNp` file at runtime.

```verilog
`define INLINE_DEVICE_TABLE \
    `S2P_FIRST(193.4e12, 0.1,0.2, -0.2,0.15, 0.3,-0.4, -0.05,-0.1) \
    `S2P_POINT(193.5e12, 0.2,-0.1, 0.4,-0.2, -0.1,0.25, 0.05,0.15) \
    `S2P_POINT(193.7e12, -0.1,0.05, 0.2,0.3, 0.1,-0.2, 0.15,-0.05)
```

Each row is absolute optical frequency in **Hz**, followed by **S11, S21, S12,
S22**, each as a real/imaginary pair. These synthetic coefficients explicitly
represent optical root-power waves under `exp(+j*omega*t)`. No modal basis,
phase conversion or reference renormalization is inferred.

The model declares `S2P_DECLARE` once and evaluates:

```verilog
`S2P_EVAL(299792458.0/wavelength,`INLINE_DEVICE_TABLE,outside)
```

The example's `wavelength` is in metres. `outside=1` errors, the explicit example
default; `outside=0` clamps. The table bounds are its first/last rows, here
193.4–193.7 THz inclusive. There is no extrapolation. Each scalar coefficient
interpolates linearly in real/imaginary parts against Hz on adjacent intervals;
exact knots and endpoint clamps assign the stored coefficients directly.
`SROW2` consumes the scalar outputs and the existing wave macros stamp F/Q.
The ordered port references are `port_references[0],port_references[1]`; both default to the
`GPDK_OPTICAL_REFERENCE` macro, defined as `1.0` Ohm in
`photonic_disciplines.vams`. There is no shared `r0` parameter. Callers must bind
the complete `port_references` array to the references used for the authored S data. Changing these parameters does not renormalize S.

## Explicit units and pair encodings

The original `S2P_FIRST`/`S2P_POINT` Hz/RI rows remain supported unchanged.
`S2P_FIRST_FORMAT` and `S2P_POINT_FORMAT` additionally take a frequency unit and
pair encoding before the eight coefficient values:

```verilog
`define PHASE_TABLE \
    `S2P_FIRST_FORMAT(193400,`S2P_GHZ,`S2P_MA, 0,0, 0.9,-170, 0.9,-170, 0,0) \
    `S2P_POINT_FORMAT(193700,`S2P_GHZ,`S2P_MA, 0,0, 0.8,170, 0.8,170, 0,0)
```

Supported frequency selectors are `S2P_HZ`, `S2P_KHZ`, `S2P_MHZ` and `S2P_GHZ`.
The pairs still follow two-port order S11, S21, S12, S22:

| Selector | Pair meaning |
| --- | --- |
| `S2P_RI` | Real and imaginary |
| `S2P_MA` | Nonnegative magnitude and phase in degrees |
| `S2P_DB` | Amplitude in dB and phase in degrees; magnitude is `10^(dB/20)` |

Each sample converts to absolute Hz and RI **before** the existing interpolation.
There is no interpolation of dB or phase and no phase unwrapping. For example,
the midpoint of equal-magnitude +170/-170 degree samples stays near the negative
real axis rather than rotating through zero degrees. Unit/encoding selectors
are numeric macros, not parsed strings or a Touchstone option line. Unknown
selectors and negative MA magnitudes reject. Authored data, converted Hz and
converted RI values must all be finite; these exploratory wrappers do not provide
general overflow/finiteness validation of arbitrary expressions.

The ordinary `S2P_EVAL` query remains in Hz. To give query units explicitly:

```verilog
`S2P_EVAL_UNITS(193550,`S2P_GHZ,`PHASE_TABLE,outside)
```

Query units are independent of row units. Bounds compare converted binary64 Hz
strictly: scaling decimal values or converting wavelength to frequency can move
an otherwise equivalent endpoint by one ulp. No tolerance or extrapolation is
inserted. These helpers do not infer file reference impedance, change modal
normalization or renormalize S.

The helper uses a fixed expansion of scalar comparisons/arithmetic, not a
runtime array interpreter. Every evaluation resets coefficient and previous-row
scratch. The previous row is arithmetic scratch within one evaluation, never
accepted temporal history. The caller must supply finite literal data, one
`S2P_FIRST` followed by at least one strictly increasing `S2P_POINT`. Guards
reject missing/extra first rows, nonincreasing frequencies, too few rows and
invalid policy. They do not validate finiteness of arbitrary macro expressions.

There is **one table context per module**. All helper variables, including the
`s2p_s11r/s2p_s11i/.../s2p_s22r/s2p_s22i` destinations, use the reserved
`s2p_*` prefix. Coefficients and query must not alias this scratch.

## Compilation and verification

Compile the example from the repository root with OpenVAF-r:

```sh
openvaf-r \
  -I packages/gpdk-va-models/src-python/gpdk_va_models/photonics \
  packages/gpdk-va-models/src-python/gpdk_va_models/photonics/examples/inline_table/device.va \
  -o /tmp/inline_table_device.osdi
```

Compiler success alone does not qualify a model for a simulation host or
analysis. A compatible OSDI host must verify interpolation at knots and interior
points, bounds policies, units and pair encodings, coefficient ordering, and
power normalization with the declared per-port references. Host compatibility
and numerical qualification are separate requirements from compilation.

The model is deliberately **memoryless at a fixed carrier**. Optical spectral
dispersion, group delay, both physical modulation sidebands and causal broadband
realization require separate validation. The inline example remains outside the
published binary catalog.
