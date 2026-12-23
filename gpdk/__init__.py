"""Generic PDK for gdsfactory."""

import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.util import find_spec
from typing import Any

import gdsfactory as gf
from gdsfactory.get_factories import get_cells
from pdk_schema import MaterialCard
from pydantic import TypeAdapter

from gpdk import (
    _schematic,  # noqa: F401  # registers cell metadata annotations
    cells,
    config,
    tech,
)
from gpdk._from_yaml import from_yaml
from gpdk._optional import require_module
from gpdk.config import PATH
from gpdk.material_cards import MATERIAL_CARDS
from gpdk.routing_strategies import routing_strategies
from gpdk.simulation_settings import materials_index
from gpdk.tech import (
    CONSTANTS,
    LAYER,
    LAYER_CONNECTIVITY,
    LAYER_STACK,
    LAYER_VIEWS,
    TECH,
    cross_sections,
)

_MODEL_EXECUTION_MODULES = ("jax", "sax", "jaxtyping")


def _missing_model_modules() -> list[str]:
    """The modules that run the Python models and are not installed."""
    return [name for name in _MODEL_EXECUTION_MODULES if find_spec(name) is None]


if find_spec("gpdk_py_models") is not None and not _missing_model_modules():
    # Importing it declares the models, which is how ``gf.models()`` finds them.
    from gpdk.models import declarations as _model_declarations  # noqa: F401

__version__ = "0.0.4"

# Every cell of ``gpdk.cells`` and, apart, those of ``gpdk.cells.containers`` (which are
# among the first too), by leaf name.
_cells = get_cells([cells])
_containers = get_cells([cells.containers])


_material_cards_adapter = TypeAdapter(dict[str, MaterialCard])


@dataclass(frozen=True, eq=False)
class GpdkKit:
    """What the generic PDK carries besides its process data.

    gdsfactory 10 keeps only process data in ``gf.Technology`` (``TECH``): layers,
    stack, views, constants, connectivity, material data, and the *names* of
    transitions and routing strategies. Everything else a PDK user reaches through
    ``gpdk.PDK`` lives here: the cells, the container cells, the cross-section
    factories, the routing strategies as callables, the validated material cards and
    the callable refractive-index functions (``materials_index``).

    The process data is read through ``tech``; the properties and methods below
    forward to it so that code written against ``gf.Pdk`` (``PDK.layer_stack``,
    ``PDK.get_constant("wavelength")``) keeps working.
    """

    tech: gf.Technology
    cells: Mapping[str, Callable[..., Any]]
    containers: Mapping[str, Callable[..., Any]]
    cross_sections: Mapping[str, Callable[..., Any]]
    routing_strategies: dict[str, Callable[..., Any]]
    material_cards: dict[str, MaterialCard] = field(default_factory=dict)
    materials_index: Mapping[str, Callable[..., Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate the material cards."""
        object.__setattr__(
            self,
            "material_cards",
            _material_cards_adapter.validate_python(self.material_cards),
        )

    @property
    def models(self) -> dict[str, Callable[..., Any]]:
        """The SAX models by cell name, a new dict on each access.

        Empty when ``gpdk-py-models``, or what runs its models, is not installed.
        """
        if find_spec("gpdk_py_models") is None or _missing_model_modules():
            return {}
        return get_models()

    @property
    def name(self) -> str:
        """The technology's name."""
        return self.tech.name

    @property
    def layers(self) -> Any:
        """The layer map."""
        return self.tech.layers

    @property
    def layer_stack(self) -> Any:
        """A copy of the layer stack."""
        return self.tech.layer_stack

    @property
    def layer_views(self) -> Any:
        """A copy of the layer views."""
        return self.tech.layer_views

    @property
    def constants(self) -> Any:
        """The constants."""
        return self.tech.constants

    @property
    def connectivity(self) -> Any:
        """The via connectivity."""
        return self.tech.connectivity

    @property
    def layer_transitions(self) -> Any:
        """The layer transitions, as factory names."""
        return self.tech.layer_transitions

    @property
    def dbu(self) -> float:
        """The database unit in um."""
        return self.tech.dbu

    def get_layer(self, layer: Any) -> tuple[int, int]:
        """A layer spec as a ``(layer, datatype)`` pair."""
        return self.tech.get_layer(layer)

    def get_layer_tuple(self, layer: Any) -> tuple[int, int]:
        """A layer spec as a ``(layer, datatype)`` pair."""
        return self.tech.get_layer_tuple(layer)

    def get_layer_name(self, layer: Any) -> str:
        """The name bound to a layer spec."""
        return self.tech.get_layer_name(layer)

    def get_layer_info(self, layer: Any) -> Any:
        """A layer spec as a layer info."""
        return self.tech.get_layer_info(layer)

    def get_layer_stack(self) -> Any:
        """A copy of the layer stack."""
        return self.tech.layer_stack

    def get_layer_views(self) -> Any:
        """A copy of the layer views."""
        return self.tech.layer_views

    def get_constant(self, constant_name: Any) -> Any:
        """A constant by name, or the value itself."""
        return self.tech.get_constant(constant_name)

    def get_material_index(self, material: str, *args: Any, **kwargs: Any) -> Any:
        """A material's data (a ``gdsfactory`` ``Material``) by name."""
        return self.tech.get_material_index(material, *args, **kwargs)

    def get_component(self, component: Any, **kwargs: Any) -> Any:
        """Build a component from a name, a factory or a spec (``gf.get_component``)."""
        return gf.get_component(component, **kwargs)

    def get_cell(self, cell: Any, **kwargs: Any) -> Any:
        """Resolve a cell spec to its factory (``gf.get_cell``)."""
        return gf.get_cell(cell, **kwargs)

    def activate(self, force: bool = False) -> None:
        """Do nothing: gdsfactory 10 has no PDK activation.

        A build selects its technology (``gf.build(tech=gpdk.TECH)``, or the one
        discovered from the calling package). Kept so that ``gpdk.PDK.activate()``
        in code written for gdsfactory 9 keeps running.
        """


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
def get_pdk() -> GpdkKit:
    """Return the generic PDK: ``TECH`` plus the cells, strategies and cards.

    ``cells`` holds every cell of ``gpdk.cells`` by leaf name, ``containers`` those of
    ``gpdk.cells.containers``. ``models`` is not a field: gdsfactory 10 declares models
    with ``@gf.model``, which ``gpdk.models.declarations`` does for every model of
    ``gpdk_py_models``. It warns once when the model sources are installed without
    what runs them.
    """
    missing = _missing_model_modules()
    if missing and find_spec("gpdk_py_models") is not None:
        warnings.warn(
            "Python model sources are installed, but PDK.models is empty because "
            f"execution dependencies are missing: {', '.join(missing)}. "
            "Install 'gpdk-py-models[jax]' to enable Python model execution.",
            UserWarning,
            stacklevel=2,
        )
    return GpdkKit(
        tech=TECH,
        cells=_cells,
        containers=_containers,
        cross_sections=cross_sections,
        routing_strategies=routing_strategies,
        material_cards=MATERIAL_CARDS,
        materials_index=materials_index,
    )


def activate_pdk() -> None:
    """Do nothing: gdsfactory 10 has no PDK activation.

    A build resolves names in its project's context. The function stays so that code
    written for gdsfactory 9 (``gpdk.activate_pdk()``) keeps running; ``gpdk.PDK`` is a
    plain value and ``gpdk.TECH`` the process data for ``gf.build(tech=...)``.
    """


PDK = get_pdk()

__all__ = [
    "CONSTANTS",
    "LAYER",
    "LAYER_CONNECTIVITY",
    "LAYER_STACK",
    "LAYER_VIEWS",
    "MATERIAL_CARDS",
    "PATH",
    "PDK",
    "TECH",
    "GpdkKit",
    "activate_pdk",
    "cells",
    "config",
    "from_yaml",
    "get_pdk",
    "models",
    "tech",
]
