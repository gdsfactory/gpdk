"""Declare the ``gpdk_py_models`` circuit models with ``@gf.model``.

gdsfactory 9 carried the models on the PDK (``Pdk.models``). gdsfactory 10 has no such
field: a model is declared with ``@gf.model(engine=..., cells=[...])`` and found
through ``gf.models()``. ``gpdk_py_models`` must not import gdsfactory (its tests
forbid it), so the declarations live here, in thin wrappers.

Each wrapper has the signature and docstring of the model it wraps and calls it
unchanged, so the numerical results are those of ``gpdk_py_models``. The wrappers are
declared in a loop at import time; the declaration is made in this process, which is
what ``gf.models()`` reads. Whether a tool that scans *source files* for
``@gf.model`` also sees a loop-made declaration is not known.

The declaration name is ``gpdk.models.declarations.<model name>``. ``cells=`` links a
model to the GPDK cell of the same name (``gpdk.cells.<module>.<name>``); models that
describe a variant or a building block (``straight_strip``, ``directional_coupler``,
``mmi1x2_rib``, ...) have no cell of that name and carry no link.

The engine is ``"circuitsim"``, the name the gdsfactory maintainer gave for these
models (docs/adr/0002-gdsfactory-10.md, item 14). gdsfactory records the string and its
own default is ``"circulox"``; `gf.model` accepts any string, and this module only
checks that the declarations are made and listed under that engine. Whether the
circuitsim engine runs these functions is not checked here [unverified].
"""

from __future__ import annotations

import inspect
from collections.abc import Callable

import gdsfactory as gf
import gpdk_py_models
from gdsfactory.get_factories import get_cells

from gpdk import cells as _cells

ENGINE = "circuitsim"
PREFIX = f"{__name__}."


def _cell_links() -> dict[str, str]:
    """Return the qualified name of each GPDK cell, by leaf name."""
    return {
        leaf: f"{factory.__module__}.{leaf}"
        for leaf, factory in get_cells([_cells]).items()
    }


def _wrap(leaf: str, func: Callable[..., object]) -> Callable[..., object]:
    """Return a function with the signature of ``func`` that calls it."""

    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)

    wrapper.__name__ = wrapper.__qualname__ = leaf
    wrapper.__module__ = __name__
    wrapper.__doc__ = func.__doc__
    wrapper.__signature__ = inspect.signature(func)  # type: ignore[attr-defined]
    return wrapper


def _declare() -> dict[str, Callable[..., object]]:
    """Declare every model of ``gpdk_py_models`` and return the wrappers by name."""
    links = _cell_links()
    declared: dict[str, Callable[..., object]] = {}
    for leaf, func in gpdk_py_models.get_models().items():
        cell = links.get(leaf)
        wrapper = _wrap(leaf, func)
        declared[leaf] = gf.model(
            wrapper,
            engine=ENGINE,
            name=f"{PREFIX}{leaf}",
            cells=[cell] if cell else None,
        )
    return declared


MODELS: dict[str, Callable[..., object]] = _declare()
"""The declared models, by leaf name (the keys of ``gpdk_py_models.get_models()``)."""


def declarations() -> list:
    """Return the ``gf.models`` declarations made by this module, by name."""
    return [d for d in gf.models(engine=ENGINE) if d.name.startswith(PREFIX)]


__all__ = ["ENGINE", "MODELS", "declarations"]
