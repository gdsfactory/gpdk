# gpdk 0.0.5

The generic PDK for [gdsfactory](https://github.com/gdsfactory/gdsfactory), packaged as a
standalone PDK.

`gpdk` wraps every generic gdsfactory cell as a PDK cell, and owns the generic technology
(layers, layer stack, layer views, KLayout assets). It is the reference shape for other PDKs.

## Installation

    pip install gpdk

The full `gpdk==0.0.5` installation retains SAX/JAX models and the existing
routing/plugin dependencies. Its `active`, `verilog-a`, `dev`, `docs` and
`femwell` extras remain explicit. VA models remain opt-in.

For layout and compiled-model consumers without JAX:

```sh
pip install gpdk-core==0.0.5 gpdk-va-models==0.0.5
pip check
```

`gpdk-core` exclusively owns the `gpdk` import package, layout cells and
technology. Its base runtime dependency closure excludes JAX/JAXlib, SAX and
Circulax. `gpdk` is a dependency aggregate and installs no `gpdk/` files.
`gpdk-py-models` owns `gpdk_py_models`; existing `gpdk.models` imports and full
PDK model registration are preserved when its `[jax]` dependencies are installed.
Installing only model sources leaves the core PDK model registry empty.
Requesting Python models
or optional routing without their dependencies raises installation guidance.
`gpdk-core[models]`, `[routing]` and `[plugins]` opt into those integrations.

`gpdk-va-models` discovers and validates the installed qualified pack offline;
installation never compiles a model. Native consumers select the checked
`bosdi-runtime` library explicitly through Circulox's public typed facade.
The full BOSDI JAX adapter has a separate supported JAX environment and is not
a dependency of core or VA models. See [packaging and release checks](docs/packaging.md).

## Usage

    import gpdk

    gpdk.PDK.activate()
    c = gpdk.cells.straight(length=20)
    c.show()

## Cell library

`gpdk/cells/` is generated from the pinned gdsfactory version and is not hand-edited.
See `make cells-check` and `make cells-regen`.

## Simulation materials

The layer stack uses canonical material names (for example, `Si`, `SiO2`, and
`SiN`). Use those names for explicit solver overrides. The index and Lumerical
lookup dictionaries also accept the old `si`, `sio2`, and `sin` keys. The
gplugins 2.1.5 Tidy3D, FEMwell, and Lumerical mappings recognize the canonical
optical keys. For FDTDZ or other lowercase-only maps, provide a mapping keyed
by the actual stack tokens (for example, `material_name_to_index` in FDTDZ).
Custom maps should also account for `Ge`, `Air`, and `Al` replacing `ge`, `air`,
and `Aluminum` where those layers are in scope; not all optical solvers have
models for every layer.

The project silicon card used by gsim is valid from 1.357 to 11.04 µm. This is
not an O-band material model. A material name in the stack does not guarantee
that a matching optical model is available for that solver.

## Circuit models without layout tools

`gpdk-py-models` provides Python model sources and lookup data without JAX or
layout tools, for source-capture consumers such as Frosdi. Install
`gpdk-py-models[jax]` for ordinary `import gpdk_py_models` and SAX execution,
or `gpdk-py-models[active]` for its Circulax active models. GPDK includes the Python package by default and
keeps the existing `gpdk.models` imports as compatibility exports. The analytical
waveguide/MMI/grating/crossing laws live in GPDK; their installed sources can
be captured through Frosdi without installing JAX or SAX. See the
[model package guide](packages/gpdk-py-models/README.md).

`gpdk-va-models` provides the [Verilog-A sources and precompiled OSDI models](packages/gpdk-va-models/README.md).
Install it on its own for simulation, or select `gpdk[verilog-a]` alongside
layout tools. Import it as `gpdk_va_models`; `manifest()` returns the installed
manifest path and its release-pinned SHA-256 identity. No model is compiled
at installation or import time. Verilog-A support is optional.

Circulax verifies the compiled OSDI 0.5 models in CI, with basic DC, AC and
transient checks against analytic results. See the model package guide for
verification coverage and examples.
