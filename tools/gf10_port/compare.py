"""Compare two sets of GDS files (and optionally ports / settings) per cell.

Uses only the standalone ``klayout.db`` package, so neither gdsfactory
version judges itself.

    python compare.py REF RUN --report OUT.json [--only a,b] [--tol-nm 1]
                      [--ref-meta REF/meta.json --run-meta RUN/meta.json]
                      [--settings] [--fail-on-diff]
    python compare.py --self-test

REF and RUN are directories holding ``<cell>.gds`` files (``tests/gds_ref``
or the ``gds/`` folder written by ``build_cells.py``) or two ``.gds`` files.

Per cell the report holds

* ``xor``: {"layer/datatype": area in um^2} of the merged per-layer XOR of the
  flattened top cell (only layers with area > 0). Pass = empty.
* ``labels``: text labels present on one side only (reported separately).
* ``ports`` (with --ref-meta/--run-meta): missing / extra ports, geometry
  differences beyond ``--tol-nm`` and port_type changes, split into
  "mapped" (equal under PORT_TYPE_TO_DOMAIN) and "changed".
* ``settings`` (with --settings): settings keys / values that differ, ignoring
  ``name``.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
from collections import Counter

try:
    import klayout.db as kdb
except ImportError:  # ports and settings can still be compared (--no-xor)
    kdb = None

# 9.51 port_type -> the gdsfactory 10 port_type it is expected to become (Step 8,
# docs/adr/0002-gdsfactory-10.md item 11). Only the free-form "dc" is renamed.
# ``vertical_*`` and ``edge_coupler`` have no entry: a core cell that reports something
# else for them is listed as "port_type_changed" (open question Q5).
PORT_TYPE_TO_DOMAIN = {
    "optical": "optical",
    "electrical": "electrical",
    "dc": "electrical",
    "placement": "unspecified",
    "unspecified": "unspecified",
}


def _top(layout: kdb.Layout, path: pathlib.Path) -> kdb.Cell:
    tops = [c for c in layout.top_cells() if not c.name.startswith("$$$")]
    if len(tops) != 1:
        raise ValueError(f"{path}: expected 1 top cell, got {[c.name for c in tops]}")
    return tops[0]


def _read(path: pathlib.Path) -> tuple[kdb.Layout, kdb.Cell]:
    if kdb is None:
        raise ImportError("klayout is not installed: use --no-xor or install klayout")
    lay = kdb.Layout()
    lay.read(str(path))
    return lay, _top(lay, path)


def _layer_keys(a: kdb.Layout, b: kdb.Layout) -> list[tuple[int, int]]:
    keys = set()
    for lay in (a, b):
        for i in lay.layer_infos():
            if i.layer >= 0 and i.datatype >= 0:
                keys.add((i.layer, i.datatype))
    return sorted(keys)


def xor_area(ref: pathlib.Path, run: pathlib.Path) -> dict[tuple[int, int], float]:
    """{(layer, datatype): xor area in um^2} for layers that differ."""
    a, ta = _read(ref)
    b, tb = _read(run)
    if abs(a.dbu - b.dbu) > 1e-12:
        raise ValueError(f"dbu differs: {a.dbu} vs {b.dbu}")
    out = {}
    for layer, datatype in _layer_keys(a, b):
        ra = kdb.Region(ta.begin_shapes_rec(a.layer(layer, datatype)))
        rb = kdb.Region(tb.begin_shapes_rec(b.layer(layer, datatype)))
        area = (ra ^ rb).merged().area() * a.dbu * a.dbu
        if area > 0:
            out[(layer, datatype)] = area
    return out


def label_diff(ref: pathlib.Path, run: pathlib.Path) -> dict[str, list[str]]:
    """Text labels (layer, string, x, y in dbu, flattened) on one side only."""

    def labels(path: pathlib.Path) -> Counter:
        lay, top = _read(path)
        c: Counter = Counter()
        for layer, datatype in _layer_keys(lay, lay):
            it = top.begin_shapes_rec(lay.layer(layer, datatype))
            for t in kdb.Texts(it).each():
                c[(layer, datatype, t.string, t.x, t.y)] += 1
        return c

    ca, cb = labels(ref), labels(run)
    only_ref = [f"{k}" for k in (ca - cb)]
    only_run = [f"{k}" for k in (cb - ca)]
    out = {}
    if only_ref:
        out["only_ref"] = sorted(only_ref)[:20]
    if only_run:
        out["only_run"] = sorted(only_run)[:20]
    return out


def ports_diff(ref: list[dict], run: list[dict], tol_um: float) -> dict:
    """Compare two port lists by name: missing, extra, geometry, port type."""
    rp = {p["name"]: p for p in ref}
    qp = {p["name"]: p for p in run}
    out: dict = {}
    if set(rp) - set(qp):
        out["missing"] = sorted(set(rp) - set(qp))
    if set(qp) - set(rp):
        out["extra"] = sorted(set(qp) - set(rp))
    geom, mapped, changed = [], [], []
    for n in sorted(set(rp) & set(qp)):
        a, b = rp[n], qp[n]
        ca, cb = a.get("center"), b.get("center")
        if (
            ca
            and cb
            and any(
                x is None or y is None or abs(x - y) > tol_um for x, y in zip(ca, cb)
            )
        ):
            geom.append(f"{n}: center {ca} -> {cb}")
        oa, ob = a.get("orientation"), b.get("orientation")
        if oa is not None and ob is not None:
            d = abs((oa - ob + 180) % 360 - 180)
            if d > 1e-6:
                geom.append(f"{n}: orientation {oa} -> {ob}")
        wa, wb = a.get("width"), b.get("width")
        if wa is not None and wb is not None and abs(wa - wb) > tol_um:
            geom.append(f"{n}: width {wa} -> {wb}")
        ta, tb = a.get("port_type"), b.get("port_type")
        if ta != tb:
            da = PORT_TYPE_TO_DOMAIN.get(ta)
            db = PORT_TYPE_TO_DOMAIN.get(tb, tb)
            (mapped if da is not None and da == db else changed).append(
                f"{n}: {ta} -> {tb}"
            )
    if geom:
        out["geometry"] = geom
    if mapped:
        out["port_type_mapped"] = mapped
    if changed:
        out["port_type_changed"] = changed
    return out


def _flatten(d, prefix="") -> dict:
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flatten(v, f"{prefix}{k}."))
    elif isinstance(d, list | tuple):
        for i, v in enumerate(d):
            out.update(_flatten(v, f"{prefix}{i}."))
    else:
        out[prefix.rstrip(".")] = d
    return out


def settings_diff(ref: dict, run: dict) -> dict:
    """Compare two settings dicts leaf by leaf, ignoring ``name`` keys."""
    a, b = _flatten(ref), _flatten(run)
    ignore = lambda k: k == "name" or k.endswith(".name")  # noqa: E731
    out: dict = {}
    only_a = sorted(k for k in a if k not in b and not ignore(k))
    only_b = sorted(k for k in b if k not in a and not ignore(k))
    diff = []
    for k in sorted(set(a) & set(b)):
        if ignore(k):
            continue
        x, y = a[k], b[k]
        if isinstance(x, int | float) and isinstance(y, int | float):
            if not math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-12):
                diff.append(f"{k}: {x} -> {y}")
        elif x != y:
            diff.append(f"{k}: {x!r} -> {y!r}")
    if only_a:
        out["only_ref"] = only_a[:30]
    if only_b:
        out["only_run"] = only_b[:30]
    if diff:
        out["value_diff"] = diff[:30]
    return out


def _pairs(ref: pathlib.Path, run: pathlib.Path, only: set[str]):
    if ref.is_file() and run.is_file():
        yield ref.stem, ref, run
        return
    ref_names = {p.stem: p for p in ref.glob("*.gds")}
    run_names = {p.stem: p for p in run.glob("*.gds")}
    for name in sorted(set(ref_names) | set(run_names)):
        if only and name not in only:
            continue
        yield name, ref_names.get(name), run_names.get(name)


def compare(
    ref: pathlib.Path,
    run: pathlib.Path,
    only: set[str] | None = None,
    tol_nm: float = 1.0,
    ref_meta: dict | None = None,
    run_meta: dict | None = None,
    settings: bool = False,
    xor: bool = True,
) -> dict:
    """Compare every cell found in ``ref`` and ``run``; return the per-cell report.

    With ``xor=False`` the GDS geometry is not read (no klayout needed); only the
    ports and settings are compared, for cells that are in both directories.
    """
    report: dict = {}
    for name, rp, qp in _pairs(ref, run, only or set()):
        entry: dict = {}
        if rp is None or qp is None:
            entry["error"] = "missing in REF" if rp is None else "missing in RUN"
            report[name] = entry
            continue
        if xor:
            try:
                entry["xor"] = {
                    f"{k[0]}/{k[1]}": v for k, v in xor_area(rp, qp).items()
                }
                lab = label_diff(rp, qp)
                if lab:
                    entry["labels"] = lab
            except Exception as e:  # noqa: BLE001
                entry["error"] = f"{type(e).__name__}: {e}"
        if ref_meta is not None and run_meta is not None:
            ra, rb = ref_meta.get(name), run_meta.get(name)
            if ra is not None and rb is not None:
                pd = ports_diff(ra.get("ports", []), rb.get("ports", []), tol_nm / 1000)
                if pd:
                    entry["ports"] = pd
                if settings:
                    sd = settings_diff(ra.get("settings", {}), rb.get("settings", {}))
                    if sd:
                        entry["settings"] = sd
        report[name] = entry
    return report


def summarize(report: dict) -> str:
    """Return a short text summary of a report."""
    n = len(report)
    xor_bad = {k: v for k, v in report.items() if v.get("xor")}
    err = {k: v["error"] for k, v in report.items() if "error" in v}
    lab = [k for k, v in report.items() if v.get("labels")]
    prt = [k for k, v in report.items() if v.get("ports")]
    stg = [k for k, v in report.items() if v.get("settings")]
    lines = [
        f"{n} cells compared: xor non-zero {len(xor_bad)}, errors {len(err)}, "
        f"label diffs {len(lab)}, port diffs {len(prt)}, settings diffs {len(stg)}"
    ]
    for k, v in sorted(xor_bad.items())[:20]:
        lines.append(
            f"  XOR {k}: " + ", ".join(f"{key}={a:.5g}" for key, a in v["xor"].items())
        )
    for k, e in sorted(err.items())[:20]:
        lines.append(f"  ERR {k}: {e[:160]}")
    return "\n".join(lines)


def self_test(ref_dir: pathlib.Path) -> int:
    """Straight vs straight must be empty; straight vs bend_euler must not.

    ``taper`` is deliberately NOT used: the default taper draws the same
    polygon as ``straight`` (XOR 0).
    """
    s, b = ref_dir / "straight.gds", ref_dir / "bend_euler.gds"
    same = xor_area(s, s)
    diff = xor_area(s, b)
    print("self-test straight vs straight:", same)
    print(
        "self-test straight vs bend_euler:", {k: round(v, 5) for k, v in diff.items()}
    )
    ok = same == {} and bool(diff)
    print("self-test:", "OK" if ok else "FAILED")
    return 0 if ok else 1


def _load_meta(path: str | None) -> dict | None:
    if not path:
        return None
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["cells"]


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ref", nargs="?", type=pathlib.Path)
    ap.add_argument("run", nargs="?", type=pathlib.Path)
    ap.add_argument("--report", type=pathlib.Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--tol-nm", type=float, default=1.0)
    ap.add_argument("--ref-meta")
    ap.add_argument("--run-meta")
    ap.add_argument("--settings", action="store_true")
    ap.add_argument("--fail-on-diff", action="store_true")
    ap.add_argument(
        "--no-xor",
        action="store_true",
        help="skip the GDS geometry (no klayout needed); compare ports/settings only",
    )
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--ref-dir-for-self-test", type=pathlib.Path)
    args = ap.parse_args(argv)

    if args.self_test:
        d = args.ref_dir_for_self_test
        if d is None:
            here = pathlib.Path(__file__).resolve()
            d = next(
                p / "tests" / "gds_ref"
                for p in here.parents
                if (p / "tests" / "gds_ref").is_dir()
            )
        return self_test(d)
    if args.ref is None or args.run is None:
        ap.error("REF and RUN are required")
    only = {n.strip() for n in args.only.split(",") if n.strip()}
    report = compare(
        args.ref,
        args.run,
        only,
        args.tol_nm,
        _load_meta(args.ref_meta),
        _load_meta(args.run_meta),
        args.settings,
        xor=not args.no_xor,
    )
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(summarize(report))
    bad = any(v.get("xor") or "error" in v for v in report.values())
    return 1 if (bad and args.fail_on_diff) else 0


if __name__ == "__main__":
    sys.exit(main())
