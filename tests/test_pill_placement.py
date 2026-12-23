"""Relation pills placed clear of geometry (pill_placement).

Run with: python3 tests/test_pill_placement.py
"""

from __future__ import annotations

import itertools
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from freecad.nxt.tools import pill_placement as pp  # noqa: E402

SIZE = (40.0, 20.0)


class CrossingTests(unittest.TestCase):
    def test_a_segment_through_the_box(self) -> None:
        self.assertTrue(pp.crosses(pp.Box(0, 0, 10, 5), (-50, 0, 50, 0)))

    def test_a_segment_beside_the_box(self) -> None:
        self.assertFalse(pp.crosses(pp.Box(0, 0, 10, 5), (-50, 9, 50, 9)))

    def test_a_segment_ending_inside(self) -> None:
        self.assertTrue(pp.crosses(pp.Box(0, 0, 10, 5), (0, 0, 80, 80)))


class PlacementTests(unittest.TestCase):
    def test_first_choice_when_it_is_clear(self) -> None:
        geometry = pp.Geometry([(0, 0, 200, 0)])
        chosen = pp.place([[(100, -30), (100, 30)]], [SIZE], geometry, [])
        self.assertEqual(chosen, [(100, -30)])

    def test_moves_off_a_line_in_the_way(self) -> None:
        geometry = pp.Geometry([(0, -30, 200, -30)])
        chosen = pp.place([[(100, -30), (100, 30)]], [SIZE], geometry, [])
        self.assertEqual(chosen, [(100, 30)])

    def test_pills_avoid_each_other(self) -> None:
        geometry = pp.Geometry([])
        spots = [[(0, 0), (0, 60)], [(0, 0), (0, 60)]]
        chosen = pp.place(spots, [SIZE, SIZE], geometry, [])
        self.assertEqual(chosen, [(0, 0), (0, 60)])

    def test_labels_already_there_count(self) -> None:
        taken = [pp.Box(0, 0, 30, 10)]
        chosen = pp.place([[(0, 0), (0, 60)]], [SIZE], pp.Geometry([]),
                          taken)
        self.assertEqual(chosen, [(0, 60)])

    def test_least_covered_when_nothing_is_clear(self) -> None:
        geometry = pp.Geometry([(-100, 0, 100, 0), (-100, 4, 100, 4),
                                (-100, 60, 100, 60)])
        chosen = pp.place([[(0, 0), (0, 60)]], [SIZE], geometry, [])
        self.assertEqual(chosen, [(0, 60)])

    def test_the_search_ends_at_a_clear_spot(self) -> None:
        geometry = pp.Geometry([(-100, 0, 100, 0)])
        spots = [(0.0, 0.0), *((0.0, 60.0 * i) for i in range(1, 9))]
        with mock.patch.object(geometry, "covered",
                               wraps=geometry.covered) as covered:
            chosen = pp.place([spots], [SIZE], geometry, [])
        self.assertEqual(chosen, [(0, 60)])
        self.assertEqual(covered.call_count, 2)

    def test_the_cheapest_spot_of_all_wins(self) -> None:
        """What the shortened search picks costs no more than any spot."""
        spread = (i * i * 37 % 301 for i in itertools.count(1))
        segments = [tuple(itertools.islice(spread, 4)) for _ in range(40)]
        geometry, taken = pp.Geometry(segments), []
        for _ in range(60):
            spots = [tuple(itertools.islice(spread, 2)) for _ in range(12)]
            before = pp.Taken(taken)
            boxes = [pp.Box(x, y, SIZE[0] / 2, SIZE[1] / 2)
                     for x, y in spots]
            costs = [sum(pp.crosses(box, s) for s in segments)
                     * pp.COVERS_GEOMETRY
                     + before.overlapped(box) * pp.OVERLAPS_PILL
                     + rank * pp.LATER_CHOICE
                     for rank, box in enumerate(boxes)]
            chosen = pp.place([spots], [SIZE], geometry, taken)
            self.assertEqual(chosen, [spots[costs.index(min(costs))]])


if __name__ == "__main__":
    unittest.main()
