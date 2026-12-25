"""Where relation pills go on screen so they cover as little as they can.

Each pill has candidate spots, in order of preference: along its element
and on either side of it. A spot's cost is the geometry it covers, then
the pills and labels already placed that it overlaps, then how far down
the preference list it is; the cheapest wins. Pure geometry in screen
pixels: no Qt, no FreeCAD.

Segments and placed boxes sit in grids of square cells so a spot only
tests what is near it.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

Point = tuple[float, float]
Segment = tuple[float, float, float, float]

#: Grid cell size in pixels: about a pill's width.
CELL = 48.0
#: Cost of one geometry segment under a pill, against one overlapped
#: pill or label, against one step down the preference list.
COVERS_GEOMETRY = 100.0
OVERLAPS_PILL = 30.0
LATER_CHOICE = 1.0


@dataclass(frozen=True)
class Box:
    """A pill's rectangle: centre and half sizes, in pixels."""

    x: float
    y: float
    half_width: float
    half_height: float

    def overlaps(self, other: Box) -> bool:
        return (abs(self.x - other.x) < self.half_width + other.half_width
                and abs(self.y - other.y)
                < self.half_height + other.half_height)


def crosses(box: Box, segment: Segment) -> bool:
    """Whether a segment passes through a box (Liang-Barsky clipping)."""
    x1, y1, x2, y2 = segment
    dx, dy = x2 - x1, y2 - y1
    low, high = 0.0, 1.0
    for step, room in ((-dx, x1 - (box.x - box.half_width)),
                       (dx, (box.x + box.half_width) - x1),
                       (-dy, y1 - (box.y - box.half_height)),
                       (dy, (box.y + box.half_height) - y1)):
        if step == 0:
            if room < 0:
                return False
            continue
        t = room / step
        if step < 0:
            low = max(low, t)
        else:
            high = min(high, t)
        if low > high:
            return False
    return True


class Geometry:
    """The sketch's segments on screen, bucketed for nearby lookups."""

    def __init__(self, segments: Iterable[Segment]) -> None:
        self._cells: dict[tuple[int, int], list[Segment]] = {}
        for segment in segments:
            for cell in self._cells_of(*_bounds(segment)):
                self._cells.setdefault(cell, []).append(segment)

    @staticmethod
    def _cells_of(left: float, top: float, right: float, bottom: float
                  ) -> Iterable[tuple[int, int]]:
        for i in range(int(left // CELL), int(right // CELL) + 1):
            for j in range(int(top // CELL), int(bottom // CELL) + 1):
                yield i, j

    def covered(self, box: Box, enough: float = math.inf) -> int:
        """How many segments pass through `box`, counted up to `enough`."""
        near: set[Segment] = set()
        for cell in self._cells_of(box.x - box.half_width,
                                   box.y - box.half_height,
                                   box.x + box.half_width,
                                   box.y + box.half_height):
            near.update(self._cells.get(cell, ()))
        count = 0
        for segment in near:
            if count >= enough:
                break
            count += crosses(box, segment)
        return count


class Taken:
    """The boxes already on screen, bucketed like `Geometry`."""

    def __init__(self, boxes: Iterable[Box]) -> None:
        self._cells: dict[tuple[int, int], list[Box]] = {}
        for box in boxes:
            self.add(box)

    @staticmethod
    def _cells_of(box: Box) -> Iterable[tuple[int, int]]:
        return Geometry._cells_of(box.x - box.half_width,
                                  box.y - box.half_height,
                                  box.x + box.half_width,
                                  box.y + box.half_height)

    def add(self, box: Box) -> None:
        for cell in self._cells_of(box):
            self._cells.setdefault(cell, []).append(box)

    def overlapped(self, box: Box) -> int:
        """How many boxes `box` overlaps."""
        near: dict[int, Box] = {}
        for cell in self._cells_of(box):
            for other in self._cells.get(cell, ()):
                near[id(other)] = other
        return sum(box.overlaps(other) for other in near.values())


def _bounds(segment: Segment) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = segment
    return min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)


def place(spots: list[list[Point]], sizes: list[Point],
          geometry: Geometry, taken: list[Box]) -> list[Point]:
    """The chosen centre for each pill, placed in order.

    `spots[i]` are pill i's candidate centres, best first; `sizes[i]`
    its (width, height). `taken` holds what is already on screen and
    grows with each pill placed.
    """
    on_screen = Taken(taken)
    chosen = []
    for candidates, (width, height) in zip(spots, sizes):
        best: tuple[float, Box] | None = None
        for rank, (x, y) in enumerate(candidates):
            cost = rank * LATER_CHOICE
            cheapest = math.inf if best is None else best[0]
            if cost >= cheapest:
                break       # later spots cost no less
            box = Box(x, y, width / 2, height / 2)
            cost += on_screen.overlapped(box) * OVERLAPS_PILL
            if cost < cheapest:
                cost += COVERS_GEOMETRY * geometry.covered(
                    box, (cheapest - cost) / COVERS_GEOMETRY)
            if cost < cheapest:
                best = (cost, box)
        if best is None:
            chosen.append((0.0, 0.0))
            continue
        taken.append(best[1])
        on_screen.add(best[1])
        chosen.append((best[1].x, best[1].y))
    return chosen
