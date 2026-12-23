"""Build every GPDK cell and dump GDS + ports + settings (+ status).

    python build_cells.py --out DIR [--only a,b,c] [--warn-error dotted.Category]

Writes ``DIR/gds/<name>.gds``, ``DIR/meta.json`` (ports and ``to_dict()``
settings per cell, plus the registry name lists) and ``DIR/status.json``
(``ok``/``error``/``warnings`` per cell). Works on gdsfactory 9.51 and is
written defensively (``getattr`` fallbacks) so the same file can run on
gdsfactory 10.

The cell set is ``{**PDK.cells, **PDK.containers}`` minus ``SKIP_TEST``,
copied from tests/test_pdk.py:24-41 (cells that need a positional argument).
"""

from __future__ import annotations

import argparse
import importlib
import json
import pathlib
import sys
import time
import traceback
import warnings

SKIP_TEST = {
    "add_electrical_pads_top",
    "add_electrical_pads_top_dc",
    "add_padding_to_size",
    "add_padding_to_size_container",
    "bbox",
    "component_sequence",
    "extend_ports_list",
    "extract",
    "move_port_to_zero",
    "rotate90",
    "rotate180",
    "rotate270",
    "straight_piecewise",
    "trim",
}


def _get(obj, *names, default=None):
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
    return default


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def port_record(p) -> dict:
    """Return name, centre, orientation, width and port type of one port."""
    center = _get(p, "center", "dcenter")
    record = {
        "name": str(_get(p, "name")),
        "center": [_num(center[0]), _num(center[1])] if center is not None else None,
        "orientation": _num(_get(p, "orientation", "dangle")),
        "width": _num(_get(p, "width", "dwidth")),
        "port_type": str(_get(p, "port_type")),
    }
    # gdsfactory 10 only: the legacy port_type string stays, the domain is added
    domain = _get(p, "domain")
    if domain is not None:
        record["domain"] = str(domain)
    return record


def _ports(component) -> list[dict]:
    ports = component.ports
    return sorted((port_record(p) for p in ports), key=lambda r: r["name"])


def write_gds(component, path: pathlib.Path) -> None:
    """Write ``component`` to ``path`` (keyword form first, positional as fallback)."""
    try:
        component.write_gds(gdspath=str(path))
    except TypeError:
        component.write_gds(str(path))


def build_one(name: str, factory, gds_dir: pathlib.Path) -> tuple[dict, dict]:
    """Build one cell with default arguments; return its (status, meta) records."""
    status: dict = {"ok": False, "error": None, "warnings": [], "seconds": None}
    meta: dict = {}
    t0 = time.perf_counter()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for cat in _ERROR_CATEGORIES:
            warnings.simplefilter("error", cat)
        try:
            component = factory()
            write_gds(component, gds_dir / f"{name}.gds")
            meta["ports"] = _ports(component)
            try:
                meta["settings"] = component.to_dict()
            except Exception as e:  # noqa: BLE001
                meta["settings_error"] = f"{type(e).__name__}: {e}"
            status["ok"] = True
        except Exception as e:  # noqa: BLE001
            status["error"] = f"{type(e).__name__}: {e}"
            status["traceback"] = traceback.format_exc()[-1500:]
    status["seconds"] = round(time.perf_counter() - t0, 3)
    status["warnings"] = sorted(
        {f"{w.category.__name__}: {str(w.message)[:200]}" for w in caught}
    )[:10]
    return status, meta


_ERROR_CATEGORIES: list[type] = []


def _resolve(dotted: str) -> type:
    mod, _, attr = dotted.rpartition(".")
    return getattr(importlib.import_module(mod), attr)


def main(argv: list[str] | None = None) -> int:
    """Build the cells selected on the command line and write the result files."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--only", default="", help="comma separated cell names")
    ap.add_argument("--warn-error", default="", help="dotted warning class to raise")
    ap.add_argument(
        "--budget",
        type=float,
        default=0,
        help="stop starting new cells after this many seconds (write a partial result)",
    )
    ap.add_argument(
        "--resume",
        action="store_true",
        help="keep the cells already in DIR/status.json and build only the others",
    )
    args = ap.parse_args(argv)

    if args.warn_error:
        _ERROR_CATEGORIES.append(_resolve(args.warn_error))

    import gdsfactory as gf

    import gpdk

    # gdsfactory 9 needs an active PDK (tests/test_pdk.py:105-108); in
    # gdsfactory 10 activate() is a no-op with a warning, so skip it there.
    major = str(getattr(gf, "__version__", "0")).split(".")[0]
    if major.isdigit() and int(major) < 10:
        gpdk.PDK.activate()

    out: pathlib.Path = args.out
    gds_dir = out / "gds"
    gds_dir.mkdir(parents=True, exist_ok=True)

    # gdsfactory 10 keys ``PDK.cells`` by qualified name (``gpdk.cells.bends.bend_euler``);
    # the reference data and the skip list use the leaf name, so key by that.
    registry = {
        key.rsplit(".", 1)[-1]: factory
        for key, factory in {**gpdk.PDK.cells, **gpdk.PDK.containers}.items()
    }
    names = sorted(n for n in registry if not n.startswith("_"))
    names = [n for n in names if n not in SKIP_TEST]
    if args.only:
        wanted = [n.strip() for n in args.only.split(",") if n.strip()]
        names = [n for n in names if n in wanted]

    statuses: dict[str, dict] = {}
    metas: dict[str, dict] = {}
    if args.resume and (out / "status.json").exists():
        statuses = json.loads((out / "status.json").read_text(encoding="utf-8"))[
            "status"
        ]
        metas = json.loads((out / "meta.json").read_text(encoding="utf-8"))["cells"]
    started = time.perf_counter()
    partial = False
    for name in names:
        if name in statuses:
            continue
        if args.budget and time.perf_counter() - started > args.budget:
            partial = True
            break
        statuses[name], metas[name] = build_one(name, registry[name], gds_dir)

    errors = {n: s["error"] for n, s in statuses.items() if not s["ok"]}
    header = {
        "gdsfactory": getattr(gf, "__version__", "?"),
        "n_cells_registry": len(gpdk.PDK.cells),
        "n_containers_registry": len(gpdk.PDK.containers),
        "cells": sorted(k.rsplit(".", 1)[-1] for k in gpdk.PDK.cells),
        "containers": sorted(k.rsplit(".", 1)[-1] for k in gpdk.PDK.containers),
        "built": len(statuses),
        "errors": len(errors),
        "partial": partial,
    }
    (out / "meta.json").write_text(
        json.dumps({"header": header, "cells": metas}, indent=1, default=str),
        encoding="utf-8",
    )
    (out / "status.json").write_text(
        json.dumps({"header": header, "status": statuses}, indent=1, default=str),
        encoding="utf-8",
    )
    print(
        f"gdsfactory {header['gdsfactory']}: built {len(statuses)} of {len(names)} "
        f"cells, {len(errors)} errors -> {out}"
    )
    if partial:
        print("PARTIAL: run again with --resume")
    for n, e in sorted(errors.items())[:40]:
        print(f"  ERROR {n}: {e[:200]}")
    if len(errors) > 40:
        print(f"  ... and {len(errors) - 40} more, see status.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
