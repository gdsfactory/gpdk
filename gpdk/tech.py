"""Technology definitions for the generic PDK."""

import functools
from collections.abc import Callable, Sequence
from typing import Any

import gdsfactory as gf
from gdsfactory.cross_section import cross_sections
from gdsfactory.technology import LayerViews
from gdsfactory.typings import RoutingStrategy

from gpdk.config import PATH
from gpdk.layer_map import LAYER
from gpdk.layer_stack import LAYER_STACK
from gpdk.simulation_settings import MATERIALS

LAYER_VIEWS = LayerViews.from_yaml(PATH.lyp_yaml)


def support_nets(func: Callable[..., Any]) -> RoutingStrategy:
    """Adapt a ``ports1``/``ports2`` bundle router to the three ways it is called.

    gdsfactory 10's own ``support_nets`` accepts ``(component, nets)`` and
    ``(component, ports1=, ports2=)`` but not the form its ``from_yaml`` uses,
    ``strategy(component, ports1, ports2, **settings)`` with the port lists
    positional: that call raises, and ``from_yaml`` turns the error into a
    "Routing failed" warning and skips the route (docs/adr/0002-gdsfactory-10.md,
    item 8). This adapter accepts all three:

    - ``strategy(component, nets)``, a schematic's list of ``(port1, port2)`` pairs;
    - ``strategy(component, ports1, ports2)``, the YAML reader's form;
    - ``strategy(component, ports1=..., ports2=...)``, the gdsfactory 9 form.

    The router is always called with ``ports1=`` and ``ports2=`` keywords.
    """

    @functools.wraps(func)
    def wrapper(
        component: Any,
        *args: Any,
        ports1: Sequence[Any] | None = None,
        ports2: Sequence[Any] | None = None,
        nets: Sequence[tuple[Any, Any]] | None = None,
        **kwargs: Any,
    ) -> Any:
        if len(args) == 1 and nets is None:
            (nets,) = args
        elif len(args) == 2 and ports1 is None and ports2 is None:
            ports1, ports2 = args
        elif args:
            raise TypeError(
                "expected (component, nets) or (component, ports1, ports2); got "
                f"{len(args)} positional arguments after the component "
                "together with keyword ports or nets"
            )
        if nets is not None:
            ports1 = [net[0] for net in nets]
            ports2 = [net[1] for net in nets]
        return func(component, ports1=ports1, ports2=ports2, **kwargs)

    return wrapper


# Port domains by marker / port layer. In gdsfactory 10 a port has a `domain`, one of
# "optical", "electrical" or "unspecified"; `port_type` is the legacy free-form string.
# The old strings "vertical_te", "vertical_tm" (fibre ports) and "dc" are not domains
# and are not used any more: the vertical fibre ports are "optical" and the metal
# layers "electrical". The TE / TM marker layers therefore share the domain "optical"
# and the inverse map below holds one marker layer per domain (the plain port markers).
PORT_MARKER_LAYER_TO_DOMAIN = {
    LAYER.PORT: "optical",
    LAYER.PORTE: "electrical",
    LAYER.TE: "optical",
    LAYER.TM: "optical",
}

PORT_LAYER_TO_DOMAIN = {
    LAYER.WG: "optical",
    LAYER.WGN: "optical",
    LAYER.SLAB150: "optical",
    LAYER.M1: "electrical",
    LAYER.M2: "electrical",
    LAYER.M3: "electrical",
    LAYER.TE: "optical",
    LAYER.TM: "optical",
}

DOMAIN_TO_PORT_MARKER_LAYER = {
    "optical": LAYER.PORT,
    "electrical": LAYER.PORTE,
}

LAYER_CONNECTIVITY = [
    ("NPP", "VIAC", "M1"),
    ("PPP", "VIAC", "M1"),
    ("M1", "VIA1", "M2"),
    ("M2", "VIA2", "M3"),
    ("ACTIVE", "VIAC", "M1"),
    ("POLY", "VIAC", "M1"),
    ("MIM", "VIA2", "M3"),
]


# gdsfactory 10 has no ``Constants`` base class: a PDK carries a plain mapping and
# reads it with ``Pdk.get_constant(name)`` (docs/adr/0002-gdsfactory-10.md, item 3).
CONSTANTS: dict[str, float | tuple[float, float]] = {
    "fiber_input_to_output_spacing": 200.0,
    "metal_spacing": 10.0,
    "pad_pitch": 100.0,
    "pad_size": (80.0, 80.0),
    "wavelength": 1.55,
}


# A transition names a factory (a ``Technology`` stores no callable): the layer, or a
# (from, to) pair of layers, maps to the cell that joins them. Keys are plain tuples.
# The old ``WG_ABSTRACT`` entry, a ``partial(taper, cross_section="rib_with_trenches")``,
# cannot be named and nothing in gdsfactory 10 read it (docs/adr/0002-gdsfactory-10.md,
# item 3): it is dropped.
LAYER_TRANSITIONS: dict[Any, str] = {
    tuple(LAYER.WG): "taper",
    (tuple(LAYER.WG), tuple(LAYER.WGN)): "taper_sc_nc",
    (tuple(LAYER.WGN), tuple(LAYER.WG)): "taper_nc_sc",
    tuple(LAYER.M3): "taper_electrical",
}

# The routing strategies by key. ``Technology.routing_strategies`` maps a key to the
# dotted name of a callable, which gdsfactory imports when it needs it, so this module
# holds names only (the callables live in ``gpdk.routing_strategies``, which imports
# the cells).
_ROUTING_STRATEGY_KEYS = (
    "route_bundle",
    "route_bundle_all_angle",
    "route_bundle_electrical",
    "route_bundle_nitride",
    "route_bundle_rib",
    "route_bundle_metal1",
    "route_bundle_metal2",
    "route_bundle_metal3",
    "route_bundle_sbend",
    "route_bundle_sbend_nitride",
    "route_bundle_sbend_metal3",
    "route_astar",
    "route_astar_metal3",
    "route_bundle_3d",
    "route_bundle_playdough",
)

ROUTING_STRATEGY_NAMES: dict[str, str] = {
    key: f"gpdk.routing_strategies.{key}" for key in _ROUTING_STRATEGY_KEYS
}

# The process data of the generic PDK: a plain module-level assignment, which
# gdsfactory's technology discovery reads from source (docs/guide/pdk.md of gdsfactory).
TECH = gf.Technology(
    name="gpdk",
    layers=LAYER,
    layer_stack=LAYER_STACK,
    layer_views=LAYER_VIEWS,
    constants=CONSTANTS,
    connectivity=LAYER_CONNECTIVITY,
    layer_transitions=LAYER_TRANSITIONS,
    routing_strategies=ROUTING_STRATEGY_NAMES,
    materials=MATERIALS,
)

__all__ = [
    "CONSTANTS",
    "LAYER",
    "LAYER_CONNECTIVITY",
    "LAYER_STACK",
    "LAYER_TRANSITIONS",
    "LAYER_VIEWS",
    "ROUTING_STRATEGY_NAMES",
    "TECH",
    "cross_sections",
    "support_nets",
]
