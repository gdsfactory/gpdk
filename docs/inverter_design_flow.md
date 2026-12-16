# Inverter design flow: gpdk

This tutorial takes one inverter from schematic to signed-off layout, using only the gdsfactory tools.
It follows the classic full-custom flow: schematic, testbench, simulation, layout, DRC, LVS,
parasitic extraction and post-layout simulation.

| Step | Tool |
|---|---|
| Schematic and testbench | [oxymorph](https://github.com/gdsfactory/oxymorph) |
| Circuit simulation | ngspice, with its built-in BSIM4 transistor model |
| Layout | gdsfactory, drawn with `Component.plot()` |
| Design rule check (DRC) | FabCheck, run locally |
| Layout versus schematic (LVS) | gflvs |
| Parasitic extraction (PEX) | gfpex |

gpdk is gdsfactory's generic teaching PDK: it has no foundry transistor models and no front-end design rules.
**The transistor models and design rules below are illustrative** (ngspice's default BSIM4 cards with a 3.3 V
oxide thickness and threshold, GF180MCU rule values);
do not use the numbers for a real design.

To run it: `uv sync --extra tutorial`, ngspice on the PATH, and the `gdsfactory-drc` local runner
with a GDSFactory+ key in `~/.gdsfactory/gdsfactoryplus.toml` for DRC.
The code on this page is `notebooks/inverter_design_tutorial.ipynb`; the outputs shown come from one run of it.

## 1. Process setup

Everything that depends on the process sits in this one cell.
The transistors use gpdk's minimum 3.3 V gate length; the PMOS is twice as wide as the NMOS
to balance its lower hole mobility.


```python
import hashlib
import json
import subprocess
import tomllib
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import gdsfactory as gf
import matplotlib.pyplot as plt
import numpy as np
import oxymorph
import pandas as pd
from IPython.display import display

import gpdk
from gpdk.cells import bulk_tap, nch, pch
from gpdk.layer_map import LAYER

gpdk.PDK.activate()

SUPPLY_VOLTAGE = 3.3  # V
GATE_LENGTH = 0.28  # um, minimum for gpdk's 3.3 V nch/pch
NMOS_WIDTH = 0.56  # um
PMOS_WIDTH = 1.12  # um
LOAD_CAPACITANCE = 10e-15  # F, the tutorial's 0.01 pF output load
NMOS_MODEL, PMOS_MODEL = "nch", "pch"
# ILLUSTRATIVE, not a real process: ngspice's built-in BSIM4 (level 54) with its default parameters,
# except a 3.3 V device's oxide thickness (toxe, m) and threshold (vth0, V)
BSIM4_CARDS = {
    NMOS_MODEL: ("nmos", {"toxe": 7.5e-9, "vth0": 0.5}),
    PMOS_MODEL: ("pmos", {"toxe": 7.5e-9, "vth0": -0.6}),
}
SPICE_LIBRARY = "\n".join(
    f".model {model} {kind} (level=54 version=4.8 "
    + " ".join(f"{name}={value:g}" for name, value in parameters.items())
    + ")"
    for model, (kind, parameters) in BSIM4_CARDS.items()
)
GF_PLUS_API_HOST = "https://api.gdsfactory.com/"  # checks the key only

BUILD = Path("build/inverter_tutorial").resolve()
BUILD.mkdir(parents=True, exist_ok=True)
signoff = {}
```

## 2. Schematic

The inverter is one NMOS pull-down and one PMOS pull-up with shared gates and drains.
We describe it with oxymorph and wrap it as a subcircuit, the *device under test* (DUT).
oxymorph writes it out as a SPICE netlist. Sizes are in micrometres, as in the layout,
written with the SPICE `u` prefix.


```python
MOS_TERMINALS = ["drain", "gate", "source", "bulk"]  # SPICE order d g s b


def inverter_schematic(nmos_width: float = NMOS_WIDTH) -> oxymorph.Circuit:
    inverter = oxymorph.module("inverter")
    inverter.ports.extend(oxymorph.port(name) for name in ("in", "out", "vdd", "gnd"))
    inverter.add(
        oxymorph.module_reference("N1", NMOS_MODEL, w=nmos_width, l=GATE_LENGTH),
        oxymorph.module_reference("P1", PMOS_MODEL, w=PMOS_WIDTH, l=GATE_LENGTH),
    )
    inverter.connect("in", ("", "in"), ("N1", "gate"), ("P1", "gate"))
    inverter.connect("out", ("", "out"), ("N1", "drain"), ("P1", "drain"))
    inverter.connect("vdd", ("", "vdd"), ("P1", "source"), ("P1", "bulk"))
    inverter.connect("gnd", ("", "gnd"), ("N1", "source"), ("N1", "bulk"))
    circuit = oxymorph.Circuit(name="inverter", top_module="inverter").add(inverter)
    for model in (NMOS_MODEL, PMOS_MODEL):
        terminals = [oxymorph.port(name) for name in MOS_TERMINALS]
        circuit.add_ext(
            oxymorph.ext_module(
                model, ports=terminals, properties={"spice_prefix": "M"}
            )
        )
    return circuit


schematic = inverter_schematic()
print(oxymorph.write_spice(schematic))
```

    * inverter
    .subckt inverter in out vdd gnd
    MN1 out in gnd gnd nch w=0.56 l=0.28
    MP1 out in vdd vdd pch w=1.12 l=0.28
    .ends inverter
    .end



## 3. Testbench

The testbench places the DUT between a supply, an input source and a load capacitor,
just like the tutorial's `inverter_test` schematic.
Each analysis then programs the input source: a DC sweep, a square wave or a small AC signal.


```python
def inverter_testbench(dut: oxymorph.Circuit) -> oxymorph.Circuit:
    two_terminals = [oxymorph.port("p"), oxymorph.port("n")]
    # oxymorph writes the "__top__" module's instances at the top level
    bench = oxymorph.module("__top__")
    bench.add(
        oxymorph.module_reference("Xdut", dut.top_module),
        oxymorph.module_reference("VDD", "vsource", value=SUPPLY_VOLTAGE),
        oxymorph.module_reference("VIN", "vsource", value=0.0),
        oxymorph.module_reference("CLOAD", "capacitor", value=LOAD_CAPACITANCE),
    )
    bench.connect("in", ("Xdut", "in"), ("VIN", "p"))
    bench.connect("vdd", ("Xdut", "vdd"), ("VDD", "p"))
    bench.connect("out", ("Xdut", "out"), ("CLOAD", "p"))
    bench.connect("0", ("Xdut", "gnd"), ("VDD", "n"), ("VIN", "n"), ("CLOAD", "n"))
    testbench = oxymorph.Circuit(name="inverter_testbench", top_module="__top__").add(
        bench
    )
    for module in dut.modules:
        testbench.add(module)
    for device in dut.ext_modules:
        testbench.add_ext(device)
    testbench.add_ext(
        oxymorph.ext_module(
            "vsource", ports=two_terminals, properties={"spice_prefix": ""}
        )
    )
    testbench.add_ext(
        oxymorph.ext_module(
            "capacitor", ports=two_terminals, properties={"spice_prefix": ""}
        )
    )
    return testbench


# square wave: v1 v2 delay rise fall width period
SQUARE_WAVE = f"0 {SUPPLY_VOLTAGE} 0 100p 100p 900p 2n"
ANALYSES = {
    "dc": [f"dc VIN 0 {SUPPLY_VOLTAGE} 0.005", "wrdata dc.txt v(out)"],
    "tran": [
        f"alter @VIN[pulse] = [ {SQUARE_WAVE} ]",
        "tran 10p 15n",
        "wrdata tran.txt v(in) v(out)",
    ],
    "ac": [
        "alter @VIN[dc] = {trip_point_v}",
        "alter @VIN[acmag] = 1",
        "ac dec 50 1k 100G",
        "wrdata ac.txt vm(out)",
    ],
}


def spice_deck(dut: oxymorph.Circuit, analysis: str, trip_point_v: float = 0.0) -> str:
    netlist = oxymorph.write_spice(inverter_testbench(dut)).replace(".end\n", "")
    commands = "\n".join(ANALYSES[analysis]).format(trip_point_v=trip_point_v)
    # W and L are in um, as LVS and PEX read them from the layout
    return f"{netlist}.option scale=1e-6\n{SPICE_LIBRARY}\n.control\n{commands}\n.endc\n.end\n"


print(spice_deck(schematic, "ac", trip_point_v=1.5))
```

    * inverter_testbench
    Xdut in out vdd 0 inverter
    VDD vdd 0 3.3
    VIN in 0 0
    CLOAD out 0 1e-14
    .subckt inverter in out vdd gnd
    MN1 out in gnd gnd nch w=0.56 l=0.28
    MP1 out in vdd vdd pch w=1.12 l=0.28
    .ends inverter
    .option scale=1e-6
    .model nch nmos (level=54 version=4.8 toxe=7.5e-09 vth0=0.5)
    .model pch pmos (level=54 version=4.8 toxe=7.5e-09 vth0=-0.6)
    .control
    alter @VIN[dc] = 1.5
    alter @VIN[acmag] = 1
    ac dec 50 1k 100G
    wrdata ac.txt vm(out)
    .endc
    .end



## 4. Simulation before layout

ngspice runs the BSIM4 model cards in batch mode; each analysis writes a small text table.
From the DC sweep we read the trip point (where `out = in`) and the output swing.
The AC sweep, biased at the trip point, gives the small-signal bandwidth.


```python
def run_ngspice(deck: str, analysis: str, label: str) -> np.ndarray:
    (BUILD / f"{label}_{analysis}.cir").write_text(deck)
    run = subprocess.run(
        ["ngspice", "-b", f"{label}_{analysis}.cir"],
        cwd=BUILD,
        capture_output=True,
        text=True,
    )
    if run.returncode != 0:
        raise RuntimeError(run.stdout[-2000:] + run.stderr[-2000:])
    return np.loadtxt(BUILD / f"{analysis}.txt")


def first_crossing(
    time: np.ndarray, signal: np.ndarray, level: float, rising: bool
) -> float:
    """When `signal` first crosses `level` (interpolated between samples)."""
    direction = 1 if rising else -1
    index = np.flatnonzero(
        (direction * (signal[:-1] - level) < 0)
        & (direction * (signal[1:] - level) >= 0)
    )[0]
    fraction = (level - signal[index]) / (signal[index + 1] - signal[index])
    return float(time[index] + fraction * (time[index + 1] - time[index]))


def measure_inverter(
    dut: oxymorph.Circuit, label: str
) -> tuple[dict[str, float], dict[str, np.ndarray]]:
    dc = run_ngspice(spice_deck(dut, "dc"), "dc", label)
    input_v, output_v = dc[:, 0], dc[:, 1]
    trip_point_v = float(np.interp(0.0, (output_v - input_v)[::-1], input_v[::-1]))
    ac = run_ngspice(spice_deck(dut, "ac", trip_point_v), "ac", label)
    frequency, gain = ac[:, 0], ac[:, 1]
    corner_gain = gain[0] / np.sqrt(2)
    if gain.min() >= corner_gain:
        raise ValueError(
            "the AC response never drops 3 dB below its low-frequency gain"
        )
    # interpolate the -3 dB crossing in log-frequency, between AC samples
    log_corner = first_crossing(np.log10(frequency), gain, corner_gain, rising=False)
    tran = run_ngspice(spice_deck(dut, "tran"), "tran", label)
    time, input_wave, output_wave = tran[:, 0], tran[:, 1], tran[:, 3]
    half = SUPPLY_VOLTAGE / 2
    fall_delay = first_crossing(time, output_wave, half, rising=False) - first_crossing(
        time, input_wave, half, rising=True
    )
    rise_delay = first_crossing(time, output_wave, half, rising=True) - first_crossing(
        time, input_wave, half, rising=False
    )
    metrics = {
        "trip_point_v": trip_point_v,
        "swing_v": float(output_v.max() - output_v.min()),
        "bandwidth_mhz": 10**log_corner / 1e6,
        # input crossing VDD/2 to output crossing VDD/2
        "fall_delay_ps": fall_delay * 1e12,
        "rise_delay_ps": rise_delay * 1e12,
    }
    waveforms = {"dc": dc, "ac": ac, "tran": tran}
    return metrics, waveforms


pre_layout, pre_layout_waveforms = measure_inverter(schematic, "pre_layout")
pd.Series(pre_layout, name="pre-layout")
```




    trip_point_v       1.597936
    swing_v            3.300006
    bandwidth_mhz    301.478529
    fall_delay_ps     74.095033
    rise_delay_ps     70.865712
    Name: pre-layout, dtype: float64




```python
def plot_waveforms(waveforms: dict[str, dict[str, np.ndarray]]) -> None:
    figure, (dc_axis, tran_axis, ac_axis) = plt.subplots(1, 3, figsize=(13, 3.6))
    for label, data in waveforms.items():
        dc_axis.plot(data["dc"][:, 0], data["dc"][:, 1], label=label)
        tran_axis.plot(data["tran"][:, 0] * 1e9, data["tran"][:, 3], label=label)
        ac_axis.semilogx(data["ac"][:, 0], 20 * np.log10(data["ac"][:, 1]), label=label)
    tran_axis.plot(data["tran"][:, 0] * 1e9, data["tran"][:, 1], "k:", label="input")
    dc_axis.set(title="DC transfer", xlabel="in (V)", ylabel="out (V)")
    tran_axis.set(
        title="Square-wave response",
        xlabel="time (ns)",
        ylabel="V",
        xlim=(0, 6),
    )
    ac_axis.set(
        title="Small-signal gain at the trip point",
        xlabel="frequency (Hz)",
        ylabel="gain (dB)",
    )
    for axis in (dc_axis, tran_axis, ac_axis):
        axis.grid(alpha=0.3)
        axis.legend()
    figure.tight_layout()


plot_waveforms({"ngspice": pre_layout_waveforms})
assert 0.3 * SUPPLY_VOLTAGE < pre_layout["trip_point_v"] < 0.7 * SUPPLY_VOLTAGE
assert pre_layout["swing_v"] > 0.9 * SUPPLY_VOLTAGE
```



![png](inverter_design_flow_files/inverter_design_flow_9_0.png)



## 5. Layout

The layout follows the tutorial's floorplan, from top to bottom:
a VDD metal-1 rail over an N+ well tap, the PMOS in its n-well, one vertical poly gate shared by both
transistors with the input contact on its left, the NMOS, and a GND rail over a P+ substrate tap.
The two drains are joined by a metal-1 strap on the right: the output.

The transistors come from the PDK with their guard rings and gate contacts turned off.
The taps come from `bulk_tap`, a PDK cell sized from the DRC values it is given.
The spacings below are the design rules (GF180MCU values, as gpdk has none) that set the cell height.


```python
CONTACT_SIZE = 0.22  # CO.1
POLY_ENCLOSURE_OF_CONTACT = 0.07  # CO.3
METAL1_PAD = 0.40  # >= M1.3 minimum area 0.1444 um^2
# >= 2 x 0.43: n-well beyond P+ active (DF.4c) + n-well to N+ active (DF.16)
ACTIVE_GAP_BETWEEN_TRANSISTORS = 1.0
IMPLANT_BEYOND_ACTIVE = 0.23  # how far nch/pch draw N+/P+ beyond active
# bulk_tap: contact/2 + active enclosure + implant enclosure
TAP_IMPLANT_HALF_HEIGHT = 0.34
RAIL_HEIGHT = 0.5
CELL_HALF_WIDTH = 1.2
NWELL_ENCLOSURE_OF_P_ACTIVE = 0.43  # DF.4c


PIN_HALF_SIZE = 0.1  # the 0.2 um pin squares sit inside the metal 1 under each label


def rectangle(
    component: gf.Component,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    layer: LAYER,
) -> None:
    component.add_polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], layer=layer)


@gf.cell
def inverter_layout() -> gf.Component:
    c = gf.Component()
    # transistors, mirrored so their drains face right as in the tutorial
    nmos = c.add_ref(
        nch(l_gate=GATE_LENGTH, w_gate=NMOS_WIDTH, grw=0, gate_con_pos="none")
    ).dmirror_x()
    pmos = c.add_ref(
        pch(l_gate=GATE_LENGTH, w_gate=PMOS_WIDTH, grw=0, gate_con_pos="none")
    ).dmirror_x()
    pmos_bottom = NMOS_WIDTH / 2 + ACTIVE_GAP_BETWEEN_TRANSISTORS
    pmos.dmovey(pmos_bottom + PMOS_WIDTH / 2)
    pmos_top = pmos_bottom + PMOS_WIDTH

    # taps under the rails, implants butting the transistors' implants
    vdd_y = pmos_top + IMPLANT_BEYOND_ACTIVE + TAP_IMPLANT_HALF_HEIGHT
    gnd_y = -NMOS_WIDTH / 2 - IMPLANT_BEYOND_ACTIVE - TAP_IMPLANT_HALF_HEIGHT
    tap_width = 2 * CELL_HALF_WIDTH - 0.4
    c.add_ref(bulk_tap(doping="n", width=tap_width)).dmovey(vdd_y)
    c.add_ref(bulk_tap(doping="p", width=tap_width)).dmovey(gnd_y)
    for y in (vdd_y, gnd_y):
        rectangle(
            c,
            -CELL_HALF_WIDTH,
            y - RAIL_HEIGHT / 2,
            CELL_HALF_WIDTH,
            y + RAIL_HEIGHT / 2,
            LAYER.M1,
        )
    nwell_top = vdd_y + 0.43
    rectangle(
        c,
        -CELL_HALF_WIDTH,
        pmos_bottom - NWELL_ENCLOSURE_OF_P_ACTIVE,
        CELL_HALF_WIDTH,
        nwell_top,
        LAYER.NWELL,
    )

    # sources to the rails (left), drains joined by the output strap (right)
    source_x, drain_x = (
        nmos.ports["Source_0"].dcenter[0],
        nmos.ports["Drain_0"].dcenter[0],
    )
    strap = nmos.ports["Source_0"].dwidth / 2
    rectangle(c, source_x - strap, gnd_y, source_x + strap, 0, LAYER.M1)
    rectangle(c, source_x - strap, pmos.dcenter[1], source_x + strap, vdd_y, LAYER.M1)
    rectangle(c, drain_x - strap, 0, drain_x + strap, pmos.dcenter[1], LAYER.M1)

    # shared poly gate and the input contact on its left
    gate_top_of_nmos = NMOS_WIDTH / 2 + 0.22
    gate_bottom_of_pmos = pmos_bottom - 0.22
    rectangle(
        c,
        -GATE_LENGTH / 2,
        gate_top_of_nmos,
        GATE_LENGTH / 2,
        gate_bottom_of_pmos,
        LAYER.POLY,
    )
    input_y = (NMOS_WIDTH / 2 + pmos_bottom) / 2
    pad = CONTACT_SIZE / 2 + POLY_ENCLOSURE_OF_CONTACT
    input_x = -GATE_LENGTH / 2 - pad
    rectangle(c, input_x - pad, input_y - pad, 0, input_y + pad, LAYER.POLY)
    rectangle(
        c,
        input_x - CONTACT_SIZE / 2,
        input_y - CONTACT_SIZE / 2,
        input_x + CONTACT_SIZE / 2,
        input_y + CONTACT_SIZE / 2,
        LAYER.VIAC,
    )
    # the input pin sits on a metal-1 tab left of the contact
    input_pin_x = -CELL_HALF_WIDTH + METAL1_PAD / 2
    rectangle(
        c,
        input_pin_x - METAL1_PAD / 2,
        input_y - METAL1_PAD / 2,
        input_x + METAL1_PAD / 2,
        input_y + METAL1_PAD / 2,
        LAYER.M1,
    )

    # pins: a labelled M1_PIN square on the metal 1 of each terminal, and a port
    pins = {
        "vdd": (0, vdd_y),
        "gnd": (0, gnd_y),
        "in": (input_pin_x, input_y),
        "out": (drain_x, pmos_bottom - 0.5),
    }
    for name, (x, y) in pins.items():
        rectangle(
            c,
            x - PIN_HALF_SIZE,
            y - PIN_HALF_SIZE,
            x + PIN_HALF_SIZE,
            y + PIN_HALF_SIZE,
            LAYER.M1_PIN,
        )
        c.add_label(name, position=(x, y), layer=LAYER.M1_PIN)
        c.add_port(
            name,
            center=(x, y),
            width=0.2,
            orientation=90,
            layer=LAYER.M1,
            port_type="electrical",
        )
    c.flatten()
    return c


layout = inverter_layout()
gds_path = layout.write_gds(BUILD / "inverter.gds")
layout.plot()
plt.savefig(BUILD / "inverter.png", dpi=200)
print(f"cell size: {layout.dxsize:.2f} um x {layout.dysize:.2f} um")
```

    cell size: 2.50 um x 4.59 um




![png](inverter_design_flow_files/inverter_design_flow_11_1.png)



## 6. Design rule check (DRC)

gpdk has no front-end rule deck, so we write a minimal one with [FabCheck](https://github.com/doplaydo/fabcheck):
width and spacing, contact size and enclosures, poly end cap, implant and n-well enclosures,
with GF180MCU values on gpdk layers.
The `gdsfactory-drc` runner executes it locally; it only checks the GDSFactory+ key, the layout is never uploaded.


```python
from fabcheck import Deck, and_, or_


def minimal_drc_deck() -> Deck:
    deck = Deck("gpdk_inverter_minimal", units="um")
    active = deck.layer(*LAYER.ACTIVE, name="ACTIVE")
    poly = deck.layer(*LAYER.POLY, name="POLY")
    contact = deck.layer(*LAYER.VIAC, name="VIAC")
    metal1 = deck.layer(*LAYER.M1, name="M1")
    n_implant = deck.layer(*LAYER.NPP, name="NPP")
    p_implant = deck.layer(*LAYER.PPP, name="PPP")
    nwell = deck.layer(*LAYER.NWELL, name="NWELL")
    implant = or_(n_implant, p_implant)
    p_active_in_nwell = and_(active, p_implant).interacting(nwell)
    n_tap_in_nwell = and_(active, n_implant).interacting(nwell)
    rules = [  # (GF180MCU rule ID, description, violations)
        ("DF.1a", "Active width >= 0.22", active.min_width(0.22)),
        ("DF.3a", "Active space >= 0.28", active.min_space(0.28)),
        ("PL.1", "Poly width >= 0.18", poly.min_width(0.18)),
        ("PL.3a", "Poly space >= 0.24", poly.min_space(0.24)),
        ("PL.4", "Poly end cap >= 0.22", poly.enclosing_edges(active, 0.22)),
        (
            "CO.1",
            "Contact is 0.22 x 0.22",
            contact.size_check(allowed=((0.22, 0.22),)),
        ),
        ("CO.2a", "Contact space >= 0.25", contact.min_space(0.25)),
        (
            "CO.3",
            "Poly enclosure of contact >= 0.07",
            contact.interacting(poly).min_enclosure(poly, 0.07),
        ),
        (
            "CO.4",
            "Active enclosure of contact >= 0.07",
            contact.interacting(active).min_enclosure(active, 0.07),
        ),
        (
            "CO.6",
            "Metal1 enclosure of contact >= 0.005",
            contact.min_enclosure(metal1, 0.005),
        ),
        ("M1.1", "Metal1 width >= 0.23", metal1.min_width(0.23)),
        ("M1.2a", "Metal1 space >= 0.23", metal1.min_space(0.23)),
        (
            "NP/PP.5",
            "Implant enclosure of active >= 0.16",
            active.min_enclosure(implant, 0.16),
        ),
        (
            "DF.4c",
            "N-well enclosure of P+ active >= 0.43",
            p_active_in_nwell.min_enclosure(nwell, 0.43),
        ),
        (
            "DF.4d",
            "N-well enclosure of N+ tap >= 0.12",
            n_tap_in_nwell.min_enclosure(nwell, 0.12),
        ),
    ]
    for rule_id, description, violations in rules:
        deck.rule(rule_id, f"{description} um", violations=violations)
    return deck


DRC_DECK = BUILD / "minimal_rules.fcd"
DRC_DECK.unlink(missing_ok=True)  # FabCheck never overwrites a deck
minimal_drc_deck().write(DRC_DECK)


def run_drc(gds: Path) -> dict[str, int]:
    """Run the deck on `gds`; return the violation count per rule."""
    report = gds.with_suffix(".lyrdb")
    report.unlink(missing_ok=True)  # the runner never overwrites a report
    settings = Path.home() / ".gdsfactory/gdsfactoryplus.toml"
    api = tomllib.loads(settings.read_text())["tool"]["gdsfactoryplus"]["api"]
    deck_sha256 = hashlib.sha256(DRC_DECK.read_bytes()).hexdigest()
    command = ["gdsfactory-drc", "run", str(gds), "--deck", str(DRC_DECK)]
    command += ["--deck-sha256", deck_sha256, "--output", str(report)]
    result = subprocess.run(
        [*command, "--auth-stdin"],
        input=json.dumps({"api_host": GF_PLUS_API_HOST, "api_key": api["key"]}),
        capture_output=True,
        text=True,
    )
    if result.returncode not in (0, 1):  # 0 clean, 1 violations
        raise RuntimeError(result.stdout + result.stderr)
    items = ElementTree.parse(report).iter("item")
    return dict(Counter(item.findtext("category").strip("'") for item in items))


drc_violations = run_drc(gds_path)
signoff["DRC clean"] = not drc_violations
print("DRC violations:", drc_violations or "none")
```

    DRC violations: none


### What a failing DRC run looks like

Here is the same inverter with two common mistakes: a metal-1 line half the 0.23 um minimum width,
and the output strap stretched to 0.1 um from the VDD rail (the minimum metal-1 spacing is 0.23 um).
DRC names the broken rule for each.


```python
@gf.cell
def inverter_with_drc_errors() -> gf.Component:
    c = gf.Component()
    c.add_ref(inverter_layout())
    drain_x = layout.ports["out"].dcenter[0]
    vdd_y = layout.ports["vdd"].dcenter[1]
    gnd_y = layout.ports["gnd"].dcenter[1]
    # metal-1 line 0.115 um wide, below the GND rail (rule M1.1)
    rectangle(
        c,
        -CELL_HALF_WIDTH,
        gnd_y - 1,
        CELL_HALF_WIDTH,
        gnd_y - 0.885,
        LAYER.M1,
    )
    # output strap ending 0.1 um below the VDD rail (rule M1.2a)
    vdd_rail_bottom = vdd_y - RAIL_HEIGHT / 2
    rectangle(c, drain_x - 0.15, 1.0, drain_x + 0.15, vdd_rail_bottom - 0.1, LAYER.M1)
    return c


broken_drc_layout = inverter_with_drc_errors()
broken_drc_violations = run_drc(
    broken_drc_layout.write_gds(BUILD / "inverter_drc_errors.gds")
)
# if these are not caught, the clean result above means nothing
assert {"M1.1", "M1.2a"} <= broken_drc_violations.keys(), broken_drc_violations
display(pd.Series(broken_drc_violations, name="violations").rename_axis("rule"))
```


    rule
    M1.1     1
    M1.2a    1
    Name: violations, dtype: int64


## 7. Layout versus schematic (LVS)

gflvs extracts the transistors and nets from the layout and compares them with the oxymorph schematic.
The rules are the PDK's defaults, `gpdk.lvs.rules.DEFAULT_LVS_CONFIG`, which cover its photonic and pad cells and
`nch`/`pch`. A device template says which layer shapes form a transistor and its drain, source, gate and bulk
(the transistors use gflvs's `mosfet` base template, which measures W, L and the finger count on the terminals);
the connectivity says which layers touch electrically.
An NMOS sits outside the n-well (N+ drain and source, P+ bulk tap), a PMOS inside it (P+ drain and source, N+ tap);
a "reach" region around the gate ties the tap, which sits under the rail, to its transistor.
Drain and source are interchangeable, so the mirrored transistors still match.


```python
import gflvs

from gpdk.lvs.rules import DEFAULT_LVS_CONFIG


def run_inverter_lvs(reference: oxymorph.Circuit, layout_component: gf.Component):
    library = gflvs.layout_component_to_gdstk_library(layout_component, BUILD)
    return gflvs.run_lvs(reference, library, DEFAULT_LVS_CONFIG)


lvs_clean, extracted_netlist, layout_to_netlist, lvs_report = run_inverter_lvs(
    schematic, layout
)
signoff["LVS clean"] = lvs_clean
print("LVS:", "the netlists match" if lvs_clean else "MISMATCH")
print(
    pd.Series([item.category for item in lvs_report.items], dtype=str)
    .value_counts()
    .to_string()
)
```

    LVS: the netlists match
    Series([], )



```python
devices = [
    reference
    for device in layout_to_netlist.devices
    for reference in device.device_references
]
lvs_summary = pd.DataFrame(
    {
        "layout": [
            len(layout_to_netlist.nets),
            sum(d.class_name == PMOS_MODEL for d in devices),
            sum(d.class_name == NMOS_MODEL for d in devices),
        ],
        "schematic": [4, 1, 1],
    },
    index=["nets", "pmos", "nmos"],
)  # the same summary as the tutorial's "Net-list summary"
assert all(any(t.name == "Bulk" for t in device.terminals) for device in devices), (
    "a transistor has no bulk tap"
)
lvs_summary
```




<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>layout</th>
      <th>schematic</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>nets</th>
      <td>4</td>
      <td>4</td>
    </tr>
    <tr>
      <th>pmos</th>
      <td>1</td>
      <td>1</td>
    </tr>
    <tr>
      <th>nmos</th>
      <td>1</td>
      <td>1</td>
    </tr>
  </tbody>
</table>
</div>



### What a failing LVS run looks like

Two classic mistakes: a metal-1 bridge that shorts the output to VDD,
and a schematic whose NMOS is twice as wide as the one drawn.
gflvs names each problem; the tables list the errors.


```python
from gflvs.gflvs_schema import LvsErrorSeverity


def lvs_errors(report) -> pd.DataFrame:
    errors = [
        item
        for item in report.items
        if item.severity == LvsErrorSeverity.LVS_ERROR_SEVERITY_ERROR
    ]
    return pd.DataFrame(
        {
            "category": [error.category for error in errors],
            "message": [error.comment for error in errors],
        }
    )


@gf.cell
def inverter_with_short() -> gf.Component:
    c = gf.Component()
    c.add_ref(inverter_layout())
    drain_x = layout.ports["out"].dcenter[0]
    vdd_y = layout.ports["vdd"].dcenter[1]
    # the output strap runs on into the VDD rail
    rectangle(c, drain_x - 0.15, 1.0, drain_x + 0.15, vdd_y, LAYER.M1)
    c.add_ports(layout.ports)
    c.flatten()
    return c


shorted_layout = inverter_with_short()
shorted_clean, *_, shorted_report = run_inverter_lvs(schematic, shorted_layout)
print("output shorted to VDD:")
print(lvs_errors(shorted_report).to_string(index=False))

wrong_size_clean, *_, wrong_size_report = run_inverter_lvs(
    inverter_schematic(nmos_width=2 * NMOS_WIDTH), layout
)
print("schematic NMOS twice as wide as the layout:")
print(lvs_errors(wrong_size_report).to_string(index=False))
assert not shorted_clean and not wrong_size_clean
```

    output shorted to VDD:
                  category                                         message
    LVS/net_count_mismatch net:electrical: 4 in the reference, 3 in layout
    schematic NMOS twice as wide as the layout:
                  category                                                                message
    LVS/parameter_mismatch inverter_layout/nch_0<nch>: w is 1.12 in the reference, 0.56 in layout


## 8. Parasitic extraction (PEX)

gfpex computes the resistance of every wire and contact and the capacitance
of every net, to the substrate and between nets, from the PDK's process
stack (`DEFAULT_PEX_RULES_CONFIG`). It reads the record gflvs wrote as is:
LVS's cross-reference names everything after the schematic, and the pins
are the labelled `M1_PIN` squares LVS read from the layout. gfpex does not read the pin layers yet
([gf-pex#140](https://github.com/doplaydo/gf-pex/issues/140)): a pin layer only marks where a port sits on
its metal and has no resistance of its own, so `pins_on_their_metal` hands gfpex the same record with
each pin square on its metal 1.



```python
import gfpex

from gpdk.pex.rules import DEFAULT_PEX_RULES_CONFIG


# TODO(gf-pex#140): gfpex 0.5.0 never reads LayerInfo.pin_gds_pair, so it drops pins drawn on a pin layer.
# A pin layer only marks where a port sits on its metal and has no resistance of its own, so until gfpex
# reads it, the record PEX reads carries each pin shape on its metal and leaves the pin squares out of the
# nets (the metal under them already covers them).
def pins_on_their_metal(layout_to_netlist, technology):
    """A copy of `layout_to_netlist` with every pin-layer shape moved to its drawing layer."""
    drawing_layer_of_pin_layer = {
        (layer.pin_gds_pair.layer, layer.pin_gds_pair.datatype): layer.drawing_gds_pair
        for layer in technology.layers
        if layer.HasField("pin_gds_pair")
    }

    def is_on_pin_layer(shape) -> bool:
        return (
            shape.HasField("polygon")
            and (
                shape.polygon.layer.layer,
                shape.polygon.layer.datatype,
            )
            in drawing_layer_of_pin_layer
        )

    record = type(layout_to_netlist)()
    record.CopyFrom(layout_to_netlist)
    for device in record.devices:
        for terminal in device.terminals:
            for shape in terminal.shapes:
                if is_on_pin_layer(shape):
                    pin_layer = (
                        shape.polygon.layer.layer,
                        shape.polygon.layer.datatype,
                    )
                    shape.polygon.layer.CopyFrom(drawing_layer_of_pin_layer[pin_layer])
    for net in record.nets:
        shapes_off_pin_layers = [
            shape for shape in net.connected_shapes if not is_on_pin_layer(shape)
        ]
        del net.connected_shapes[:]
        net.connected_shapes.extend(shapes_off_pin_layers)
    return record
```

Extraction, then back-annotation: every transistor terminal becomes a node of the extracted RC network,
and the result is a SPICE subcircuit with the same pins as the schematic.


```python
extracted_inverter, pex_report = gfpex.ParasiticExtractor().extract(
    schematic,
    pins_on_their_metal(layout_to_netlist, DEFAULT_PEX_RULES_CONFIG),
    DEFAULT_PEX_RULES_CONFIG,
    gfpex.PexConfig(
        mode=gfpex.PexExtractionMode.R_C_CC,
    ),
)
post_layout_spice = oxymorph.write_spice(extracted_inverter)
(BUILD / "inverter_post_layout.spice").write_text(post_layout_spice)
elements = {
    line.split()[0][0].upper()
    for line in post_layout_spice.splitlines()
    if line and line[0].isalpha()
}
signoff["PEX done"] = {"R", "C"} <= elements
print("\n".join(post_layout_spice.splitlines()[:12]), "\n...")
display(pex_report.resistance_table.round(2))
display(
    pex_report.capacitance_table.groupby("net")["capacitance_ff"]
    .sum()
    .round(3)
    .to_frame("total capacitance (fF)")
)
```

    * inverter
    .subckt inverter in out vdd gnd
    MN1 N1/drain N1/gate N1/source N1/bulk nch w=0.56 l=0.28
    MP1 P1/drain N1/gate P1/source P1/bulk pch w=1.12 l=0.28
    Rgnd_0 gnd N1/bulk 1.3349205735758833
    Rgnd_1 gnd N1/source 6.694392061508134
    Rgnd_2 N1/bulk N1/source 337.6774794723316
    Rin_0 in N1/gate 6.00527325066132
    Rout_0 out N1/drain 6.4529431044170344
    Rout_1 out P1/drain 2.79138447963241
    Rout_2 N1/drain P1/drain 12056.356706215327
    Rvdd_0 vdd P1/bulk 1.596013247772566
    ...



<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>net</th>
      <th>source</th>
      <th>sink</th>
      <th>resistance_ohm</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>0</th>
      <td>gnd</td>
      <td>gnd</td>
      <td>N1/bulk</td>
      <td>1.33</td>
    </tr>
    <tr>
      <th>1</th>
      <td>gnd</td>
      <td>gnd</td>
      <td>N1/source</td>
      <td>6.56</td>
    </tr>
    <tr>
      <th>2</th>
      <td>gnd</td>
      <td>N1/bulk</td>
      <td>N1/source</td>
      <td>7.84</td>
    </tr>
    <tr>
      <th>3</th>
      <td>in</td>
      <td>in</td>
      <td>N1/gate</td>
      <td>6.01</td>
    </tr>
    <tr>
      <th>4</th>
      <td>out</td>
      <td>out</td>
      <td>N1/drain</td>
      <td>6.45</td>
    </tr>
    <tr>
      <th>5</th>
      <td>out</td>
      <td>out</td>
      <td>P1/drain</td>
      <td>2.79</td>
    </tr>
    <tr>
      <th>6</th>
      <td>out</td>
      <td>N1/drain</td>
      <td>P1/drain</td>
      <td>9.24</td>
    </tr>
    <tr>
      <th>7</th>
      <td>vdd</td>
      <td>vdd</td>
      <td>P1/bulk</td>
      <td>1.59</td>
    </tr>
    <tr>
      <th>8</th>
      <td>vdd</td>
      <td>vdd</td>
      <td>P1/source</td>
      <td>2.83</td>
    </tr>
    <tr>
      <th>9</th>
      <td>vdd</td>
      <td>P1/bulk</td>
      <td>P1/source</td>
      <td>4.41</td>
    </tr>
  </tbody>
</table>
</div>



<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>total capacitance (fF)</th>
    </tr>
    <tr>
      <th>net</th>
      <th></th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>gnd</th>
      <td>0.336</td>
    </tr>
    <tr>
      <th>in</th>
      <td>0.153</td>
    </tr>
    <tr>
      <th>out</th>
      <td>0.243</td>
    </tr>
    <tr>
      <th>vdd</th>
      <td>0.147</td>
    </tr>
  </tbody>
</table>
</div>


## 9. Simulation after layout

The extracted inverter drops into the same testbench as the schematic one.
We compare trip point, output swing and bandwidth; each must stay within 10% of the pre-layout value.


```python
post_layout, post_layout_waveforms = measure_inverter(extracted_inverter, "post_layout")
comparison = pd.DataFrame({"pre-layout": pre_layout, "post-layout": post_layout})
comparison["change (%)"] = 100 * (
    comparison["post-layout"] / comparison["pre-layout"] - 1
)
gated = ["trip_point_v", "swing_v", "bandwidth_mhz"]
signoff["post-layout within 10%"] = bool(
    (comparison.loc[gated, "change (%)"].abs() <= 10).all()
)
plot_waveforms(
    {"pre-layout": pre_layout_waveforms, "post-layout": post_layout_waveforms}
)
comparison.round(3)
```




<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>pre-layout</th>
      <th>post-layout</th>
      <th>change (%)</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>trip_point_v</th>
      <td>1.598</td>
      <td>1.598</td>
      <td>0.012</td>
    </tr>
    <tr>
      <th>swing_v</th>
      <td>3.300</td>
      <td>3.300</td>
      <td>-0.000</td>
    </tr>
    <tr>
      <th>bandwidth_mhz</th>
      <td>301.479</td>
      <td>291.868</td>
      <td>-3.188</td>
    </tr>
    <tr>
      <th>fall_delay_ps</th>
      <td>74.095</td>
      <td>76.078</td>
      <td>2.677</td>
    </tr>
    <tr>
      <th>rise_delay_ps</th>
      <td>70.866</td>
      <td>72.555</td>
      <td>2.384</td>
    </tr>
  </tbody>
</table>
</div>





![png](inverter_design_flow_files/inverter_design_flow_26_1.png)



## 10. Sign-off summary


```python
summary = pd.Series(signoff, name="result").map({True: "PASS", False: "FAIL"})
display(summary.to_frame())
assert all(signoff.values()), signoff
```


<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>result</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>DRC clean</th>
      <td>PASS</td>
    </tr>
    <tr>
      <th>LVS clean</th>
      <td>PASS</td>
    </tr>
    <tr>
      <th>PEX done</th>
      <td>PASS</td>
    </tr>
    <tr>
      <th>post-layout within 10%</th>
      <td>PASS</td>
    </tr>
  </tbody>
</table>
</div>
