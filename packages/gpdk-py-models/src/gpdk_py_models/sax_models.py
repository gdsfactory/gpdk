"""GPDK-owned ports of SAX 0.18.2's fixed-port optical base models.

These are analytical S-dictionary functions with fixed optical port names.
Importing this module requires JAX; install ``gpdk-py-models[jax]``.
"""

from ._sax_models import (
    attenuator,
    bend,
    circulator,
    coupler,
    coupler_ideal,
    crossing_ideal,
    grating_coupler,
    ideal_probe,
    isolator,
    mirror,
    mmi1x2,
    mmi1x2_ideal,
    mmi2x2,
    mmi2x2_ideal,
    phase_shifter,
    reflector,
    splitter_ideal,
    straight,
    terminator,
)

__all__ = [
    "attenuator",
    "bend",
    "circulator",
    "coupler",
    "coupler_ideal",
    "crossing_ideal",
    "grating_coupler",
    "ideal_probe",
    "isolator",
    "mirror",
    "mmi1x2",
    "mmi1x2_ideal",
    "mmi2x2",
    "mmi2x2_ideal",
    "phase_shifter",
    "reflector",
    "splitter_ideal",
    "straight",
    "terminator",
]
