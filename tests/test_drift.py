"""Drift guards.

Tier A guards gpdk against gdsfactory's component set and survives the later stage where
core drops its own generic PDK. Tier B compares gpdk's copied technology against
``gdsfactory.gpdk`` and is deliberately temporary: when core removes that module these
tests skip themselves. The migration at that point is to DELETE tier B, not to fix it.

gpdk is a superset of core: it adds hand-written electrical / electro-optic cells,
layers and stack levels (docs/adr/0001-hand-written-electrical-cells.md). Every guard
therefore checks that core is contained in gpdk, unchanged, not that they are equal.
"""

import functools

import pytest

import gpdk


@pytest.fixture
def gf_gpdk():
    """Tier B only: core's own generic-PDK module.

    ``pytest.importorskip`` is called here, inside a fixture, rather than at module
    level. At module level, a failed import raises ``Skipped`` with
    ``allow_module_level=True``, which skips collection of the *entire file* -- that
    would silently take the tier-A tests down with it the day core drops
    ``gdsfactory.gpdk``, at exactly the moment tier A is supposed to fail loudly if
    gpdk's coverage guard breaks. Requesting this fixture (only the tier-B tests
    below do) confines the skip to those tests.
    """
    return pytest.importorskip(
        "gdsfactory.gpdk", reason="tier B: core dropped its gpdk"
    )


def test_layer_map_matches_core(gf_gpdk):
    """Tier B: every core layer name and (layer, datatype) pair is in gpdk unchanged.

    A gdsfactory 10 ``LayerMap`` iterates over names, so the table is read with
    ``items()`` (name to ``(layer, datatype)``).
    """
    ours = dict(gpdk.tech.LAYER.items())
    theirs = dict(gf_gpdk.LAYER.items())
    assert theirs, "core's layer map is empty: the comparison would pass vacuously"
    assert theirs.items() <= ours.items()


# The pn doping levels of core's layer stack (GDS 20-25). gdsfactory 10 added them to
# core's generic stack on the waveguide silicon (0.22 um); gpdk's own doping levels
# (`gpdk.layer_stack.DOPING`, docs/adr/0001) sit on the 90 nm slab. The two are
# different on purpose (this is not drift to repair here), so they are excluded from the
# containment check and pinned by `test_doping_levels_differ_from_core_on_purpose`.
_CORE_PN_DOPING_LEVELS = ("n", "p", "np", "pp", "npp", "ppp")


def _stack_levels(layer_stack) -> dict[str, tuple[float, float]]:
    """Return ``{level name: (thickness, zmin)}`` of a gdsfactory 10 ``LayerStack``."""
    return {
        name: (level.thickness, level.zmin)
        for name, level in layer_stack.layers.items()
    }


def test_layer_stack_matches_core(gf_gpdk):
    """Tier B: every core layer stack level is in gpdk with the same thickness/zmin.

    The pn doping levels are excluded (see `_CORE_PN_DOPING_LEVELS`).
    """
    ours = _stack_levels(gpdk.tech.LAYER_STACK)
    theirs = {
        name: value
        for name, value in _stack_levels(gf_gpdk.LAYER_STACK).items()
        if name not in _CORE_PN_DOPING_LEVELS
    }
    assert theirs, "core's layer stack is empty: the comparison would pass vacuously"
    assert theirs.items() <= ours.items()


def test_doping_levels_differ_from_core_on_purpose(gf_gpdk):
    """Tier B: pin the one known difference, so a change on either side is noticed.

    Core (gdsfactory 10) puts the pn doping on the waveguide silicon, gpdk on the slab.
    Strict on purpose: when core's thickness changes to gpdk's or the reverse, this
    fails and the exclusion above must go.
    """
    from gdsfactory.gpdk.layer_stack import LayerStackParameters as CoreParameters

    from gpdk.layer_stack import LayerStackParameters

    ours = _stack_levels(gpdk.tech.LAYER_STACK)
    theirs = _stack_levels(gf_gpdk.LAYER_STACK)
    for name in _CORE_PN_DOPING_LEVELS:
        assert theirs[name] == (CoreParameters.thickness_wg, 0.0)
        assert ours[name] == (LayerStackParameters.thickness_slab_deep_etch, 0.0)


def test_layer_views_cover_core(gf_gpdk):
    """Tier B: every layer core's ``LAYER_VIEWS`` draws is also drawn by layers.yaml.

    Compared by GDS layer rather than view name: gpdk renames core's CAPACITOR view to
    MIM. gdsfactory 10 ships its views as a Python value, not as a ``layer_views.yaml``
    file, so core's ``LAYER_VIEWS`` is read directly. layers.lyp is generated from
    layers.yaml, so it is not compared separately.
    """

    def drawn(layer_views):
        # layers.yaml nests views in groups (WAFER is a member of one), so group
        # members are followed.
        found = set()
        pending = [view for _, view in layer_views.get_layer_views().items()]
        while pending:
            view = pending.pop()
            if view.layer is not None:
                found.add(tuple(view.layer))
            members = view.group_members
            if members:
                pending.extend(member for _, member in members.items())
        return found

    core = drawn(gf_gpdk.LAYER_VIEWS)
    assert core, "core draws no layer: the comparison would pass vacuously"
    assert core <= drawn(gpdk.tech.LAYER_VIEWS)


def _gpdk_cells_by_leaf_name() -> dict[str, object]:
    """Return gpdk's cells and containers keyed by leaf name.

    ``PDK.cells`` keys are qualified (``gpdk.cells.waveguides.straight``). Core's keys
    are leaf names, so a leaf name that two gpdk modules both define would make the
    comparison ambiguous; that is an error here.
    """
    cells: dict[str, object] = {}
    for qualified, factory in {**gpdk.PDK.cells, **gpdk.PDK.containers}.items():
        leaf = qualified.rsplit(".", 1)[-1]
        assert cells.get(leaf, factory) is factory, f"leaf name {leaf!r} is ambiguous"
        cells[leaf] = factory
    return cells


def test_tier_a_cell_coverage_matches_gdsfactory():
    """Tier A: gpdk wraps every cell gdsfactory registers (plus its own extras).

    This guard survives the later stage where core drops @cell from gf.components:
    the plain functions remain in gf.components, and they are what gpdk decorates.

    gdsfactory 10 has no ``gdsfactory.containers`` module (its container cells are in
    ``gf.components``), and ``PDK.cells`` is keyed by qualified name, so gpdk's cells
    are compared by leaf name (docs/adr/0002-gdsfactory-10.md, item 4).
    """
    import gdsfactory as gf
    from gdsfactory.get_factories import get_cells

    core = set(get_cells([gf.components]))
    assert core, "core registers no cell: the comparison would pass vacuously"
    assert core <= set(_gpdk_cells_by_leaf_name())


def _is_literal_comparable(value: object) -> bool:
    """True if ``value`` has a meaningful equality beyond identity.

    ``functools.partial`` objects have no custom ``__eq__``, so two independently
    constructed partials with identical func/args/keywords are never ``==``. gpdk's
    generated wrappers necessarily build their own partial instances at gpdk's
    module-load time, distinct objects from whatever core built at its own
    module-load time, even when the wrapper is a completely faithful re-emission.
    Skip default-value comparison for those; everything else compares normally.
    """
    return not isinstance(value, functools.partial)


def _annotation_str(annotation: object) -> str:
    """Normalize an annotation to its ``from __future__ import annotations`` string form.

    Every generated wrapper module uses that future import, so its annotations are
    already plain strings (e.g. ``"float | None"``). Core modules that do *not* use it
    carry live objects (e.g. the class ``float``, or a ``TypeAliasType`` like ``Size``)
    for the same conceptual annotation. ``inspect.formatannotation`` renders a live
    object the same way Python's own future-annotations stringification would; a
    string annotation is already in that form and is returned unchanged.
    """
    import inspect

    return (
        annotation
        if isinstance(annotation, str)
        else inspect.formatannotation(annotation)
    )


def _kind_ok(core_kind: object, wrapper_kind: object) -> bool:
    """Accept the one parameter-kind asymmetry ``functools.partial`` derivation forces.

    Some core cells are themselves registered as ``functools.partial(base, angle=180)``
    (e.g. ``bend_circular180``, ``mzi1x2``, ``grating_coupler_te``). ``inspect.signature``
    on such a partial promotes the bound parameter, and every parameter after it, to
    ``KEYWORD_ONLY`` -- that ``*`` is an artifact of how partials are introspected, not an
    author-written ``*`` in any ``def``. The generated wrapper flattens the partial into a
    plain ``def`` with the bound value as an explicit default, so those parameters come
    back as ``POSITIONAL_OR_KEYWORD``. gpdk is strictly more permissive here (any call
    valid against core is still valid against the wrapper), so this one direction of
    mismatch is accepted; any other kind difference (VAR_POSITIONAL, VAR_KEYWORD,
    POSITIONAL_ONLY, or the reverse direction) is still treated as real drift.
    """
    import inspect

    return core_kind == wrapper_kind or (
        core_kind is inspect.Parameter.KEYWORD_ONLY
        and wrapper_kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    )


def test_tier_a_signatures_match_gdsfactory():
    """Tier A: each wrapper's signature matches the gdsfactory function it wraps.

    Compared structurally (per-parameter name/kind/annotation, and default only when
    both defaults are literal-comparable) rather than via ``Signature.__eq__``, for two
    reasons, both rooted in ``functools.partial``:

    1. A handful of core cells (e.g. ``add_fiber_array``, ``ring_double_pn``, ``awg``)
       have a parameter whose *default value* is a ``functools.partial`` instance.
       ``functools.partial`` has no custom ``__eq__``, so two independently-constructed
       partial instances with identical func/args/keywords are never ``==``, even though
       the wrapper faithfully re-emits the same partial call.
    2. Some core cells *are themselves* a ``functools.partial`` of a base cell with one
       or more keywords bound (e.g. ``bend_circular180 == partial(bend_circular,
       angle=180)``). ``inspect.signature`` promotes the bound parameter and everything
       after it to ``KEYWORD_ONLY`` for such partials; see ``_kind_ok`` above.

    Annotations are compared via ``_annotation_str`` rather than raw ``!=`` because the
    generated wrapper modules use ``from __future__ import annotations`` (annotations are
    plain strings) while some core modules do not (annotations are live objects); the two
    representations must be normalized before comparison or every parameter would report
    as a false mismatch.

    This still catches real drift: added/removed/renamed/reordered params, wrong
    annotation, wrong literal default, or any parameter-kind change other than the one
    partial-derived asymmetry called out above.
    """
    import inspect

    import gdsfactory as gf
    from gdsfactory.get_factories import get_cells

    core = dict(get_cells([gf.components]))
    all_cells = _gpdk_cells_by_leaf_name()
    mismatched = []
    for name, func in core.items():
        core_params = list(inspect.signature(func).parameters.values())
        wrapper_params = list(inspect.signature(all_cells[name]).parameters.values())
        if len(core_params) != len(wrapper_params):
            mismatched.append(name)
            continue
        for core_param, wrapper_param in zip(core_params, wrapper_params):
            if core_param.name != wrapper_param.name:
                mismatched.append(name)
                break
            if not _kind_ok(core_param.kind, wrapper_param.kind):
                mismatched.append(name)
                break
            if _annotation_str(core_param.annotation) != _annotation_str(
                wrapper_param.annotation
            ):
                mismatched.append(name)
                break
            if (
                _is_literal_comparable(core_param.default)
                and _is_literal_comparable(wrapper_param.default)
                and core_param.default != wrapper_param.default
            ):
                mismatched.append(name)
                break
    assert not mismatched
