"""An edited sketch's relations, as plain data for the relation overlay.

Sketcher draws a glyph beside every geometric constraint (coincident,
horizontal, equal ...) with a list of constraint numbers. Nxt's overlay
shows them instead as pills for the elements under the pointer or
selected: one pill per element, glyphs only.

No Qt and no FreeCADGui: a sketch in, tuples of numbers and text out.
Positions are in the sketch's own plane (x, y).
"""

from __future__ import annotations

import contextlib
import math
from dataclasses import dataclass
from typing import Any

from .sketch_state import DIMENSIONAL

#: The glyph a relation's pill shows, by Sketcher's constraint type.
GLYPHS: dict[str, str] = {
    "PointOnObject": "◦",
    "Horizontal": "—",
    "Vertical": "|",
    "Parallel": "∥",
    "Perpendicular": "⟂",
    "Tangent": "⌒",
    "Equal": "=",
    "Symmetric": "><",
    "Block": "▪",
    "InternalAlignment": "⊙",
}
#: Relations left out of the pills: every joined end has one, and the
#: joint itself shows it.
UNSHOWN = frozenset({"Coincident"})
#: A constraint type not named above.
OTHER_GLYPH = "?"
#: Sketcher's GeoUndef: a constraint's unused geometry slot.
NO_GEOMETRY = -2000
#: Where a circle without an arc's ends carries its pill.
CIRCLE_ANGLE = math.pi / 4
#: Where along an element its pill is tried, best first.
SHARES = (0.5, 0.3, 0.7, 0.15, 0.85)
#: Eighth-turns from CIRCLE_ANGLE a circle's pill is tried at, best first.
CIRCLE_TURNS = (0, 1, -1, 2, -2, 3, -3, 4)
#: Segments a curve is drawn with when testing what a pill covers.
CURVE_STEPS = 24
#: The way out from a point, which has no side of its own.
DIAGONAL = (math.sqrt(0.5), math.sqrt(0.5))
#: Sketcher's selection-name prefixes, longest first where one holds another.
NAME_PREFIXES = ("ExternalEdge", "Edge", "Vertex", "Constraint", "H_Axis",
                 "V_Axis", "RootPoint")
#: External geometry's indices count down from this one (GeoEnum::RefExt).
FIRST_EXTERNAL = -3

Point = tuple[float, float]


@dataclass(frozen=True)
class Relation:
    """One geometric constraint: its index and the elements it ties."""

    index: int
    glyph: str
    elements: tuple[int, ...]


@dataclass(frozen=True)
class Pill:
    """One relation's glyph, shown beside one of its elements."""

    element: int
    at: Point
    outward: Point
    glyphs: str
    indices: tuple[int, ...]
    #: Every place the pill may go, best first (`at` is the first).
    spots: tuple[tuple[Point, Point], ...] = ()
    #: Every element the relation ties, for highlighting and selecting.
    ties: tuple[int, ...] = ()


def relations(sketch: Any) -> list[Relation]:
    """Every constraint that holds no value and gets a pill, in order."""
    found = []
    for index, constraint in enumerate(sketch.Constraints):
        if constraint.Type in DIMENSIONAL or constraint.Type in UNSHOWN:
            continue
        slots = (getattr(constraint, name, NO_GEOMETRY)
                 for name in ("First", "Second", "Third"))
        found.append(Relation(
            index, GLYPHS.get(constraint.Type, OTHER_GLYPH),
            tuple(geo for geo in slots if geo != NO_GEOMETRY)))
    return found


def element_name(name: str) -> str:
    """Sketcher's element name in its usual case: "Edge5", "Constraint2".

    In an edit, FreeCAD can hand selections over mapped and lowercase
    (";g255.edge5"): the last part is kept and its prefix re-cased.
    """
    name = name.rsplit(".", 1)[-1]
    for prefix in NAME_PREFIXES:
        if name.lower().startswith(prefix.lower()):
            return prefix + name[len(prefix):]
    return name


def element_of(sketch: Any, name: str) -> int | None:
    """The geometry index Sketcher's element name `name` refers to.

    "Edge3" is geometry 2, "ExternalEdge1" is -3; a vertex is its
    geometry's. None for names that are no element here: a constraint,
    the root point and the axes, which are the sketch's frame.
    """
    name = element_name(name)
    for prefix, first in (("ExternalEdge", FIRST_EXTERNAL), ("Edge", 0)):
        if name.startswith(prefix) and name[len(prefix):].isdigit():
            number = int(name[len(prefix):])
            return first + 1 - number if first < 0 else number - 1
    if name.startswith("Vertex") and name[6:].isdigit():
        try:
            return int(sketch.getGeoVertexIndex(int(name[6:]) - 1)[0])
        except Exception:  # noqa: BLE001 - a vertex the sketch lost
            return None
    return None


def unit(x: float, y: float) -> Point:
    """(x, y) scaled to length 1; a diagonal when it has none."""
    length = math.hypot(x, y)
    return (x / length, y / length) if length else DIAGONAL


def _along(shape: Any, kind: str, share: float) -> tuple[Point, Point]:
    """The point `share` of the way along a curve, and the way out."""
    if kind == "LineSegment":
        start, end = shape.StartPoint, shape.EndPoint
        normal = unit(start.y - end.y, end.x - start.x)
        return ((start.x + (end.x - start.x) * share,
                 start.y + (end.y - start.y) * share), normal)
    first, last = shape.FirstParameter, shape.LastParameter
    if hasattr(shape, "Radius"):
        centre = getattr(shape, "Location", None) or shape.Center
        angle = first + (last - first) * share
        out = (math.cos(angle), math.sin(angle))
        return ((centre.x + shape.Radius * out[0],
                 centre.y + shape.Radius * out[1]), out)
    point = shape.value(first + (last - first) * share)
    return (point.x, point.y), DIAGONAL


def anchors(sketch: Any, geo: int) -> list[tuple[Point, Point]]:
    """Places an element's pill may go, best first, each with its way out.

    Along a line or an arc from the middle outwards; around a circle
    from CIRCLE_ANGLE; the point itself. None for the axes and external
    geometry, which have no pill.
    """
    if not 0 <= geo < len(sketch.Geometry):
        return []
    shape = sketch.Geometry[geo]
    kind = type(shape).__name__
    if kind == "Point":
        return [((shape.X, shape.Y), DIAGONAL)]
    if kind == "Circle":
        return [_circle_spot(shape, CIRCLE_ANGLE + turn * math.pi / 4)
                for turn in CIRCLE_TURNS]
    try:
        return [_along(shape, kind, share) for share in SHARES]
    except Exception:  # noqa: BLE001 - a curve type without parameters
        return []


def _circle_spot(shape: Any, angle: float) -> tuple[Point, Point]:
    centre = getattr(shape, "Location", None) or shape.Center
    out = (math.cos(angle), math.sin(angle))
    return ((centre.x + shape.Radius * out[0],
             centre.y + shape.Radius * out[1]), out)


def anchor(sketch: Any, geo: int) -> tuple[Point, Point] | None:
    """An element's first-choice pill place and way out, or None."""
    found = anchors(sketch, geo)
    return found[0] if found else None


def outline(sketch: Any) -> dict[int, list[Point]]:
    """Each element as a polyline in the sketch's plane, by geometry index.

    Points have none.
    """
    lines: dict[int, list[Point]] = {}
    for geo, shape in enumerate(sketch.Geometry):
        kind = type(shape).__name__
        with_ends = kind == "LineSegment"
        steps = 1 if with_ends else CURVE_STEPS
        with contextlib.suppress(Exception):  # curves without parameters
            if kind == "Point":
                continue
            if kind == "Circle":
                lines[geo] = [
                    _circle_spot(shape, 2 * math.pi * i / steps)[0]
                    for i in range(steps + 1)]
                continue
            lines[geo] = [_along(shape, kind, i / steps)[0]
                          for i in range(steps + 1)]
    return lines


def pills(sketch: Any, found: list[Relation], focus: set[int] | None
          ) -> list[Pill]:
    """The pills to show: for the focused elements, or every element.

    One per relation and element: with `focus` None beside the
    relation's first element, otherwise beside each focused one it ties.
    """
    shown = []
    for relation in found:
        owners = (relation.elements[:1] if focus is None
                  else [geo for geo in relation.elements if geo in focus])
        for geo in owners:
            spots = anchors(sketch, geo)
            if spots:
                shown.append(Pill(geo, spots[0][0], spots[0][1],
                                  relation.glyph, (relation.index,),
                                  tuple(spots), relation.elements))
    return shown
