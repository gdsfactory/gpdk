"""Probe gdsfactory 10 for the points the GPDK port depends on (Step 6).

    python probe_gf10.py [--out FILE] [--keep]

Run it with the interpreter of the gdsfactory 10 environment. It prints one
PASS/FAIL/INFO line per probe item, then the evidence for each item.

* PASS: gdsfactory 10 supports what GPDK does today, in the form the port needs.
* FAIL: it does not; the port needs a decision (see docs/adr/0002-gdsfactory-10.md).
* INFO: evidence only, nothing to decide from it alone.

How it runs: the parent process writes a throwaway project (a ``pyproject.toml``,
a package and a script) into a temporary directory and runs the checks there in a
child process. gdsfactory 10 resolves layers, cells and its store from the project
that starts the build, so the checks must not run inside this repository (that
would write a ``.gdsf`` store into it and resolve names in GPDK's own package).

``GdsfDivergenceWarning`` is turned into an error in the child
(``warnings.simplefilter("error", gf.GdsfDivergenceWarning)``), which is the same
filter as ``-W error::gdsfactory.GdsfDivergenceWarning``. A check that wants to
*see* a warning records it instead.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
import importlib
import importlib.metadata as md
import importlib.util
import inspect
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import traceback
import warnings

# --------------------------------------------------------------------------- #
# Throwaway project (written by the parent, used by the child)
# --------------------------------------------------------------------------- #

PYPROJECT = """\
[project]
name = "probeproj"
version = "0.0.0"
requires-python = ">=3.12"
"""

DEFAULT_LAYERS = [
    ("WG", (1, 0)),
    ("WGCLAD", (111, 0)),
    ("M3", (49, 0)),
    ("MTOP", (49, 0)),
    ("PORT", (1, 10)),
    ("WG_PIN", (1, 10)),
    ("ACTIVE", (10, 0)),
]

LAYER_MAP_TEMPLATE = '''\
"""Layer map of the probe project, in the class form GPDK uses."""

from gdsfactory.technology.layer_map import Layer, LayerMap


class LAYER(LayerMap):
    """Probe layer map."""

{body}
    CUSTOM: Layer = (77, 0)
'''

CELLS = '''\
"""Cells for the probe: wrapper shapes, scratch components, bare-name clashes."""

from __future__ import annotations

import gdsfactory as gf


@gf.cell
def straight(length: float = 10.0, width: float = 0.5) -> gf.Component:
    """Wrapper that returns the core cell's component (the generated-wrapper shape)."""
    return gf.components.straight(length=length, width=width)


@gf.cell
def straight_ref(length: float = 10.0, width: float = 0.5) -> gf.Component:
    """Wrapper that places the core cell and re-exports its ports."""
    c = gf.Component()
    ref = c << gf.components.straight(length=length, width=width)
    c.add_ports(ref.ports)
    return c


@gf.cell
def scratch_polygons(w: float = 2.0) -> gf.Component:
    """Throwaway component used to hold shapes that are then read back."""
    tmp = gf.Component()
    tmp.add_rectangle((1, 0), 0, 0, w, 1)
    c = gf.Component()
    for points in tmp.get_polygons_points(layer=(1, 0)):
        c.add_polygon(points, layer=(1, 0))
    return c


@gf.cell
def scratch_boolean(w: float = 2.0) -> gf.Component:
    """Throwaway components combined with gf.boolean."""
    a = gf.Component()
    a.add_rectangle((1, 0), 0, 0, w, 1)
    b = gf.Component()
    b.add_rectangle((1, 0), w / 2, 0, w * 1.5, 1)
    merged = gf.boolean(a, b, "or", layer=(1, 0))
    c = gf.Component()
    c << merged
    return c


@gf.cell
def scratch_boolean_polygons(w: float = 2.0) -> gf.Component:
    """Throwaway components combined with gf.boolean; only the polygons are kept."""
    a = gf.Component()
    a.add_rectangle((1, 0), 0, 0, w, 1)
    b = gf.Component()
    b.add_rectangle((1, 0), w / 2, 0, w * 1.5, 1)
    merged = gf.boolean(a, b, "or", layer=(1, 0))
    c = gf.Component()
    for points in merged.get_polygons_points(layer=(1, 0)):
        c.add_polygon(points, layer=(1, 0))
    return c


@gf.cell
def custom_layer_cell(w: float = 2.0) -> gf.Component:
    """Draws on a layer name only the project's layer map knows."""
    c = gf.Component()
    c.add_rectangle("CUSTOM", 0, 0, w, 1)
    return c
'''

CELLS_CLASH = '''\
"""A wrapper with core's leaf name AND core's signature (what every generated GPDK
wrapper has), but a different drawing, so a silent name merge would show."""

from __future__ import annotations

import gdsfactory as gf


@gf.cell
def straight(
    length: float = 10.0,
    npoints: int = 2,
    cross_section: gf.cross_section.CrossSectionSpec = "strip",
    width: float | None = None,
    port_type: str | None = None,
) -> gf.Component:
    return gf.components.straight(
        length=length,
        npoints=npoints,
        cross_section=cross_section,
        width=1.0,
        port_type=port_type,
    )


@gf.cell
def top_both() -> gf.Component:
    c = gf.Component()
    c << gf.components.straight(length=10.0)
    c << straight(length=10.0)
    return c
'''

CELLS_OK_DECORATORS = '''\
"""Decorator arguments GPDK's generated cells carry today."""

from __future__ import annotations

import gdsfactory as gf


@gf.cell(tags=["probe"])
def with_tags(length: float = 5.0) -> gf.Component:
    return gf.components.straight(length=length)


@gf.cell(tags=["probe"], check_instances="ignore")
def with_check_instances_str(length: float = 5.0) -> gf.Component:
    return gf.components.straight(length=length)


@gf.cell(check_instances=True)
def with_check_instances_bool(length: float = 5.0) -> gf.Component:
    return gf.components.straight(length=length)


@gf.cell(symbol="straight")
def with_symbol(length: float = 5.0) -> gf.Component:
    return gf.components.straight(length=length)
'''

CELLS_LEGACY_DECORATOR = '''\
"""A decorator argument gdsfactory 10 says it removed."""

from __future__ import annotations

import gdsfactory as gf


def _schematic() -> None:
    return None


@gf.cell(schematic_function=_schematic)
def with_schematic_function(length: float = 5.0) -> gf.Component:
    return gf.components.straight(length=length)
'''

MODELS = '''\
"""A model declaration in the form the migration guide describes."""

from __future__ import annotations

import gdsfactory as gf


@gf.model(engine="sax", cells=["probepkg.cells.straight"])
def straight_model(wl: float = 1.55, length: float = 10.0) -> dict:
    return {("o1", "o2"): 1.0}
'''

YAML_ROUTE = """\
instances:
  a:
    component: straight_ref
    settings: {length: 10}
  b:
    component: straight_ref
    settings: {length: 10}
placements:
  a: {x: 0, y: 0}
  b: {x: 100, y: 60}
routes:
  r1:
    links:
      a,o2: b,o1
    routing_strategy: STRATEGY
    settings: {}
"""


def write_project(root: pathlib.Path, gpdk_layer_map: pathlib.Path | None) -> None:
    """Write the throwaway project into ``root``."""
    pairs = parse_gpdk_layer_map(gpdk_layer_map) if gpdk_layer_map else None
    pairs = pairs or DEFAULT_LAYERS
    body = "\n".join(f"    {name}: Layer = {value!r}" for name, value in pairs)
    pkg = root / "probepkg"
    pkg.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "layer_map.py").write_text(
        LAYER_MAP_TEMPLATE.format(body=body), encoding="utf-8"
    )
    (pkg / "cells.py").write_text(CELLS, encoding="utf-8")
    (pkg / "clash.py").write_text(CELLS_CLASH, encoding="utf-8")
    (pkg / "cells_ok_decorators.py").write_text(CELLS_OK_DECORATORS, encoding="utf-8")
    (pkg / "cells_legacy_decorator.py").write_text(
        CELLS_LEGACY_DECORATOR, encoding="utf-8"
    )
    (pkg / "models.py").write_text(MODELS, encoding="utf-8")
    (root / "route.pic.yml.tmpl").write_text(YAML_ROUTE, encoding="utf-8")


def parse_gpdk_layer_map(
    path: pathlib.Path | None,
) -> list[tuple[str, tuple[int, int]]]:
    """``(name, (layer, datatype))`` of every ``NAME: Layer = (a, b)`` in ``class LAYER``."""
    if path is None or not path.is_file():
        return []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "LAYER":
            return [
                (st.target.id, ast.literal_eval(st.value))
                for st in node.body
                if isinstance(st, ast.AnnAssign)
                and isinstance(st.target, ast.Name)
                and isinstance(st.value, ast.Tuple)
            ]
    return []


def find_repo_root() -> pathlib.Path | None:
    """Find the checkout this file sits in.

    It is the nearest parent with ``gpdk/layer_map.py`` *and* a ``pyproject.toml``
    (a copy under ``plan-gf10/proposed`` has no pyproject).
    """
    for parent in pathlib.Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file() and (
            parent / "gpdk" / "layer_map.py"
        ).is_file():
            return parent
    return None


def find_baseline(root: pathlib.Path | None) -> pathlib.Path | None:
    """The 9.51 build's meta.json (``build_cells.py --out build/gf10/baseline-9.51``)."""
    candidates = (
        [pathlib.Path(os.environ["PROBE_BASELINE"])]
        if os.environ.get("PROBE_BASELINE")
        else []
    )
    if root is not None:
        candidates += [
            root / "build" / "gf10" / "baseline-9.51" / "meta.json",
            root / "plan-gf10" / "build" / "gf10" / "baseline-9.51" / "meta.json",
        ]
    return next((c for c in candidates if c.is_file()), None)


# --------------------------------------------------------------------------- #
# Result bookkeeping
# --------------------------------------------------------------------------- #


class Result:
    """Evidence of one item: ``expect`` lines decide PASS/FAIL, ``note`` lines do not."""

    def __init__(self, informational: bool = False) -> None:
        """Start with no evidence; ``informational`` items never FAIL."""
        self.ok = True
        self.informational = informational
        self.lines: list[str] = []

    def note(self, text: str) -> None:
        """Record a line of evidence that does not decide the result."""
        self.lines.append(f"     {text}")

    def expect(self, condition: object, text: str) -> bool:
        """Record a line of evidence; a false ``condition`` makes the item FAIL."""
        self.lines.append(f"  {'ok  ' if condition else 'FAIL'} {text}")
        self.ok = self.ok and bool(condition)
        return bool(condition)

    @property
    def status(self) -> str:
        """``PASS``, ``FAIL`` or ``INFO``."""
        if self.informational:
            return "INFO"
        return "PASS" if self.ok else "FAIL"


ITEMS: list[tuple[int, str, bool, object]] = []


def item(number: int, title: str, informational: bool = False):
    """Register a probe function as item ``number`` of the report."""

    def decorate(func):
        ITEMS.append((number, title, informational, func))
        return func

    return decorate


@contextlib.contextmanager
def recording():
    """Record every warning (instead of the error filter the child sets)."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        yield caught


def fmt_warnings(caught, limit: int = 3) -> str:
    """Format the first ``limit`` recorded warnings on one line."""
    texts = [f"{w.category.__name__}: {str(w.message)[:300]}" for w in caught]
    return "; ".join(texts[:limit]) + (
        f" (+{len(texts) - limit} more)" if len(texts) > limit else ""
    )


def short(exc: BaseException, limit: int = 220) -> str:
    """One-line text of an exception, cut at ``limit`` characters."""
    return f"{type(exc).__name__}: {str(exc)[:limit]}".replace("\n", " ")


def pair_of(value) -> tuple[int, int] | None:
    """A layer value as a ``(layer, datatype)`` tuple, whatever its type."""
    try:
        t = tuple(value)
        if len(t) == 2:
            return (int(t[0]), int(t[1]))
    except Exception:  # noqa: BLE001
        pass
    try:
        return (int(value.layer), int(value.datatype))
    except Exception:  # noqa: BLE001
        return None


def gpdk_like_layer_map():
    """A LayerMap built like GPDK's: class form, annotated, with aliases."""
    from gdsfactory.technology.layer_map import Layer, LayerMap

    path = os.environ.get("PROBE_GPDK_LAYER_MAP")
    pairs = parse_gpdk_layer_map(pathlib.Path(path)) if path else []
    pairs = pairs or DEFAULT_LAYERS
    namespace = {"__annotations__": {name: Layer for name, _ in pairs}}
    namespace.update(dict(pairs))
    namespace["__module__"] = "probe_gf10"
    # The same call the class statement makes: the metaclass turns it into a map.
    return type(LayerMap)("LAYER", (LayerMap,), namespace)


# --------------------------------------------------------------------------- #
# Items
# --------------------------------------------------------------------------- #


@item(1, "LayerMap declaration form (class form, aliases, iteration)")
def probe_layer_map(r: Result) -> None:
    """Item 1: how a ``LayerMap`` is declared, aliases, iteration."""
    import gdsfactory as gf
    import gdsfactory.gpdk.layer_map as core_map
    from gdsfactory.technology.layer_map import Layer, LayerMap

    source = inspect.getsource(core_map)
    declaration = [ln for ln in source.splitlines() if ln.startswith("LAYER")]
    r.note(f"gdsfactory.gpdk.layer_map source: {declaration[:2]}")
    r.note(f"gf.technology.LayerMap = {LayerMap!r}")

    # 1a: the class form (what GPDK writes today, with the kfactory line removed).
    class Small(LayerMap):
        WG: Layer = (1, 0)
        M3: Layer = (49, 0)
        MTOP: Layer = (49, 0)
        PORT: Layer = (1, 10)
        WG_PIN: Layer = (1, 10)

    r.expect(
        not isinstance(Small, type),
        f"`class X(LayerMap)` evaluates to a value: {type(Small).__name__}",
    )
    r.expect(
        len(Small) == 5 if hasattr(Small, "__len__") else False,
        f"all 5 annotated entries kept, including 2 aliased pairs (len={len(Small) if hasattr(Small, '__len__') else '?'})",
    )
    wg = Small.WG
    r.note(f"X.WG -> {wg!r} ({type(wg).__name__})")
    r.expect(pair_of(wg) == (1, 0), "X.WG reads as the pair (1, 0)")
    r.expect(wg == (1, 0), "X.WG == (1, 0)")
    r.expect(
        hash(wg) == hash((1, 0)),
        "hash(X.WG) == hash((1, 0)) (usable as dict key next to tuples)",
    )
    table = {Small.PORT: "optical", Small.WG: "optical"}
    r.expect(
        table.get((1, 10)) == "optical",
        "dict keyed by X.PORT is found with the tuple (1, 10)",
    )

    # 1b: two names for one pair.
    r.expect(
        Small.M3 == Small.MTOP and Small.PORT == Small.WG_PIN,
        "aliases M3/MTOP and PORT/WG_PIN both readable and equal",
    )
    try:
        back = Small.get_layer_name((49, 0))
        r.note(f"reverse lookup of (49, 0) names it {back!r} (M3 or MTOP)")
        r.expect(back in ("M3", "MTOP"), "reverse lookup returns one of the aliases")
    except Exception as exc:  # noqa: BLE001
        r.expect(False, f"reverse lookup get_layer_name((49, 0)) raised {short(exc)}")

    # 1c: iteration, as tests/test_drift.py:46-47 does it.
    try:
        elements = list(Small)
        r.note(f"iterating X yields {type(elements[0]).__name__}: {elements[:3]!r}")
        has_attrs = all(
            hasattr(e, a) for e in elements for a in ("name", "layer", "datatype")
        )
        r.expect(
            has_attrs,
            "iterating yields objects with .name .layer .datatype (test_drift as written)",
        )
    except Exception as exc:  # noqa: BLE001
        r.expect(False, f"iterating X raised {short(exc)}")
    try:
        mapping = {k: pair_of(v) for k, v in Small.items()}
        r.expect(mapping["WG"] == (1, 0), f"X.items() gives name -> pair: {mapping}")
    except Exception as exc:  # noqa: BLE001
        r.expect(False, f"X.items() raised {short(exc)}")

    # 1d: core's layers are contained in GPDK's, with the same pairs (tier-B drift test).
    path = os.environ.get("PROBE_GPDK_LAYER_MAP")
    ours = dict(parse_gpdk_layer_map(pathlib.Path(path))) if path else {}
    if ours:
        theirs = {k: pair_of(v) for k, v in gf.gpdk.LAYER.items()}
        missing = {k: v for k, v in theirs.items() if ours.get(k) != v}
        r.note(
            f"core gf.gpdk.LAYER has {len(theirs)} names; GPDK's class LAYER has {len(ours)}"
        )
        r.expect(
            not missing,
            f"every core name is in GPDK with the same pair (differences: {missing})",
        )
        extra = sorted(set(ours) - set(theirs))
        r.note(f"names only GPDK has ({len(extra)}): {extra}")
    else:
        r.note(
            "GPDK's gpdk/layer_map.py not found next to this file: core-vs-GPDK pair check skipped"
        )

    # 1e: a project-level class LAYER(LayerMap) is the layer map its cells resolve names in.
    sys.path.insert(0, str(pathlib.Path.cwd()))
    cells = importlib.import_module("probepkg.cells")
    try:
        c = cells.custom_layer_cell()
        pairs = [tuple(p) for p in c.layer_pairs()]
        r.expect(
            (77, 0) in pairs,
            f"layer name only the project map knows (CUSTOM) resolves inside a project cell: layer_pairs={pairs}",
        )
    except BaseException as exc:  # noqa: BLE001
        r.expect(
            False, f"project cell drawing on layer name 'CUSTOM' raised {short(exc)}"
        )


@item(2, "LogicalLayer operators (- & |), LayerLevel, LayerStack, processes")
def probe_layer_stack(r: Result) -> None:
    """Item 2: ``LogicalLayer`` operators and the layer stack API."""
    from gdsfactory.technology import DerivedLayer, LayerLevel, LayerStack, LogicalLayer
    from gdsfactory.technology.processes import (  # noqa: F401
        Anneal,
        Etch,
        Grow,
        ImplantPhysical,
        Planarize,
        ProcessStep,
    )

    r.expect(
        True,
        "gdsfactory.technology.processes: Anneal Etch Grow ImplantPhysical Planarize ProcessStep import",
    )
    layers = gpdk_like_layer_map()
    a = LogicalLayer(layer=layers.WG)
    b = LogicalLayer(layer=layers.M3)
    c = LogicalLayer(layer=layers.PORT)
    for label, make in (
        ("a - b", lambda: a - b),
        ("a & b", lambda: a & b),
        ("a | b", lambda: a | b),
        ("(a - b) - c", lambda: (a - b) - c),
        ("a & (b | c)", lambda: a & (b | c)),
    ):
        try:
            value = make()
            r.expect(
                isinstance(value, DerivedLayer),
                f"{label} -> {type(value).__name__} operation={getattr(value, 'operation', '?')!r}",
            )
        except Exception as exc:  # noqa: BLE001
            r.expect(False, f"{label} raised {short(exc)}")
    try:
        level = LayerLevel(
            layer=a - b,
            thickness=0.22,
            zmin=0.0,
            material="Si",
            mesh_order=2,
            sidewall_angle=10,
            width_to_z=0.5,
            derived_layer=LogicalLayer(layer=layers.WG),
            info={"ion": "P", "concentration": 5e17},
        )
        stack = LayerStack(layers={"core": level})
        r.expect(
            stack.layers["core"].thickness == 0.22,
            "LayerLevel(... sidewall_angle, width_to_z, derived_layer, info) and LayerStack(layers=) build; .layers['core'].thickness reads back",
        )
        r.note(
            f"LayerStack members with 'dump': {[m for m in dir(stack) if 'dump' in m or m.startswith('to_')]}"
        )
        try:
            dumped = stack.model_dump()
            r.expect(
                "layers" in dumped,
                f"LayerStack.model_dump()['layers'] (tests/test_layer_stack.py:48) -> keys {list(dumped)[:4]}",
            )
        except Exception as exc:  # noqa: BLE001
            r.expect(False, f"LayerStack.model_dump() raised {short(exc)}")
    except Exception as exc:  # noqa: BLE001
        r.expect(False, f"LayerLevel/LayerStack construction raised {short(exc)}")

    # 2b: the real gpdk/layer_stack.py, executed as it is, on top of gpdk/layer_map.py
    map_path = os.environ.get("PROBE_GPDK_LAYER_MAP")
    stack_path = os.environ.get("PROBE_GPDK_LAYER_STACK")
    if not (map_path and stack_path and pathlib.Path(stack_path).is_file()):
        r.note(
            "gpdk/layer_stack.py not found next to this file: executing it unchanged was skipped"
        )
        return
    import types

    saved = {
        name: sys.modules.get(name)
        for name in ("gpdk", "gpdk.layer_map", "gpdk.layer_stack")
    }
    try:
        package = types.ModuleType("gpdk")
        package.__path__ = []
        sys.modules["gpdk"] = package
        for name, path in (
            ("gpdk.layer_map", map_path),
            ("gpdk.layer_stack", stack_path),
        ):
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            setattr(package, name.rpartition(".")[2], module)
        stack_module = sys.modules["gpdk.layer_stack"]
        stack = stack_module.get_layer_stack()
        materials = {name: level.material for name, level in stack.layers.items()}
        r.expect(
            len(materials) == 28
            and materials["core"] == "Si"
            and materials["box"] == "SiO2"
            and materials["nitride"] == "SiN",
            f"gpdk/layer_stack.py runs unchanged on {pathlib.Path(map_path).as_posix()}: {len(materials)} levels (tests/test_layer_stack.py expects 28), core={materials.get('core')}, box={materials.get('box')}, nitride={materials.get('nitride')}",
        )
        derived = stack.layers["np"]
        r.note(
            f"a doping level built with `LogicalLayer(layer=...) & silicon`: layer={derived.layer!r}"
        )
        steps = stack_module.get_process()
        r.expect(
            len(steps) > 0,
            f"get_process() builds {len(steps)} steps ({sorted({type(s).__name__ for s in steps})}); steps with .material: {sum(hasattr(s, 'material') for s in steps)} (test expects 5)",
        )
        serialized = stack.to_dict()
        keys = (
            list(serialized)[:6]
            if isinstance(serialized, dict)
            else type(serialized).__name__
        )
        r.note(f"LayerStack.to_dict() -> {type(serialized).__name__} with keys {keys}")
        try:
            # to_dict() is keyed by level name; model_dump() wrapped the same dict in {"layers": ...}
            levels = serialized.get("layers", serialized)
            ok = [levels[n]["material"] for n in ("core", "box", "nitride")] == [
                "Si",
                "SiO2",
                "SiN",
            ]
            r.expect(
                ok,
                f"LayerStack.to_dict()[level]['material'] gives Si/SiO2/SiN for core/box/nitride (what test_layer_stack.py:48-52 reads from model_dump()['layers']); 'layers' wrapper present: {'layers' in serialized}",
            )
        except Exception as exc:  # noqa: BLE001
            r.expect(
                False, f"LayerStack.to_dict()[level]['material'] raised {short(exc)}"
            )
    except BaseException as exc:  # noqa: BLE001
        r.expect(
            False, f"executing gpdk/layer_stack.py unchanged raised {short(exc, 300)}"
        )
    finally:
        for name, value in saved.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value


@item(3, "gf.Pdk: fields, prefix, constructor keywords, subclassing")
def probe_pdk(r: Result) -> None:
    """Item 3: fields, keyword arguments and subclassing of ``gf.Pdk``."""
    import gdsfactory as gf

    importlib.import_module("probepkg.cells")
    names = [f.name for f in dataclasses.fields(gf.Pdk)]
    r.note(
        f"gf.Pdk is a dataclass: {dataclasses.is_dataclass(gf.Pdk)}; fields: {names}"
    )
    r.expect(
        hasattr(gf.Pdk, "model_copy") and hasattr(gf.Pdk, "model_dump"),
        "gf.Pdk has the pydantic surface (model_copy, model_dump) that tests/test_tech.py:27-40 uses",
    )
    r.note(
        f"pydantic installed in this environment: {importlib.util.find_spec('pydantic') is not None}"
    )

    # keyword acceptance; GPDK passes all of these today
    wanted = {
        "cells": {},
        "containers": {},
        "constants": {"wavelength": 1.55},
        "layer_transitions": {},
        "connectivity": [],
        "routing_strategies": {},
        "materials_index": {},
        "models": {},
        "port_cross_sections": {},
        "prefix": "probepkg",
    }
    must_work = {
        "cells",
        "constants",
        "layer_transitions",
        "connectivity",
        "routing_strategies",
        "materials_index",
    }
    for key, value in wanted.items():
        with recording() as caught:
            try:
                gf.Pdk(name="probe", **{key: value})
                outcome = "accepted"
            except TypeError as exc:
                outcome = f"TypeError: {str(exc)[:90]}"
            except Exception as exc:  # noqa: BLE001
                outcome = short(exc)
        clean = outcome == "accepted" and not caught
        text = f"Pdk({key}=...) -> {outcome}" + (
            f"; warned: {fmt_warnings(caught)}" if caught else ""
        )
        if key in must_work or key in ("containers", "models"):
            r.expect(clean, text)
        else:
            r.note(text)

    # prefix and the views
    with_prefix = gf.Pdk(name="p", prefix="probepkg")
    no_prefix = gf.Pdk(name="g")
    r.note(
        f"Pdk(prefix='probepkg').cells = {with_prefix.cells!r}; names {list(with_prefix.cells)}"
    )
    r.note(f"Pdk() (no prefix).cells = {no_prefix.cells!r}")
    try:
        got = with_prefix.cells["straight"]
        r.expect(
            got.cell_name == "probepkg.cells.straight",
            f"Pdk(prefix=...).cells['straight'] is unambiguous and is {got.cell_name}",
        )
    except Exception as exc:  # noqa: BLE001
        r.expect(False, f"Pdk(prefix=...).cells['straight'] raised {short(exc)}")
    try:
        got = no_prefix.cells["straight"]
        r.note(f"Pdk() (no prefix).cells['straight'] -> {got.cell_name}")
    except Exception as exc:  # noqa: BLE001
        r.note(f"Pdk() (no prefix).cells['straight'] raised {short(exc)}")

    # constants
    pdk = gf.Pdk(name="c", constants={"wavelength": 1.55, "pad_size": (80.0, 80.0)})
    r.expect(
        pdk.get_constant("wavelength") == 1.55,
        "Pdk(constants={dict}).get_constant('wavelength') == 1.55",
    )

    # subclassing, to carry material_cards
    @dataclasses.dataclass
    class FieldPdk(gf.Pdk):
        material_cards: dict = dataclasses.field(default_factory=dict)

    try:
        p = FieldPdk(name="x", material_cards={"Si": 1})
        copied = dataclasses.replace(p)
        r.expect(
            p.material_cards == {"Si": 1} and copied.material_cards == {"Si": 1},
            "dataclass subclass adds a field; dataclasses.replace keeps it",
        )
        try:
            dumped = dataclasses.asdict(p)
            r.note(f"dataclasses.asdict(subclass) works, keys: {list(dumped)[:6]}")
        except Exception as exc:  # noqa: BLE001
            r.note(f"dataclasses.asdict(subclass) raised {short(exc)}")
    except Exception as exc:  # noqa: BLE001
        r.expect(False, f"dataclass subclass raised {short(exc)}")

    class InitPdk(gf.Pdk):
        """The shape GPDK's `_MaterialCardPdk` has today (explicit __init__)."""

        def __init__(self, *, material_cards, **data):
            super().__init__(**data)
            self.material_cards = material_cards

    try:
        p2 = InitPdk(name="y", material_cards={"Si": 2})
        r.expect(
            p2.material_cards == {"Si": 2},
            "plain subclass with its own __init__ keeps an extra attribute",
        )
    except Exception as exc:  # noqa: BLE001
        r.expect(False, f"plain subclass with __init__ raised {short(exc)}")

    # who reads layer_transitions / connectivity / constants inside gdsfactory 10?
    root = pathlib.Path(gf.__file__).parent
    readers: dict[str, list[str]] = {}
    for needle in ("layer_transitions", "connectivity"):
        hits = []
        for py in root.rglob("*.py"):
            try:
                text = py.read_text(encoding="utf-8")
            except OSError:
                continue
            if needle in text and py.name not in ("pdk.py", "typings.py"):
                hits.append(str(py.relative_to(root)).replace("\\", "/"))
        readers[needle] = sorted(hits)
    r.note(
        f"files outside pdk.py/typings.py that mention layer_transitions: {readers['layer_transitions'][:8]}"
    )
    r.note(
        f"files outside pdk.py/typings.py that mention connectivity: {readers['connectivity'][:8]}"
    )


@item(4, "gdsfactory.containers module; where rotate90 / add_fiber_array live")
def probe_containers(r: Result) -> None:
    """Item 4: whether ``gdsfactory.containers`` exists and what covers its names."""
    import gdsfactory as gf
    from gdsfactory.get_factories import get_cells

    module = None
    try:
        module = importlib.import_module("gdsfactory.containers")
        r.note(
            f"import gdsfactory.containers -> {module.__file__ if hasattr(module, '__file__') else module}"
        )
    except Exception as exc:  # noqa: BLE001
        r.note(f"import gdsfactory.containers -> {short(exc)}")
    r.note(f"gf.containers attribute: {hasattr(gf, 'containers')}")
    here = (
        {name: hasattr(module, name) for name in ("rotate90", "add_fiber_array")}
        if module
        else {}
    )
    r.expect(
        module is not None and all(here.values()),
        f"gdsfactory.containers exists and has rotate90 and add_fiber_array: {here or 'no module'}",
    )

    candidates = {
        "gf.functions.rotate90": lambda: gf.functions.rotate90,
        "gf.components.rotate90": lambda: gf.components.rotate90,
        "gf.components.add_fiber_array": lambda: gf.components.add_fiber_array,
        "gf.routing.add_fiber_array": lambda: gf.routing.add_fiber_array,
        "gf.components.pack_doe": lambda: gf.components.pack_doe,
        "gf.components.extend_ports": lambda: gf.components.extend_ports,
    }
    for label, get in candidates.items():
        try:
            obj = get()
            r.note(
                f"{label}: found, __module__={getattr(obj, '__module__', '?')}, cell_name={getattr(obj, 'cell_name', None)}"
            )
        except Exception as exc:  # noqa: BLE001
            r.note(f"{label}: {short(exc)}")
    try:
        comps = get_cells([gf.components])
        r.note(f"len(get_cells([gf.components])) = {len(comps)}")
    except Exception as exc:  # noqa: BLE001
        r.note(f"get_cells([gf.components]) raised {short(exc)}")
    try:
        import gdsfactory.components.containers as cont

        r.note(
            f"get_cells([gdsfactory.components.containers]) = {sorted(get_cells([cont]))}"
        )
    except Exception as exc:  # noqa: BLE001
        r.note(f"gdsfactory.components.containers: {short(exc)}")
    try:
        r.note(f"gf.get_cell('rotate90') -> {gf.get_cell('rotate90')!r}")
    except Exception as exc:  # noqa: BLE001
        r.note(f"gf.get_cell('rotate90') raised {short(exc)}")


@item(5, "gf.cell(check_instances=..., tags=...) and the removed schematic_function")
def probe_cell_options(r: Result) -> None:
    """Item 5: ``@gf.cell`` arguments GPDK's generated cells use."""
    import gdsfactory as gf

    with recording() as caught:
        module = importlib.import_module("probepkg.cells_ok_decorators")
    r.expect(
        not caught,
        f"importing cells with tags=, check_instances='ignore'|True, symbol= raises no warning{': ' + fmt_warnings(caught) if caught else ''}",
    )
    r.note(f"with_tags.tags = {getattr(module.with_tags, 'tags', None)!r}")
    try:
        comp = module.with_check_instances_str()
        r.note(f"cell with check_instances='ignore' builds: {comp.name}")
    except BaseException as exc:  # noqa: BLE001
        r.expect(False, f"cell with check_instances builds: raised {short(exc)}")
    try:
        names = list(gf.factories_by_tag("probe"))
        r.note(f"gf.factories_by_tag('probe') -> {names}")
    except Exception as exc:  # noqa: BLE001
        r.note(f"gf.factories_by_tag raised {short(exc)}")
    # kfactory's CheckInstances enum, as the generated cells import it today
    r.note(
        f"kfactory importable (generated cells import kfactory.conf.CheckInstances): {importlib.util.find_spec('kfactory') is not None}"
    )

    # schematic_function: documented as removed; look at what it does
    sys.modules.pop("probepkg.cells_legacy_decorator", None)
    with recording() as caught:
        try:
            importlib.import_module("probepkg.cells_legacy_decorator")
            outcome = "accepted"
        except BaseException as exc:  # noqa: BLE001
            outcome = short(exc)
    r.note(
        f"cell(schematic_function=...) -> {outcome}; warnings: {fmt_warnings(caught) or 'none'}"
    )
    r.expect(
        any(w.category.__name__ == "GdsfDivergenceWarning" for w in caught)
        or outcome != "accepted",
        "schematic_function= is reported (GdsfDivergenceWarning or an error), never silent",
    )


@item(6, "generator inputs: getsourcefile + decorator AST + tags on core cells")
def probe_generator_inputs(r: Result) -> None:
    """Item 6: whether the generator can still read core cell source and decorators."""
    import gdsfactory as gf
    from gdsfactory.get_factories import get_cells

    fn = gf.components.bend_euler
    base = inspect.unwrap(fn)
    r.note(
        f"gf.components.bend_euler: {type(fn).__name__}; unwrap is same object: {base is fn}; __module__={fn.__module__}"
    )
    path = inspect.getsourcefile(base)
    r.expect(
        bool(path) and pathlib.Path(path).suffix == ".py",
        f"inspect.getsourcefile(bend_euler) -> {path}",
    )
    if not path:
        return
    tree = ast.parse(pathlib.Path(path).read_text(encoding="utf-8"))
    decorators = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == base.__name__:
            decorators = [ast.unparse(d) for d in node.decorator_list]
            break
    r.expect(
        bool(decorators) and any("cell" in d for d in decorators),
        f"AST finds `def {base.__name__}` and its decorators: {decorators}",
    )
    r.note(
        f"category by module path (`_category`): {fn.__module__.split('.')[2] if fn.__module__.count('.') >= 2 else fn.__module__}"
    )

    # over every core cell
    cells = get_cells([gf.components])
    total = len(cells)
    with_source = with_def = with_tags_attr = with_deco_tags = 0
    legacy_names: dict[str, int] = {}
    parsed: dict[str, ast.Module] = {}
    for obj in cells.values():
        b = inspect.unwrap(obj)
        while hasattr(b, "func"):
            b = b.func
        try:
            p = inspect.getsourcefile(b)
        except TypeError:
            p = None
        if not p:
            continue
        with_source += 1
        if p not in parsed:
            parsed[p] = ast.parse(pathlib.Path(p).read_text(encoding="utf-8"))
        for node in ast.walk(parsed[p]):
            if isinstance(node, ast.FunctionDef) and node.name == getattr(
                b, "__name__", None
            ):
                with_def += 1
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call):
                        keys = {kw.arg for kw in dec.keywords if kw.arg}
                        if "tags" in keys:
                            with_deco_tags += 1
                        for legacy in ("schematic_function", "check_instances"):
                            if legacy in keys:
                                legacy_names[legacy] = legacy_names.get(legacy, 0) + 1
                break
        if getattr(obj, "tags", ()):
            with_tags_attr += 1
    r.note(
        f"{total} core cells via get_cells([gf.components]); source file found for {with_source}; `def` found in AST for {with_def}"
    )
    r.note(
        f"cells whose decorator names tags=: {with_deco_tags}; cells with a non-empty `.tags` attribute: {with_tags_attr}"
    )
    r.note(
        f"decorator keywords the generator reads (schematic_function/check_instances) used by core cells: {legacy_names or 'none'}"
    )
    r.expect(
        total > 0 and with_def >= 0.95 * total,
        f"decorator AST is readable for >= 95% of core cells ({with_def}/{total})",
    )


@item(7, "bare-name lookup when a project cell shadows a core cell")
def probe_bare_names(r: Result) -> None:
    """Item 7: bare-name lookup when a project cell and a core cell share a name."""
    import gdsfactory as gf

    importlib.import_module("probepkg.cells")
    core_name = gf.components.straight.cell_name
    r.note(f"core straight is declared as {core_name!r}")
    for spec in (
        "straight",
        "straight_ref",
        "bend_euler",
        "probepkg.cells.straight",
        core_name,
    ):
        with recording() as caught:
            try:
                comp = gf.get_component(spec)
                outcome = f"ok, cell name {comp.name!r}"
            except BaseException as exc:  # noqa: BLE001
                outcome = short(exc)
        r.note(
            f"gf.get_component({spec!r}) -> {outcome}"
            + (f"; warned: {fmt_warnings(caught)}" if caught else "")
        )
    try:
        bare = gf.get_component("straight")
        mine = gf.get_component("probepkg.cells.straight")
        core = gf.get_component(core_name)
        r.expect(
            bare.name == mine.name and bare.name != core.name,
            f"get_component('straight') resolves to the project's wrapper, not core (bare={bare.name!r}, project={mine.name!r}, core={core.name!r})",
        )
    except BaseException as exc:  # noqa: BLE001
        r.expect(
            False,
            f"get_component('straight') with a project `straight` and a core `straight`: {short(exc)}",
        )
    try:
        f = gf.get_cell("straight")
        r.note(f"gf.get_cell('straight') -> {getattr(f, 'cell_name', f)!r}")
    except BaseException as exc:  # noqa: BLE001
        r.note(f"gf.get_cell('straight') raised {short(exc)}")


@item(8, "gf.read.from_yaml with a routing_strategy resolved from a Python dict")
def probe_from_yaml(r: Result) -> None:
    """Item 8: ``from_yaml`` with routing strategies given as a Python dict."""
    from functools import partial

    import gdsfactory as gf
    from gdsfactory.routing.factories import support_nets

    importlib.import_module("probepkg.cells")
    template = pathlib.Path("route.pic.yml.tmpl").read_text(encoding="utf-8")

    def build(strategy: str, strategies):
        with recording() as caught:
            try:
                comp = gf.read.from_yaml(
                    template.replace("STRATEGY", strategy),
                    routing_strategies=strategies,
                )
                n = len(list(comp.insts))
                err = None
            except BaseException as exc:  # noqa: BLE001
                comp, n, err = None, -1, short(exc)
        failed = [
            str(w.message)[:160] for w in caught if "Routing failed" in str(w.message)
        ]
        return n, err, failed, caught

    n0, err0, failed0, _ = build("route_bundle", None)
    r.note(
        f"core strategy `route_bundle`, no dict: insts={n0} error={err0} routing-failed warnings={failed0}"
    )
    r.expect(
        err0 is None and not failed0 and n0 >= 3,
        "a gdsfactory.routing strategy name resolves with no dict (instances + route cell)",
    )

    def positional_adapter(func):
        """What from_yaml calls: strategy(component, ports1, ports2, **settings)."""

        def wrapper(component, ports1, ports2, **kwargs):
            return func(component, ports1=ports1, ports2=ports2, **kwargs)

        return wrapper

    plain = partial(gf.routing.route_bundle, cross_section="strip")
    strategies = {
        "probe_route": plain,
        "probe_route_nets": support_nets(plain),
        "probe_route_adapter": positional_adapter(plain),
    }
    for key in strategies:
        n, err, failed, caught = build(key, strategies)
        r.expect(
            err is None and not failed and n >= 3,
            f"routing_strategies={{'{key}': ...}} resolves: insts={n} error={err} routing-failed={failed}",
        )
    r.note(
        "`probe_route_nets` is GPDK's current shape (gf.routing.factories.support_nets(partial(route_bundle, ...))); from_yaml calls strategy(component, ports1, ports2) positionally, support_nets' wrapper takes (component, nets=None, *, ports1, ports2)"
    )
    try:
        r.note(
            f"strategies on the context PDK (gf.get_active_pdk().routing_strategies): {sorted(gf.get_active_pdk().routing_strategies)}"
        )
    except Exception as exc:  # noqa: BLE001
        r.note(f"gf.get_active_pdk().routing_strategies raised {short(exc)}")

    n, err, failed, caught = build("probe_route", None)
    r.note(f"same name WITHOUT the dict: insts={n} error={err} routing-failed={failed}")
    r.expect(
        bool(failed) or err is not None,
        "an unknown strategy is reported (warning 'Routing failed' or an error); a build that only checks `insts` would still pass if it is a warning",
    )
    r.note(
        "source reading (read/from_yaml.py `_run_routes`): lookup order is the routing_strategies argument, then the context's generic PDK strategies, then gdsfactory.routing; a project Pdk value is not consulted"
    )
    r.note(
        "so every GPDK sample that names a GPDK strategy needs routing_strategies=gpdk.PDK.routing_strategies passed explicitly (tests/test_samples.py:46)"
    )


@item(9, "a @gf.cell that returns a component built by another cell")
def probe_wrappers(r: Result) -> None:
    """Item 9: a cell that returns or places another cell (the generated wrappers)."""
    import gdsfactory as gf

    cells = importlib.import_module("probepkg.cells")
    inner = gf.components.straight(length=7.0, width=0.5)
    r.note(
        f"inner core cell: name={inner.name!r}, ports={[p.name for p in inner.ports]}"
    )
    for label, factory in (
        ("returns inner directly", cells.straight),
        ("places inner, re-exports ports", cells.straight_ref),
    ):
        with recording() as caught:
            try:
                comp = factory(length=7.0)
                err = None
            except BaseException as exc:  # noqa: BLE001
                comp, err = None, short(exc)
        if comp is None:
            r.expect(False, f"{label}: raised {err}")
            continue
        same_ports = sorted(p.name for p in comp.ports) == sorted(
            p.name for p in inner.ports
        )
        same_area = abs(comp.area() - inner.area()) < 1e-9
        r.expect(
            not caught and same_ports and same_area,
            f"{label}: name={comp.name!r}, ports={[p.name for p in comp.ports]}, area={comp.area():.4f} (inner {inner.area():.4f})"
            + (f"; warned: {fmt_warnings(caught)}" if caught else ""),
        )
        try:
            r.note(f"  settings of the wrapper: {dict(comp.settings.model_dump())}")
        except Exception as exc:  # noqa: BLE001
            r.note(f"  settings dump raised {short(exc)}")

    # A generated GPDK wrapper has core's leaf name and core's signature. Does a GDS holding
    # both (a GPDK cell and the core cell it wraps, drawn differently) keep two cells?
    clash = importlib.import_module("probepkg.clash")
    core = gf.components.straight(length=10.0)
    mine = clash.straight(length=10.0)
    r.note(
        f"same leaf + same signature: core name={core.name!r}, wrapper name={mine.name!r}"
    )
    top = clash.top_both()
    path = pathlib.Path("clash.gds")
    with recording() as caught:
        try:
            top.write_gds(gdspath=str(path))
            names = gds_cell_names(path.read_bytes())
            err = None
        except BaseException as exc:  # noqa: BLE001
            names, err = [], short(exc)
    straights = [n for n in names if n.startswith("straight")]
    r.note(f"cell names in the written GDS: {names}")
    r.expect(
        err is None and len(set(straights)) == 2,
        f"core and wrapper with equal leaf/signature stay two cells in one GDS (straight cells: {straights}; error: {err})"
        + (f"; warned: {fmt_warnings(caught)}" if caught else ""),
    )


@item(10, "throwaway gf.Component() inside a cell body")
def probe_scratch(r: Result) -> None:
    """Item 10: throwaway components inside a cell body."""
    cells = importlib.import_module("probepkg.cells")
    for label, factory in (
        ("read polygons back from a scratch component", cells.scratch_polygons),
        (
            "combine scratch components with gf.boolean and place the result as an instance",
            cells.scratch_boolean,
        ),
        (
            "combine scratch components with gf.boolean and keep only its polygons",
            cells.scratch_boolean_polygons,
        ),
    ):
        with recording() as caught:
            try:
                comp = factory()
                area = comp.area()
                err = None
            except BaseException as exc:  # noqa: BLE001
                comp, area, err = None, 0.0, short(exc)
        r.expect(
            err is None and not caught and area > 0,
            f"{label}: "
            + (f"area={area:.3f} um^2" if err is None else err)
            + (f"; warned: {fmt_warnings(caught)}" if caught else ""),
        )


@item(
    17,
    "extra: anonymous top-level component that places a library cell",
    informational=True,
)
def probe_anonymous_top(r: Result) -> None:
    """Item 17: an anonymous top component that places a library cell."""
    import gdsfactory as gf

    first = gf.components.straight(length=12.0)
    first.write_gds(gdspath="anon_first.gds")
    for label, place in (
        (
            "placing a cell built once before",
            lambda: gf.components.straight(length=12.0),
        ),
        (
            "placing a cell built for the first time",
            lambda: gf.components.straight(length=13.0),
        ),
    ):
        with recording() as caught:
            try:
                top = gf.Component()
                top << place()
                top.write_gds(gdspath="anon_top.gds")
                outcome = "written"
            except BaseException as exc:  # noqa: BLE001
                outcome = short(exc)
        r.note(
            f"anonymous gf.Component() outside any cell, {label}: write_gds -> {outcome}"
            + (f"; warned: {fmt_warnings(caught)}" if caught else "")
        )
    with recording() as caught:
        try:
            with gf.build():
                top = gf.Component()
                top << gf.components.straight(length=14.0)
                top.write_gds(gdspath="anon_top_build.gds")
            outcome = "written"
        except BaseException as exc:  # noqa: BLE001
            outcome = short(exc)
    r.note(
        f"same, inside `with gf.build():` -> {outcome}"
        + (f"; warned: {fmt_warnings(caught)}" if caught else "")
    )


@item(11, "port types of grating couplers, pads, and free-form port types")
def probe_port_types(r: Result) -> None:
    """Item 11: port types and domains."""
    import gdsfactory as gf

    importlib.import_module("probepkg.cells")
    for label, make in (
        (
            "grating_coupler_elliptical",
            lambda: gf.components.grating_coupler_elliptical(),
        ),
        (
            "grating_coupler_rectangular",
            lambda: gf.components.grating_coupler_rectangular(),
        ),
        ("straight", lambda: gf.components.straight()),
        ("pad", lambda: gf.components.pad()),
        ("taper_electrical", lambda: gf.components.taper_electrical()),
    ):
        try:
            comp = make()
            rows = [
                (p.name, p.port_type, getattr(p, "domain", None)) for p in comp.ports
            ]
            r.note(f"{label}: (name, port_type, domain) = {rows}")
        except BaseException as exc:  # noqa: BLE001
            r.note(f"{label}: raised {short(exc)}")
    # GPDK (and gdsfactory 9.51) report 'vertical_te' on a grating coupler's fibre port.
    try:
        te = gf.components.grating_coupler_elliptical()
        types = sorted({p.port_type for p in te.ports})
        r.expect(
            "vertical_te" in types,
            f"grating_coupler_elliptical reports a 'vertical_te' port as in 9.51 (gdsfactory 10 reports {types})",
        )
    except BaseException as exc:  # noqa: BLE001
        r.expect(False, f"grating_coupler_elliptical raised {short(exc)}")

    # can GPDK keep its free-form port types?
    for wanted in ("dc", "vertical_te", "vertical_tm", "edge_coupler"):
        with recording() as caught:
            try:
                c = gf.Component()
                c.add_port("o1", 0, 0, 180, gf.cross_section.strip(), port_type=wanted)
                got = c.ports["o1"].port_type
                outcome = f"stored as {got!r}"
            except BaseException as exc:  # noqa: BLE001
                got, outcome = None, short(exc)
        r.expect(
            got == wanted and not caught,
            f"add_port(port_type={wanted!r}) -> {outcome}"
            + (f"; warned: {fmt_warnings(caught)}" if caught else ""),
        )
    for wanted in ("dc", "vertical_te"):
        with recording() as caught:
            try:
                c = gf.Component()
                c.add_port("o1", 0, 0, 180, gf.cross_section.strip())
                c.set_port_type("o1", wanted)
                got = c.ports["o1"].port_type
                outcome = f"stored as {got!r}, domain {c.ports['o1'].domain!r}"
            except BaseException as exc:  # noqa: BLE001
                got, outcome = None, short(exc)
        r.expect(
            got == wanted and not caught,
            f"set_port_type('o1', {wanted!r}) -> {outcome}"
            + (f"; warned: {fmt_warnings(caught)}" if caught else ""),
        )
    for wanted in ("electrical", "vertical_te"):
        with recording() as caught:
            try:
                xs = gf.CrossSection(
                    "probe_xs", [((1, 0), -0.25, 0.25)], port_type=wanted
                )
                outcome = f"domain={xs.domain!r}"
            except BaseException as exc:  # noqa: BLE001
                outcome = short(exc)
        r.note(
            f"CrossSection(port_type={wanted!r}) -> {outcome}"
            + (f"; warned: {fmt_warnings(caught)}" if caught else "")
        )


@item(12, "gf.kcl.metadata_for / gf.kcl.factories (Mosaic symbol metadata)")
def probe_kcl(r: Result) -> None:
    """Item 12: ``gf.kcl.metadata_for`` and ``gf.kcl.factories``."""
    import gdsfactory as gf

    kcl = gf.kcl
    r.note(
        f"gf.kcl is {type(kcl).__name__}; public attributes: {[a for a in dir(kcl) if not a.startswith('_')][:12]}"
    )
    for attribute in ("metadata_for", "factories"):
        r.expect(hasattr(kcl, attribute), f"gf.kcl.{attribute} exists")
    with recording() as caught:
        try:
            _ = kcl.metadata_for
            outcome = "attribute access ok"
        except BaseException as exc:  # noqa: BLE001
            outcome = short(exc, 300)
    r.note(f"gf.kcl.metadata_for -> {outcome}")
    # use it as gpdk/_schematic.py does: a decorator keyed by the factory's qualified name
    importlib.import_module("probepkg.cells")
    with recording() as caught:
        try:

            @gf.kcl.metadata_for("probepkg.cells.straight")
            def straight_metadata() -> dict:
                return {"device_type": "straight", "tags": ["waveguide"]}

            outcome = f"decorator applied, returned {type(straight_metadata).__name__}"
            ok = True
        except BaseException as exc:  # noqa: BLE001
            outcome, ok = short(exc, 300), False
    r.expect(
        ok and not caught,
        f"@gf.kcl.metadata_for('probepkg.cells.straight') as a decorator: {outcome}"
        + (f"; warned: {fmt_warnings(caught)}" if caught else ""),
    )
    for w in caught[:1]:
        r.note(f"full text of the warning: {w.message}")
    for label, read in (
        (
            "gf.definition('probepkg.cells.straight')",
            lambda: gf.definition("probepkg.cells.straight"),
        ),
        (
            "gf.kcl.metadata_for('probepkg.cells.straight') called alone",
            lambda: gf.kcl.metadata_for("probepkg.cells.straight"),
        ),
    ):
        try:
            value = read()
            r.note(f"{label} -> {str(value)[:300]}")
        except BaseException as exc:  # noqa: BLE001
            r.note(f"{label} raised {short(exc)}")
    # what gdsfactory 10 offers instead
    for label, present in (
        ("gf.factories_by_tag", hasattr(gf, "factories_by_tag")),
        ("gf.definitions", hasattr(gf, "definitions")),
        ("gf.definition", hasattr(gf, "definition")),
        ("gf.model / gf.models", hasattr(gf, "model") and hasattr(gf, "models")),
        ("gf.Component.get_circuit", hasattr(gf.Component, "get_circuit")),
    ):
        r.note(f"replacement candidate {label}: {present}")


@item(13, "database unit of a written GDS")
def probe_dbu(r: Result) -> None:
    """Item 13: database unit of a written GDS."""
    import gdsfactory as gf

    out = pathlib.Path("probe_straight.gds")
    comp = gf.components.straight(length=10.0)
    comp.write_gds(gdspath=str(out))
    data = out.read_bytes()
    pos, units = 0, None
    while pos + 4 <= len(data):
        length = int.from_bytes(data[pos : pos + 2], "big")
        rectype, datatype = data[pos + 2], data[pos + 3]
        if rectype == 0x03 and datatype == 0x05:
            raw = data[pos + 4 : pos + 20]
            units = tuple(_gds_real8(raw[i : i + 8]) for i in (0, 8))
            break
        if length < 4:
            break
        pos += length
    r.note(
        f"UNITS record of a written GDS: {units} (database unit in user units, in metres)"
    )
    r.expect(
        units is not None
        and abs(units[0] - 1e-3) < 1e-12
        and abs(units[1] - 1e-9) < 1e-15,
        "default database unit is 1 nm (0.001 user units; 1e-9 m), as tests/gds_ref were written",
    )
    for attribute in ("dbu",):
        with contextlib.suppress(Exception):
            r.note(f"gf.kcl.{attribute} = {getattr(gf.kcl, attribute)}")
    with contextlib.suppress(Exception):
        r.note(f"gf.Pdk().dbu = {gf.Pdk().dbu}")


def gds_cell_names(data: bytes) -> list[str]:
    """STRNAME records of a GDS stream (no klayout in the gdsfactory 10 environment)."""
    names, pos = [], 0
    while pos + 4 <= len(data):
        length = int.from_bytes(data[pos : pos + 2], "big")
        if length < 4:
            break
        if data[pos + 2] == 0x06 and data[pos + 3] == 0x06:
            names.append(
                data[pos + 4 : pos + length].rstrip(b"\x00").decode("ascii", "replace")
            )
        pos += length
    return names


def _gds_real8(raw: bytes) -> float:
    sign = -1.0 if raw[0] & 0x80 else 1.0
    exponent = (raw[0] & 0x7F) - 64
    mantissa = int.from_bytes(raw[1:8], "big") / float(1 << 56)
    return sign * mantissa * 16.0**exponent


# ---- extras (not in the plan's 13): evidence for later steps ----------------- #


@item(
    14,
    "extra: @gf.model declaration and gf.cell(symbol=, schematic=)",
    informational=True,
)
def probe_models(r: Result) -> None:
    """Item 14: the ``@gf.model`` declaration form."""
    import gdsfactory as gf

    with recording() as caught:
        try:
            module = importlib.import_module("probepkg.models")
            decls = [(d.name, d.engine, d.cells) for d in gf.models()]
            r.note(
                f"@gf.model(engine='sax', cells=[...]) accepted; gf.models() -> {decls}"
            )
            r.note(f"decorated function unchanged: {module.straight_model(1.55, 10.0)}")
        except BaseException as exc:  # noqa: BLE001
            r.note(f"@gf.model(engine='sax', ...) raised {short(exc)}")
    if caught:
        r.note(f"warnings: {fmt_warnings(caught)}")
    r.note(f"gf.cell signature has: {list(inspect.signature(gf.cell).parameters)[:14]}")


@item(15, "extra: packages importable in this environment", informational=True)
def probe_environment(r: Result) -> None:
    """Item 15: which third-party packages are installed."""
    import gdsfactory as gf

    r.note(f"gdsfactory {gf.__version__} from {pathlib.Path(gf.__file__).parent}")
    for name in (
        "pydantic",
        "pdk_schema",
        "gpdk_py_models",
        "yaml",
        "numpy",
        "kfactory",
        "klayout",
        "doroutes",
        "playdough",
        "gplugins",
        "gsim",
        "sax",
        "gflvs",
        "kfnetlist",
        "gdstk",
        "pytest",
        "pytest_randomly",
    ):
        r.note(
            f"{name}: {'importable' if importlib.util.find_spec(name) else 'NOT installed'}"
        )


@item(
    16,
    "extra: 9.51 cell names and port types against gdsfactory 10's core cells",
    informational=True,
)
def probe_baseline(r: Result) -> None:
    """Needs the 9.51 build written by tools/gf10_port/build_cells.py (meta.json)."""
    import collections
    import time

    import gdsfactory as gf
    from gdsfactory.get_factories import get_cells

    path = os.environ.get("PROBE_BASELINE")
    if not path or not pathlib.Path(path).is_file():
        r.note(
            "no 9.51 baseline meta.json found (build/gf10/baseline-9.51/meta.json): skipped"
        )
        return
    meta = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    header = meta["header"]
    names = sorted(set(header["cells"]) | set(header["containers"]))
    r.note(
        f"9.51 baseline: gdsfactory {header['gdsfactory']}, {len(header['cells'])} cells + {len(header['containers'])} containers (GPDK registry)"
    )
    core = get_cells([gf.components])
    present = [n for n in names if n in core]
    missing = [n for n in names if n not in core]
    r.note(
        f"names also in get_cells([gf.components]) of gdsfactory 10: {len(present)} of {len(names)}"
    )
    where = {}
    for n in missing:
        hits = [
            label
            for label, mod in (
                ("gf.functions", gf.functions),
                ("gf.routing", gf.routing),
            )
            if hasattr(mod, n)
        ]
        where[n] = hits
    r.note(f"names not among gdsfactory 10's cells ({len(missing)}): {where}")
    only_new = sorted(set(core) - set(names))
    r.note(
        f"names gdsfactory 10 has that the 9.51 GPDK registry lacks ({len(only_new)}): {only_new}"
    )

    deadline = time.perf_counter() + 150
    categories: collections.Counter = collections.Counter()
    first_messages: dict[str, str] = {}
    transitions: collections.Counter = collections.Counter()
    same_ports = differ = not_built = skipped_time = 0
    errors: dict[str, str] = {}
    divergent_cells: list[str] = []
    for n in present:
        if time.perf_counter() > deadline:
            skipped_time += 1
            continue
        with recording() as caught:
            try:
                comp = core[n]()
                err = None
            except BaseException as exc:  # noqa: BLE001
                comp, err = None, short(exc, 140)
        for w in caught:
            categories[w.category.__name__] += 1
            first_messages.setdefault(w.category.__name__, str(w.message)[:160])
        if any(w.category.__name__ == "GdsfDivergenceWarning" for w in caught):
            divergent_cells.append(n)
        if comp is None:
            not_built += 1
            errors[n] = err
            continue
        old = {
            p["name"]: p["port_type"] for p in meta["cells"].get(n, {}).get("ports", [])
        }
        new = {p.name: p.port_type for p in comp.ports}
        if old == new:
            same_ports += 1
        else:
            differ += 1
            for name, kind in old.items():
                transitions[(kind, new.get(name, "<port missing>"))] += 1
    r.note(
        f"default-argument builds of the shared cells: {len(present) - not_built - skipped_time} built, {not_built} raised, {skipped_time} not tried (time budget)"
    )
    r.note(
        f"warnings while building, by class: {dict(categories)}; first message per class: {first_messages}"
    )
    r.note(
        f"cells that emitted GdsfDivergenceWarning at default arguments ({len(divergent_cells)}): {divergent_cells[:40]}"
    )
    r.note(f"cells that raised ({len(errors)}): {dict(list(errors.items())[:25])}")
    r.note(
        f"port names and port types identical to 9.51: {same_ports} cells; different: {differ} cells"
    )
    r.note(
        f"port-type transitions on the differing cells (9.51 -> gdsfactory 10: count): {dict(transitions)}"
    )


# --------------------------------------------------------------------------- #
# Child and parent
# --------------------------------------------------------------------------- #


def run_child() -> int:
    """Run every item inside the throwaway project; write ``results.json``."""
    import gdsfactory as gf

    warnings.simplefilter("error", gf.GdsfDivergenceWarning)
    results = []
    for number, title, informational, func in sorted(ITEMS, key=lambda entry: entry[0]):
        res = Result(informational)
        try:
            func(res)
        except BaseException as exc:  # noqa: BLE001
            if isinstance(exc, KeyboardInterrupt):
                raise
            res.ok = False
            res.lines.append(f"  FAIL probe crashed: {short(exc, 300)}")
            res.lines.append(
                "     " + traceback.format_exc()[-700:].replace("\n", "\n     ")
            )
        results.append(
            {"n": number, "title": title, "status": res.status, "lines": res.lines}
        )
    meta = {
        "gdsfactory": gf.__version__,
        "file": gf.__file__,
        "python": sys.version.split()[0],
    }
    pathlib.Path("results.json").write_text(
        json.dumps({"meta": meta, "items": results}), encoding="utf-8"
    )
    return 0


def distribution_commit() -> str:
    """Commit id the installed gdsfactory was built from (``direct_url.json``)."""
    try:
        text = md.distribution("gdsfactory").read_text("direct_url.json")
        if text:
            info = json.loads(text)
            return (
                str(info.get("vcs_info", {}).get("commit_id", ""))
                or "(no commit_id in direct_url.json)"
            )
    except Exception:  # noqa: BLE001
        pass
    return "(unknown: gdsfactory was not installed from a git URL)"


def run_parent(out: pathlib.Path | None, keep: bool) -> int:
    """Write the throwaway project, run the child in it and print the report."""
    root = find_repo_root()
    layer_map = root / "gpdk" / "layer_map.py" if root else None
    if os.environ.get(
        "PROBE_GPDK_LAYER_MAP"
    ):  # e.g. a proposed file not yet in the repo
        layer_map = pathlib.Path(os.environ["PROBE_GPDK_LAYER_MAP"])
    layer_stack = root / "gpdk" / "layer_stack.py" if root else None
    project = pathlib.Path(tempfile.mkdtemp(prefix="gf10_probe_"))
    try:
        write_project(project, layer_map)
        shutil.copyfile(__file__, project / "probe_child.py")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env["PYTHONIOENCODING"] = "utf-8"
        if layer_map is not None:
            env["PROBE_GPDK_LAYER_MAP"] = str(layer_map)
        if layer_stack is not None:
            env["PROBE_GPDK_LAYER_STACK"] = str(layer_stack)
        baseline = find_baseline(root)
        if baseline is not None:
            env["PROBE_BASELINE"] = str(baseline)
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "probe_child.py", "--child"],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=270,
            check=False,
        )
        results_path = project / "results.json"
        data = (
            json.loads(results_path.read_text(encoding="utf-8"))
            if results_path.is_file()
            else None
        )
        lines = format_report(data, proc, layer_map)
    finally:
        if keep:
            print(f"(kept probe project: {project})")
        else:
            shutil.rmtree(project, ignore_errors=True)
    text = "\n".join(lines) + "\n"
    print(text)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return 0 if data else 1


def format_report(data, proc, layer_map) -> list[str]:
    """Format the child's results as report lines."""
    lines = [
        "gdsfactory 10 probe",
        f"python: {sys.executable} {sys.version.split()[0]}",
        f"gdsfactory commit (direct_url.json): {distribution_commit()}",
        f"GPDK layer map read from: {layer_map or 'not found (default layer set used)'}",
    ]
    if not data:
        lines += [
            f"child exit code {proc.returncode}; no results.json written",
            "--- child stdout ---",
            proc.stdout[-3000:],
            "--- child stderr ---",
            proc.stderr[-3000:],
        ]
        return lines
    meta = data["meta"]
    lines.append(f"gdsfactory.__version__: {meta['gdsfactory']} ({meta['file']})")
    lines.append("")
    plan = [i for i in data["items"] if i["n"] <= 13]
    extra = [i for i in data["items"] if i["n"] > 13]
    counts = {s: sum(1 for i in plan if i["status"] == s) for s in ("PASS", "FAIL")}
    for i in plan:
        lines.append(f"{i['n']:>2} {i['status']:<4} {i['title']}")
    for i in extra:
        lines.append(f"{i['n']:>2} {i['status']:<4} {i['title']}")
    lines.append(f"plan items 1-13: {counts['PASS']} PASS, {counts['FAIL']} FAIL")
    lines.append("")
    lines.append(
        "Evidence ('ok' = what the port needs holds, 'FAIL' = needs a decision, blank = note)"
    )
    for i in data["items"]:
        lines.append("")
        lines.append(f"[{i['n']}] {i['status']} {i['title']}")
        lines.extend(i["lines"])
    if proc.stderr.strip():
        lines += ["", "--- child stderr (tail) ---", proc.stderr[-1500:]]
    return lines


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument(
        "--out", type=pathlib.Path, default=None, help="also write the report here"
    )
    parser.add_argument(
        "--keep", action="store_true", help="keep the throwaway project"
    )
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.child:
        return run_child()
    return run_parent(args.out, args.keep)


if __name__ == "__main__":
    sys.exit(main())
