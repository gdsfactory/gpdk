"""Pack."""

import gdsfactory as gf


@gf.cell
def sample6_cross_section():
    p = gf.path.straight()

    # Add a few bands to the cross-section. A band is ((layer, datatype), lower edge,
    # upper edge) in um across the path: the first is the core, 1 um wide and centred;
    # the other two are 2 um wide, centred 2 um to either side.
    s0 = ((1, 0), -0.5, 0.5)
    s1 = ((2, 0), 1.0, 3.0)
    s2 = ((2, 0), -3.0, -1.0)
    x = gf.CrossSection("sample6", [s0, s1, s2], domain="optical")

    # The ports sit on the core band (index 0); in gdsfactory 10 their names are an
    # argument of `extrude`, not of the section.
    return gf.path.extrude(p, cross_section=x, ports={0: ("in", "out")})
