"""Sketcher's section view, drawn by Nxt's section in sketch edit.

Run with: python3 tests/test_sketch_section.py   (needs PySide6)

Logic with stubs: the section itself (section_view.py) and FreeCAD's
clip plane need a running FreeCAD and are stood in for here.
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtCore  # noqa: E402

APP = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
App, Gui = fakes.install()

from freecad.nxt.tools import sketch_section  # noqa: E402

SKETCH = "Sketcher::SketchObject"


class Vec:
    """App.Vector: from three numbers, or a copy of another."""

    def __init__(self, x: Any, y: float = 0.0, z: float = 0.0) -> None:
        self.v = x.v if isinstance(x, Vec) else (x, y, z)

    def __mul__(self, k: float) -> Vec:
        return Vec(*(c * k for c in self.v))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Vec) and all(
            abs(a - b) < 1e-12 for a, b in zip(self.v, other.v))


class Placement:
    """A sketch on the YZ plane, 5 mm out: (x, y, z) turns to (z, x, y).

    As the editing transform ((0,0,1),(1,0,0),(0,1,0)) does.
    """

    def __init__(self, _matrix: Any) -> None:
        self.Base = Vec(5.0, 0.0, 0.0)
        self.Rotation = types.SimpleNamespace(
            multVec=lambda v: Vec(v.v[2], v.v[0], v.v[1]))


class View:
    """The 3D view: FreeCAD's global clip plane on or off."""

    def __init__(self, clipped: bool) -> None:
        self.clipped = clipped

    def hasClippingPlane(self) -> bool:  # noqa: N802 - FreeCAD's API
        return self.clipped

    def toggleClippingPlane(self, toggle: int) -> None:  # noqa: N802
        self.clipped = bool(toggle)


class Section:
    def __init__(self) -> None:
        self.removed = False

    def remove(self) -> None:
        self.removed = True


def edit(type_id: str, section_view: bool, clipped: bool) -> View:
    """Make the active document edit an object of `type_id`."""
    view = View(clipped)
    obj = types.SimpleNamespace(isDerivedFrom=lambda kind: kind == type_id)
    editing = types.SimpleNamespace(Object=obj, SectionView=section_view)
    Gui.ActiveDocument = types.SimpleNamespace(
        getInEdit=lambda: editing, ActiveView=view, Document=object(),
        EditingTransform=None)
    return view


def stop_editing() -> None:
    Gui.ActiveDocument = types.SimpleNamespace(getInEdit=lambda: None)


class SketchSectionTests(unittest.TestCase):

    def setUp(self) -> None:
        self.made: list[Section] = []

        def make(_view: Any, _doc: Any, _gui_doc: Any) -> Section:
            self.made.append(Section())
            return self.made[-1]

        Gui.Command = types.SimpleNamespace(  # no Sketcher loaded
            get=lambda _name: None)
        self.watch = sketch_section.SketchSection(make_section=make)

    def tearDown(self) -> None:
        self.watch.poll.stop()
        stop_editing()

    def test_nxt_section_replaces_sketchers(self) -> None:
        view = edit(SKETCH, section_view=True, clipped=True)
        self.watch.sync()
        self.assertFalse(view.clipped)
        self.assertEqual(len(self.made), 1)
        self.watch.sync()
        self.assertEqual(len(self.made), 1)     # one section, kept

    def test_sketchers_plane_coming_back_is_hidden_again(self) -> None:
        view = edit(SKETCH, section_view=True, clipped=True)
        self.watch.sync()
        view.clipped = True
        self.watch.sync()
        self.assertFalse(view.clipped)
        self.assertEqual(len(self.made), 1)

    def test_section_view_off_ends_it(self) -> None:
        edit(SKETCH, section_view=True, clipped=True)
        self.watch.sync()
        edit(SKETCH, section_view=False, clipped=False)
        self.watch.sync()
        self.assertTrue(self.made[0].removed)
        self.assertIsNone(self.watch.section)
        self.assertTrue(self.watch.poll.isActive())  # still editing

    def test_the_command_shows_the_whole_model_again(self) -> None:
        view = edit(SKETCH, section_view=True, clipped=True)
        self.watch.sync()
        for section_on in (False, True, False):
            # FreeCAD's sketchClipPlane toggles both, each by itself.
            Gui.ActiveDocument.getInEdit().SectionView = section_on
            view.toggleClippingPlane(not view.clipped)
            self.watch.sync()
            self.assertFalse(view.clipped)
            self.assertEqual(self.watch.section is not None, section_on)

    def test_a_clip_plane_of_the_users_own_is_kept(self) -> None:
        view = edit(SKETCH, section_view=False, clipped=True)
        self.watch.sync()
        self.assertTrue(view.clipped)

    def test_leaving_the_sketch_ends_it(self) -> None:
        edit(SKETCH, section_view=True, clipped=True)
        self.watch.sync()
        stop_editing()
        self.watch.sync()
        self.assertTrue(self.made[0].removed)
        self.assertFalse(self.watch.poll.isActive())

    def test_other_edits_are_left_alone(self) -> None:
        view = edit("PartDesign::Pad", section_view=True, clipped=True)
        self.watch.sync()
        self.assertTrue(view.clipped)
        self.assertEqual(self.made, [])

    def test_remove_takes_the_section_down(self) -> None:
        edit(SKETCH, section_view=True, clipped=True)
        self.watch.sync()
        self.watch.remove()
        self.assertTrue(self.made[0].removed)


class PlaneTests(unittest.TestCase):

    def test_plane_from_the_editing_transform(self) -> None:
        App.Placement = Placement
        App.Vector = Vec
        normal, point, x_axis = sketch_section.sketch_plane(
            types.SimpleNamespace(EditingTransform=None))
        self.assertEqual(normal, Vec(1.0, 0.0, 0.0))
        self.assertEqual(point, Vec(5.0, 0.0, 0.0))
        self.assertEqual(x_axis, Vec(0.0, 1.0, 0.0))

    def test_the_side_behind_the_sketch_is_kept(self) -> None:
        App.Vector = Vec
        self.assertEqual(sketch_section.kept_normal(Vec(1.0, 0.0, 0.0)),
                         Vec(-1.0, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
