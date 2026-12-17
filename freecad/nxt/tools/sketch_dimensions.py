"""An edited sketch's dimensions, laid out as Sketcher lays them out.

With Sketcher's constraint drawings switched off, Nxt draws the
dimensions itself: dimension and extension lines, arrows, an arc for an
angle, and a label where Sketcher would put it (LabelDistance and
LabelPosition, as SoDatumLabel reads them). A case not worked out here
keeps its label beside the element, so no value is ever lost from view.

No Qt and no FreeCADGui; positions are in the sketch's plane.
"""

from __future__ import annotations

import contextlib
import math
import re
from dataclasses import dataclass, field
from typing import Any

from . import sketch_relations
from .sketch_relations import NO_GEOMETRY, Point, unit
from .sketch_state import DIMENSIONAL, datum_text

#: Sketcher's PointPos: none, start, end, middle.
NO_POINT = 0
#: Sketcher's LabelPosition for "not placed yet" on a radius/diameter.
UNPLACED = 10.0
#: Points along an angle's arc.
ARC_STEPS = 24
#: A value as FreeCAD writes it: a number, then a unit or a degree sign.
VALUE = re.compile(r"^(-?[\d.,]+)\s*(°|[^\d\s]*)$")
#: Units left off a value: the sketch's own length unit.
IMPLIED_UNITS = frozenset({"mm", ""})
#: What a label starts with, by constraint type.
PREFIXES = {"Diameter": "⌀", "Radius": "R"}


@dataclass
class Dimension:
    """One dimensional constraint, ready to project."""

    index: int
    text: str
    label: Point
    lines: list[tuple[Point, Point]] = field(default_factory=list)
    arrows: list[tuple[Point, Point]] = field(default_factory=list)
    driving: bool = True
    active: bool = True
    elements: tuple[int, ...] = ()
    kind: str = ""
    #: From the geometry out to the dimension line, trimmed on screen.
    extensions: list[tuple[Point, Point]] = field(default_factory=list)


def _point(sketch: Any, geo: int, pos: int) -> Point:
    vector = sketch.getPoint(geo, pos)
    return (vector.x, vector.y)


def _add(a: Point, b: Point, scale: float = 1.0) -> Point:
    return (a[0] + b[0] * scale, a[1] + b[1] * scale)


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


#: The axes as lines, by geometry index.
AXES = {-1: ((0.0, 0.0), (1.0, 0.0)), -2: ((0.0, 0.0), (0.0, 1.0))}


def _shape(sketch: Any, geo: int) -> Any:
    """Geometry `geo` as constraints number it, or None.

    External geometry counts down from -3; ExternalGeo lists it after
    the two axes (-1, -2), so -3 is its third entry.
    """
    if geo >= 0:
        shapes = sketch.Geometry
        return shapes[geo] if geo < len(shapes) else None
    external = sketch.ExternalGeo
    index = -geo - 1
    return external[index] if index < len(external) else None


def _line_ends(sketch: Any, geo: int) -> tuple[Point, Point] | None:
    if geo in AXES:
        return AXES[geo]
    shape = _shape(sketch, geo)
    if type(shape).__name__ != "LineSegment":
        return None
    return ((shape.StartPoint.x, shape.StartPoint.y),
            (shape.EndPoint.x, shape.EndPoint.y))


def _circle(sketch: Any, geo: int) -> tuple[Point, float, float] | None:
    """(centre, radius, default label angle) of a circle or an arc."""
    shape = _shape(sketch, geo)
    if not hasattr(shape, "Radius"):
        return None
    centre = getattr(shape, "Location", None) or shape.Center
    middle = ((shape.FirstParameter + shape.LastParameter) / 2
              if type(shape).__name__ == "ArcOfCircle" else 0.0)
    return (centre.x, centre.y), shape.Radius, middle


def _distance_ends(sketch: Any, c: Any) -> tuple[Point, Point] | None:
    """The two points a distance measures between, as Sketcher picks them."""
    if c.Second != NO_GEOMETRY and c.SecondPos != NO_POINT:
        return (_point(sketch, c.First, c.FirstPos),
                _point(sketch, c.Second, c.SecondPos))
    if c.Second != NO_GEOMETRY:
        return _to_curve(sketch, c)
    if c.FirstPos != NO_POINT:
        return (0.0, 0.0), _point(sketch, c.First, c.FirstPos)
    return _line_ends(sketch, c.First)


#: Circles closer than this share a centre: no one way between them.
CONCENTRIC = 1e-9


def _foot(point: Point, line: tuple[Point, Point]) -> Point:
    """The point of `line` (taken as endless) nearest `point`."""
    start, end = line
    along = unit(end[0] - start[0], end[1] - start[1])
    offset = _dot((point[0] - start[0], point[1] - start[1]), along)
    return _add(start, along, offset)


def _rim(centre: Point, radius: float, towards: Point) -> Point:
    """The point of a circle on its way to `towards`."""
    way = unit(towards[0] - centre[0], towards[1] - centre[1])
    return _add(centre, way, radius)


def _to_curve(sketch: Any, c: Any) -> tuple[Point, Point] | None:
    """A distance to a whole line or circle, nearest point to nearest.

    A point to a line or circle, a line to a circle, or two circles:
    the shortest way between them, as Sketcher draws it.
    """
    line, circle = _line_ends(sketch, c.Second), _circle(sketch, c.Second)
    if c.FirstPos != NO_POINT:
        start = _point(sketch, c.First, c.FirstPos)
        if line is not None:
            return start, _foot(start, line)
        if circle is not None:
            return start, _rim(circle[0], circle[1], start)
        return None
    first_line, first_circle = (_line_ends(sketch, c.First),
                                _circle(sketch, c.First))
    if first_circle is not None and circle is not None:
        (c1, r1, _a1), (c2, r2, _a2) = first_circle, circle
        apart = math.hypot(c2[0] - c1[0], c2[1] - c1[1])
        if apart < CONCENTRIC:
            return None
        if apart >= r1 + r2:
            return _rim(c1, r1, c2), _rim(c2, r2, c1)
        # One inside the other: across the gap, on the inner one's side.
        # Each end stays on its own circle: the first circle's is p1.
        big, small = (c1, c2) if r1 >= r2 else (c2, c1)
        way = (small[0] - big[0], small[1] - big[1])
        return _rim(c1, r1, _add(c1, way)), _rim(c2, r2, _add(c2, way))
    # Line and circle, either way round: Sketcher measures from the line
    # (p1) to the circle (p2), and its label's side follows that order.
    pairs = ((first_circle, line), (circle, first_line))
    for round_one, straight in pairs:
        if round_one is not None and straight is not None:
            foot = _foot(round_one[0], straight)
            return foot, _rim(round_one[0], round_one[1], foot)
    return None


def _distance(sketch: Any, c: Any, dim: Dimension) -> bool:
    ends = _distance_ends(sketch, c)
    if ends is None:
        return False
    p1, p2 = ends
    if c.Type == "DistanceX":
        direction: Point = (1.0 if p2[0] - p1[0] >= 0 else -1.0, 0.0)
    elif c.Type == "DistanceY":
        direction = (0.0, 1.0 if p2[1] - p1[1] >= 0 else -1.0)
    else:
        direction = unit(p2[0] - p1[0], p2[1] - p1[1])
    normal = (-direction[1], direction[0])
    across = _dot((p2[0] - p1[0], p2[1] - p1[1]), normal)
    p1_ = _add(p1, normal, across)
    middle = ((p1_[0] + p2[0]) / 2, (p1_[1] + p2[1]) / 2)
    out = float(c.LabelDistance)
    a, b = _add(p1_, normal, out), _add(p2, normal, out)
    dim.extensions = [(p1, a), (p2, b)]
    dim.lines = [(a, b)]
    dim.arrows = [(a, (-direction[0], -direction[1])), (b, direction)]
    along = float(c.LabelPosition)
    dim.label = _add(_add(middle, normal, out), direction, along)
    # A label slid past an end: the dimension line runs on out to it.
    half = _dot((p2[0] - p1_[0], p2[1] - p1_[1]), direction) / 2
    if abs(along) > abs(half):
        dim.lines.append((b if along * half > 0 else a, dim.label))
    return True


def _radial(sketch: Any, c: Any, dim: Dimension) -> bool:
    found = _circle(sketch, c.First)
    if found is None:
        return False
    centre, radius, default = found
    angle = float(c.LabelPosition)
    angle = default if angle == UNPLACED else angle
    way = (math.cos(angle), math.sin(angle))
    rim = _add(centre, way, radius)
    label = _add(rim, way, float(c.LabelDistance))
    # One leader from the label to the rim, its arrow on the rim: no line
    # across the circle and no arrow inside it.
    dim.lines = [(label, rim)]
    toward = (rim[0] - label[0], rim[1] - label[1])
    dim.arrows = [(rim, unit(*toward) if any(toward) else way)]
    dim.label = label
    return True


def _angle_frame(sketch: Any, c: Any) -> tuple[Point, float, float] | None:
    """(vertex, start angle, range) of an angle, as Sketcher draws it."""
    if c.Second != NO_GEOMETRY and c.Third == NO_GEOMETRY:
        one, two = _line_ends(sketch, c.First), _line_ends(sketch, c.Second)
        if one is None or two is None:
            return None
        flip1, flip2 = c.FirstPos == 2, c.SecondPos == 2
        d1 = unit(one[1][0] - one[0][0], one[1][1] - one[0][1])
        d2 = unit(two[1][0] - two[0][0], two[1][1] - two[0][1])
        d1 = (-d1[0], -d1[1]) if flip1 else d1
        d2 = (-d2[0], -d2[1]) if flip2 else d2
        q1, q2 = one[1 if flip1 else 0], two[1 if flip2 else 0]
        det = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(det) < 1e-10:
            vertex = ((q1[0] + q2[0]) / 2, (q1[1] + q2[1]) / 2)
        else:
            c1 = d1[1] * q1[0] - d1[0] * q1[1]
            c2 = d2[1] * q2[0] - d2[0] * q2[1]
            vertex = ((d1[0] * c2 - d2[0] * c1) / det,
                      (d1[1] * c2 - d2[1] * c1) / det)
        return vertex, math.atan2(d1[1], d1[0]), float(c.Value)
    if c.Second != NO_GEOMETRY:
        return None
    line = _line_ends(sketch, c.First)
    if line is not None:
        middle = ((line[0][0] + line[1][0]) / 2, (line[0][1] + line[1][1]) / 2)
        return middle, 0.0, math.atan2(line[1][1] - line[0][1],
                                       line[1][0] - line[0][0])
    shape = _shape(sketch, c.First)
    if shape is not None and type(shape).__name__ == "ArcOfCircle":
        centre = getattr(shape, "Location", None) or shape.Center
        return ((centre.x, centre.y), shape.FirstParameter,
                shape.LastParameter - shape.FirstParameter)
    return None


def label_turn(c: Any) -> float:
    """How far an angle's label sits round from its arc's middle, radians.

    Nxt keeps it in LabelPosition, which Sketcher does not use for an
    angle (its own drawing keeps the label at the middle). Sketcher's
    default there (10) and anything past half a turn read as 0.
    """
    turn = float(c.LabelPosition)
    return turn if abs(turn) <= math.pi else 0.0


def _arc(vertex: Point, radius: float, start: float, sweep: float
         ) -> list[Point]:
    return [_add(vertex, (math.cos(start + sweep * i / ARC_STEPS),
                          math.sin(start + sweep * i / ARC_STEPS)), radius)
            for i in range(ARC_STEPS + 1)]


def _angle(sketch: Any, c: Any, dim: Dimension) -> bool:
    frame = _angle_frame(sketch, c)
    if frame is None:
        return False
    vertex, start, sweep = frame
    radius = 2 * float(c.LabelDistance)
    arc = _arc(vertex, radius, start, sweep)
    dim.lines = list(zip(arc, arc[1:]))
    turn = 1.0 if sweep * radius >= 0 else -1.0
    first, last = start, start + sweep
    dim.arrows = [
        (arc[0], (turn * math.sin(first), -turn * math.cos(first))),
        (arc[-1], (-turn * math.sin(last), turn * math.cos(last)))]
    spans = _angle_spans(sketch, c)
    for end, angle, span in ((arc[0], first, spans[0]),
                             (arc[-1], last, spans[1])):
        reach = _reach(vertex, angle, radius, span)
        if reach is not None:
            dim.extensions.append((reach, end))
    turn = label_turn(c)
    middle = start + sweep / 2 + turn
    dim.label = _add(vertex, (math.cos(middle), math.sin(middle)), radius)
    # A label turned past an end of the arc: the arc runs on out to it.
    past = abs(turn) - abs(sweep) / 2
    if past > 0:
        forward = (turn >= 0) == (sweep >= 0)
        edge = start + sweep if forward else start
        more = _arc(vertex, radius, edge, math.copysign(past, turn))
        dim.lines += list(zip(more, more[1:]))
    return True


Span = tuple[float, float] | None


def _along_ray(vertex: Point, angle: float, points: tuple[Point, ...]
               ) -> Span:
    """How far the points lie out along a ray from `vertex`: (near, far)."""
    way = (math.cos(angle), math.sin(angle))
    reach = [_dot((p[0] - vertex[0], p[1] - vertex[1]), way) for p in points]
    return min(reach), max(reach)


def _angle_spans(sketch: Any, c: Any) -> tuple[Span, Span]:
    """What lies along each of an angle's two rays, as Sketcher reads it.

    Each span is (near, far) along the ray from the vertex; None for an
    axis, which runs on for ever. A line's angle measures from the
    horizontal through its middle (nothing there but the vertex) to the
    line; an arc's runs out from its rim.
    """
    frame = _angle_frame(sketch, c)
    if frame is None:
        return None, None
    vertex, start, sweep = frame
    if c.Second != NO_GEOMETRY:
        rays = []
        for geo, angle in ((c.First, start), (c.Second, start + sweep)):
            ends = None if geo in AXES else _line_ends(sketch, geo)
            rays.append(None if ends is None
                        else _along_ray(vertex, angle, ends))
        return rays[0], rays[1]
    line = _line_ends(sketch, c.First)
    if line is not None:
        half = math.hypot(line[1][0] - line[0][0],
                          line[1][1] - line[0][1]) / 2
        return (0.0, 0.0), (-half, half)
    shape = _shape(sketch, c.First)
    return (shape.Radius, shape.Radius), (shape.Radius, shape.Radius)


def _reach(vertex: Point, angle: float, radius: float, span: Span
           ) -> Point | None:
    """Where an angle's extension line starts, Sketcher's way.

    It bridges the gap between the arc and the nearer end of what the
    ray measures; when the arc already crosses it, there is none.
    """
    if span is None:
        return None
    near, far = span
    way = (math.cos(angle), math.sin(angle))
    if radius < 0:
        way, near, far, radius = ((-way[0], -way[1]), -far, -near,
                                  -radius)
    if radius > far:
        return _add(vertex, way, far)
    if radius < near:
        return _add(vertex, way, near)
    return None


#: How each kind of dimension is laid out.
LAYOUTS = {"Distance": _distance, "DistanceX": _distance,
           "DistanceY": _distance, "Radius": _radial, "Diameter": _radial,
           "Angle": _angle}


def _fallback_label(sketch: Any, c: Any) -> Point:
    place = sketch_relations.anchor(sketch, c.First)
    return place[0] if place is not None else (0.0, 0.0)


class Moved:
    """A constraint as it reads with its label moved (a drag's preview)."""

    def __init__(self, constraint: Any, distance: float,
                 position: float | None) -> None:
        self._constraint = constraint
        self.LabelDistance = distance
        self.LabelPosition = (constraint.LabelPosition if position is None
                              else position)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._constraint, name)


def _has_decimals(number: str) -> bool:
    """Whether the last separator in `number` is a decimal one.

    A separator met more than once groups thousands ("1,000,000").
    """
    marks = [mark for mark in number if mark in ".,"]
    return bool(marks) and marks.count(marks[-1]) == 1


def compact(text: str) -> str:
    """A value without trailing zeros, and without the unit if it's mm.

    "62.00 mm" reads "62", "40.00°" "40°", "1.50 in" "1.5 in".
    """
    found = VALUE.match(text.strip())
    if found is None:
        return text
    number, unit = found.groups()
    if _has_decimals(number):
        number = number.rstrip("0").rstrip(".,")
    return number if unit in IMPLIED_UNITS else (
        number + unit if unit == "°" else "%s %s" % (number, unit))


def dimension(sketch: Any, index: int, c: Any) -> Dimension:
    """One dimensional constraint with what to draw for it."""
    text = PREFIXES.get(c.Type, "") + compact(datum_text(sketch, c, index))
    dim = Dimension(
        index, text if c.Driving else "(%s)" % text, (0.0, 0.0),
        driving=bool(c.Driving),
        active=bool(getattr(c, "IsActive", True)),
        elements=tuple(geo for geo in (c.First, c.Second,
                                       getattr(c, "Third", NO_GEOMETRY))
                       if geo != NO_GEOMETRY),
        kind=str(c.Type))
    layout = LAYOUTS.get(c.Type)
    laid = False
    with contextlib.suppress(Exception):  # geometry Sketcher rejects
        laid = layout is not None and layout(sketch, c, dim)
    if not laid:
        dim.lines, dim.arrows = [], []
        dim.label = _fallback_label(sketch, c)
    return dim


def dimensions(sketch: Any) -> list[Dimension]:
    """Every dimensional constraint with what to draw for it."""
    return [dimension(sketch, index, c)
            for index, c in enumerate(sketch.Constraints)
            if c.Type in DIMENSIONAL]


def dropped_label(sketch: Any, c: Any, to: Point
                  ) -> tuple[float, float | None] | None:
    """(LabelDistance, LabelPosition) that put a label at `to`.

    As Sketcher's moveConstraint works them out; None where the
    dimension can't be moved. An angle's position is how far its label
    turns from the arc's middle (label_turn), which Nxt alone reads.
    An angle between two lines keeps its side: Sketcher would flip it
    to the supplement.
    """
    if c.Type in ("Distance", "DistanceX", "DistanceY"):
        ends = _distance_ends(sketch, c)
        if ends is None:
            return None
        p1, p2 = ends
        if c.Type == "DistanceX":
            way: Point = (1.0 if p2[0] - p1[0] >= 0 else -1.0, 0.0)
        elif c.Type == "DistanceY":
            way = (0.0, 1.0 if p2[1] - p1[1] >= 0 else -1.0)
        else:
            way = unit(p2[0] - p1[0], p2[1] - p1[1])
        normal = (-way[1], way[0])
        middle = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
        return (_dot((to[0] - p2[0], to[1] - p2[1]), normal),
                _dot((to[0] - middle[0], to[1] - middle[1]), way))
    if c.Type in ("Radius", "Diameter"):
        found = _circle(sketch, c.First)
        if found is None:
            return None
        centre, radius, _default = found
        way = unit(to[0] - centre[0], to[1] - centre[1])
        rim = _add(centre, way, radius)
        return (_dot((to[0] - rim[0], to[1] - rim[1]), way),
                math.atan2(way[1], way[0]))
    if c.Type == "Angle":
        frame = _angle_frame(sketch, c)
        if frame is None:
            return None
        vertex, start, sweep = frame
        turn = math.atan2(to[1] - vertex[1], to[0] - vertex[0]) \
            - (start + sweep / 2)
        turn = math.atan2(math.sin(turn), math.cos(turn))   # (-pi, pi]
        return (math.hypot(to[0] - vertex[0], to[1] - vertex[1]) / 2,
                turn)
    return None
