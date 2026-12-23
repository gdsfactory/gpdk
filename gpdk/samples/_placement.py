"""Small placement helpers for the transceiver samples.

The two transceiver samples were written against ``kdb.DTrans`` / ``DCplxTrans``
products and ``Instance.transform``. gdsfactory 10 has no such instance API
(``Instance.transform``, ``dtrans`` setter, ``dcplx_trans``, ``dbbox`` are gone and
``gf.kdb.DTrans`` cannot be composed). ``Tf`` is a pure-Python value with the same
convention as ``kdb.DTrans`` (a mirror across the x-axis first, then quarter turns
counter-clockwise, then the displacement, in microns), and the functions below
apply it to a gdsfactory 10 instance with ``mirror_y`` / ``rotate`` / ``move``.

Every operation works on exact integers for the linear part (quarter turns), so a
chain of transformations does not accumulate angle error.
"""

from __future__ import annotations

from typing import NamedTuple

import gdsfactory as gf


class Box(NamedTuple):
    """Axis-aligned box in microns."""

    left: float
    bottom: float
    right: float
    top: float

    @property
    def center_x(self) -> float:
        return (self.left + self.right) / 2

    @property
    def center_y(self) -> float:
        return (self.bottom + self.top) / 2


def union(*boxes: Box) -> Box:
    """Smallest box that holds all ``boxes`` (kdb ``Box + Box``)."""
    return Box(
        min(b.left for b in boxes),
        min(b.bottom for b in boxes),
        max(b.right for b in boxes),
        max(b.top for b in boxes),
    )


def _quarter_turns(angle: float) -> int:
    turns = round(angle / 90)
    if abs(angle - 90 * turns) > 1e-6:
        raise ValueError(f"angle {angle} is not a multiple of 90 degrees")
    return turns % 4


class Tf:
    """Transformation with ``kdb.DTrans`` semantics: ``p -> R(rot) M^mirror p + (x, y)``.

    ``a * b`` applies ``b`` first and then ``a``, as ``DTrans * DTrans`` does.
    """

    __slots__ = ("a", "b", "c", "d", "x", "y")

    def __init__(
        self,
        rot: int = 0,
        mirrx: bool = False,
        x: float = 0.0,
        y: float = 0.0,
        *,
        _matrix: tuple[int, int, int, int] | None = None,
    ) -> None:
        if _matrix is None:
            cos, sin = ((1, 0), (0, 1), (-1, 0), (0, -1))[rot % 4]
            # R(rot) * M, M = diag(1, -1): columns (cos, sin) and (+-sin, -+cos)
            m = -1 if mirrx else 1
            _matrix = (cos, -sin * m, sin, cos * m)
        self.a, self.b, self.c, self.d = _matrix
        self.x = float(x)
        self.y = float(y)

    # -- value semantics -------------------------------------------------
    @property
    def mirror(self) -> bool:
        return self.a * self.d - self.b * self.c < 0

    @property
    def rot(self) -> int:
        """Quarter turns (0..3) after the mirror."""
        return _quarter_turns(_atan_deg(self.c, self.a))

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return (
            self.a * x + self.b * y + self.x,
            self.c * x + self.d * y + self.y,
        )

    def apply_angle(self, angle: float) -> float:
        """Orientation (degrees) of a direction after the transformation."""
        dx, dy = _unit(angle)
        ox = self.a * dx + self.b * dy
        oy = self.c * dx + self.d * dy
        return _atan_deg(oy, ox) % 360

    def __mul__(self, other: Tf) -> Tf:
        a = self.a * other.a + self.b * other.c
        b = self.a * other.b + self.b * other.d
        c = self.c * other.a + self.d * other.c
        d = self.c * other.b + self.d * other.d
        x, y = self.apply(other.x, other.y)
        return Tf(_matrix=(a, b, c, d), x=x, y=y)

    def inverted(self) -> Tf:
        # The linear part is orthogonal with integer entries: its inverse is the transpose.
        inv = Tf(_matrix=(self.a, self.c, self.b, self.d))
        inv.x = -(inv.a * self.x + inv.b * self.y)
        inv.y = -(inv.c * self.x + inv.d * self.y)
        return inv

    def __repr__(self) -> str:
        return f"Tf(rot={self.rot}, mirrx={self.mirror}, x={self.x}, y={self.y})"

    # -- constructors from gdsfactory objects ----------------------------
    @classmethod
    def of_instance(cls, inst: gf.Instance) -> Tf:
        """Placement of an instance (what ``inst.dtrans`` was in gdsfactory 9)."""
        ox, oy = inst.origin
        return cls(_quarter_turns(inst.angle), bool(inst.mirrored), ox, oy)

    @classmethod
    def of_port(cls, port: gf.Port) -> Tf:
        """Placement of a port frame (what ``port.dcplx_trans`` was in gdsfactory 9).

        A port of a mirrored instance carries the mirror; its quarter turns are the
        port's orientation (``R(b) M R(a) = R(b - a) M``, and ``b - a`` is the outward
        direction after the mirror).
        """
        cx, cy = port.center
        return cls(_quarter_turns(port.orientation), bool(port.mirror), cx, cy)


def _unit(angle: float) -> tuple[int, int]:
    return ((1, 0), (0, 1), (-1, 0), (0, -1))[_quarter_turns(angle)]


def _atan_deg(y: float, x: float) -> float:
    return {(1, 0): 0.0, (0, 1): 90.0, (-1, 0): 180.0, (0, -1): 270.0}[
        (round(x), round(y))
    ]


def transform(inst: gf.Instance, tf: Tf) -> None:
    """``kdb.Instance.transform``: apply ``tf`` after the instance's own transformation."""
    if tf.mirror:
        inst.mirror_y(0.0)
    turns = tf.rot
    if turns:
        inst.rotate(90.0 * turns, center=(0.0, 0.0))
    if tf.x or tf.y:
        inst.move((tf.x, tf.y))


def set_transform(inst: gf.Instance, tf: Tf) -> None:
    """``inst.dtrans = tf``: make the placement of ``inst`` equal to ``tf``."""
    transform(inst, tf * Tf.of_instance(inst).inverted())


def place_apart(inst: gf.Instance, port: str, target: gf.Port, x: float) -> None:
    """Turn ``inst`` so ``port`` faces ``target`` and leave it ``x`` um away from it.

    ``connect`` followed by ``movex`` gives the same place, but gdsfactory 10 records
    the connection, and the netlist keeps it after the move.
    """
    facing = Tf(rot=2) * Tf.of_port(inst.ports[port]).inverted()
    towards = Tf(_quarter_turns(target.orientation), False, *target.center)
    set_transform(inst, Tf(x=x) * towards * facing * Tf.of_instance(inst))


def inst_box(inst: gf.Instance, layer: gf.typings.LayerSpec | None = None) -> Box:
    """Bounding box of an instance in its parent's coordinates (``Instance.dbbox``).

    With ``layer`` only the shapes of that layer count (``Instance.dbbox(layer)``).
    """
    if layer is None:
        b = inst.bbox()
        return Box(b.left, b.bottom, b.right, b.top)
    b = inst.cell.bbox(layer=layer)
    tf = Tf.of_instance(inst)
    xs, ys = zip(
        *(tf.apply(x, y) for x in (b.left, b.right) for y in (b.bottom, b.top)),
        strict=True,
    )
    return Box(min(xs), min(ys), max(xs), max(ys))


def comp_box(c: gf.Component) -> Box:
    """Bounding box of a component (``Component.dbbox``)."""
    b = c.bbox()
    return Box(b.left, b.bottom, b.right, b.top)


def with_profile(port: gf.Port, cross_section: gf.typings.CrossSectionSpec) -> gf.Port:
    """Copy of ``port`` (same place, direction and width) that carries ``cross_section``.

    gdsfactory 9 joined a port to a route of another cross-section when the widths agreed
    (a ring's rib port to a strip route). gdsfactory 10 asks for a transition component
    whenever the two ends have different profiles, and supports one only on a straight
    route. The samples route strip waveguides to every optical port, so they route from
    and to strip-profile copies, which gives the same polygons as before.
    """
    return gf.Port(
        name=port.name,
        center=port.center,
        orientation=port.orientation,
        width=port.width,
        cross_section=cross_section,
    )


def auto_taper(
    c: gf.Component,
    port: gf.Port,
    cross_section: gf.CrossSection,
    taper: gf.typings.ComponentSpec,
    length: float = 10.0,
) -> gf.Port:
    """The port a strip route should start (or end) at, after gdsfactory 9's ``auto_taper``.

    gdsfactory 9 put a ``taper`` (10 um, from the port width to the route width) on every
    port whose width differs from the route's, and routed from its far end. gdsfactory 10
    does not model that (``layer_transitions``): ``auto_taper`` is pending, so the taper
    is placed here. A port of the route's width only gets the strip-profile copy of
    ``with_profile``.
    """
    width = cross_section.width
    if abs(port.width - width) < 1e-6:
        return with_profile(port, cross_section)
    t = c << taper(
        length=length, width1=port.width, width2=width, cross_section=cross_section
    )
    t.connect("o1", port, allow_width_mismatch=True)
    return with_profile(t.ports["o2"], cross_section)


def finish_steps(
    steps: list[dict[str, float]] | None,
    end_port: gf.Port,
    end_straight_length: float,
    radius: float,
) -> list[dict[str, float]] | None:
    """Make the last step of a route close in front of the end port, as in gdsfactory 9.

    In gdsfactory 9 a final relative step along the axis of the end port (``{"dx": -10}``,
    ``{"dx": 50}``...) only gave the last leg its heading; the router then
    closed the route itself, with the last corner a straight run plus one bend radius in
    front of the end port (``end_port + end_straight_length + radius``). gdsfactory 10
    turns the last corner one radius after the last step instead, so the leg ran along
    the whole route and the closing corner moved far from the port (and a 10 um leg
    between two radius-50 bends did not fit at all). This replaces such a final step by
    the absolute coordinate that puts gdsfactory 10's corner where gdsfactory 9 had it:
    one radius before it, in the direction of travel
    (``end_port + end_straight_length + 2 * radius``). A step that goes away from the port,
    steps across the port axis (which only line up the last leg with the port) and
    absolute steps (``{"y": 2404.5}``: converting them made routes cross, checked) stay
    as they are.
    """
    if not steps:
        return steps
    last = steps[-1]
    if len(last) != 1:
        return steps
    ((key, value),) = last.items()
    orientation = round(end_port.orientation) % 360
    if orientation in (0, 180):
        axis, sign, base = "x", 1 if orientation == 0 else -1, end_port.center[0]
    elif orientation in (90, 270):
        axis, sign, base = "y", 1 if orientation == 90 else -1, end_port.center[1]
    else:
        return steps
    if key != "d" + axis or value * sign > 0:
        return steps  # across the port axis, absolute, or moving away from the port
    reach = end_straight_length + 2 * radius
    return [*steps[:-1], {axis: base + sign * reach}]


def straights_length(route: object) -> float:
    """Sum of the lengths of the straight pieces of a route, in microns.

    gdsfactory 9's ``ManhattanRoute.length_straights`` (database units there). A
    gdsfactory 10 route has the placed pieces in ``route.instances``; a straight is
    the piece whose two ports lie on one line, facing opposite ways.
    """
    total = 0.0
    for inst in route.instances:  # type: ignore[attr-defined]
        p1, p2 = inst.ports["o1"], inst.ports["o2"]
        same_line = abs(p1.x - p2.x) < 1e-6 or abs(p1.y - p2.y) < 1e-6
        if same_line:
            total += abs(p1.x - p2.x) + abs(p1.y - p2.y)
    return total


def backbone_x(route: object, index: int) -> float:
    """X of a route backbone point (gdsfactory 9: ``to_um(route.backbone[i].x)``)."""
    return float(route.backbone[index][0])  # type: ignore[attr-defined]
