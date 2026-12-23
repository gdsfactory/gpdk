"""``pack_doe``: a DOE (design of experiments) packed into one component.

gdsfactory 9 shipped ``pack_doe`` as a container cell. gdsfactory 10 keeps only a
review stub of that name (it has ``pack_doe_grid``, which places the DOE on a grid),
so GPDK carries this cell itself. It is built on the two functions gdsfactory 10 does
provide: ``generate_doe`` (the components and their settings) and ``gf.pack``.

Hand-written: ``.github/generate_cells.py`` re-exports this module from
``gpdk/cells/__init__.py`` (``HAND_WRITTEN``) and does not check it. See
docs/adr/0002-gdsfactory-10.md, item 25.

Departure from gdsfactory 9: ``gf.pack`` of gdsfactory 10 is a shelf packer, not
rectpack's MaxRects, so the packed positions differ; the children, their ports
(``<index>_<name>``) and the spacing rule are the same.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import gdsfactory as gf
from gdsfactory.component_functions.containers.pack_doe import generate_doe

__all__ = ["pack_doe"]


@gf.cell
def pack_doe(
    doe: str | Callable[..., Any] | dict[str, object] | None = "straight",
    settings: Mapping[str, Sequence[object]] | None = None,
    do_permutations: bool = False,
    function: str | Callable[..., Any] | dict[str, object] | None = None,
    spacing: float = 10.0,
    aspect_ratio: tuple[float, float] = (1.0, 1.0),
    max_size: tuple[float | None, float | None] = (None, None),
    sort_by_area: bool = True,
    density: float = 1.1,
    precision: float = 0.01,
    text: str | None = None,
    text_prefix: str = "",
    text_mirror: bool = False,
    text_rotation: int = 0,
    text_offsets: tuple[tuple[float, float], ...] = ((0, 0),),
    text_anchors: tuple[str, ...] = ("cc",),
    rotation: int = 0,
    h_mirror: bool = False,
    v_mirror: bool = False,
    add_ports_prefix: bool = True,
    add_ports_suffix: bool = False,
) -> gf.Component:
    """Pack a component DOE (design of experiments) into one component.

    Args:
        doe: the component (name, factory or spec) built once per settings row.
            ``None`` means ``"straight"``.
        settings: parameter name -> values. Zipped column-wise, or all products with
            ``do_permutations``. ``None`` means ``{"length": [5.0]}``.
        do_permutations: use every combination of the values.
        function: applied to each component (add padding, grating couplers).
        spacing: minimum distance between adjacent shapes.
        aspect_ratio: (width, height) ratio of the rectangular bin.
        max_size: limits the size into which the shapes are packed.
        sort_by_area: pre-sort the shapes by area.
        density: kept for gdsfactory 9 compatibility; must be at least 1.01.
        precision: rounding step of the packed positions.
        text: name of a text cell (``"text_rectangular"``), to label each shape.
        text_prefix: label prefix: ``"A"`` gives ``A1``, ``A2``, ...
        text_mirror: mirror the labels.
        text_rotation: label rotation in degrees.
        text_offsets: label offsets, relative to the anchors.
        text_anchors: label anchors on each shape (``cc``, ``nc``, ``sw``, ...).
        rotation: rotation of each shape in degrees.
        h_mirror: mirror each shape about the y axis.
        v_mirror: mirror each shape about the x axis.
        add_ports_prefix: name the ports ``<index>_<name>``.
        add_ports_suffix: name the ports ``<name>_<index>``.

    Raises:
        ValueError: if the shapes do not fit in one bin (``max_size`` too small).
    """
    components, settings_list = generate_doe(
        doe=doe or "straight",
        settings=settings or {"length": [5.0]},
        do_permutations=do_permutations,
        function=function or None,
    )

    def label(value: str) -> gf.Component:
        return gf.get_component(text, text=value)

    bins = gf.pack(
        components,
        spacing=spacing,
        aspect_ratio=aspect_ratio,
        max_size=max_size,
        sort_by_area=sort_by_area,
        density=density,
        precision=precision,
        text=label if text else None,
        text_prefix=text_prefix,
        text_mirror=text_mirror,
        text_rotation=text_rotation,
        text_offsets=text_offsets,
        text_anchors=text_anchors,
        rotation=rotation,
        h_mirror=h_mirror,
        v_mirror=v_mirror,
        add_ports_prefix=add_ports_prefix,
        add_ports_suffix=add_ports_suffix,
    )
    if len(bins) > 1:
        raise ValueError(
            f"failed to pack in one Component, it created {len(bins)} Components"
        )

    packed = bins[0]
    packed.info["doe_names"] = [component.name for component in components]
    packed.info["doe_settings"] = settings_list
    return packed
