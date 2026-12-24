"""Tracing a face picked on a Body back to the feature that made it.

The element histories here are the ones FreeCAD 26.3 reported for a Body
of Pad, Pocket (ID 0x13), Pocket001 (0x16) and Pocket002, the tip.

Run with: python3 tests/test_picking.py
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from freecad.nxt.tree import picking  # noqa: E402


class Shape:
    """A shape's element map: name -> (owner ID, name before)."""

    def __init__(self, history: dict[str, tuple[int, str]]) -> None:
        self.history = history

    def getElementHistory(self, name: str) -> Any:
        if name not in self.history:
            return None
        owner, before = self.history[name]
        return (owner, before, [])


class Obj:
    def __init__(self, doc: Doc, name: str, ident: int,
                 history: dict[str, tuple[int, str]] | None = None) -> None:
        self.Document, self.Name, self.ID = doc, name, ident
        self.Shape = Shape(history or {})
        self.children: dict[str, Obj] = {}
        doc.Objects.append(self)

    def isDerivedFrom(self, type_name: str) -> bool:
        if self.Name.startswith("Sketch"):
            return type_name in ("Part::Feature", "Part::Part2DObject")
        return type_name in ("Part::Feature", "PartDesign::Feature")

    def getSubObject(self, subname: str,
                     retType: int = 0) -> Any:  # noqa: N803 - FreeCAD API
        return self.children.get(subname.split(".", 1)[0], self)


class Doc:
    def __init__(self) -> None:
        self.Objects: list[Obj] = []

    def getObject(self, name: str) -> Obj | None:
        return next((o for o in self.Objects if o.Name == name), None)


# Pocket001's own face: generated (;:G) from Sketch003's edges (0xf).
OWN = ";#134:46b;:H16,F"
# Made by Pocket (;:H13), then cut again (;:M) by Pocket001.
CHANGED = ";#132:467;:H16,F"
BEFORE_CHANGED = "#b8:1127;:M;CUT;:H13:7,F"
# Made by the Pad, passed on untouched by Pocket and Pocket001.
CARRIED = ";#12c:463;:H16,F"


def body() -> Doc:
    doc = Doc()
    top = Obj(doc, "Body", 1)
    Obj(doc, "Sketch002", 0x0d)
    Obj(doc, "Sketch003", 0x0f)
    Obj(doc, "Pad", 0x0a)
    Obj(doc, "Pocket", 0x13, {
        BEFORE_CHANGED: (0x13, "#a1:22;:G;XTR;:Hd:7,F")})
    Obj(doc, "Pocket001", 0x16)
    tip = Obj(doc, "Pocket002", 0x17, {
        OWN: (-0x16, "#85:4401;:G0;XTR;:Hf:8,F"),
        CHANGED: (0x16, BEFORE_CHANGED),
        ";#99:1;:H17,F": (0x17, "#98:2;:G;XTR;:Hf:8,F"),
    })
    top.children["Pocket002"] = tip
    return doc


class TargetTests(unittest.TestCase):

    def test_a_face_made_by_an_earlier_feature(self) -> None:
        self.assertEqual(picking.target(
            body(), "Body", "Pocket002." + OWN + ".Face23"), "Pocket001")

    def test_a_face_changed_later_goes_back_to_its_maker(self) -> None:
        self.assertEqual(picking.target(
            body(), "Body", "Pocket002." + CHANGED + ".Face22"), "Pocket")

    def test_a_face_carried_through_goes_back_to_its_maker(self) -> None:
        # Pocket001 passed the face on untouched: a bare tag, no marker.
        doc = body()
        doc.getObject("Pocket002").Shape.history[CARRIED] = (
            0x16, "#ac:1123;:H13,F")
        doc.getObject("Pocket").Shape.history["#ac:1123;:H13,F"] = (
            0x13, "#9a:40;:M;CUT;:Ha:7,F")
        doc.getObject("Pad").Shape.history["#9a:40;:M;CUT;:Ha:7,F"] = (
            0x0a, "#88:1;:G;XTR;:H9:7,F")
        self.assertEqual(picking.target(
            doc, "Body", "Pocket002." + CARRIED + ".Face5"), "Pad")

    def test_the_walk_stops_where_history_ends(self) -> None:
        doc = body()
        doc.getObject("Pocket").Shape.history = {}
        self.assertEqual(picking.target(
            doc, "Body", "Pocket002." + CHANGED + ".Face22"), "Pocket")

    def test_the_tips_own_face_stays_on_the_tip(self) -> None:
        self.assertEqual(picking.target(
            body(), "Body", "Pocket002.;#99:1;:H17,F.Face1"), "Pocket002")

    def test_no_element_map_falls_back_to_what_was_picked(self) -> None:
        self.assertEqual(picking.target(body(), "Body", "Pocket002.Face9"),
                         "Pocket002")

    def test_the_tag_in_the_name_when_freecad_has_no_history(self) -> None:
        self.assertEqual(picking.target(
            body(), "Body", "Pocket002.;#77:7;:H16,F.Face3"), "Pocket001")

    def test_an_object_without_an_element(self) -> None:
        self.assertEqual(picking.target(body(), "Body", ""), "Body")
        self.assertEqual(picking.target(body(), "Body", "Pocket002."),
                         "Pocket002")

    def test_an_unknown_object(self) -> None:
        self.assertIsNone(picking.target(body(), "Nothing", "Face1"))


class Plane:
    """The plane at a height, by x and y."""

    TypeId = "Part::GeomPlane"

    def __init__(self, z: float) -> None:
        self.z = z

    def value(self, u: float, v: float) -> tuple[float, float, float]:
        return u, v, self.z

    def parameter(self, point: Any) -> tuple[float, float]:
        return point[0], point[1]

    def projectPoint(self, point: Any,
                     _what: str) -> float:  # noqa: N802
        return float(abs(point[2] - self.z))


class Bent(Plane):
    """Another kind of surface, as flat as the first."""

    TypeId = "Part::GeomBSplineSurface"


class Rect:
    """A face from (x0, y0) to (x1, y1), less a corner that is cut off."""

    ShapeType = "Face"

    def __init__(self, x0: float, y0: float, x1: float, y1: float,
                 z: float = 0, kind: type = Plane, hole: bool = False
                 ) -> None:
        self.sides, self.hole = (x0, y0, x1, y1), hole
        self.Surface = kind(z)
        self.ParameterRange = (x0, x1, y0, y1)
        self.Vertexes = [types.SimpleNamespace(Point=(x, y, z))
                         for x in (x0, x1) for y in (y0, y1)]
        self.BoundBox = types.SimpleNamespace(
            XMin=x0, YMin=y0, ZMin=z, XMax=x1, YMax=y1, ZMax=z)
        self.measured = 0

    def isPartOfDomain(self, u: float, v: float) -> bool:  # noqa: N802
        x0, y0, x1, y1 = self.sides
        return not self.hole and x0 <= u <= x1 and y0 <= v <= y1

    def distToShape(self, other: Rect) -> tuple[float]:  # noqa: N802
        self.measured += 1
        a, b = self.sides, other.sides
        return (max(b[0] - a[2], a[0] - b[2], b[1] - a[3],
                    a[1] - b[3], 0.0),)


class Solid:
    """A feature with faces; reading them is counted."""

    def __init__(self, *faces: Rect) -> None:
        self.Document = types.SimpleNamespace(Name="Doc")
        self.Name = "Solid%x" % id(self)
        self.faces = list(faces)
        self.read = 0
        self.BoundBox = types.SimpleNamespace(DiagonalLength=100.0)

    @property
    def Shape(self) -> Solid:  # noqa: N802
        return self

    @property
    def Faces(self) -> list[Rect]:  # noqa: N802
        self.read += 1
        return self.faces

    def findSubShape(self, face: Rect) -> tuple[str, int]:  # noqa: N802
        return "Face", next((i + 1 for i, f in enumerate(self.faces)
                             if f is face), 0)


class MakerTests(unittest.TestCase):
    """Whether a feature has a picked face, or one it is a piece of."""

    def holds(self, solid: Solid, face: Rect) -> bool:
        """The same for one click as for a pick late in a burst."""
        once = picking.Makers().holds(solid, face)
        makers = picking.Makers()
        for _pick in range(3):
            self.assertEqual(makers.holds(solid, face), once)
        return once

    def test_its_own_face_needs_no_look_at_the_others(self) -> None:
        own = Rect(0, 0, 10, 10)
        solid = Solid(own, Rect(0, 0, 10, 10, 5))
        self.assertTrue(self.holds(solid, own))
        self.assertEqual(solid.read, 0)

    def test_a_piece_of_a_face_without_measuring(self) -> None:
        whole = Rect(0, 0, 10, 10)
        self.assertTrue(self.holds(Solid(whole), Rect(2, 2, 4, 4)))
        self.assertEqual(whole.measured, 0)

    def test_a_piece_whose_corners_lie_outside_is_measured(self) -> None:
        for kind in (Plane, Bent):
            whole = Rect(4, 4, 6, 6, kind=kind)
            self.assertTrue(self.holds(Solid(whole),
                                       Rect(0, 0, 10, 10, kind=kind)))
            self.assertGreater(whole.measured, 0)

    def test_faces_apart_on_one_plane(self) -> None:
        far = Rect(50, 0, 60, 10)
        self.assertFalse(self.holds(Solid(far), Rect(0, 0, 10, 10)))
        self.assertEqual(far.measured, 0)       # their boxes tell

    def test_a_mesh_that_cuts_corners_hides_no_touch(self) -> None:
        # The box of a curved face, as measured on its mesh, is short.
        bent = Rect(0, 0, 10, 10, kind=Bent, hole=True)
        bent.BoundBox.XMax = 9.5
        self.assertTrue(self.holds(Solid(bent),
                                   Rect(9.8, 0, 20, 10, kind=Bent)))

    def test_other_surfaces_do_not_count(self) -> None:
        self.assertFalse(self.holds(Solid(Rect(0, 0, 10, 10, z=1)),
                                    Rect(0, 0, 10, 10)))
        self.assertFalse(self.holds(Solid(Rect(0, 0, 10, 10, kind=Bent)),
                                    Rect(0, 0, 10, 10)))

    def test_a_burst_reads_the_faces_twice_at_most(self) -> None:
        solid = Solid(*(Rect(i, 0, i + 1, 1) for i in range(20)))
        makers = picking.Makers()
        for i in range(20):
            self.assertTrue(makers.holds(solid, Rect(i, 0, i + 1, 1)))
        self.assertEqual(solid.read, 2)

    def test_a_shape_that_cannot_be_read_holds_nothing(self) -> None:
        self.assertFalse(picking.Makers().holds(
            types.SimpleNamespace(Name="X"), Rect(0, 0, 1, 1)))


class PickTests(unittest.TestCase):

    def entry(self) -> Any:
        return types.SimpleNamespace(
            Object=types.SimpleNamespace(Name="Body"),
            SubElementNames=["Pocket002.;#12:3;:H9,F.Face2",
                             "Pocket002." + OWN + ".Face23"])

    def full_pick(self, top: str, sub: str, entries: list[Any]
                  ) -> tuple[str, str]:
        return picking.Selected(entries).full_pick(top, sub)

    def test_the_newest_entry_that_fits_is_the_pick(self) -> None:
        def entry(top: str, *names: str) -> Any:
            return types.SimpleNamespace(
                Object=types.SimpleNamespace(Name=top),
                SubElementNames=list(names))

        entries = [entry("Body", "A.;#1;:H1,F.Face1", "A.;#2;:H1,F.Face1",
                         "A.Face1"),
                   entry("Other", "B.;#3;:H1,F.Face1")]
        self.assertEqual(self.full_pick("A", "Face1", entries),
                         ("Body", "A.;#2;:H1,F.Face1"))
        self.assertEqual(self.full_pick("Other", "Face1", entries),
                         ("Other", "B.;#3;:H1,F.Face1"))
        self.assertEqual(self.full_pick("C", "Face1", entries),
                         ("C", "Face1"))
        self.assertEqual(self.full_pick("A", "Face1", []), ("A", "Face1"))

    def test_the_selection_supplies_the_mapped_name(self) -> None:
        # What the observer is told, and what the selection holds.
        self.assertEqual(
            self.full_pick("Pocket002", "Face23", [self.entry()]),
            ("Body", "Pocket002." + OWN + ".Face23"))
        self.assertEqual(
            self.full_pick("Body", "Pocket002.Face23", [self.entry()]),
            ("Body", "Pocket002." + OWN + ".Face23"))
        self.assertEqual(
            self.full_pick("Pocket002", "Face5", [self.entry()]),
            ("Pocket002", "Face5"))

    def test_the_whole_live_path(self) -> None:
        top, sub = self.full_pick("Pocket002", "Face23", [self.entry()])
        self.assertEqual(picking.target(body(), top, sub), "Pocket001")

    def test_names(self) -> None:
        sub = "P.;#134:46b;:H16,F.Face23"
        self.assertEqual(picking.mapped_of(sub), "#134:46b;:H16,F")
        self.assertEqual(picking.element_of(sub), "Face23")
        self.assertEqual(picking.mapped_of("P.Face23"), "")
        self.assertEqual(picking.element_of("Pad001.Face6"), "Face6")
        self.assertEqual(picking.element_of("Pad001."), "")
        self.assertEqual(picking.element_of(""), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
