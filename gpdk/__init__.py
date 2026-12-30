"""Generic PDK for gdsfactory."""

import warnings
from functools import lru_cache
from importlib.util import find_spec
from typing import Any

from gdsfactory.get_factories import get_cells
from gdsfactory.pdk import Pdk
from pdk_schema import MaterialCard
from pydantic import TypeAdapter

from gpdk import (
    _schematic,  # noqa: F401  # registers cell metadata annotations
    cells,
    config,
    tech,
)
from gpdk._optional import require_module
from gpdk.config import PATH
from gpdk.material_cards import MATERIAL_CARDS
from gpdk.routing_strategies import routing_strategies
from gpdk.simulation_settings import materials_index
from gpdk.tech import (
    LAYER,
    LAYER_CONNECTIVITY,
    LAYER_STACK,
    LAYER_VIEWS,
    GenericConstants,
    cross_sections,
    layer_transitions,
)

__version__ = "0.0.5"

_cells = get_cells([cells])
_containers = get_cells([cells.containers])
_cells = {name: cell for name, cell in _cells.items() if name not in _containers}


_material_cards_adapter = TypeAdapter(dict[str, MaterialCard])
_MODEL_EXECUTION_MODULES = ("jax", "sax", "jaxtyping")


class _MaterialCardPdk(Pdk):
    """Declare project material cards on the pinned gdsfactory PDK."""

    material_cards: dict[str, MaterialCard]

    def __init__(self, *, material_cards: dict[str, MaterialCard], **data: Any) -> None:
        # gdsfactory 9.51 constructs the base Pdk explicitly in its initializer.
        # Validate and assign the subclass field separately so it is serialized.
        super().__init__(**data)
        self.material_cards = _material_cards_adapter.validate_python(material_cards)


def get_models() -> dict:
    """Return Python circuit models, requiring the optional model distribution."""
    for name in _MODEL_EXECUTION_MODULES:
        require_module(name, extra="models")
    return require_module("gpdk_py_models", extra="models").get_models()


def __getattr__(name: str) -> Any:
    if name == "models":
        require_module("gpdk_py_models", extra="models")
        from importlib import import_module

        return import_module("gpdk.models")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@lru_cache
def get_pdk() -> _MaterialCardPdk:
    """Return the generic PDK."""
    models = {}
    if find_spec("gpdk_py_models") is not None:
        missing = [name for name in _MODEL_EXECUTION_MODULES if find_spec(name) is None]
        if missing:
            warnings.warn(
                "Python model sources are installed, but PDK.models is empty because "
                f"execution dependencies are missing: {', '.join(missing)}. "
                "Install 'gpdk-py-models[jax]' to enable Python model execution.",
                UserWarning,
                stacklevel=2,
            )
        else:
            models = get_models()
    return _MaterialCardPdk(
        name="gpdk",
        version=__version__,
        cells=_cells,
        containers=_containers,
        cross_sections=cross_sections,
        layers=LAYER,
        layer_stack=LAYER_STACK,
        layer_views=LAYER_VIEWS,
        layer_transitions=layer_transitions,
        materials_index=materials_index,
        material_cards=MATERIAL_CARDS,
        constants=GenericConstants(),
        connectivity=LAYER_CONNECTIVITY,
        routing_strategies=routing_strategies,
        models=models,
    )


def activate_pdk() -> None:
    """Activate the generic PDK."""
    get_pdk().activate()


PDK = get_pdk()

__all__ = [
    "LAYER",
    "LAYER_STACK",
    "LAYER_VIEWS",
    "MATERIAL_CARDS",
    "PATH",
    "PDK",
    "activate_pdk",
    "cells",
    "config",
    "get_pdk",
    "models",
    "tech",
]
