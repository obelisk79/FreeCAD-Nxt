"""The attachment panel's core, against stand-in objects and widgets.

Checks that picks reach the object, that FreeCAD's own attachment box is
kept in step when the cards stand in for it, which object a dialog is
found to be for, and that a binder is made attachable when asked.

Run with: python3 tests/test_attach_task.py
"""

from __future__ import annotations

import os
import sys
import time
import types
import unittest
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

store: dict[str, Any] = {}
App, Gui = fakes.install(ParamGet=fakes.params(store))
selection_log: list[str] = []
Gui.Selection = types.SimpleNamespace(
    clearSelection=lambda: selection_log.append("clear"),
    addObserver=lambda _o: selection_log.append("observe"),
    removeObserver=lambda _o: selection_log.append("forget"))

from freecad.nxt.tools import attach_task  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
FRIENDLY = {"FlatFace": "Plane face", "ObjectXY": "Object's XY",
            "TwoPointLine": "Line through two points"}
#: How many references each mode takes, as FreeCAD's getModeInfo says.
TAKES = {"FlatFace": [["Face"]], "ObjectXY": [["Any"]],
         "TangentPlane": [["Face", "Vertex"]]}


class Engine:
    """An AttachEngine copy: a face fits two modes."""

    ImplementedModes = ["Deactivated", "FlatFace", "ObjectXY",
                        "TangentPlane"]

    def __init__(self, obj: Any) -> None:
        self.obj = obj
        self.References: list[tuple[Any, str]] = []
        self.Mode = "Deactivated"
        self.Reverse = False
        self.Parameter = 0.0
        self.AttachmentOffset = None

    def readParametersFromFeature(self, obj: Any) -> None:  # noqa: N802
        self.References = list(obj.refs)
        self.Mode = obj.MapMode

    def writeParametersToFeature(self, obj: Any) -> None:  # noqa: N802
        obj.refs = list(self.References)
        obj.MapMode = self.Mode

    def suggestModes(self) -> dict[str, Any]:  # noqa: N802
        if not self.References:
            return {"message": "NoModesFit", "references_Types": []}
        return {"message": "OK", "bestFitMode": "FlatFace",
                "allApplicableModes": ["FlatFace", "ObjectXY"],
                "reachableModes": {"TangentPlane": [["Vertex"]]},
                "references_Types": ["Plane"],
                "nextRefTypeHint": []}

    def getModeInfo(self, mode: str) -> dict[str, Any]:  # noqa: N802
        return {"UserFriendlyName": FRIENDLY.get(mode, mode),
                "ReferenceCombinations": TAKES.get(mode, [])}


class Thing:
    """A document object, attachable unless told otherwise."""

    def __init__(self, name: str, attachable: bool = True,
                 types_: tuple[str, ...] = ()) -> None:
        self.Name = self.Label = name
        self.Document = DOC
        self.refs: list[tuple[Any, str]] = []
        self.MapMode = "Deactivated"
        self.ViewObject = types.SimpleNamespace(Selectable=True)
        self._types = types_
        if attachable:
            self.make_attachable()

    def make_attachable(self) -> None:
        self.AttachmentSupport = []
        self.Attacher = Engine(self)

    def addExtension(self, name: str) -> None:  # noqa: N802
        self.extension = name
        self.make_attachable()

    def isDerivedFrom(self, kind: str) -> bool:  # noqa: N802
        return kind in self._types

    def positionBySupport(self) -> bool:  # noqa: N802
        return self.MapMode != "Deactivated"


DOC = types.SimpleNamespace(Name="Doc", objects={})


def stock_box() -> QtWidgets.QWidget:
    """FreeCAD's attachment box, as far as the cards touch it."""
    box = QtWidgets.QWidget()
    button = QtWidgets.QPushButton(box)
    button.setObjectName("buttonRef1")
    button.setCheckable(True)
    button.setChecked(True)
    box.edited = []  # type: ignore[attr-defined]
    for index in range(1, 5):
        line = QtWidgets.QLineEdit(box)
        line.setObjectName("lineRef%d" % index)
        line.textEdited.connect(
            lambda text, i=index: box.edited.append((i, text)))
    modes = QtWidgets.QListWidget(box)
    modes.setObjectName("listOfModes")
    modes.addItems(["Deactivated", "Plane face", "Object's XY"])
    return box


class EmbeddedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.obj = Thing("Sketch")
        self.face = (Thing("Pad"), "Face6")
        self.box = stock_box()
        self.attachment = attach_task.EmbeddedAttachment(self.obj, self.box)
        self.attachment.start()

    def modes(self) -> Any:
        return self.box.findChild(QtWidgets.QListWidget, "listOfModes")

    def test_freecads_box_stops_taking_picks(self) -> None:
        button = self.box.findChild(QtWidgets.QPushButton, "buttonRef1")
        self.assertFalse(button.isChecked())

    def test_a_pick_attaches_and_the_box_follows(self) -> None:
        self.attachment.add(self.face)
        self.assertEqual(self.obj.refs, [self.face])
        self.assertEqual(self.obj.MapMode, "FlatFace")
        self.assertTrue(self.attachment.attached)
        self.assertIn((2, ""), self.box.edited)
        self.assertEqual(self.modes().currentRow(), 1)

    def test_a_chosen_variant_reaches_the_box(self) -> None:
        self.attachment.add(self.face)
        self.attachment.choose_mode("ObjectXY")
        self.assertEqual(self.obj.MapMode, "ObjectXY")
        self.assertEqual(self.modes().currentRow(), 2)

    def test_another_face_moves_a_plane_face_to_it(self) -> None:
        self.attachment.add(self.face)
        other = (Thing("Pocket"), "Face2")
        self.attachment.add(other)
        self.assertEqual(self.obj.refs, [other])
        self.assertEqual(self.obj.MapMode, "FlatFace")
        self.assertTrue(self.attachment.picking)

    def test_a_way_still_wanting_picks_takes_another(self) -> None:
        self.attachment.add(self.face)
        self.attachment.choose_mode("TangentPlane")
        point = (Thing("Point"), "Vertex1")
        self.attachment.add(point)
        self.assertEqual(self.obj.refs, [self.face, point])

    def test_a_way_needing_more_picks_waits_for_them(self) -> None:
        self.attachment.add(self.face)
        self.attachment.choose_mode("TangentPlane")
        self.assertEqual(self.obj.MapMode, "FlatFace")
        self.assertTrue(self.attachment.picking)
        self.assertEqual(self.attachment.wanted, "TangentPlane")

    def test_detach_puts_the_box_on_its_first_row(self) -> None:
        self.attachment.add(self.face)
        self.attachment.detach()
        self.assertEqual(self.obj.refs, [])
        self.assertEqual(self.modes().currentRow(), 0)

    def test_ungrouped_modes_take_freecads_name(self) -> None:
        self.attachment.engine.Mode = "TwoPointLine"
        self.assertEqual(self.attachment.bridge.wayLabel,
                         "Line through two points")
        self.attachment.engine.Mode = "FlatFace"
        self.assertEqual(self.attachment.bridge.wayLabel, "On face")

    def test_finishing_gives_the_object_its_picking_back(self) -> None:
        self.assertFalse(self.obj.ViewObject.Selectable)
        self.attachment.finish()
        self.assertTrue(self.obj.ViewObject.Selectable)


class TargetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.panels = attach_task.AttachPanels()
        App.listDocuments = lambda: {"Doc": DOC}
        App.getDocument = lambda _name: DOC
        DOC.getObject = lambda name: DOC.objects.get(name)

    def editing(self, obj: Any) -> None:
        view = types.SimpleNamespace(Object=obj) if obj else None
        Gui.ActiveDocument = types.SimpleNamespace(getInEdit=lambda: view)

    def test_the_object_in_edit_comes_first(self) -> None:
        datum = Thing("DatumPlane")
        self.editing(datum)
        self.assertIs(self.panels._target(), datum)

    def test_else_the_object_just_made(self) -> None:
        sketch = DOC.objects["Sketch"] = Thing("Sketch")
        self.editing(None)
        self.panels._made.slotCreatedObject(sketch)
        self.assertIs(self.panels._target(), sketch)

    def test_an_object_made_long_ago_is_not_it(self) -> None:
        DOC.objects["Sketch"] = Thing("Sketch")
        self.editing(None)
        self.panels._made.last = ("Doc", "Sketch",
                                  time.monotonic() - 2 * attach_task.NEW_FOR_S)
        self.assertIsNone(self.panels._target())


class Feature:
    """A Body member: solid features build the history, a sketch not."""

    def __init__(self, name: str, solid: bool = True) -> None:
        self.Name = name
        self.solid = solid
        self.InList: list[Any] = []
        self.ViewObject = types.SimpleNamespace(Visibility=False)

    def isDerivedFrom(self, kind: str) -> bool:  # noqa: N802
        return kind == attach_task.SOLID and self.solid


class Body:
    def __init__(self, group: list[Feature], tip: Feature | None) -> None:
        self.Group = group
        self.Tip = tip
        self.recomputes = 0
        self.Document = types.SimpleNamespace(recompute=self._recompute)
        for feature in group:
            feature.InList = [self]
        if tip is not None:
            tip.ViewObject.Visibility = True

    def _recompute(self, _objects: Any = None) -> None:
        self.recomputes += 1

    def isDerivedFrom(self, kind: str) -> bool:  # noqa: N802
        return kind == attach_task.BODY


class RollbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pad = Feature("Pad")
        self.sketch = Feature("Sketch001", solid=False)
        self.pocket = Feature("Pocket")
        self.body = Body([self.pad, self.sketch, self.pocket], self.pocket)

    def test_a_sketch_in_the_history_rolls_the_tip_before_it(self) -> None:
        rollback = attach_task.Rollback(self.sketch)
        self.assertIs(self.body.Tip, self.pad)
        self.assertTrue(self.pad.ViewObject.Visibility)
        self.assertFalse(self.pocket.ViewObject.Visibility)
        rollback.restore()
        self.assertIs(self.body.Tip, self.pocket)
        self.assertTrue(self.pocket.ViewObject.Visibility)
        self.assertFalse(self.pad.ViewObject.Visibility)

    def test_a_sketch_past_the_tip_leaves_it(self) -> None:
        self.body.Tip = self.pad
        rollback = attach_task.Rollback(self.sketch)
        self.assertFalse(rollback.moved)
        self.assertIs(self.body.Tip, self.pad)
        self.assertEqual(self.body.recomputes, 0)

    def test_the_first_feature_rolls_to_the_start(self) -> None:
        self.body.Group.insert(0, sketch := Feature("Sketch", solid=False))
        sketch.InList = [self.body]
        attach_task.Rollback(sketch)
        self.assertIsNone(self.body.Tip)

    def test_outside_a_body_nothing_moves(self) -> None:
        loose = Feature("Sketch002", solid=False)
        self.assertFalse(attach_task.Rollback(loose).moved)

    def test_a_hidden_tip_stays_hidden_when_put_back(self) -> None:
        self.pocket.ViewObject.Visibility = False
        attach_task.Rollback(self.sketch).restore()
        self.assertFalse(self.pocket.ViewObject.Visibility)


class GuideTests(unittest.TestCase):
    def test_plane_and_axes_show_while_editing_then_go_back(self) -> None:
        obj = types.SimpleNamespace(ViewObject=types.SimpleNamespace(
            Visibility=False, ShowPlane=False, ShowPlacement=True))
        guides = attach_task.Guides(obj)
        self.assertTrue(obj.ViewObject.Visibility)
        self.assertTrue(obj.ViewObject.ShowPlane)
        self.assertTrue(obj.ViewObject.ShowPlacement)
        guides.restore()
        self.assertFalse(obj.ViewObject.Visibility)
        self.assertFalse(obj.ViewObject.ShowPlane)
        self.assertTrue(obj.ViewObject.ShowPlacement)

    def test_a_view_without_them_is_left_alone(self) -> None:
        obj = types.SimpleNamespace(ViewObject=types.SimpleNamespace())
        attach_task.Guides(obj).restore()
        self.assertEqual(vars(obj.ViewObject), {})


class Primitive:
    """A Part Design primitive: attachment properties, no Attacher."""

    def __init__(self) -> None:
        self.AttachmentSupport: list[Any] = []
        self.MapMode = "Deactivated"
        self.refs: list[tuple[Any, str]] = []
        self.AttacherType = "Attacher::AttachEngine3D"
        self.State: list[str] = []
        self.recomputes = 0

    def recompute(self) -> None:
        self.recomputes += 1

    def getStatusString(self) -> str:  # noqa: N802
        return "Too few references"


class PrimitiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.made: list[str] = []

        def engine(kind: str) -> Engine:
            self.made.append(kind)
            return Engine(None)
        sys.modules["Part"] = types.SimpleNamespace(  # type: ignore
            AttachEngine=engine)

    def tearDown(self) -> None:
        sys.modules.pop("Part", None)

    def test_a_primitive_is_attachable(self) -> None:
        self.assertTrue(attach_task.attachable(Primitive()))

    def test_its_engine_is_made_of_its_type(self) -> None:
        primitive = Primitive()
        primitive.MapMode = "FlatFace"
        engine = attach_task.engine_of(primitive)
        self.assertEqual(self.made, ["Attacher::AttachEngine3D"])
        self.assertEqual(engine.Mode, "FlatFace")

    def test_a_recompute_places_it(self) -> None:
        primitive = Primitive()
        self.assertFalse(attach_task.place(primitive))
        primitive.MapMode = "FlatFace"
        self.assertTrue(attach_task.place(primitive))
        self.assertEqual(primitive.recomputes, 2)

    def test_a_failed_placing_says_why(self) -> None:
        primitive = Primitive()
        primitive.State = ["Invalid"]
        with self.assertRaisesRegex(RuntimeError, "Too few references"):
            attach_task.place(primitive)


class BinderTests(unittest.TestCase):
    def test_a_binder_is_made_attachable_when_asked(self) -> None:
        binder = Thing("Binder", attachable=False,
                       types_=attach_task.ATTACHES_ON_ASK)
        self.assertTrue(attach_task.make_attachable(binder))
        self.assertEqual(binder.extension, attach_task.ADDED_EXTENSION)

    def test_other_objects_are_not(self) -> None:
        box = Thing("Box", attachable=False, types_=("Part::Feature",))
        self.assertFalse(attach_task.make_attachable(box))


class Node:
    """An object in a container tree, picked through its top object."""

    def __init__(self, name: str, group: Any = None,
                 types_: tuple[str, ...] = ()) -> None:
        self.Name = name
        self.group = group
        self._types = types_

    def getParentGeoFeatureGroup(self) -> Any:  # noqa: N802
        return self.group

    def isDerivedFrom(self, kind: str) -> bool:  # noqa: N802
        return kind in self._types


class ReferenceTests(unittest.TestCase):
    """A pick is kept from the picking object's own container down."""

    def setUp(self) -> None:
        self.part = Node("Part")
        self.body = Node("Body", self.part)
        self.fillet = Node("Fillet", self.body)
        self.plane = Node("DatumPlane", self.body,
                          ("PartDesign::Plane",))
        chain = {"Body.Fillet.Face3": [self.part, self.body, self.fillet],
                 "Body.DatumPlane.": [self.part, self.body, self.plane]}
        leaf = {"Body.Fillet.Face3": (self.fillet, "Face3"),
                "Body.DatumPlane.": (self.plane, "")}
        self.part.getSubObjectList = chain.get
        self.part.resolveSubElement = lambda sub: (
            leaf[sub][0], "", leaf[sub][1])
        self.doc = types.SimpleNamespace(getObject={"Part": self.part}.get)

    def pick(self, own: Any, sub: str = "Body.Fillet.Face3") -> Any:
        return attach_task.reference(self.doc, "Part", sub, own)

    def test_outside_every_container_the_whole_path(self) -> None:
        self.assertEqual(self.pick(Node("Sketch")),
                         (self.part, "Body.Fillet.Face3"))

    def test_in_the_body_the_feature_itself(self) -> None:
        self.assertEqual(self.pick(Node("Sketch", self.body)),
                         (self.fillet, "Face3"))

    def test_in_the_part_from_the_body(self) -> None:
        self.assertEqual(self.pick(Node("Sketch", self.part)),
                         (self.body, "Fillet.Face3"))

    def test_a_datum_whole_along_its_path(self) -> None:
        self.assertEqual(self.pick(Node("Sketch"), "Body.DatumPlane."),
                         (self.part, "Body.DatumPlane."))

    def test_the_object_itself_is_no_reference(self) -> None:
        self.assertIsNone(self.pick(self.fillet))


if __name__ == "__main__":
    unittest.main()
