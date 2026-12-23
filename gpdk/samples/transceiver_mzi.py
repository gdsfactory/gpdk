from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import gdsfactory as gf
from gdsfactory.gpdk import LAYER
from gdsfactory.typings import LayerSpec

from gpdk import cross_section
from gpdk.cells import (
    bend_euler,
    mmi1x2,
    mmi2x2,
    straight,
    taper,
)
from gpdk.cells.detectors import ge_detector_straight_si_contacts
from gpdk.cells.filters import dbr_tapered
from gpdk.cells.grating_couplers import (
    grating_coupler_array,
    grating_coupler_elliptical,
)
from gpdk.cells.mmis import mmi2x2_with_sbend
from gpdk.cells.mzis import mzi as _mzi
from gpdk.cells.pads import bump_pad_grid
from gpdk.samples._placement import (
    Tf,
    auto_taper,
    backbone_x,
    comp_box,
    finish_steps,
    inst_box,
    place_apart,
    set_transform,
    straights_length,
    transform,
    union,
)

if TYPE_CHECKING:
    from gdsfactory.routing.route_bundle import Route

# gdsfactory 9 took the bend radius of every bend, router and MZI arm from
# ``cross_section.strip(radius=50)``. A gdsfactory 10 cross-section has no radius
# (``radius=`` is dropped), bends default to 10 um and routers choose their own, so the
# radius is passed explicitly: to ``bend_euler`` and ``route_bundle`` here, and to the
# MZI cells below, which are the gdsfactory 10 core ``mzi*`` cells re-built through
# ``mzi(bend=...)`` because the GPDK wrappers have no ``bend`` or ``radius`` argument.
BEND_RADIUS = 50.0


def _bend() -> partial[gf.Component]:
    return partial(bend_euler, radius=BEND_RADIUS)


@gf.cell
def mzi1x2_2x2_r50(
    delta_length: float = 10.0,
    length_y: float = 2.0,
    length_x: float = 0.1,
    cross_section: gf.typings.CrossSectionSpec = "strip",
) -> gf.Component:
    """``mzi1x2_2x2`` with radius-50 bends (the core cell's body, with ``bend=``)."""
    c = gf.Component()
    mzi = c << _mzi(
        delta_length=delta_length,
        length_y=length_y,
        length_x=length_x,
        combiner="mmi2x2",
        port_e1_combiner="o3",
        port_e0_combiner="o4",
        cross_section=cross_section,
        bend=_bend(),
    )
    c.add_ports(mzi.ports)
    return c


@gf.cell
def mzi2x2_2x2_r50(
    delta_length: float = 10.0,
    length_y: float = 2.0,
    cross_section: gf.typings.CrossSectionSpec = "strip",
) -> gf.Component:
    """``mzi2x2_2x2`` with radius-50 bends (the core cell's body, with ``bend=``)."""
    c = gf.Component()
    mzi = c << _mzi(
        delta_length=delta_length,
        length_y=length_y,
        length_x=-1.0,
        splitter="mmi2x2",
        combiner="mmi2x2",
        with_splitter=True,
        port_e1_splitter="o3",
        port_e0_splitter="o4",
        port_e1_combiner="o3",
        port_e0_combiner="o4",
        cross_section=cross_section,
        bend=_bend(),
    )
    c.add_ports(mzi.ports)
    return c


@gf.cell
def mzi2x2_2x2_phase_shifter_r50(
    delta_length: float = 10.0,
    length_y: float = 2.0,
    length_x: float = 200.0,
    cross_section: gf.typings.CrossSectionSpec = "strip",
) -> gf.Component:
    """``mzi2x2_2x2_phase_shifter`` with radius-50 bends (the core cell's body, with ``bend=``).

    The core cell also records eight named pins; they are metadata, not shapes, and the
    samples do not read them, so they are not copied.
    """
    c = gf.Component()
    mzi = c << _mzi(
        delta_length=delta_length,
        length_y=length_y,
        length_x=length_x,
        splitter="mmi2x2",
        combiner="mmi2x2",
        port_e1_splitter="o3",
        port_e0_splitter="o4",
        port_e1_combiner="o3",
        port_e0_combiner="o4",
        straight_x_top="straight_heater_metal",
        cross_section=cross_section,
        bend=_bend(),
    )
    c.add_ports(mzi.ports)
    return c


@gf.cell
def mzm_r50(
    delta_length: float = 10.0,
    length_y: float = 2.0,
    length_x: float = 200.0,
    cross_section: gf.typings.CrossSectionSpec = "strip",
) -> gf.Component:
    """``mzm`` with radius-50 bends (the core cell's body, with ``bend=``)."""
    c = gf.Component()
    mzi = c << _mzi(
        delta_length=delta_length,
        length_y=length_y,
        length_x=length_x,
        straight_x_top="straight_pin",
        straight_x_bot="straight_pin",
        cross_section=cross_section,
        bend=_bend(),
    )
    c.add_ports(mzi.ports)
    return c


@gf.cell
def flat_det() -> gf.Component:
    c = gf.Component()
    det = c << ge_detector_straight_si_contacts()
    c.add_ports(ports=det.ports)
    c.flatten()
    return c


@gf.cell
def det_two_ports() -> gf.Component:
    c = gf.Component()
    det1 = c << flat_det()
    det2 = c << flat_det()
    det1.name = "DET_1"
    det2.name = "DET_2"
    det1.movey(-15)
    det2.movey(15)
    # gdsfactory 9 called ``c.auto_rename_ports()`` here; ``Component.auto_rename_ports``
    # is gone. The two optical ports face west, so the clockwise naming is bottom to top
    # (same result as ``gf.port.auto_rename_ports`` in gdsfactory 10).
    c.add_port(port=det1.ports["o1"], name="o1")
    c.add_port(port=det2.ports["o1"], name="o2")
    c.add_port(port=det1.ports["bot"], name="bot_1")
    c.add_port(port=det2.ports["bot"], name="bot_2")
    c.add_port(port=det1.ports["top"], name="top_1")
    c.add_port(port=det2.ports["top"], name="top_2")

    return c


@gf.cell
def transceiver_mzi(fill: bool = False, pads: bool = True) -> gf.Component:
    """Transceiver with MZM modulators and an MZI wavelength filter bank.

    ``fill=True`` (the gdsfactory 9 default) added M3 octagon fill with
    ``kfactory.utils.fill_tiled``, which gdsfactory 10 does not have; it raises
    ``NotImplementedError`` until the replacement is decided (open question Q15).
    ``pads`` (new; in gdsfactory 9 they were part of ``fill``) adds the bump pads and
    the electrical routing.
    """
    # What the gdsfactory 9 fill did, for whoever replaces it: after the layout was built,
    # ``kf.utils.fill_tiled`` filled the whole bounding box with ``octagon(layer=LAYER.M3,
    # side_length=30)`` on a 250 um grid (row_step (250, 0), col_step (0, 250)), in tiles
    # of 1000 x 1000 um with a 50 um border, keeping 100 um clear of M1 and M2 and 10 um
    # clear of WG.
    if fill:
        raise NotImplementedError(
            "M3 fill used kfactory.utils.fill_tiled, which has no gdsfactory 10 "
            "equivalent yet (docs/adr/0002-gdsfactory-10.md, Q15)"
        )
    c = gf.Component()

    # gdsfactory 10 cross-sections have no bend radius: ``BEND_RADIUS`` is passed to the
    # bends and routers below.
    xs = cross_section.strip()
    bend = bend_euler(cross_section=xs, radius=BEND_RADIUS)
    br = abs(bend.ports["o1"].dx - bend.ports["o2"].dx)

    def route_bundle(
        ports1: list[gf.Port],
        ports2: list[gf.Port],
        steps: list[dict[str, float]] | None = None,
        bboxes: list[tuple[float, float, float, float]] | None = None,
        end_straight_length: float = 0,
        start_straight_length: float = 0,
        separation: float = 9,
        sort_ports: bool = False,
    ) -> list[Route]:
        start = [auto_taper(c, p, xs, taper) for p in ports1]
        end = [auto_taper(c, p, xs, taper) for p in ports2]
        return gf.routing.route_bundle(
            c,
            start,
            end,
            straight=straight,
            bboxes=bboxes or (),
            separation=separation,
            end_straight_length=end_straight_length,
            start_straight_length=start_straight_length,
            sort_ports=sort_ports,
            steps=(
                finish_steps(steps, end[0], end_straight_length, BEND_RADIUS)
                if len(end) == 1
                else steps
            ),
            radius=BEND_RADIUS,
            cross_section=xs,
        )

    def route_elec(
        ports1: list[gf.Port],
        ports2: list[gf.Port],
        steps: list[dict[str, float]] | None = None,
        bboxes: list[tuple[float, float, float, float]] | None = None,
        end_straight_length: float = 0,
        start_straight_length: float = 0,
        separation: float = 9,
        sort_ports: bool = False,
        start_angles: int | list[int] | None = None,
        end_angles: int | list[int] | None = None,
        layer: LayerSpec = LAYER.M3,
    ) -> list[Route]:
        # gdsfactory 10 electrical routes are mitered wires: there is no bend radius
        # (``radius=13/20/30`` of gdsfactory 9) and no ``allow_width_mismatch``.
        bboxes = bboxes or []
        if layer == LAYER.M1:
            return gf.routing.route_bundle_electrical(
                c,
                ports1,
                ports2,
                bboxes=bboxes,
                separation=separation,
                end_straight_length=end_straight_length,
                start_straight_length=start_straight_length,
                sort_ports=sort_ports,
                steps=steps,
                end_angles=end_angles,
                start_angles=start_angles,
                auto_taper=False,
                cross_section=cross_section.metal1(layer=LAYER.M1),
            )
        elif layer == LAYER.M2:
            return gf.routing.route_bundle_electrical(
                c,
                ports1,
                ports2,
                bboxes=bboxes,
                separation=separation,
                end_straight_length=end_straight_length,
                start_straight_length=start_straight_length,
                sort_ports=sort_ports,
                steps=steps,
                end_angles=end_angles,
                start_angles=start_angles,
                auto_taper=False,
                cross_section=cross_section.metal2(layer=LAYER.M2),
            )
        else:
            return gf.routing.route_bundle_electrical(
                c,
                ports1,
                ports2,
                bboxes=bboxes,
                separation=separation,
                end_straight_length=end_straight_length,
                start_straight_length=start_straight_length,
                sort_ports=sort_ports,
                steps=steps,
                end_angles=end_angles,
                start_angles=start_angles,
                auto_taper=False,
                cross_section=cross_section.metal3(layer=LAYER.M3),
            )

    eams: list[gf.Instance] = []
    srcs: list[gf.Instance] = []
    mzm_pins: list[gf.Instance] = []
    src_det_pins: list[gf.Instance] = []
    mzm_det_pins: list[gf.Instance] = []
    br_det_pins: list[gf.Instance] = []
    ps_te_pins: list[gf.Instance] = []
    ps_tm_pins: list[gf.Instance] = []
    d_pd_pins: list[gf.Instance] = []
    m_pd_pins: list[gf.Instance] = []
    ecc_mpd_pins: list[gf.Instance] = []
    lb_mpd_pins: list[gf.Instance] = []
    mpd_fine_pins: list[gf.Instance] = []

    amzi_pos = [(-400, -100), (350, 100), (-400, 400), (350, 600)]

    for i in range(4):
        mzm = c << mzm_r50(cross_section=xs, length_x=0.5e3)
        mzm.name = f"MZM_{i}"
        transform(mzm, Tf(rot=2, mirrx=True, x=4500, y=-1600 + i * 930))
        eams.append(mzm)
        mzm_pins.append([p for p in mzm.ports if p.port_type == "electrical"])
        src = c << grating_coupler_elliptical()
        src.name = f"SRC_{i}"
        src.move((2400, -2000 + i * 920))
        srcs.append(src)
        arc = c << bend_euler(cross_section=xs, angle=180, radius=BEND_RADIUS)
        arc.connect("o2", src, "o1")
        src_tap = c << mmi2x2()
        src_tap.name = f"SRC_TAP_{i}"
        src_tap.connect("o1", arc, "o1")
        src_det = c << flat_det()
        src_det.name = f"SRC_DET_{i}"
        trl_bb = inst_box(src)
        transform(src_det, Tf(rot=2, x=trl_bb.right - 300, y=trl_bb.bottom - 10))
        src_det_pins.append([src_det.ports["bot"], src_det.ports["top"]])

        route_bundle(
            [src_tap.ports["o4"]], [src_det.ports["o1"]], start_straight_length=20
        )
        mzm_tap = c << mmi2x2(cross_section=xs)
        mzm_tap.name = f"MZM_TAP_{i}"
        mzm_tap.move(
            (mzm_tap.ports["o1"].dx, mzm_tap.ports["o4"].dy),
            (src_tap.ports["o1"].dx, mzm.ports["o1"].dy),
        )
        route_bundle(
            ports1=[mzm.ports["o2"], mzm.ports["o1"]],
            ports2=[mzm_tap.ports["o4"], src_tap.ports["o3"]],
            bboxes=[tuple(inst_box(mzm))],
        )
        mzm_det = c << flat_det()
        mzm_det.name = f"MZM_DET_{i}"
        transform(mzm_det, Tf(rot=2, x=mzm_tap.dx - 370, y=mzm_tap.dy - 210))
        mzm_det_pins.append([mzm_det.ports["bot"], mzm_det.ports["top"]])
        route_bundle(
            [mzm_tap.ports["o1"]],
            [mzm_det.ports["o1"]],
        )

        mzi_1 = c << mzi1x2_2x2_r50(delta_length=60, length_y=40, cross_section=xs)
        mzi_1.name = f"MZI1_{i}"
        x, y = amzi_pos[i]
        transform(mzi_1, Tf(rot=2, mirrx=True, x=-4000 + x, y=-2000 + y))

        route_bundle(
            [mzm_tap.ports["o2"]],
            [mzi_1.ports["o1"]],
            steps=[
                {"x": 785 - i * 18, "dy": -150},
                {"y": -2420 + i * 18},
                {"x": -3550 + i * 18},
                {"dy": 10},
            ],
            end_straight_length=i * 9,
        )

        tap1 = c << mmi2x2_with_sbend()
        tap1.name = f"TAP1_{i}"
        tap1.move((-4500, -1100 - i * 34))

        route_bundle(
            [mzi_1.ports["o2"]],
            [tap1.ports["o2"]],
            steps=[{"x": -5400 + i * 36, "dy": 68.25}, {"dy": 60}],
        )
        br_det = c << flat_det()
        br_det.name = f"BR_DET_{i}"
        br_det.move((1100, -1400 + i * 930))
        br_det_pins.append([br_det.ports["bot"], br_det.ports["top"]])

        amzi_bb = inst_box(mzi_1)
        if not i % 2:
            route_bundle(
                [tap1.ports["o1"]],
                [br_det.ports["o1"]],
                steps=[
                    {"x": -5386 + i * 36, "dy": -br},
                    {"y": amzi_bb.top + 20},
                    {"x": amzi_bb.right + 10},
                    {"y": amzi_bb.center_y + 30},
                    # {"x": amzi_bb.right + 20},
                    {"x": -3541 + i * 18},
                    {"y": -2411 + i * 18},
                    {"x": 776 - i * 18},
                    {"dy": 10},
                ],
            )
        else:
            route_bundle(
                [tap1.ports["o1"]],
                [br_det.ports["o1"]],
                steps=[
                    {"x": -5386 + i * 36, "dy": -br},
                    {"y": amzi_bb.center_y + 30},
                    {"x": amzi_bb.left - 10},
                    {"y": amzi_bb.top + 10},
                    # {"x": amzi_bb.right + 20},
                    {"x": -3541 + i * 18},
                    {"y": -2411 + i * 18},
                    {"x": 776 - i * 18},
                    {"dy": 10},
                ],
            )

        tx_gca = c << grating_coupler_array(n=2)
        tx_gca.name = f"TX_GCA_{i}"
        transform(tx_gca, Tf(1, True, x=-4500, y=-750 + i * 200))
        rx_gca = c << grating_coupler_array(n=2)
        rx_gca.name = f"RX_GCA_{i}"
        transform(rx_gca, Tf(1, True, x=-4500, y=650 - i * 200))

        route_bundle(
            [tap1.ports["o4"]],
            [tx_gca.ports["o1"]],
            steps=[{"dx": br + 9 + i * 27, "dy": br}, {"dy": 20}],
        )

        dbr_te = c << dbr_tapered()
        dbr_te.name = f"DBR_TE_{i}"
        dbr_tm = c << dbr_tapered()
        dbr_tm.name = f"DBR_TM_{i}"
        transform(dbr_tm, Tf(mirrx=True))  # Mirror about x-axis (DTrans.M0)
        soa_te_bbox = inst_box(dbr_te)
        soa_tm_bbox = inst_box(dbr_tm)

        dbr_te.move((150 - soa_te_bbox.left, 1225 - i * 1050 - soa_te_bbox.bottom))
        dbr_tm.move((150 - soa_tm_bbox.left, 925 - i * 1050 - soa_tm_bbox.bottom))
        ps_te = c << mzi2x2_2x2_phase_shifter_r50(cross_section=xs)
        ps_te.name = f"PS_TE_{i}"
        ps_te.move((-2430, dbr_te.ports["o1"].dy - ps_te.ports["o4"].dy))
        ps_tm = c << mzi2x2_2x2_phase_shifter_r50(cross_section=xs)
        ps_tm.name = f"PS_TM_{i}"
        ps_tm.move((-2430, dbr_tm.ports["o1"].dy - ps_tm.ports["o3"].dy))
        ps_te_pins.append([p for p in ps_te.ports if p.port_type == "electrical"])
        ps_tm_pins.append([p for p in ps_tm.ports if p.port_type == "electrical"])

        route_bundle(
            [ps_te.ports["o4"], ps_tm.ports["o3"]],
            [dbr_te.ports["o1"], dbr_tm.ports["o1"]],
            separation=7,
        )

        dpd1 = c << flat_det()
        dpd2 = c << flat_det()
        dpd1.name = f"DET_TE_{i}"
        dpd2.name = f"DET_TM_{i}"
        transform(dpd1, Tf(rot=1, mirrx=True, x=dbr_te.dx - 585 + i * 600, y=2500))
        transform(dpd2, Tf(rot=1, mirrx=True, x=dbr_tm.dx - 555 + i * 600, y=2500))
        dpd_te_route, dpd_tm_route = route_bundle(
            [dbr_te.ports["o2"], dbr_tm.ports["o2"]],
            [dpd1.ports["o1"], dpd2.ports["o1"]],
            separation=7,
            steps=[
                {"dx": br + 33.75 + i * 45, "dy": br + 3.75},
                {"y": 1691},
            ],
            end_straight_length=54 if i in [0, 3] else 0,
        )

        mpd_det = c << det_two_ports()
        mpd_det.name = f"RXSW_MPD_{i}"
        x = dbr_te.dx
        if i < 3:
            transform(mpd_det, Tf(rot=1, x=x - 640 - (3 - i) * 175, y=2500))
        else:
            transform(mpd_det, Tf(rot=1, mirrx=True, x=dbr_te.dx + 1500, y=2500))
        mpd_bb = inst_box(mpd_det)
        d_pd_pins.append([dpd1.ports["bot"], dpd1.ports["top"]])
        d_pd_pins.append([dpd2.ports["bot"], dpd2.ports["top"]])
        m_pd_pins.append(
            [
                mpd_det.ports["bot_1"],
                mpd_det.ports["top_1"],
                mpd_det.ports["bot_2"],
                mpd_det.ports["top_2"],
            ]
        )

        steps_te: list[dict[str, float]] = [
            {"x": x + br + 54 + i * 45, "dy": 150},
        ]
        match i:
            case 3:
                steps_te.extend(
                    [
                        {"y": 2395.5},
                        {"x": x + 800},
                        {"y": 2552},
                        {"x": mpd_det.dx + 100},
                    ]
                )
            case 2:
                steps_te.extend(
                    [
                        {"y": 2597},
                        {"x": x - 656},
                        {"y": mpd_bb.bottom - 9},
                    ]
                )
            case 1:
                steps_te.extend(
                    [
                        {"y": 2413.5},
                        {"x": x - 200},
                        {"y": 2570},
                        {"x": x - 629},
                        {"y": mpd_bb.bottom - 36},
                    ]
                )
            case 0:
                steps_te = []
        steps_tm: list[dict[str, float]] = [
            {"x": dbr_tm.dx + br + 81.5 + i * 45, "dy": br},
        ]
        match i:
            case 3:
                steps_tm.extend([{"y": 2359.5}, {"dx": br}])
            case 2:
                steps_tm.extend(
                    [
                        {"y": 2413.5},
                        {"x": x + 782},
                        {"y": 2606},
                        {"x": x - 665},
                        {"y": mpd_bb.bottom},
                    ]
                )
            case 1:
                steps_tm.extend(
                    [
                        {"y": 2579},
                        {"x": x - 638},
                        {"y": mpd_bb.bottom - 27},
                    ]
                )
            case 0:
                steps_tm.extend(
                    [
                        {"y": 2395.5},
                        {"x": x - 218},
                        {"y": 2552},
                        {"x": x - 611},
                        {"y": mpd_bb.bottom - 54},
                    ]
                )

        route_bundle(
            [ps_te.ports["o3"]],
            [mpd_det.ports["o2"]],
            steps=steps_te,
        )
        route_bundle(
            [ps_tm.ports["o4"]],
            [mpd_det.ports["o1"]],
            steps=steps_tm,
        )

        route_diff = (
            abs(ps_tm.ports["o1"].dy - rx_gca.ports["o0"].dy)
            - abs(ps_te.ports["o2"].dy - rx_gca.ports["o1"].dy)
            + straights_length(dpd_tm_route)
            - straights_length(dpd_te_route)
            + 20
        )
        rd2 = route_diff / 2
        steps_tm = [
            {"dx": -br - 10, "dy": br},
            {"dy": br},
            {"dx": 2 * br - min(rd2, 0)},
            {"dy": 2 * br},
            {"dx": -2 * br - 10 + min(rd2, 0)},
            {"dy": -4 * br},
            {"dx": -10},
        ]
        steps_te = [
            {"dx": -br - 30, "dy": -br},
            {"dy": -3 * br},
            {"dx": -2 * br - max(rd2, 0) - 10},
            {"dy": 2 * br},
            {"dx": 2 * br + max(rd2, 0)},
            {"dy": 2 * br},
            {"dx": -10},
        ]
        # steps_tm = []
        dtm = 9 if i == 0 else 1000
        dte = 0 if i == 0 else 1009
        route_tm = route_bundle(
            [ps_tm.ports["o2"]],
            [rx_gca.ports["o0"]],
            start_straight_length=0,
            steps=steps_tm,
            end_straight_length=dtm + (3 - i) * 54,
        )
        route_te = route_bundle(
            [ps_te.ports["o1"]],
            [rx_gca.ports["o1"]],
            start_straight_length=0,
            steps=steps_te,
            end_straight_length=dte + (3 - i) * 54,
        )
        # Lengths in um (gdsfactory 9 printed database units).
        len_te = straights_length(route_te[0]) + straights_length(dpd_te_route)
        len_tm = straights_length(route_tm[0]) + straights_length(dpd_tm_route)
        print(
            f"{route_diff=}\n",
            f"route_te[0] straights = {straights_length(route_te[0])}\n",
            f"dpd_te_route straights = {straights_length(dpd_te_route)}\n",
            f"route_tm[0] straights = {straights_length(route_tm[0])}\n",
            f"dpd_tm_route straights = {straights_length(dpd_tm_route)}\n",
            f"route_te = {len_te}\n",
            f"route_tm = {len_tm}\n",
            f"route_te - route_tm = {len_te - len_tm}",
        )

        fine_tap = c << mmi2x2()
        fine_tap.name = f"LB_FINE_TAP_{i}"
        lb_spl = c << mmi1x2()
        lb_spl.name = f"LB_SPL_{i}"
        sw_bb = inst_box(ps_te, LAYER.WG)
        ft_bb = inst_box(fine_tap, LAYER.WG)
        coarse_amzi = c << mzi2x2_2x2_r50(cross_section=xs)
        coarse_amzi.name = f"COARSE_AMZI_{i}"
        transform(
            coarse_amzi, Tf(x=-460, y=260) * Tf.of_instance(ps_te) * Tf(mirrx=True)
        )
        if i != 0:
            transform(
                fine_tap,
                Tf(
                    x=sw_bb.right - ft_bb.left + 800,
                    y=sw_bb.top - ft_bb.bottom + 285 + 8.125,
                ),
            )
            set_transform(
                lb_spl,
                Tf.of_port(coarse_amzi.ports["o1"])
                * Tf(rot=2, mirrx=True, x=70)
                * Tf.of_port(lb_spl.ports["o3"]).inverted(),
            )
            coarse_bb = inst_box(coarse_amzi)
            route_bundle(
                [lb_spl.ports["o2"]],
                [fine_tap.ports["o2"]],
                steps=[{"dx": 2 * br, "y": coarse_bb.top + 30}, {"x": coarse_bb.right}],
            )
            mpd_fine = c << flat_det()
            mpd_fine.name = f"LB_FINE_MPD_{i}"
            # R180, then the placement of fine_tap, then a shift by (100, -150)
            transform(
                mpd_fine, Tf(x=100, y=-150) * Tf.of_instance(fine_tap) * Tf(rot=2)
            )
            route_bundle(
                [fine_tap.ports["o4"]],
                [mpd_fine.ports["o1"]],
            )
            route_bundle(
                [coarse_amzi.ports["o1"]],
                [lb_spl.ports["o3"]],
            )
            mpd_fine_pins.append([mpd_fine.ports["bot"], mpd_fine.ports["top"]])

        else:
            transform(fine_tap, Tf(rot=1, x=tx_gca.ports["o1"].dx, y=1111))
            rx_top_right = inst_box(rx_gca)
            transform(lb_spl, Tf(x=rx_top_right.right - 500, y=rx_top_right.top + 100))
            mpd_fine = c << flat_det()
            mpd_fine.name = f"LB_FINE_MPD_{i}"
            transform(
                mpd_fine,
                Tf(rot=1, x=-2300, y=mpd_bb.top - inst_box(mpd_fine).right),
            )
            mpd_fine_pins.append([mpd_fine.ports["bot"], mpd_fine.ports["top"]])
            route_bundle(
                [fine_tap.ports["o4"]],
                [mpd_fine.ports["o1"]],
                start_straight_length=700,
            )
            route_bundle(
                [lb_spl.ports["o2"]],
                [fine_tap.ports["o1"]],
            )
            route_bundle(
                [mzi_1.ports["o3"]],
                [lb_spl.ports["o1"]],
                steps=[
                    {"x": comp_box(c).left - 9, "dy": br},
                    {"y": inst_box(tap1).top + 9},
                ],
            )
            route_bundle(
                [lb_spl.ports["o3"]],
                [coarse_amzi.ports["o1"]],
                start_straight_length=500,
            )

        lb_sw = c << mzi1x2_2x2_r50(cross_section=xs)
        lb_sw.name = f"LB_SW_{i}"
        # DTrans.M90 mirrors at the y-axis: a mirror at the x-axis and a half turn
        transform(
            lb_sw,
            Tf(x=370, y=-130) * Tf.of_instance(coarse_amzi) * Tf(rot=2, mirrx=True),
        )
        route_bundle(
            [coarse_amzi.ports["o3"]],
            [lb_sw.ports["o1"]],
        )
        lbin_spl = c << mmi1x2()
        lbin_spl.name = f"LBIN_SPL_{i}"

        # comment out for error in connectivity
        place_apart(lbin_spl, "o1", lb_sw.ports["o3"], x=-100)
        route_bundle([lbin_spl.ports["o1"]], [lb_sw.ports["o3"]])
        # comment out

        ecc_mpd = c << flat_det()
        ecc_mpd.name = f"ECC_MPD_{i}"
        transform(
            ecc_mpd,
            Tf.of_port(dbr_tm.ports["o1"])
            * Tf(x=-100, y=-121.002)
            * Tf.of_port(ecc_mpd.ports["o1"]).inverted(),
        )
        ecc_mpd_pins.append([ecc_mpd.ports["bot"], ecc_mpd.ports["top"]])
        tx_bb = inst_box(tx_gca)
        rx_bb = inst_box(rx_gca)
        steps = [
            {"dx": br + 0.001 + i * 27, "dy": br + 0.001},
            {"y": tx_bb.bottom - 9},
            {"x": tx_bb.left - (4 - i) * 18},
            {"y": rx_bb.bottom - 9},
            (
                {"x": backbone_x(route_tm[0], -2) - 18}
                if i > 0
                else {"x": backbone_x(route_tm[0], -2) + 18}
            ),
            {"y": ecc_mpd.ports["o1"].dy},
            {"dx": 10},
        ]
        route_bundle(
            [tap1.ports["o3"]],
            [ecc_mpd.ports["o1"]],
            steps=steps,
            end_straight_length=1600,
        )
        lb_tm = route_bundle(
            [lbin_spl.ports["o3"]],
            [ps_tm.ports["o1"]],
            steps=[
                {"dx": -2 * br, "dy": 2 * br},
                {
                    "x": backbone_x(route_te[0], -2) + (9 if i > 0 else -9),
                },
                {"y": rx_bb.top + 9},
                {"x": rx_bb.left - 18},
                {"y": rx_bb.bottom - 5},
                {"x": backbone_x(route_tm[0], -2) - (9 if i > 0 else -9)},
                {"y": ps_tm.ports["o2"].dy - 2 * br - 10},
                {"dx": 2 * br},
                {"dy": 2 * br},
                {"dx": 2 * br},
                {"dy": -2 * br},
                {"dx": br},
            ],
        )[0]

        base_te_length = (
            3255.977 if i != 0 else 4455.977
        )  # base length of the TM that is relevant,
        # this can be calculated by having the base path length `lb_tm.length_straights` to be subtracted from the lb_te length
        route_diff = straights_length(lb_tm) - base_te_length - 40

        lb_te = route_bundle(
            [lbin_spl.ports["o2"]],
            [ps_te.ports["o2"]],
            steps=[
                {
                    "dx": -br - 0.001,
                    "dy": -br,
                },
                {"y": ps_te.ports["o1"].dy + 18},
                {"x": ps_te.ports["o1"].dx + 10},
                {"dy": 2 * br + 10},
                {"dx": 699 + 2 * br + route_diff / 2},
                {"dy": -2 * br - 9},
                {"dx": -2 * br},
                {"dy": 2 * br},
                {"dx": -690 - route_diff / 2},
                {"dy": -2 * br - 10},
                {"dx": -800 if i != 0 else -1400},
                {"dy": 2 * br},
                {"dx": -br},
            ],
        )[0]
        print(f"{lb_te.n_bend90=} lb_te straights = {straights_length(lb_te)}")
        print(f"{lb_tm.n_bend90=} lb_tm straights = {straights_length(lb_tm)}")
        print(
            f"lb_tm - lb_te straights = {straights_length(lb_tm) - straights_length(lb_te)}"
        )

        if i > 0:
            lb_coarse_mpd = c << flat_det()
            lb_coarse_mpd.name = f"LB_COARSE_MPD_{i}"
            place_apart(lb_coarse_mpd, "o1", coarse_amzi.ports["o4"], x=1250)
            route_bundle(
                [coarse_amzi.ports["o4"]],
                [lb_coarse_mpd.ports["o1"]],
            )
            lb_sw_mpd = c << flat_det()
            lb_sw_mpd.name = f"LB_SW_MPD_{i}"
            set_transform(lb_sw_mpd, Tf(y=-31) * Tf.of_instance(lb_coarse_mpd))
            lb_mpd_pins.append([lb_coarse_mpd.ports["bot"], lb_coarse_mpd.ports["top"]])
            lb_mpd_pins.append([lb_sw_mpd.ports["bot"], lb_sw_mpd.ports["top"]])
            route_bundle(
                [lb_sw.ports["o2"]],
                [lb_sw_mpd.ports["o1"]],
                steps=[
                    {"dy": -2 * br - 10, "dx": -br},
                    {"dx": 755 / 2},
                    {"dy": 2 * br + 9},
                    {"dx": 2 * br},
                ],
            )
            route_bundle(
                [mzi_1.ports["o3"]],
                [lb_spl.ports["o1"]],
                steps=[
                    {"x": -5409 + i * 36, "dy": br},
                    {"y": tap1.ports["o1"].dy + 9},
                    {"x": -4182.393 - 256.606 + i * 27},
                    {"y": tx_bb.bottom - 18},
                    {"x": -4809 + 241.805 - (3 - i) * 18},
                    {"y": rx_bb.top + 18},
                    {"x": backbone_x(route_te[0], -2) + (18 if i > 0 else 0)},
                    {"y": lb_spl.ports["o1"].dy},
                    {"dx": br},
                ],
            )
        else:
            lb_coarse_mpd = c << flat_det()
            lb_coarse_mpd.name = f"LB_COARSE_MPD_{i}"
            set_transform(lb_coarse_mpd, Tf.of_instance(mpd_fine) * Tf(y=-150, x=0))
            route_bundle([coarse_amzi.ports["o4"]], [lb_coarse_mpd.ports["o1"]])

            lb_sw_mpd = c << flat_det()
            lb_sw_mpd.name = f"LB_SW_MPD_{i}"
            set_transform(lb_sw_mpd, Tf.of_instance(mpd_fine) * Tf(y=-300, x=0))

            lb_mpd_pins.append([lb_coarse_mpd.ports["bot"], lb_coarse_mpd.ports["top"]])
            lb_mpd_pins.append([lb_sw_mpd.ports["bot"], lb_sw_mpd.ports["top"]])

            route_bundle(
                [lb_sw.ports["o2"]],
                [lb_sw_mpd.ports["o1"]],
                steps=[
                    {"dx": -br - 0.001, "dy": -br},  # FIXME: rounding
                    {"dy": -br - 10},
                    {"x": ps_te.ports["o1"].dx},
                    {"dy": 2 * br + 20},
                    {"dx": 50},
                ],
            )

    power_comb_gc1 = c << grating_coupler_array(n=2)
    power_comb_gc1.name = "TP_GC_0123_WG0"
    power_comb_gc1.rotate(90, center=(0, 0))
    power_comb_gc1.move((-5000, 1500))

    power_comb_gc2 = c << grating_coupler_array(n=2)
    power_comb_gc2.name = "TP_GC_0123_WG1"
    power_comb_gc2.rotate(90, center=(0, 0))
    power_comb_gc2.move((-5000, 1300))

    power_comb1 = c << mmi2x2()
    power_comb1.name = "PWR_COMB_01"
    power_comb2 = c << mmi2x2()
    power_comb2.name = "PWR_COMB_23"
    power_comb1.move((-4700, 1750))
    power_comb2.move((-4700, 1770))

    route_bundle(
        [
            power_comb1.ports["o1"],
            power_comb1.ports["o2"],
            power_comb2.ports["o1"],
            power_comb2.ports["o2"],
        ],
        [
            power_comb_gc1.ports["o0"],
            power_comb_gc1.ports["o1"],
            power_comb_gc2.ports["o0"],
            power_comb_gc2.ports["o1"],
        ],
        separation=0.75,
        bboxes=[tuple(union(inst_box(power_comb_gc1), inst_box(power_comb_gc2)))],
        sort_ports=True,
    )
    route_bundle(
        [c.insts["LB_FINE_TAP_0"].ports["o3"]],
        [power_comb1.ports["o4"]],
    )
    route_bundle(
        [c.insts["LB_FINE_TAP_1"].ports["o3"]],
        [power_comb1.ports["o3"]],
        steps=[
            {"x": dbr_te.dx + br + 90.5, "dy": br},
            {"y": 2404.5},
            {"x": -34},
            {"y": 2561.5},
            {"x": -445},
            {"y": 2385},
            {"x": -850},
            {"y": 2550},
            {"dx": -10},
        ],
        end_straight_length=18,
    )
    route_bundle(
        [c.insts["LB_FINE_TAP_2"].ports["o3"]],
        [power_comb2.ports["o4"]],
        steps=[
            {"x": dbr_te.dx + br + 135.5, "dy": br},
            {"y": 2588.5},
            {"x": -472},
            {"y": 2412},
            {"x": -675},
            {"y": 2559},
            {"dx": -10},
        ],
        end_straight_length=9,
    )
    route_bundle(
        [c.insts["LB_FINE_TAP_3"].ports["o3"]],
        [power_comb2.ports["o3"]],
        steps=[
            {"x": dbr_te.dx + br + 180.5, "dy": br},
            {"y": 2404.5},
            {"x": 966},
            {"y": 2615},
            {"dx": -10},
        ],
    )

    if pads:
        # gdsfactory 9 ran the bump pads and the electrical routing below under the same
        # ``fill=True`` as the M3 octagon fill; they are now under ``pads`` (default True)
        # so that the default build keeps them while the fill stays off.

        # add bump fills
        bump_fill = c << bump_pad_grid(
            columns=41,
            rows=32,
            column_pitch=150,
            row_pitch=150,
            offset=0,
            add_via=True,
            skip_pads=[
                (12, 4),
                (12, 6),
                (12, 11),
                (12, 13),
                (12, 18),
                (12, 20),
                (12, 25),
                (12, 27),
                (19, 7),
                (19, 14),
                (19, 21),
                (20, 7),
                (20, 14),
                (20, 21),
                (35, 9),
                (35, 15),
                (35, 21),
            ],
        )
        bump_fill.x -= 2025 + 2100
        bump_fill.y -= 2287 + 450
        flat_te = [x for sub in ps_te_pins for x in sub]
        ps_te_pins_for_routing = [
            flat_te[i] for i in range(0, len(flat_te)) if i % 8 == 1 or i % 8 == 7
        ]
        flat_tm = [x for sub in ps_tm_pins for x in sub]
        ps_tm_pins_for_routing = [
            flat_tm[i] for i in range(0, len(flat_tm)) if i % 8 == 1 or i % 8 == 7
        ]
        flat_src_pd = [x for sub in src_det_pins for x in sub]
        flat_src_pd.sort(key=lambda port: port.y)
        flat_dpd = [x for sub in d_pd_pins for x in sub]
        flat_dpd.sort(key=lambda port: port.y)
        flat_mpd = [x for sub in m_pd_pins for x in sub]
        flat_mpd.sort(key=lambda port: port.y)
        flat_lbpd = [x for sub in lb_mpd_pins for x in sub]
        flat_lbpd.sort(key=lambda port: port.y)
        flat_fine = [x for sub in mpd_fine_pins for x in sub]
        flat_fine.sort(key=lambda port: port.y)
        ecc_mpd_flat = [x for sub in ecc_mpd_pins for x in sub]
        ecc_mpd_flat.sort(key=lambda port: port.y)
        flat_mzm_pd = [x for sub in mzm_det_pins for x in sub]
        flat_mzm_pd.sort(key=lambda port: port.y)
        br_det_flat = [x for sub in br_det_pins for x in sub]
        br_det_flat.sort(key=lambda port: port.y)
        total_pd_pins = (
            br_det_flat
            + flat_mzm_pd
            + flat_src_pd
            + flat_dpd
            + flat_mpd
            + flat_lbpd
            + flat_fine
            + ecc_mpd_flat
        )
        total_pd_pins.sort(key=lambda port: port.x)
        flat_mzm_pins = [x for sub in mzm_pins for x in sub if x.orientation == 180.0]
        flat_mzm_pins.sort(key=lambda port: port.y)

        # route the PD pins to bumps
        route_elec(
            ports1=[total_pd_pins[j] for j in range(0, 3)],
            ports2=[bump_fill.ports[f"e{28 - j}_11_e1"] for j in range(0, 3)],
            separation=8,
            start_straight_length=0,
            end_straight_length=0,
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(3, 6)],
            ports2=[bump_fill.ports[f"e{28 - j}_11_e1"] for j in range(3, 6)],
            separation=8,
            start_straight_length=90,
            end_straight_length=0,
            steps=[{"dx": -710}, {"dy": -1600}, {"dx": 120}],
            layer=LAYER.M3,
        )
        for i in range(3):
            route_elec(
                ports1=[total_pd_pins[j + 4 * i] for j in range(6, 8)],
                ports2=[
                    bump_fill.ports[f"e{7 + 7 * i - j}_20_e3"] for j in range(0, 2)
                ],
                separation=5,
                start_straight_length=0,
                end_straight_length=0,
                layer=LAYER.M3,
            )
            route_elec(
                ports1=[total_pd_pins[j + 4 * i] for j in range(8, 10)],
                ports2=[
                    bump_fill.ports[f"e{10 + 7 * i - j}_20_e3"] for j in range(0, 2)
                ],
                separation=5,
                start_straight_length=0,
                end_straight_length=0,
                layer=LAYER.M3,
            )
            route_elec(
                ports1=[total_pd_pins[j + 2 * i] for j in range(18, 19)],
                ports2=[
                    bump_fill.ports[f"e{7 + 7 * i + 2 * j}_21_e1"] for j in range(0, 1)
                ],
                separation=0,
                start_straight_length=10,
                end_straight_length=10,
                layer=LAYER.M3,
            )
            route_elec(
                ports1=[total_pd_pins[j + 2 * i] for j in range(19, 20)],
                ports2=[
                    bump_fill.ports[f"e{7 + 7 * i + 2 * j}_21_e1"] for j in range(1, 2)
                ],
                separation=0,
                start_straight_length=10,
                end_straight_length=10,
                layer=LAYER.M3,
            )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(24, 27)],
            ports2=[bump_fill.ports[f"e{28 - j}_19_e1"] for j in range(0, 3)],
            separation=8,
            start_straight_length=0,
            end_straight_length=0,
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(27, 30)],
            ports2=[bump_fill.ports[f"e{28 - j}_19_e1"] for j in range(3, 6)],
            separation=5,
            start_straight_length=90,
            end_straight_length=0,
            steps=[{"dx": -680}, {"dy": -1600}, {"dx": 120}],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(30, 33)],
            ports2=[bump_fill.ports[f"e{28 - j}_19_e1"] for j in range(6, 9)],
            separation=8,
            start_straight_length=135,
            end_straight_length=0,
            steps=[{"dx": -990}, {"dy": -2050}, {"dx": 120}],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(33, 36)],
            ports2=[bump_fill.ports[f"e{28 - j}_19_e1"] for j in range(9, 12)],
            separation=5,
            start_straight_length=190,
            end_straight_length=0,
            steps=[{"dx": -1300}, {"dy": -2500}, {"dx": 120}],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(36, 38)],
            ports2=[bump_fill.ports[f"e{28 - j}_21_e1"] for j in range(0, 2)],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            steps=[{"dx": -40}, {"dy": -700}, {"dx": -120}],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(38, 40)],
            ports2=[bump_fill.ports[f"e{28 - j}_21_e1"] for j in range(2, 4)],
            separation=5,
            start_straight_length=30,
            end_straight_length=0,
            steps=[{"dx": -160}, {"dy": -550}, {"dx": -800}, {"dy": -900}, {"dx": 120}],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(40, 42)],
            ports2=[bump_fill.ports[f"e{28 - j}_22_e1"] for j in range(0, 2)],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            steps=[{"dx": -40}, {"dy": -850}, {"dx": -120}],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(42, 44)],
            ports2=[bump_fill.ports[f"e{25 + j}_22_e3"] for j in range(0, 2)],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            steps=[{"dx": 80}, {"dy": -1000}, {"dx": -1000}],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(52, 54)],
            ports2=[bump_fill.ports[f"e{23 + j}_22_e3"] for j in range(0, 2)],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            steps=[
                {"dx": -330},
                {"dy": -1150},
                {"dx": -1200},
                {"dy": -600},
                {"dx": -120},
            ],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(54, 56)],
            ports2=[bump_fill.ports[f"e{21 + j}_22_e3"] for j in range(0, 2)],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            steps=[
                {"dx": 60},
                {"dy": -500},
                {"dx": -280},
                {"dy": -800},
                {"dx": -1200},
                {"dy": -750},
                {"dx": -120},
            ],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(44, 52)],
            ports2=[
                bump_fill.ports[f"e{4 + int(j / 2) * 7}_{32 - (j % 2)}_e4"]
                for j in range(0, 8)
            ],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(56, 64)],
            ports2=[
                bump_fill.ports[f"e{8 - int(j / 4) - (j % 2) + int(j / 2) * 7}_36_e3"]
                for j in range(0, 8)
            ],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(64, 66)],
            ports2=[bump_fill.ports[f"e{17 + j}_22_e3"] for j in range(0, 2)],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            steps=[
                {"dx": -330},
                {"dy": -1600},
                {"dx": -1350},
                {"dy": -750},
                {"dx": -300},
                {"dy": -300},
                {"dx": -120},
            ],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(66, 68)],
            ports2=[bump_fill.ports[f"e{19 + j}_22_e3"] for j in range(0, 2)],
            separation=5,
            start_straight_length=50,
            end_straight_length=0,
            steps=[
                {"dx": -500},
                {"dy": -1450},
                {"dx": -1350},
                {"dy": -750},
                {"dx": -300},
                {"dy": -300},
                {"dx": -120},
            ],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(68, 70)],
            ports2=[bump_fill.ports[f"e{13 + j}_22_e3"] for j in range(0, 2)],
            separation=5,
            start_straight_length=0,
            end_straight_length=0,
            steps=[
                {"dx": -150},
                {"dy": -1900},
                {"dx": -750},
                {"dy": -750},
                {"dx": -600},
                {"dy": -600},
                {"dx": -120},
            ],
            layer=LAYER.M3,
        )
        route_elec(
            ports1=[total_pd_pins[j] for j in range(70, 72)],
            ports2=[bump_fill.ports[f"e{15 + j}_22_e3"] for j in range(0, 2)],
            separation=5,
            start_straight_length=50,
            end_straight_length=0,
            steps=[
                {"dx": -210},
                {"dy": -500},
                {"dx": -130},
                {"dy": -1250},
                {"dx": -750},
                {"dy": -750},
                {"dx": -600},
                {"dy": -600},
                {"dx": -120},
            ],
            layer=LAYER.M3,
        )
        for i in range(0, 4):
            route_elec(
                ports1=[total_pd_pins[j + 2 * i] for j in range(72, 74)],
                ports2=[
                    bump_fill.ports[f"e{6 + j + 5 * i}_38_e3"] for j in range(0, 2)
                ],
                separation=5,
                start_straight_length=0,
                end_straight_length=10,
                steps=[{"dy": -100 - 180 * i}, {"dx": -100}],
                layer=LAYER.M3,
            )
            route_elec(
                ports1=[total_pd_pins[j + 2 * i] for j in range(80, 82)],
                ports2=[
                    bump_fill.ports[f"e{4 + j + 5 * i}_38_e3"] for j in range(0, 2)
                ],
                separation=5,
                start_straight_length=0,
                end_straight_length=10,
                steps=[{"dy": -170 - 180 * i if i < 3 else -540}, {"dx": -100}],
                layer=LAYER.M3,
            )
        # route the mzm to bumps
        for i in range(0, 8):
            route_elec(
                ports1=[flat_mzm_pins[j + 2 * i] for j in range(0, 2)],
                ports2=[
                    bump_fill.ports[f"e4_{13 + j + 2 * i}_e4"] for j in range(0, 2)
                ],
                separation=10,
                start_straight_length=0,
                end_straight_length=0,
                steps=[
                    {"dx": -100 - 40 * i},
                    {"y": -3100 + 40 * i},
                    {"x": -2100 + 300 * i},
                    {"dy": 300},
                ],
                layer=LAYER.M3,
            )
        # route the mzi heaters to bumps
        for j in range(0, 4):
            route_elec(
                ports1=[ps_te_pins_for_routing[i + 2 * j] for i in range(0, 1)],
                ports2=[
                    bump_fill.ports[f"e{28 - i - 7 * j}_12_e2"] for i in range(0, 1)
                ],
                separation=10,
                start_straight_length=0,
                end_straight_length=0,
                layer=LAYER.M3,
            )
            route_elec(
                ports1=[ps_te_pins_for_routing[i + 2 * j] for i in range(1, 2)],
                ports2=[
                    bump_fill.ports[f"e{28 - i - 7 * j}_12_e2"] for i in range(1, 2)
                ],
                separation=10,
                start_straight_length=55,
                end_straight_length=0,
                layer=LAYER.M3,
            )
            route_elec(
                ports1=[ps_tm_pins_for_routing[i + 2 * j] for i in range(0, 1)],
                ports2=[
                    bump_fill.ports[f"e{26 - i - 7 * j}_12_e2"] for i in range(0, 1)
                ],
                separation=10,
                start_straight_length=0,
                end_straight_length=0,
                layer=LAYER.M3,
            )
            route_elec(
                ports1=[ps_tm_pins_for_routing[i + 2 * j] for i in range(1, 2)],
                ports2=[
                    bump_fill.ports[f"e{26 - i - 7 * j}_12_e2"] for i in range(1, 2)
                ],
                separation=10,
                start_straight_length=55,
                end_straight_length=0,
                layer=LAYER.M3,
            )

    return c
