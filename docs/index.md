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
