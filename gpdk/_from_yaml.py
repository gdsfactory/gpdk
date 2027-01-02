"""``from_yaml`` for the generic PDK: gdsfactory's YAML reader, inside gpdk's build.

Workaround for gdsfactory issue 5199 ("instance ... has no realization").
gdsfactory 10's ``gf.read.from_yaml`` takes the caller's current store, then realizes
every instance with ``factory(**params)``. Each gpdk cell enters a build of its own,
and that build binds the store of the technology that owns the cell (gpdk's, now that
``gpdk.tech.TECH`` is declared). The compose step then runs in the first store, which
holds none of the realizations, and fails.

Running the reader inside ``gf.build(tech=TECH)`` makes gpdk's store the current one
from the start; the cell builds nested in it stay in that store, and the compose reads
the cells the build staged. Remove this helper once the issue is fixed upstream: the
strict xfail ``test_from_yaml_without_build_scope_5199`` in ``tests/test_samples.py``
reports it (XPASS).
"""

from __future__ import annotations

from typing import Any

import gdsfactory as gf

from gpdk.routing_strategies import routing_strategies as _routing_strategies
from gpdk.tech import TECH


def from_yaml(
    yaml_str: Any,
    *,
    routing_strategies: dict[str, Any] | None = None,
    **kwargs: Any,
) -> gf.Component:
    """Build a ``.pic.yml`` schematic (a path, a string or a mapping) with gpdk.

    Calls ``gf.read.from_yaml`` inside ``gf.build(tech=gpdk.TECH)`` with gpdk's routing
    strategies. ``routing_strategies`` entries given here are added to those of gpdk
    (and replace the ones of the same key); other keyword arguments go to
    ``gf.read.from_yaml``.
    """
    strategies = {**_routing_strategies, **(routing_strategies or {})}
    with gf.build(tech=TECH):
        return gf.read.from_yaml(yaml_str, routing_strategies=strategies, **kwargs)
