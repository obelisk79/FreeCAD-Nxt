"""Curvature-continuous (G2) fillet sections.

A rolling ball's arc meets its faces tangent (G1): the curvature jumps
from the face's to the ball's, and reflections break there. In G2 the
arc between the same two contacts is a quintic Bézier whose ends match
each face's curvature across the edge. Its inner control points lie on
the tangent lines from the contacts towards the corner where those lines
meet: the first row `tangent` of the way, the second `curvature` of the
way, lifted off the line just enough to match a curved face.

The contacts stay the ball's, so everything that finds, fits and trims
a round holds unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import FreeCAD as App
import Part

DEGREE = 5
#: Default rows, as fractions of the way from a contact to the corner:
#: about as deep as the ball's arc, its peak curvature close to the ball's.
TANGENT = 0.2
CURVATURE = 0.6
#: Bounds of either row, clear of the contact and of the corner.
LOWEST = 0.05
HIGHEST = 0.95
#: Under this cosine of half the arc's angle, the corner lies too far
#: off to build from, and the ball's arc is kept.
MIN_HALF_COSINE = 0.05
#: Furthest a curved face lifts the second row off the tangent line, as
#: a fraction of the way to the corner: further, the section would wave.
MAX_LIFT = 0.5
#: Shorter than this, relative to the radius, a vector has no direction.
TINY = 1e-12


@dataclass(frozen=True)
class Rows:
    """Where the section's two inner rows of control points lie."""

    tangent: float = TANGENT
    curvature: float = CURVATURE

    def clamped(self) -> Rows:
        """Within bounds, the second row no nearer than the first."""
        first = min(max(self.tangent, LOWEST), HIGHEST)
        return Rows(first, min(max(self.curvature, first), HIGHEST))


def section(touch1: App.Vector, touch2: App.Vector, centre: App.Vector,
            radius: float, rows: Rows,
            bends: tuple[App.Vector | None, App.Vector | None]
            = (None, None)) -> Any:
    """The G2 curve from `touch1` to `touch2`, or None to keep the arc.

    `bends` are the centres of curvature of the faces across the edge at
    each contact; None for a face straight across it.
    """
    out1, out2 = touch1 - centre, touch2 - centre
    halfway = out1 + out2
    cosine = halfway.Length / (2 * radius)
    normal = out1.cross(out2)
    if cosine < MIN_HALF_COSINE or normal.Length < TINY * radius * radius:
        return None
    halfway.normalize()
    normal.normalize()
    corner = centre + halfway * (radius / cosine)
    near1 = _rows(touch1, corner, rows, bends[0], normal)
    near2 = _rows(touch2, corner, rows, bends[1], normal)
    curve = Part.BezierCurve()
    curve.setPoles([touch1, near1[0], near1[1], near2[1], near2[0], touch2])
    # The same curve as a one-span B-spline: OCCT's boolean check aborts
    # on surfaces made from a Bézier.
    return curve.toBSpline().toShape()


def _rows(touch: App.Vector, corner: App.Vector, rows: Rows,
          bend: App.Vector | None, normal: App.Vector
          ) -> tuple[App.Vector, App.Vector]:
    """The two control points beside `touch`, matching the face's bend.

    A quintic's curvature at its end is (n-1)/n times the second point's
    lift off the end tangent over the first leg squared.
    """
    way = corner - touch
    reach = way.Length
    first = touch + way * rows.tangent
    second = touch + way * rows.curvature
    if bend is None:
        return first, second
    towards = bend - touch
    towards -= normal * towards.dot(normal)
    along = App.Vector(way)
    along.normalize()
    across = towards - along * towards.dot(along)
    if towards.Length < TINY * reach or across.Length < TINY * reach:
        return first, second
    leg = rows.tangent * reach
    lift = DEGREE / (DEGREE - 1) * leg * leg / towards.Length
    across.normalize()
    return first, second + across * min(lift, reach * MAX_LIFT)


def hermite(p: App.Vector, m0: App.Vector, q: App.Vector, m1: App.Vector,
            count: int) -> list[App.Vector]:
    """Points on the quintic from `p` to `q` with these end tangents.

    Its second derivative is zero at both ends: it leaves and arrives
    without curvature, G2 to flat faces.
    """
    points = []
    for i in range(count):
        t = i / (count - 1)
        t3, t4, t5 = t ** 3, t ** 4, t ** 5
        points.append(p * (1 - 10 * t3 + 15 * t4 - 6 * t5)
                      + m0 * (t - 6 * t3 + 8 * t4 - 3 * t5)
                      + m1 * (-4 * t3 + 7 * t4 - 3 * t5)
                      + q * (10 * t3 - 15 * t4 + 6 * t5))
    return points
