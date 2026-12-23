"""Layer map definitions for the generic PDK."""

from gdsfactory.technology import LayerMap

Layer = tuple[int, int]


class LAYER(LayerMap):
    """Generic layermap based on book.

    Lukas Chrostowski, Michael Hochberg, "Silicon Photonics Design",
    Cambridge University Press 2015, page 353
    You will need to create a new LayerMap with your specific foundry layers.
    """

    WAFER: Layer = (999, 0)

    WG: Layer = (1, 0)
    WGCLAD: Layer = (111, 0)
    SLAB150: Layer = (2, 0)
    SHALLOW_ETCH: Layer = (2, 6)
    SLAB90: Layer = (3, 0)
    DEEP_ETCH: Layer = (3, 6)
    DEEPTRENCH: Layer = (4, 0)
    GE: Layer = (5, 0)
    UNDERCUT: Layer = (6, 0)
    WGN: Layer = (34, 0)
    WGN_CLAD: Layer = (36, 0)
    WG_ABSTRACT: Layer = (1, 5)

    N: Layer = (20, 0)
    NP: Layer = (22, 0)
    NPP: Layer = (24, 0)
    P: Layer = (21, 0)
    PP: Layer = (23, 0)
    PPP: Layer = (25, 0)
    GEN: Layer = (26, 0)
    GEP: Layer = (27, 0)

    HEATER: Layer = (47, 0)
    M1: Layer = (41, 0)
    M2: Layer = (45, 0)
    M3: Layer = (49, 0)
    M3_ABSTRACT: Layer = (49, 1)

    MTOP: Layer = (49, 0)
    VIAC: Layer = (40, 0)
    VIA1: Layer = (44, 0)
    VIA2: Layer = (43, 0)
    PADOPEN: Layer = (46, 0)

    # Synthetic 4th metal and its via, used only by `via3` and `stacked_transformer`
    # (defaults "VIA3" and "M4"). They are NOT part of the PDK's real metal stack: no
    # layer stack level and no layer view. gdsfactory 9 registered the same two pairs
    # in its layout at import time; gdsfactory 10 resolves a layer name in the
    # project's own map, so the names are declared here (ADR 0002, item 18).
    M4: Layer = (53, 0)
    VIA3: Layer = (48, 0)

    # Electrical (CMOS front end + passives), shared with the photonic BEOL.
    ACTIVE: Layer = (10, 0)
    POLY: Layer = (11, 0)
    NWELL: Layer = (12, 0)
    SAB: Layer = (13, 0)
    RES_MK: Layer = (14, 0)
    CAP_MK: Layer = (15, 0)
    MIM: Layer = (42, 0)
    M1_RES: Layer = (41, 11)
    M2_RES: Layer = (45, 11)
    M3_RES: Layer = (49, 11)

    DICING: Layer = (100, 0)
    NO_TILE_SI: Layer = (71, 0)
    PADDING: Layer = (67, 0)
    DEVREC: Layer = (68, 0)
    FLOORPLAN: Layer = (64, 0)
    TEXT: Layer = (66, 0)
    PORT: Layer = (1, 10)
    WG_PIN: Layer = (1, 10)
    PORTE: Layer = (1, 11)
    PORTH: Layer = (70, 0)
    SHOW_PORTS: Layer = (1, 12)
    LABEL_INSTANCE: Layer = (206, 0)
    LABEL_SETTINGS: Layer = (202, 0)
    TE: Layer = (203, 0)
    TM: Layer = (204, 0)
    DRC_MARKER: Layer = (205, 0)

    SOURCE: Layer = (110, 0)
    MONITOR: Layer = (101, 0)
