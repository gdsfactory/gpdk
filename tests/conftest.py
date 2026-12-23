"""Shared test fixtures and custom difftest with visual XOR diff output."""

import filecmp
import pathlib
import shutil
from collections import Counter

import gdsfactory as gf
import pytest
import yaml
from gdsfactory.name import clean_name, get_name_short

try:
    import klayout.db as kdb
except ImportError:  # gdsfactory 10 does not depend on klayout
    kdb = None

PROJECT_ROOT = pathlib.Path(__file__).parent.parent
DIFF_DIR = PROJECT_ROOT / "test_diffs"

_config = {"update_gds_refs": False}

KLAYOUT_SKIP_REASON = (
    "klayout is not installed: the GDS references are compared with an independent "
    "klayout XOR, not with gdsfactory 10's own diff (install it with "
    "`uv sync --extra klayout`)"
)
# Marker for every test that compares a GDS file with a reference. Without klayout
# these tests are skipped (shown with ``pytest -rs``), never passed.
requires_klayout = pytest.mark.skipif(kdb is None, reason=KLAYOUT_SKIP_REASON)


def assert_yaml_equal(obtained: pathlib.Path, reference: pathlib.Path) -> None:
    """Compare netlist values exactly, ignoring YAML numeric spelling and key order."""

    def compare(actual, expected):
        if isinstance(actual, dict) and isinstance(expected, dict):
            assert actual.keys() == expected.keys()
            for key in actual:
                compare(actual[key], expected[key])
        elif isinstance(actual, list) and isinstance(expected, list):
            assert len(actual) == len(expected)
            for item, reference_item in zip(actual, expected):
                compare(item, reference_item)
        else:
            numeric = type(actual) in (int, float) and type(expected) in (int, float)
            assert numeric or type(actual) is type(expected)
            assert actual == expected

    compare(yaml.safe_load(obtained.read_text()), yaml.safe_load(reference.read_text()))


def pytest_addoption(parser):
    """Add --update-gds-refs option to pytest."""
    parser.addoption(
        "--update-gds-refs",
        action="store_true",
        default=False,
        help="Update GDS reference files instead of failing on mismatch.",
    )


def pytest_configure(config):
    """Read --update-gds-refs flag and create diff output directory."""
    DIFF_DIR.mkdir(exist_ok=True)
    _config["update_gds_refs"] = config.getoption("--update-gds-refs", default=False)
    _config["force_regen"] = config.getoption("--force-regen", default=False)


def _render_gds_to_png(gds_path: pathlib.Path, png_path: pathlib.Path) -> None:
    """Render a GDS file to a PNG image using klayout's headless LayoutView.

    Raises ``ImportError`` when klayout's GUI module (``klayout.lay``) is missing; the
    caller reports that instead of an image.
    """
    from klayout.lay import LayoutView  # noqa: PLC0415

    view = LayoutView()
    view.load_layout(str(gds_path))
    view.max_hier()
    view.zoom_fit()
    view.save_image(str(png_path), 1024, 1024)


def _read_top(path: pathlib.Path):
    """Read a GDS file and return ``(layout, top cell)`` (klayout)."""
    layout = kdb.Layout()
    layout.read(str(path))
    tops = [c for c in layout.top_cells() if not c.name.startswith("$$$")]
    if len(tops) != 1:
        raise AssertionError(
            f"{path}: expected 1 top cell, got {[c.name for c in tops]}"
        )
    return layout, tops[0]


def _layer_keys(*layouts) -> list[tuple[int, int]]:
    keys = set()
    for layout in layouts:
        for info in layout.layer_infos():
            if info.layer >= 0 and info.datatype >= 0:
                keys.add((info.layer, info.datatype))
    return sorted(keys)


def _labels(layout, top) -> Counter:
    """Flattened text labels as ``(layer, datatype, string, x, y)`` counts."""
    found: Counter = Counter()
    for layer, datatype in _layer_keys(layout):
        iterator = top.begin_shapes_rec(layout.layer(layer, datatype))
        for text in kdb.Texts(iterator).each():
            found[(layer, datatype, text.string, text.x, text.y)] += 1
    return found


def gds_differences(
    ref_file: pathlib.Path,
    run_file: pathlib.Path,
    ignore_sliver_differences: bool = False,
    sliver_tolerance: int = 1,
) -> list[str]:
    """Return the differences between two GDS files, with klayout; ``[]`` if none.

    The comparison is independent of gdsfactory: per ``(layer, datatype)`` the
    flattened top cells are XORed and any non-empty result is a difference (an XOR
    region that vanishes when shrunk by ``sliver_tolerance`` database units is
    ignored only with ``ignore_sliver_differences``). Text labels are compared too.
    Cell names are not compared (the cell names changed in gdsfactory 10).
    """
    if kdb is None:
        raise RuntimeError(KLAYOUT_SKIP_REASON)
    ref, ref_top = _read_top(ref_file)
    run, run_top = _read_top(run_file)
    if abs(ref.dbu - run.dbu) > 1e-12:
        return [f"database unit differs: {ref.dbu} against {run.dbu}"]
    found = []
    for layer, datatype in _layer_keys(ref, run):
        ref_region = kdb.Region(ref_top.begin_shapes_rec(ref.layer(layer, datatype)))
        run_region = kdb.Region(run_top.begin_shapes_rec(run.layer(layer, datatype)))
        xor = (ref_region ^ run_region).merged()
        if xor.is_empty():
            continue
        if ignore_sliver_differences and xor.sized(-sliver_tolerance).is_empty():
            continue
        area = xor.area() * ref.dbu * ref.dbu
        found.append(f"layer {layer}/{datatype}: XOR area {area:.6g} um^2")
    ref_labels, run_labels = _labels(ref, ref_top), _labels(run, run_top)
    for label in sorted((ref_labels - run_labels).elements()):
        found.append(f"label only in the reference: {label}")
    for label in sorted((run_labels - ref_labels).elements()):
        found.append(f"label only in the run: {label}")
    return found


def difftest(  # noqa: C901
    component: gf.Component,
    test_name: str | None = None,
    dirpath: pathlib.Path = pathlib.Path.cwd(),  # noqa: B008
    dirpath_run: pathlib.Path | None = None,
    ignore_sliver_differences: bool | None = None,
    sliver_tolerance: int = 1,
) -> None:
    """Compare a component's GDS with its reference; save a XOR diff on failure.

    The comparison needs klayout: the verdict comes from ``gds_differences``, not
    from gdsfactory 10's own ``diff``, so that gdsfactory does not judge itself.
    Callers are marked ``requires_klayout``; without klayout this raises
    ``RuntimeError`` instead of passing.
    """
    from gdsfactory.difftest import diff  # noqa: PLC0415

    if kdb is None:
        raise RuntimeError(KLAYOUT_SKIP_REASON)

    if test_name is None:
        test_name = component.name

    filename = get_name_short(clean_name(test_name))

    dirpath_ref = pathlib.Path(dirpath)
    dirpath_ref.mkdir(exist_ok=True, parents=True)

    if dirpath_run is None:
        dirpath_run = dirpath_ref.parent / "gds_run"
    dirpath_run.mkdir(exist_ok=True, parents=True)

    ref_file = dirpath_ref / f"{filename}.gds"
    run_file = dirpath_run / f"{filename}.gds"

    component.write_gds(gdspath=run_file)

    if not ref_file.exists():
        shutil.copy(run_file, ref_file)
        raise AssertionError(
            f"Reference GDS file not found. Created new reference: {ref_file}\n"
            "Run the test again to confirm it passes."
        )

    if filecmp.cmp(ref_file, run_file, shallow=False):
        return

    # Files differ: the verdict is the klayout XOR, not gdsfactory's own diff
    differences = gds_differences(
        ref_file,
        run_file,
        ignore_sliver_differences=bool(ignore_sliver_differences),
        sliver_tolerance=sliver_tolerance,
    )
    if not differences:
        return

    # Write the old/new/xor comparison GDS for review. It is a convenience: gdsfactory
    # may judge the pair equivalent (or fail), and then no diff file exists.
    diff_gds = DIFF_DIR / f"{filename}_diff.gds"
    diff_gds.unlink(missing_ok=True)
    try:
        diff(
            ref_file=ref_file,
            run_file=run_file,
            test_name=test_name,
            ignore_sliver_differences=ignore_sliver_differences,
            out_file=diff_gds,
            sliver_tolerance=sliver_tolerance,
        )
    except Exception as e:  # noqa: BLE001
        print(f"  gdsfactory could not write the diff GDS: {e}")
    summary = "\n".join(f"  {line}" for line in differences[:20])

    if _config["update_gds_refs"]:
        if _config.get("force_regen"):
            shutil.copy(run_file, ref_file)
            print(f"  Force-updated reference: {ref_file}")
            return

        # Open diff GDS in KLayout for interactive visual review
        print(f"\nGDS mismatch for {test_name!r}")
        print(f"  Reference: {ref_file}")
        print(f"  Run file:  {run_file}")
        print(f"  Diff GDS:  {diff_gds}")
        print(summary)
        try:
            # gdsfactory 10's show() streams the GDS to the viewer it finds (the gdsf
            # app, or KLayout with target="klayout"); it does not need klayout itself.
            gf.import_gds(diff_gds).show()
        except Exception as e:  # noqa: BLE001
            print(f"  Could not open the diff GDS in a viewer: {e}")

        answer = input("  Accept new reference? [Y/n] ")
        if answer.strip().lower() not in ("n", "no"):
            shutil.copy(run_file, ref_file)
            print(f"  Updated: {ref_file}")
            return
        raise AssertionError(
            f"GDS mismatch for {test_name!r} — update rejected.\n"
            f"  Reference: {ref_file}\n"
            f"  Run file:  {run_file}\n"
            f"  Diff GDS:  {diff_gds}"
        )

    # Render diff GDS to PNG (needs klayout.lay and the diff GDS)
    diff_png = DIFF_DIR / f"{filename}_diff.png"
    try:
        _render_gds_to_png(diff_gds, diff_png)
        image_msg = f"XOR diff image saved to: {diff_png}"
    except ImportError as e:
        image_msg = f"No diff image: klayout.lay is not available ({e})"
    except Exception as e:  # noqa: BLE001
        image_msg = f"Failed to render diff image: {e}"

    raise AssertionError(
        f"GDS mismatch for {test_name!r}.\n"
        f"  Reference: {ref_file}\n"
        f"  Run file:  {run_file}\n"
        f"  Diff GDS:  {diff_gds}\n"
        f"{summary}\n"
        f"  {image_msg}\n"
        f"To update the reference, run: pytest --update-gds-refs"
    )
