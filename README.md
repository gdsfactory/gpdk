# gpdk 0.0.1

The generic PDK for [gdsfactory](https://github.com/gdsfactory/gdsfactory), packaged as a
standalone PDK.

`gpdk` wraps every generic gdsfactory cell as a PDK cell, and owns the generic technology
(layers, layer stack, layer views, KLayout assets). It is the reference shape for other PDKs.

## Installation

    pip install gpdk                      # the PDK; never installs gdsfactoryplus
    pip install "gpdk[gdsfactoryplus]"    # opt-in: GDSFactory+ integration (proprietary SDK, Python 3.12 wheels)

playdough routing (`route_bundle_playdough`) and the playdough samples (`sample_mzi_tree`,
`playdough_obstacle_routing.pic.yml`) need `gpdk[gdsfactoryplus]` and a GDSFactory+ licence.

For contributors, `uv sync` / `make install` does not install the `gdsfactoryplus` extra; run
`uv sync --extra gdsfactoryplus` to use `gfp` locally.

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

`gpdk-py-models` provides the SAX models and their lookup data independently of
layout tools. Import it as `gpdk_py_models`. Install `gpdk-py-models[active]` for
its Circulax active models. GPDK includes the Python package by default and
keeps the existing `gpdk.models` imports as compatibility exports.

`gpdk-va-models` provides the [Verilog-A sources and precompiled OSDI models](packages/gpdk-va-models/README.md).
Install it on its own for simulation, or select `gpdk[verilog-a]` alongside
layout tools. Import it as `gpdk_va_models`; `manifest()` returns the installed
manifest path and its release-pinned SHA-256 identity. No model is compiled
at installation or import time. Verilog-A support is optional.

Circulax verifies the compiled OSDI 0.5 models in CI, with basic DC, AC and
transient checks against analytic results. See the model package guide for
verification coverage and examples.
