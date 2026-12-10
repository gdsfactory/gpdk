"""The transceiver die before optical routing: every device placed, and its optical netlist.

Four transmit/receive units on a 9.5 x 4.9 mm die, built from gdsfactory's components with its
built-in generic PDK, so it needs nothing beyond gdsfactory (activate the PDK before calling it:
``gf.gpdk.PDK.activate()``). Each unit has a source grating coupler and tap, a modulator (MZM) with its tap and monitor, an
MZI, a TX tap with its return detector and TX grating couplers; on the receive side, DBR filters,
TE/TM polarization switches, detectors, monitors and RX grating couplers, plus a loopback path
(coarse AMZI, switch, splitters and their monitors). Two power combiners feed a pair of test-point
grating couplers.

No optical route is drawn. Where the hand-drawn version of this die called ``route_bundle``, this
one declares the connection instead, as a named net: ``net("tx_out_0", tap1.ports["o4"],
tx_gca.ports["o1"])``. The nets are stored on the cell, in ``cell.info["optical_nets"]``, as
``{name: [[instance, port], [instance, port]]}``; they are what a router has to draw.
"""

from __future__ import annotations

import gdsfactory as gf
from gdsfactory import cross_section
from gdsfactory.components import bend_euler, mmi1x2, mmi2x2
from gdsfactory.gpdk import LAYER


@gf.cell
def flat_det_unrouted() -> gf.Component:
    """Flatten the detector layout for unrouted placement."""
    c = gf.Component()
    det = c << gf.components.ge_detector_straight_si_contacts()
    c.add_ports(ports=det.ports)
    c.flatten()
    return c


@gf.cell
def det_two_ports_unrouted() -> gf.Component:
    """Place two detectors and expose their ports."""
    c = gf.Component()
    det1 = c << flat_det_unrouted()
    det2 = c << flat_det_unrouted()
    det1.name = "DET_1"
    det2.name = "DET_2"
    det1.movey(-15)
    det2.movey(15)
    c.add_port(port=det1.ports["o1"])
    c.add_port(port=det2.ports["o1"])
    c.auto_rename_ports()
    c.add_port(port=det1.ports["bot"], name="bot_1")
    c.add_port(port=det2.ports["bot"], name="bot_2")
    c.add_port(port=det1.ports["top"], name="top_1")
    c.add_port(port=det2.ports["top"], name="top_2")
    return c


@gf.cell
def transceiver_mzi_unrouted() -> gf.Component:
    """The transceiver die: every device placed, optical nets declared, no optical routes."""
    c = gf.Component()
    nets: dict[str, list[list[str]]] = {}

    def net(name: str, start: gf.Port, end: gf.Port) -> None:
        """Declare an optical connection from port ``start`` to port ``end``."""

        def owner(port: gf.Port) -> list[str]:
            found = [
                [inst.name, port.name]
                for inst in c.insts
                if port.name in inst.ports and inst.ports[port.name].trans == port.trans
            ]
            if len(found) != 1:
                raise ValueError(
                    f"net {name!r}: port {port.name} belongs to {len(found)} devices"
                )
            return found[0]

        nets[name] = [owner(start), owner(end)]

    xs = cross_section.strip(radius=50)
    amzi_pos = [(-400, -100), (350, 100), (-400, 400), (350, 600)]

    for i in range(4):
        # --- transmit: source, modulator, MZI, TX tap, TX grating couplers ---
        mzm = c << gf.components.mzm(cross_section=xs, length_x=0.5e3)
        mzm.name = f"MZM_{i}"
        mzm.transform(gf.kdb.DTrans(rot=2, mirrx=True, x=4500, y=-1600 + i * 930))
        src = c << gf.components.grating_coupler_elliptical()
        src.name = f"SRC_{i}"
        src.move((2400, -2000 + i * 920))
        arc = c << bend_euler(cross_section=xs, angle=180)
        arc.connect("o2", src, "o1")
        src_tap = c << gf.components.mmi2x2()
        src_tap.name = f"SRC_TAP_{i}"
        src_tap.connect("o1", arc, "o1")
        src_det = c << flat_det_unrouted()
        src_det.name = f"SRC_DET_{i}"
        trl_bb = src.dbbox()
        src_det.transform(
            gf.kdb.DTrans(rot=2, x=trl_bb.right - 300, y=trl_bb.bottom - 10)
        )
        net(f"src_mon_{i}", src_det.ports["o1"], src_tap.ports["o4"])

        mzm_tap = c << gf.components.mmi2x2(cross_section=xs)
        mzm_tap.name = f"MZM_TAP_{i}"
        mzm_tap.move(
            (mzm_tap.ports["o1"].dx, mzm_tap.ports["o4"].dy),
            (src_tap.ports["o1"].dx, mzm.ports["o1"].dy),
        )
        net(f"mzm_out_{i}", mzm.ports["o2"], mzm_tap.ports["o4"])
        net(f"mzm_in_{i}", mzm.ports["o1"], src_tap.ports["o3"])
        mzm_det = c << flat_det_unrouted()
        mzm_det.name = f"MZM_DET_{i}"
        mzm_det.transform(gf.kdb.DTrans(rot=2, x=mzm_tap.dx - 370, y=mzm_tap.dy - 210))
        net(f"mzm_mon_{i}", mzm_det.ports["o1"], mzm_tap.ports["o1"])

        mzi_1 = c << gf.components.mzi1x2_2x2(
            delta_length=60, length_y=40, cross_section=xs
        )
        mzi_1.name = f"MZI1_{i}"
        x, y = amzi_pos[i]
        mzi_1.transform(gf.kdb.DTrans(rot=2, mirrx=True, x=-4000 + x, y=-2000 + y))
        net(f"tx_mzi_in_{i}", mzm_tap.ports["o2"], mzi_1.ports["o1"])

        tap1 = c << gf.components.mmi2x2_with_sbend()
        tap1.name = f"TAP1_{i}"
        tap1.move((-4500, -1100 - i * 34))
        net(f"tx_mzi_out_{i}", mzi_1.ports["o2"], tap1.ports["o2"])
        br_det = c << flat_det_unrouted()
        br_det.name = f"BR_DET_{i}"
        br_det.move((1100, -1400 + i * 930))
        net(f"tx_return_{i}", br_det.ports["o1"], tap1.ports["o1"])

        tx_gca = c << gf.components.grating_coupler_array(n=2)
        tx_gca.name = f"TX_GCA_{i}"
        tx_gca.transform(gf.kdb.DTrans(1, True, x=-4500, y=-750 + i * 200))
        rx_gca = c << gf.components.grating_coupler_array(n=2)
        rx_gca.name = f"RX_GCA_{i}"
        rx_gca.transform(gf.kdb.DTrans(1, True, x=-4500, y=650 - i * 200))
        net(f"tx_out_{i}", tap1.ports["o4"], tx_gca.ports["o1"])

        # --- receive: DBR filters, polarization switches, detectors, monitors ---
        dbr_te = c << gf.components.dbr_tapered()
        dbr_te.name = f"DBR_TE_{i}"
        dbr_tm = c << gf.components.dbr_tapered()
        dbr_tm.name = f"DBR_TM_{i}"
        dbr_tm.dmirror_y(0)  # Mirror about x-axis (equivalent to DTrans.M0)
        soa_te_bbox = dbr_te.dbbox()
        soa_tm_bbox = dbr_tm.dbbox()
        dbr_te.move((150 - soa_te_bbox.left, 1225 - i * 1050 - soa_te_bbox.bottom))
        dbr_tm.move((150 - soa_tm_bbox.left, 925 - i * 1050 - soa_tm_bbox.bottom))
        ps_te = c << gf.components.mzi2x2_2x2_phase_shifter(cross_section=xs)
        ps_te.name = f"PS_TE_{i}"
        ps_te.move((-2430, dbr_te.ports["o1"].dy - ps_te.ports["o4"].dy))
        ps_tm = c << gf.components.mzi2x2_2x2_phase_shifter(cross_section=xs)
        ps_tm.name = f"PS_TM_{i}"
        ps_tm.move((-2430, dbr_tm.ports["o1"].dy - ps_tm.ports["o3"].dy))
        net(f"rx_filter_te_{i}", dbr_te.ports["o1"], ps_te.ports["o4"])
        net(f"rx_filter_tm_{i}", dbr_tm.ports["o1"], ps_tm.ports["o3"])

        dpd1 = c << flat_det_unrouted()
        dpd2 = c << flat_det_unrouted()
        dpd1.name = f"DET_TE_{i}"
        dpd2.name = f"DET_TM_{i}"
        dpd1.transform(
            gf.kdb.DTrans(rot=1, mirrx=True, x=dbr_te.dx - 585 + i * 600, y=2500)
        )
        dpd2.transform(
            gf.kdb.DTrans(rot=1, mirrx=True, x=dbr_tm.dx - 555 + i * 600, y=2500)
        )
        net(f"rx_det_te_{i}", dbr_te.ports["o2"], dpd1.ports["o1"])
        net(f"rx_det_tm_{i}", dbr_tm.ports["o2"], dpd2.ports["o1"])

        mpd_det = c << det_two_ports_unrouted()
        mpd_det.name = f"RXSW_MPD_{i}"
        x = dbr_te.dx
        if i < 3:
            mpd_det.transform(gf.kdb.DTrans(rot=1, x=x - 640 - (3 - i) * 175, y=2500))
        else:
            mpd_det.transform(
                gf.kdb.DTrans(rot=1, mirrx=True, x=dbr_te.dx + 1500, y=2500)
            )
        net(f"rx_mon_te_{i}", ps_te.ports["o3"], mpd_det.ports["o2"])
        net(f"rx_mon_tm_{i}", ps_tm.ports["o4"], mpd_det.ports["o1"])
        net(f"rx_tm_out_{i}", ps_tm.ports["o2"], rx_gca.ports["o0"])
        net(f"rx_te_out_{i}", ps_te.ports["o1"], rx_gca.ports["o1"])

        # --- loopback: splitters, fine tap, coarse AMZI, switch and their monitors ---
        fine_tap = c << mmi2x2()
        fine_tap.name = f"LB_FINE_TAP_{i}"
        lb_spl = c << mmi1x2()
        lb_spl.name = f"LB_SPL_{i}"
        sw_bb = ps_te.dbbox(LAYER.WG)
        ft_bb = fine_tap.dbbox(LAYER.WG)
        coarse_amzi = c << gf.components.mzi2x2_2x2(cross_section=xs)
        coarse_amzi.name = f"COARSE_AMZI_{i}"
        coarse_amzi.transform(
            gf.kdb.DTrans(x=-460, y=260) * ps_te.dtrans * gf.kdb.DTrans.M0
        )
        if i != 0:
            fine_tap.transform(
                gf.kdb.DTrans(sw_bb.p2 - ft_bb.p1 + gf.kdb.DVector(800, 285 + 8.125))
            )
            lb_spl.dcplx_trans = (
                coarse_amzi.ports["o1"].dcplx_trans
                * gf.kdb.DCplxTrans(mirrx=True, rot=180, x=70)
                * lb_spl.ports["o3"].dcplx_trans.inverted()
            )
            net(f"lb_fine_{i}", fine_tap.ports["o2"], lb_spl.ports["o2"])
            mpd_fine = c << flat_det_unrouted()
            mpd_fine.name = f"LB_FINE_MPD_{i}"
            mpd_fine.transform(gf.kdb.DTrans.R180)
            mpd_fine.transform(fine_tap.dtrans)
            mpd_fine.transform(gf.kdb.DTrans(u=gf.kdb.DVector(100, -150)))
            net(f"lb_fine_mon_{i}", mpd_fine.ports["o1"], fine_tap.ports["o4"])
            net(f"lb_amzi_in_{i}", coarse_amzi.ports["o1"], lb_spl.ports["o3"])
        else:
            fine_tap.transform(gf.kdb.DTrans(rot=1, x=tx_gca.ports["o1"].dx, y=1111))
            lb_spl.transform(
                gf.kdb.DTrans(u=(rx_gca.dbbox().p2 + gf.kdb.DVector(-500, 100)).to_v())
            )
            mpd_fine = c << flat_det_unrouted()
            mpd_fine.name = f"LB_FINE_MPD_{i}"
            mpd_fine.transform(
                gf.kdb.DTrans(
                    rot=1, x=-2300, y=mpd_det.dbbox().top - mpd_fine.dbbox().right
                )
            )
            net(f"lb_fine_mon_{i}", mpd_fine.ports["o1"], fine_tap.ports["o4"])
            net(f"lb_fine_{i}", fine_tap.ports["o1"], lb_spl.ports["o2"])
            net(f"lb_mzi_{i}", lb_spl.ports["o1"], mzi_1.ports["o3"])
            net(f"lb_amzi_in_{i}", coarse_amzi.ports["o1"], lb_spl.ports["o3"])

        lb_sw = c << gf.components.mzi1x2_2x2(cross_section=xs)
        lb_sw.name = f"LB_SW_{i}"
        lb_sw.transform(
            gf.kdb.DTrans(x=370, y=-130) * coarse_amzi.dtrans * gf.kdb.DTrans.M90
        )
        net(f"lb_amzi_out_{i}", coarse_amzi.ports["o3"], lb_sw.ports["o1"])
        lbin_spl = c << mmi1x2()
        lbin_spl.name = f"LBIN_SPL_{i}"
        lbin_spl.connect("o1", lb_sw.ports["o3"])
        lbin_spl.movex(-100)
        net(f"lb_in_{i}", lbin_spl.ports["o1"], lb_sw.ports["o3"])

        ecc_mpd = c << flat_det_unrouted()
        ecc_mpd.name = f"ECC_MPD_{i}"
        ecc_mpd.transform(
            dbr_tm.ports["o1"].dcplx_trans
            * gf.kdb.DCplxTrans(x=-100, y=-121.002)
            * ecc_mpd.ports["o1"].dcplx_trans.inverted()
        )
        net(f"ecc_mon_{i}", ecc_mpd.ports["o1"], tap1.ports["o3"])
        net(f"lb_tm_{i}", lbin_spl.ports["o3"], ps_tm.ports["o1"])
        net(f"lb_te_{i}", lbin_spl.ports["o2"], ps_te.ports["o2"])

        if i > 0:
            lb_coarse_mpd = c << flat_det_unrouted()
            lb_coarse_mpd.name = f"LB_COARSE_MPD_{i}"
            lb_coarse_mpd.connect("o1", coarse_amzi, "o4", allow_width_mismatch=True)
            lb_coarse_mpd.movex(1250)
            net(f"lb_amzi_mon_{i}", coarse_amzi.ports["o4"], lb_coarse_mpd.ports["o1"])
            lb_sw_mpd = c << flat_det_unrouted()
            lb_sw_mpd.name = f"LB_SW_MPD_{i}"
            lb_sw_mpd.dtrans = gf.kdb.DTrans(y=-31) * lb_coarse_mpd.dtrans
            net(f"lb_sw_mon_{i}", lb_sw.ports["o2"], lb_sw_mpd.ports["o1"])
            net(f"lb_mzi_{i}", lb_spl.ports["o1"], mzi_1.ports["o3"])
        else:
            lb_coarse_mpd = c << flat_det_unrouted()
            lb_coarse_mpd.name = f"LB_COARSE_MPD_{i}"
            lb_coarse_mpd.dtrans = mpd_fine.dtrans * gf.kdb.DTrans(y=-150, x=0)
            net(f"lb_amzi_mon_{i}", coarse_amzi.ports["o4"], lb_coarse_mpd.ports["o1"])
            lb_sw_mpd = c << flat_det_unrouted()
            lb_sw_mpd.name = f"LB_SW_MPD_{i}"
            lb_sw_mpd.dtrans = mpd_fine.dtrans * gf.kdb.DTrans(y=-300, x=0)
            net(f"lb_sw_mon_{i}", lb_sw.ports["o2"], lb_sw_mpd.ports["o1"])

    # --- power combiners: the four fine taps -> two combiners -> test-point grating couplers ---
    power_comb_gc1 = c << gf.components.grating_coupler_array(n=2)
    power_comb_gc1.name = "TP_GC_0123_WG0"
    power_comb_gc1.rotate(90, center=(0, 0))
    power_comb_gc1.move((-5000, 1500))
    power_comb_gc2 = c << gf.components.grating_coupler_array(n=2)
    power_comb_gc2.name = "TP_GC_0123_WG1"
    power_comb_gc2.rotate(90, center=(0, 0))
    power_comb_gc2.move((-5000, 1300))
    power_comb1 = c << mmi2x2()
    power_comb1.name = "PWR_COMB_01"
    power_comb2 = c << mmi2x2()
    power_comb2.name = "PWR_COMB_23"
    power_comb1.move((-4700, 1750))
    power_comb2.move((-4700, 1770))

    net("pwr_out_0", power_comb1.ports["o1"], power_comb_gc1.ports["o1"])
    net("pwr_out_1", power_comb1.ports["o2"], power_comb_gc1.ports["o0"])
    net("pwr_out_2", power_comb2.ports["o1"], power_comb_gc2.ports["o1"])
    net("pwr_out_3", power_comb2.ports["o2"], power_comb_gc2.ports["o0"])
    fine_taps = [c.insts[f"LB_FINE_TAP_{i}"] for i in range(4)]
    net("pwr_feed_0", fine_taps[0].ports["o3"], power_comb1.ports["o4"])
    net("pwr_feed_1", fine_taps[1].ports["o3"], power_comb1.ports["o3"])
    net("pwr_feed_2", fine_taps[2].ports["o3"], power_comb2.ports["o4"])
    net("pwr_feed_3", fine_taps[3].ports["o3"], power_comb2.ports["o3"])

    c.info["optical_nets"] = nets
    return c


if __name__ == "__main__":
    gf.gpdk.PDK.activate()
    die = transceiver_mzi_unrouted()
    print(f"{len(die.insts)} devices, {len(die.info['optical_nets'])} optical nets")
    die.show()
