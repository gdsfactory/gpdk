"""Routing strategies of the generic PDK.

Every strategy is a module-level name equal to its key, already wrapped by
``support_nets``, so that ``gpdk.tech.TECH.routing_strategies`` can name it
(``gpdk.routing_strategies.<key>``) and gdsfactory can import it by that name.
``routing_strategies`` is the same set as a dict, the value passed to
``gf.read.from_yaml(routing_strategies=...)``.
"""

from functools import partial
from typing import Any, Protocol

import gdsfactory as gf

from gpdk._optional import require_module
from gpdk.cells.bends import bend_s as _bend_s
from gpdk.tech import ROUTING_STRATEGY_NAMES, support_nets


def add_bundle_astar(*args: Any, **kwargs: Any) -> Any:
    """Load the optional A* routing integration when requested."""
    require_module("doroutes", extra="routing")
    from doroutes.bundles import add_bundle_astar as route

    return route(*args, **kwargs)


route_single = partial(gf.routing.route_single, cross_section="strip")
_route_bundle = partial(gf.routing.route_bundle, cross_section="strip")


class _RoutingStrategy(Protocol):
    def __call__(
        self,
        *args: Any,
        **kwargs: Any,
    ) -> Any: ...


route_bundle = support_nets(_route_bundle)
route_bundle_nitride = support_nets(partial(_route_bundle, cross_section="nitride"))
route_bundle_rib = support_nets(partial(_route_bundle, cross_section="rib"))
route_bundle_metal1 = support_nets(partial(_route_bundle, cross_section="metal1"))
route_bundle_metal2 = support_nets(partial(_route_bundle, cross_section="metal2"))
route_bundle_metal3 = support_nets(partial(_route_bundle, cross_section="metal3"))

# gdsfactory 10's `route_bundle` pairs ports by geometry and no longer has
# `allow_width_mismatch` (it raises GdsfDivergenceWarning when given): the mismatch
# the old `True` allowed is simply not checked (docs/adr/0002-gdsfactory-10.md,
# "Geometry differences").
route_bundle_electrical = support_nets(
    partial(
        gf.routing.route_bundle,
        bend="wire_corner",
        cross_section="metal_routing",
    )
)

# The all-angle strategy registered before this module owned the names was the plain
# `cross_section="strip"` one (`gpdk/tech.py`); the richer partial that used to sit
# here (separation=3, all-angle bend and straight) was never registered. The
# registered behaviour is kept.
route_bundle_all_angle = support_nets(
    partial(gf.routing.route_bundle_all_angle, cross_section="strip")
)

route_bundle_sbend = support_nets(
    partial(
        gf.routing.route_bundle_sbend,
        cross_section="strip",
        bend_s=_bend_s,
    )
)

route_bundle_sbend_nitride = support_nets(
    partial(
        gf.routing.route_bundle_sbend,
        cross_section="nitride",
        bend_s=_bend_s,
    )
)

# gdsfactory 10's `bend_s` names its ports `o1`/`o2` whatever the cross-section, so
# `port_name` keeps its default `"o1"` (this strategy passed `port_name="e1"` on 9.51,
# which now raises KeyError).
route_bundle_sbend_metal3 = support_nets(
    partial(
        gf.routing.route_bundle_sbend,
        cross_section="metal3",
        bend_s=_bend_s,
    )
)


# doroutes (and the kfactory-based 3D router built on it) are optional: they
# are imported on first call, so ``import gpdk`` works without them.
def _route_astar(*args: Any, **kwargs: Any) -> Any:
    """Route a bundle with the doroutes A* router on the ``WG`` layer."""
    defaults: dict[str, Any] = {
        "layers": ["WG"],
        "bend": "bend_euler",
        "straight": "straight",
        "grid_unit": 500,
        "spacing": 3,
    }
    return add_bundle_astar(*args, **{**defaults, **kwargs})


route_astar = support_nets(_route_astar)


def _route_astar_metal3(*args: Any, **kwargs: Any) -> Any:
    """Route a bundle with the doroutes A* router on the ``M3`` layer."""
    defaults: dict[str, Any] = {
        "layers": ["M3"],
        "bend": "wire_corner",
        "straight": "wire_straight",
        "grid_unit": 500,
        "spacing": 15,
    }
    return add_bundle_astar(*args, **{**defaults, **kwargs})


route_astar_metal3 = support_nets(_route_astar_metal3)


def _route_bundle_3d(*args: Any, **kwargs: Any) -> Any:
    """Route a multi-layer electrical bundle (see ``gpdk.routing_3d``)."""
    require_module("doroutes", extra="routing")
    from gpdk.routing_3d import route_bundle_3d as _impl

    return _impl(*args, **kwargs)


route_bundle_3d = support_nets(_route_bundle_3d)


def _route_bundle_playdough(
    component: gf.Component,
    ports1: list[gf.Port],
    ports2: list[gf.Port],
    **kwargs: Any,
) -> list:
    """Routing strategy adapter for playdough.

    Matches the ``(component, ports1, ports2, **settings)`` contract
    that gdsfactory's YAML ``routing_strategy`` expects, and forwards
    to ``pld.add_route_bundle``.

    Finetune-specific keys (``lr``, ``max_steps``, ``non_manhattan``,
    etc.) are extracted from ``kwargs`` and passed to ``router.finetune()``.
    If none are present, only manhattan initialization runs.
    """
    pld = require_module("playdough", extra="routing")
    import jax

    jax.config.update("jax_enable_x64", False)
    pld.config.BACKEND = "hlo"

    finetune_keys = {
        "lr",
        "max_steps",
        "non_manhattan",
        "length_matching",
        "min_radius_violation",
        "route_collision",
        "obstacle_collision",
        "bending",
        "lengthening",
        "radius_mismatch",
        "port_straightening",
    }
    finetune_kwargs = {k: kwargs.pop(k) for k in finetune_keys & set(kwargs)}
    length_matching_groups = kwargs.pop("length_matching_groups", None)

    router = pld.add_route_bundle(
        component,
        start_ports=ports1,
        end_ports=ports2,
        **kwargs,
    )

    if length_matching_groups:
        router.length_matching_groups = length_matching_groups

    if finetune_kwargs:
        router.finetune(**finetune_kwargs, manhattan_constrained=False)
        router.build_gds()

    return []


route_bundle_playdough = support_nets(_route_bundle_playdough)

# The public set, in the order of ``ROUTING_STRATEGY_NAMES``: a key whose module-level
# name is missing here fails at import, so the names `TECH` carries cannot drift from
# the callables. Strategies accept both YAML port lists and editor nets.
routing_strategies: dict[str, _RoutingStrategy] = {
    key: globals()[key] for key in ROUTING_STRATEGY_NAMES
}
