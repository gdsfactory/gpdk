"""Inventory every gdsfactory/kfactory/klayout name GPDK uses (AST only).

Parses every .py file under gpdk/, tests/, .github/ and install_tech.py
(nothing is imported), collects

* ``from gdsfactory... import X`` / ``import gdsfactory...``
* attribute chains rooted at ``gf``
* imports of kfactory / klayout / gdsfactoryplus / doroutes / playdough / gplugins

and looks every gdsfactory name up in the gdsfactory 10 name index.

    python inventory.py [--index PATH] [--out PATH] [--paths PREFIX ...]
                        [--fail-on removed,removed-alt,NI]

``--fail-on`` makes the exit code 1 when any selected status still has a use
inside the files selected by ``--paths`` (repo-relative prefixes; default: all
files). Statuses: ``removed``, ``removed-alt`` (removed with an alternative),
``NI`` (not in index), ``review``, ``semi``.
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import re
import sys
from collections import defaultdict

HERE = pathlib.Path(__file__).resolve().parent


def _find_repo() -> pathlib.Path:
    for p in (HERE, *HERE.parents):
        if (p / "pyproject.toml").exists() and (p / "gpdk").is_dir():
            return p
    raise SystemExit("cannot find the repository root")


REPO = _find_repo()


def _find_index() -> pathlib.Path:
    for p in (REPO / "plan-gf10" / "gf10" / "name-index.md", HERE / "name-index.md"):
        if p.exists():
            return p
    raise SystemExit("name-index.md not found; pass --index")


STATUS_KEYS = {
    "removed": "removed",
    "removed-alt": "removed with an alternative",
    "NI": "NOT IN INDEX",
    "review": "review",
    "semi": "semi-ported",
}
ALIASES = {"gf": "gdsfactory"}
OTHER = (
    "kfactory",
    "klayout",
    "gdsfactoryplus",
    "doroutes",
    "playdough",
    "gplugins",
    "pdk_schema",
    "kf",
    "kdb",
)
PKG_REEXPORT = {
    "gdsfactory.c": "gdsfactory.components.",
    "gdsfactory.components": "gdsfactory.components.",
    "gdsfactory.containers": "gdsfactory.",
}


def _chain(node: ast.AST) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def load_rows(index: pathlib.Path) -> dict[str, tuple[str, str]]:
    """Read the name index table: name -> (status, note)."""
    rows = {}
    for line in index.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| `([^`]+)` \| ([^|]*) \| ([^|]*) \| (.*) \|$", line)
        if m:
            rows[m.group(1)] = (m.group(3).strip(), m.group(4).strip()[:160])
    return rows


def collect_files() -> list[pathlib.Path]:
    """List the Python files that are scanned."""
    return [
        *sorted((REPO / "gpdk").rglob("*.py")),
        *sorted((REPO / "tests").rglob("*.py")),
        *sorted((REPO / ".github").glob("*.py")),
        REPO / "install_tech.py",
    ]


def scan(files: list[pathlib.Path]) -> tuple[dict, dict]:
    """Collect gdsfactory name uses and other layout-package uses, by location."""
    uses: dict[str, list[str]] = defaultdict(list)
    other: dict[str, list[str]] = defaultdict(list)
    for f in files:
        if not f.exists():
            continue
        rel = f.relative_to(REPO).as_posix()
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError as e:
            other["<syntax error>"].append(f"{rel}:{e.lineno}")
            continue
        local_alias: dict[str, str] = dict(ALIASES)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                for a in node.names:
                    full = f"{node.module}.{a.name}"
                    if root == "gdsfactory":
                        uses[full].append(f"{rel}:{node.lineno}")
                        local_alias[a.asname or a.name] = full
                    elif root in OTHER:
                        other[full].append(f"{rel}:{node.lineno}")
            elif isinstance(node, ast.Import):
                for a in node.names:
                    root = a.name.split(".")[0]
                    if root == "gdsfactory":
                        uses[a.name].append(f"{rel}:{node.lineno}")
                        if a.asname:
                            local_alias[a.asname] = a.name
                    elif root in OTHER:
                        other[a.name].append(f"{rel}:{node.lineno}")
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                child._parent = parent  # type: ignore[attr-defined]
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and not isinstance(
                getattr(node, "_parent", None), ast.Attribute
            ):
                c = _chain(node)
                if not c:
                    continue
                head, _, rest = c.partition(".")
                if head in local_alias and local_alias[head].startswith("gdsfactory"):
                    uses[f"{local_alias[head]}.{rest}"].append(f"{rel}:{node.lineno}")
                elif head in ("kf", "kdb", "klayout", "kfactory"):
                    other[c].append(f"{rel}:{node.lineno}")
    return uses, other


def make_lookup(rows: dict[str, tuple[str, str]]):
    """Return a function that maps a used name to (key, status, note)."""
    by_leaf: dict[str, list[str]] = defaultdict(list)
    for k in rows:
        by_leaf[k.rsplit(".", 1)[-1]].append(k)

    def lookup(name: str) -> tuple[str, str, str]:
        if name in rows:
            st, note = rows[name]
            return name, st, note
        parts = name.split(".")
        for pkg, prefix in PKG_REEXPORT.items():
            if name.startswith(pkg + ".") and len(parts) == len(pkg.split(".")) + 1:
                leaf = parts[-1]
                cands = [k for k in by_leaf.get(leaf, []) if k.startswith(prefix)]
                if cands:
                    k = sorted(cands, key=len)[0]
                    st, note = rows[k]
                    return f"{name} (= {k})", st, note
                return name, "NOT IN INDEX", "(re-export, leaf not found)"
        for i in range(len(parts) - 1, 0, -1):
            key = ".".join(parts[:i])
            if key in rows:
                st, note = rows[key]
                return f"{name} (via {key})", st, note
        return name, "NOT IN INDEX", ""

    return lookup


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--index", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path)
    ap.add_argument("--paths", nargs="*", default=[])
    ap.add_argument("--fail-on", default="")
    args = ap.parse_args(argv)

    rows = load_rows(args.index or _find_index())
    lookup = make_lookup(rows)
    uses, other = scan(collect_files())

    by_key: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for name, locs in uses.items():
        if name == "gdsfactory":  # bare `import gdsfactory as gf`, not an API use
            continue
        key, st, note = lookup(name)
        for loc in locs:
            by_key[(key, st, note)].add(loc)

    order = {
        "NOT IN INDEX": 0,
        "removed": 1,
        "removed with an alternative": 2,
        "review": 3,
        "semi-ported": 4,
        "fully ported": 5,
    }
    lines: list[str] = []
    counts: dict[str, int] = defaultdict(int)
    fully: list[str] = []
    for (key, st, note), locs in sorted(
        by_key.items(), key=lambda kv: (order.get(kv[0][1], 9), kv[0][0])
    ):
        counts[st] += 1
        locs_s = sorted(locs)
        if st == "fully ported":
            fully.append(f"{key.split(' ')[0]} ({len(locs_s)})")
            continue
        shown = ", ".join(locs_s[:5]) + (
            f", ... (+{len(locs_s) - 5})" if len(locs_s) > 5 else ""
        )
        lines.append(f"[{st}] {key} | {len(locs_s)} uses | {shown} | {note}")
    lines += ["", "=== counts"]
    lines += [f"{st}: {n}" for st, n in sorted(counts.items())]
    lines += ["", "=== fully ported names used (count of uses)", ", ".join(fully)]
    lines += ["", "=== non-gdsfactory layout deps"]
    for name, locs in sorted(other.items()):
        locs_s = sorted(set(locs))
        shown = ", ".join(locs_s[:6]) + (
            f", ... (+{len(locs_s) - 6})" if len(locs_s) > 6 else ""
        )
        lines.append(f"{name} | {len(locs_s)} | {shown}")
    text = "\n".join(lines) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(
        f"{len(by_key)} keys; "
        + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    )

    rc = 0
    wanted = [s.strip() for s in args.fail_on.split(",") if s.strip()]
    if wanted:
        bad_status = {STATUS_KEYS[w] for w in wanted}
        prefixes = tuple(args.paths)
        for (key, st, _note), locs in sorted(by_key.items()):
            if st not in bad_status:
                continue
            hits = sorted(
                loc for loc in locs if not prefixes or loc.startswith(prefixes)
            )
            if hits:
                rc = 1
                print(f"FAIL [{st}] {key}: {', '.join(hits[:5])}")
        print("fail-on:", "FAIL" if rc else "ok (0 matching uses)")
    return rc


if __name__ == "__main__":
    sys.exit(main())
