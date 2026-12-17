"""The relation overlay's reading of a sketch (sketch_relations).

Run with: python3 tests/test_sketch_relations.py
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402

App, Gui = fakes.install()

from freecad.nxt.tools import sketch_dimensions as dims  # noqa: E402
from freecad.nxt.tools import sketch_relations as rel  # noqa: E402

UNSET = rel.NO_GEOMETRY


def vec(x: float, y: float) -> Any:
    return SimpleNamespace(x=x, y=y)


class LineSegment:
    def __init__(self, start: tuple[float, float],
                 end: tuple[float, float]) -> None:
        self.StartPoint, self.EndPoint = vec(*start), vec(*end)


class Circle:
    def __init__(self, x: float, y: float, radius: float) -> None:
        self.Location, self.Radius = vec(x, y), radius


class Constraint:
    def __init__(self, kind: str, first: int, second: int = UNSET,
                 value: float = 0.0, label_distance: float = 0.0,
                 label_position: float = 0.0, first_pos: int = 0,
                 second_pos: int = 0) -> None:
        self.Type, self.First, self.Second, self.Third = (
            kind, first, second, UNSET)
        self.FirstPos, self.SecondPos = first_pos, second_pos
        self.Value, self.Driving, self.IsActive = value, True, True
        self.LabelDistance, self.LabelPosition = (label_distance,
                                                  label_position)


class Sketch:
    """A horizontal line, a vertical line and a circle on the second."""

    def __init__(self) -> None:
        self.Geometry = [LineSegment((0, 0), (10, 0)),
                         LineSegment((10, 0), (10, 10)),
                         Circle(10, 10, 2)]
        #: The two axes, then an external line (-3, y = 5) and circle (-4).
        self.ExternalGeo = [LineSegment((0, 0), (1, 0)),
                            LineSegment((0, 0), (0, 1)),
                            LineSegment((0, 5), (20, 5)),
                            Circle(30, 0, 5)]
        self.Constraints = [Constraint("Horizontal", 0),
                            Constraint("Distance", 0),
                            Constraint("Coincident", 0, 1),
                            Constraint("Vertical", 1),
                            Constraint("PointOnObject", 2, 1),
                            Constraint("Radius", 2)]

    def getPoint(self, geo: int, pos: int) -> Any:  # noqa: N802
        shape = self.Geometry[geo]
        point = shape.StartPoint if pos == 1 else shape.EndPoint
        return vec(point.x, point.y)

    def getGeoVertexIndex(self, vertex: int) -> tuple[int, int]:  # noqa: N802
        return [(0, 1), (0, 2), (1, 2)][vertex]


class RelationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sketch = Sketch()
        self.found = rel.relations(self.sketch)

    def test_dimensions_are_left_to_sketcher(self) -> None:
        self.assertEqual([r.index for r in self.found], [0, 3, 4])

    def test_unused_slots_are_dropped(self) -> None:
        self.assertEqual(self.found[0].elements, (0,))
        self.assertEqual(self.found[2].elements, (2, 1))

    def test_element_names(self) -> None:
        cases = {"Edge1": 0, "Sketch.Edge3": 2, "ExternalEdge1": -3,
                 "ExternalEdge2": -4, "H_Axis": None, "V_Axis": None,
                 "Vertex3": 1,
                 "Constraint2": None, "RootPoint": None}
        for name, geo in cases.items():
            self.assertEqual(rel.element_of(self.sketch, name), geo, name)

    def test_mapped_lowercase_names(self) -> None:
        self.assertEqual(rel.element_name(";g255.edge5"), "Edge5")
        self.assertEqual(rel.element_name("Body.Sketch.constraint3"),
                         "Constraint3")
        self.assertEqual(rel.element_of(self.sketch, ";g1.edge2"), 1)

    def test_line_anchor_is_its_middle_with_a_normal(self) -> None:
        at, out = rel.anchor(self.sketch, 0)  # type: ignore[misc]
        self.assertEqual(at, (5.0, 0.0))
        self.assertAlmostEqual(abs(out[1]), 1.0)

    def test_circle_anchor_is_on_the_circle(self) -> None:
        at, _out = rel.anchor(self.sketch, 2)  # type: ignore[misc]
        self.assertAlmostEqual(math.hypot(at[0] - 10, at[1] - 10), 2.0)

    def test_axes_have_no_anchor(self) -> None:
        self.assertIsNone(rel.anchor(self.sketch, -1))

    def test_focus_shows_each_relation_of_the_element_alone(self) -> None:
        shown = rel.pills(self.sketch, self.found, {1})
        self.assertEqual([(p.indices, p.glyphs) for p in shown],
                         [((3,), "|"), ((4,), "◦")])
        self.assertEqual(shown[1].ties, (2, 1))

    def test_everything_shows_each_relation_once(self) -> None:
        shown = rel.pills(self.sketch, self.found, None)
        indices = sorted(i for pill in shown for i in pill.indices)
        self.assertEqual(indices, [0, 3, 4])

    def test_no_focus_no_pills(self) -> None:
        self.assertEqual(rel.pills(self.sketch, self.found, set()), [])


class DimensionTests(unittest.TestCase):
    def laid(self, constraint: Constraint) -> dims.Dimension:
        sketch = Sketch()
        sketch.Constraints = [constraint]
        return dims.dimensions(sketch)[0]

    def test_relations_are_not_dimensions(self) -> None:
        sketch = Sketch()
        self.assertEqual([d.index for d in dims.dimensions(sketch)], [1, 5])

    def test_line_length_sits_out_by_its_label_distance(self) -> None:
        dim = self.laid(Constraint("Distance", 0, value=10,
                                   label_distance=3, label_position=1))
        self.assertEqual(dim.text, "10")
        self.assertAlmostEqual(dim.label[0], 6.0)
        self.assertAlmostEqual(dim.label[1], 3.0)
        self.assertEqual(len(dim.lines), 1)
        self.assertEqual(len(dim.extensions), 2)
        self.assertEqual(len(dim.arrows), 2)

    def test_horizontal_distance_between_points(self) -> None:
        dim = self.laid(Constraint("DistanceX", 0, 1, value=10,
                                   first_pos=1, second_pos=2))
        (a, b), = dim.lines
        self.assertAlmostEqual(a[1], b[1])
        self.assertAlmostEqual(b[0] - a[0], 10.0)

    def test_unplaced_radius_points_along_x(self) -> None:
        dim = self.laid(Constraint("Radius", 2, value=2,
                                   label_position=dims.UNPLACED))
        self.assertEqual(dim.text, "R2")
        self.assertEqual(dim.arrows[0], ((12.0, 10.0), (1.0, 0.0)))

    def test_radial_leader_ends_on_the_rim(self) -> None:
        for kind in ("Radius", "Diameter"):
            dim = self.laid(Constraint(kind, 2, value=2, label_distance=3,
                                       label_position=0.0))
            self.assertEqual(dim.lines, [((15.0, 10.0), (12.0, 10.0))])
            self.assertEqual(dim.arrows, [((12.0, 10.0), (-1.0, 0.0))])

    def test_angle_to_the_axis_has_an_arc(self) -> None:
        dim = self.laid(Constraint("Angle", -1, 1, value=math.pi / 2,
                                   label_distance=2))
        self.assertEqual(len(dim.lines), dims.ARC_STEPS)
        # The arc crosses the line; the axis runs on: no extensions.
        self.assertEqual(dim.extensions, [])
        self.assertAlmostEqual(math.hypot(dim.label[0] - 10,
                                          dim.label[1]), 4.0)

    def test_angle_extension_bridges_the_gap_to_the_line(self) -> None:
        dim = self.laid(Constraint("Angle", -1, 1, value=math.pi / 2,
                                   label_distance=8))
        (start, end), = dim.extensions
        self.assertAlmostEqual(start[0], 10.0)
        self.assertAlmostEqual(start[1], 10.0)
        self.assertAlmostEqual(end[1], 16.0)

    def test_a_label_slid_past_an_end_extends_the_line(self) -> None:
        inside = self.laid(Constraint("Distance", 0, value=10,
                                      label_distance=3, label_position=1))
        self.assertEqual(len(inside.lines), 1)
        past = self.laid(Constraint("Distance", 0, value=10,
                                    label_distance=3, label_position=8))
        (_a, b), (start, end) = past.lines
        self.assertEqual(start, b)
        self.assertAlmostEqual(end[0], past.label[0])
        self.assertAlmostEqual(end[1], past.label[1])

    def test_an_angle_label_turned_past_the_arc_extends_it(self) -> None:
        inside = self.laid(Constraint("Angle", -1, 1, value=math.pi / 2,
                                      label_distance=2, label_position=0.3))
        self.assertEqual(len(inside.lines), dims.ARC_STEPS)
        past = self.laid(Constraint("Angle", -1, 1, value=math.pi / 2,
                                    label_distance=2, label_position=1.2))
        self.assertEqual(len(past.lines), 2 * dims.ARC_STEPS)
        self.assertAlmostEqual(past.lines[-1][1][0], past.label[0])
        self.assertAlmostEqual(past.lines[-1][1][1], past.label[1])

    def test_sketchers_default_angle_position_reads_as_the_middle(
            self) -> None:
        dim = self.laid(Constraint("Angle", -1, 1, value=math.pi / 2,
                                   label_distance=2, label_position=10.0))
        self.assertEqual(len(dim.lines), dims.ARC_STEPS)

    def test_reference_dimension_in_brackets(self) -> None:
        constraint = Constraint("Distance", 0, value=10)
        constraint.Driving = False
        self.assertEqual(self.laid(constraint).text, "(10)")

    def test_point_to_external_line_is_laid_out(self) -> None:
        # The external line is numbered -3; it was looked up in Geometry
        # and the dimension drew no lines (only its label, misplaced).
        dim = self.laid(Constraint("Distance", 1, -3, value=5,
                                   first_pos=1))
        self.assertNotEqual(dim.lines, [])
        ends = [point for line in dim.extensions for point in line]
        self.assertTrue(any(abs(y - 5.0) < 1e-9 for _x, y in ends))

    def measured(self, constraint: Constraint) -> list[tuple[float, float]]:
        """Where the extension lines meet the geometry."""
        dim = self.laid(constraint)
        self.assertNotEqual(dim.lines, [])
        return [line[0] for line in dim.extensions]

    def test_point_to_external_circle_meets_its_rim(self) -> None:
        # Point (10, 0) to the circle at (30, 0), r 5: rim at (25, 0).
        ends = self.measured(Constraint("Distance", 1, -4, value=15,
                                        first_pos=1))
        self.assertTrue(any(abs(x - 25) < 1e-9 and abs(y) < 1e-9
                            for x, y in ends))

    def test_circle_to_circle_runs_rim_to_rim(self) -> None:
        # Circle (10, 10) r 2 to circle (30, 0) r 5.
        ends = self.measured(Constraint("Distance", 2, -4, value=1))
        rims = [math.hypot(x - 10, y - 10) for x, y in ends] + [
            math.hypot(x - 30, y) for x, y in ends]
        self.assertTrue(any(abs(r - 2) < 1e-9 for r in rims))
        self.assertTrue(any(abs(r - 5) < 1e-9 for r in rims))

    def test_circle_to_external_line_runs_square_to_it(self) -> None:
        # Circle (10, 10) r 2 to the line y = 5: rim (10, 8), foot (10, 5).
        ends = self.measured(Constraint("Distance", 2, -3, value=3))
        for x, _y in ends:
            self.assertAlmostEqual(x, 10.0)
        # Measured from the line to the circle, as Sketcher does: the
        # other way round, its label moved opposite to the pointer.
        self.assertAlmostEqual(ends[0][1], 5.0)
        self.assertAlmostEqual(ends[1][1], 8.0)

    def test_unknown_layout_keeps_its_label(self) -> None:
        # Two whole lines: no shortest way Sketcher would draw.
        dim = self.laid(Constraint("Distance", 0, 1, value=1))
        self.assertEqual(dim.lines, [])
        self.assertIsNotNone(dim.label)


class CompactTests(unittest.TestCase):
    def test_values(self) -> None:
        cases = {"62.00 mm": "62", "40.00°": "40°", "1.50 in": "1.5 in",
                 "12,70 mm": "12,7", "1,000.50 mm": "1,000.5",
                 "1.000.000 mm": "1.000.000", "-3.00 mm": "-3"}
        for text, short in cases.items():
            self.assertEqual(dims.compact(text), short, text)


class DropTests(unittest.TestCase):
    """A label dropped at a point is then drawn at that point."""

    def lands(self, constraint: Constraint, to: tuple[float, float]
              ) -> tuple[float, float]:
        sketch = Sketch()
        sketch.Constraints = [constraint]
        dropped = dims.dropped_label(sketch, constraint, to)
        if dropped is None:
            self.fail("the label had nowhere to land")
        moved = dims.Moved(constraint, *dropped)
        return dims.dimension(sketch, 0, moved).label

    def test_distance(self) -> None:
        for kind in ("Distance", "DistanceX", "DistanceY"):
            at = self.lands(Constraint(kind, 0, value=10), (3.0, -4.0))
            self.assertAlmostEqual(at[0], 3.0, msg=kind)
            self.assertAlmostEqual(at[1], -4.0, msg=kind)

    def test_radius(self) -> None:
        at = self.lands(Constraint("Radius", 2, value=2), (10.0, 16.0))
        self.assertAlmostEqual(at[0], 10.0)
        self.assertAlmostEqual(at[1], 16.0)

    def test_angle_moves_its_arc_out(self) -> None:
        at = self.lands(Constraint("Angle", -1, 1, value=math.pi / 2),
                        (10.0, 6.0))
        self.assertAlmostEqual(math.hypot(at[0] - 10, at[1]), 6.0)

    def test_angle_label_turns_round_its_arc(self) -> None:
        # the arc from the axis to line 1 runs from 0 to 90 degrees
        at = self.lands(Constraint("Angle", -1, 1, value=math.pi / 2),
                        (16.0, 0.0))
        self.assertAlmostEqual(at[0], 16.0)
        self.assertAlmostEqual(at[1], 0.0)

    def test_relations_do_not_move(self) -> None:
        sketch = Sketch()
        self.assertIsNone(dims.dropped_label(
            sketch, sketch.Constraints[0], (1.0, 1.0)))


if __name__ == "__main__":
    unittest.main()
