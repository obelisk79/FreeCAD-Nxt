"""Selection keys and 3D picks, against a stand-in selection.

Space, the arrow keys and Shift+click; revealing objects picked in the
3D view; and the undo step an edit begun from Nxt runs in.

Run with: python3 tests/test_selection_keys.py   (needs PySide6)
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
from PySide6 import QtWidgets  # noqa: E402


class Selection:
    """FreeCADGui.Selection, kept in a list of names."""

    def __init__(self) -> None:
        self.names: list[str] = []

    def getSelection(self, *_doc: Any) -> list[Any]:
        return [DOC.getObject(n) for n in self.names]

    def getSelectionEx(self, *_args: Any) -> list[Any]:
        return [types.SimpleNamespace(Object=DOC.getObject(n),
                                      SubElementNames=())
                for n in self.names]

    def clearSelection(self) -> None:
        self.names = []

    def addSelection(self, _doc: str, name: str) -> None:
        if name not in self.names:
            self.names.append(name)

    def removeSelection(self, _doc: str, name: str) -> None:
        self.names.remove(name)


class Obj:
    def __init__(self, name: str, visible: bool = True) -> None:
        self.Name = self.Label = name
        self.ViewObject = types.SimpleNamespace(Visibility=visible)


class Doc:
    Name = "Doc"

    def __init__(self) -> None:
        self.objects = {n: Obj(n) for n in "ABCDE"}
        self.log: list[str] = []

    def getObject(self, name: str) -> Obj:
        return self.objects[name]

    def openTransaction(self, name: str) -> None:
        self.log.append("open " + name)

    def commitTransaction(self) -> None:
        self.log.append("commit")

    def abortTransaction(self) -> None:
        self.log.append("abort")


DOC = Doc()
SELECTION = Selection()
App = types.ModuleType("FreeCAD")
App.Console = types.SimpleNamespace(PrintError=lambda _m: None,
                                    PrintMessage=lambda _m: None,
                                    PrintLog=lambda _m: None)
App.ActiveDocument = DOC
App.ParamGet = lambda _g: types.SimpleNamespace(
    GetBool=lambda _k, d: d, GetInt=lambda _k, d: d,
    GetFloat=lambda _k, d: d, GetString=lambda _k, d: d)
Gui = types.ModuleType("FreeCADGui")
Gui.Selection = SELECTION
sys.modules.update(FreeCAD=App, FreeCADGui=Gui)

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.tree import bridge as bridge_mod  # noqa: E402


class Rows:
    """The tree model's row lookups, over five flat rows."""

    names = list("ABCDE")

    def row_of(self, name: str) -> int:
        return self.names.index(name) if name in self.names else -1

    def name_at(self, row: int) -> str | None:
        return self.names[row] if 0 <= row < len(self.names) else None

    def rowCount(self) -> int:
        return len(self.names)


def make_bridge() -> Any:
    bridge = bridge_mod.TreeBridge.__new__(bridge_mod.TreeBridge)
    bridge_mod.QtCore.QObject.__init__(bridge)
    bridge._tree = Rows()
    bridge._anchor = bridge._cursor = None
    bridge._snapshot = types.SimpleNamespace(doc_name="Doc")
    bridge._pushing_selection = False
    bridge._related = False
    bridge._auto_timer = types.SimpleNamespace(
        start=lambda: None, stop=lambda: None)
    bridge._auto_name = bridge._auto_detail = ""
    bridge._pinned = set()
    bridge.sync_selection = lambda: None
    bridge.invalidate = lambda *a, **k: None
    bridge._rollback = bridge_mod.rollback.Rollback(bridge)
    bridge._drag_drop = bridge_mod.drag_drop.DragDrop(bridge)
    bridge._activation = bridge_mod.activation.Activation(bridge)
    return bridge


class KeyTests(unittest.TestCase):

    def setUp(self) -> None:
        SELECTION.names = []
        for obj in DOC.objects.values():
            obj.ViewObject.Visibility = True
        DOC.log = []
        self.bridge = make_bridge()

    def test_shift_click_selects_the_range_from_the_anchor(self) -> None:
        self.bridge.select("B")
        self.bridge.selectRange("D")
        self.assertEqual(SELECTION.names, ["B", "C", "D"])
        self.bridge.selectRange("A")           # the anchor stays at B
        self.assertEqual(SELECTION.names, ["A", "B"])

    def test_down_and_up_move_the_selection(self) -> None:
        self.bridge.select("B")
        self.assertEqual(self.bridge.stepSelection(1, False), 2)
        self.assertEqual(SELECTION.names, ["C"])
        self.bridge.stepSelection(-1, False)
        self.assertEqual(SELECTION.names, ["B"])

    def test_the_ends_do_not_wrap(self) -> None:
        self.bridge.select("E")
        self.assertEqual(self.bridge.stepSelection(1, False), 4)
        self.assertEqual(SELECTION.names, ["E"])

    def test_shift_arrow_extends(self) -> None:
        self.bridge.select("B")
        self.bridge.stepSelection(1, True)
        self.bridge.stepSelection(1, True)
        self.assertEqual(SELECTION.names, ["B", "C", "D"])

    def test_with_nothing_selected_down_starts_at_the_top(self) -> None:
        self.assertEqual(self.bridge.stepSelection(1, False), 0)
        self.assertEqual(SELECTION.names, ["A"])

    def test_home_and_end_go_to_the_first_and_last_row(self) -> None:
        self.bridge.select("C")
        self.assertEqual(self.bridge.jumpSelection(True, False), 4)
        self.assertEqual(SELECTION.names, ["E"])
        self.assertEqual(self.bridge.jumpSelection(False, False), 0)
        self.assertEqual(SELECTION.names, ["A"])

    def test_shift_end_extends_to_the_last_row(self) -> None:
        self.bridge.select("C")
        self.bridge.jumpSelection(True, True)
        self.assertEqual(SELECTION.names, ["C", "D", "E"])
        self.bridge.jumpSelection(False, True)     # the anchor stays at C
        self.assertEqual(SELECTION.names, ["A", "B", "C"])

    def test_end_needs_no_selection(self) -> None:
        self.assertEqual(self.bridge.jumpSelection(True, False), 4)
        self.assertEqual(SELECTION.names, ["E"])

    def test_space_hides_all_selected_as_one_step(self) -> None:
        DOC.objects["C"].ViewObject.Visibility = False
        SELECTION.names = ["B", "C"]
        self.bridge.toggleSelectedVisibility()
        self.assertEqual([DOC.objects[n].ViewObject.Visibility
                          for n in "BC"], [False, False])
        self.assertEqual(DOC.log, ["open Toggle visibility", "commit"])

    def test_space_shows_all_when_all_are_hidden(self) -> None:
        for name in "BC":
            DOC.objects[name].ViewObject.Visibility = False
        SELECTION.names = ["B", "C"]
        self.bridge.toggleSelectedVisibility()
        self.assertTrue(all(DOC.objects[n].ViewObject.Visibility
                            for n in "BC"))


class Branches:
    """A Body `A` holding `B` and `C`, then `D` and `E` at the top."""

    children = {"A": ["B", "C"]}

    def __init__(self) -> None:
        self.expanded: set[str] = set()

    def _rows(self) -> list[tuple[str, int]]:
        rows = [("A", 0)]
        if "A" in self.expanded:
            rows += [("B", 1), ("C", 1)]
        return rows + [("D", 0), ("E", 0)]

    def row_of(self, name: str) -> int:
        names = [n for n, _d in self._rows()]
        return names.index(name) if name in names else -1

    def name_at(self, row: int) -> str | None:
        rows = self._rows()
        return rows[row][0] if 0 <= row < len(rows) else None

    def depth_at(self, row: int) -> int:
        rows = self._rows()
        return rows[row][1] if 0 <= row < len(rows) else 0

    def rowCount(self) -> int:
        return len(self._rows())

    def is_expanded(self, name: str) -> bool:
        return name in self.expanded

    def set_expanded(self, name: str, expanded: bool) -> None:
        (self.expanded.add if expanded else self.expanded.discard)(name)


class TreeLineTests(unittest.TestCase):
    """The connector lines each row draws (models.branch_lines)."""

    # Body          0
    #   Sketch      1
    #   Pad         1
    #     Inner     2
    #   Pocket      1
    # Part          0
    #   Box         1
    ROWS = [("Body", 0), ("Sketch", 1), ("Pad", 1), ("Inner", 2),
            ("Pocket", 1), ("Part", 0), ("Box", 1)]

    def lines(self, active: str = "") -> dict[str, Any]:
        from freecad.nxt.tree import models
        return models.branch_lines(self.ROWS, active)

    def test_tees_until_the_last_child_which_ends_the_line(self) -> None:
        lines = self.lines()
        self.assertEqual([lines[n][0] for n in ("Sketch", "Pad", "Pocket")],
                         [(2,), (2,), (3,)])
        self.assertEqual(lines["Box"][0], (3,))

    def test_top_level_rows_draw_none(self) -> None:
        self.assertEqual(self.lines()["Body"][0], ())

    def test_a_line_passes_through_while_siblings_follow(self) -> None:
        self.assertEqual(self.lines()["Inner"][0], (1, 3))

    def test_no_line_passes_after_the_last_child(self) -> None:
        from freecad.nxt.tree import models
        rows = [("A", 0), ("B", 1), ("C", 2)]
        self.assertEqual(models.branch_lines(rows)["C"][0], (0, 3))

    def test_nothing_is_accented_with_nothing_active(self) -> None:
        self.assertEqual({v[1] for v in self.lines().values()}, {-1})

    def test_the_active_containers_lines_are_accented(self) -> None:
        lines = self.lines("Body")
        self.assertEqual([lines[n][1] for n, _d in self.ROWS],
                         [-1, 0, 0, 0, 0, -1, -1])

    def test_only_lines_inside_a_nested_active_one(self) -> None:
        # Pad's own line belongs to Body; the line to Inner is Pad's.
        lines = self.lines("Pad")
        self.assertEqual(lines["Pad"][1], -1)
        self.assertEqual(lines["Inner"][1], 1)


class ActivateTests(unittest.TestCase):
    """Double-click: an inactive container is activated, not opened."""

    def setUp(self) -> None:
        self.bridge = make_bridge()
        node = types.SimpleNamespace
        self.bridge._snapshot.nodes = {
            "A": node(is_container=True, is_lifted=False),
            "B": node(is_container=True, is_lifted=False),
        }
        DOC.objects["A"].TypeId = "PartDesign::Body"
        DOC.objects["B"].TypeId = "App::DocumentObjectGroup"
        DOC.objects["B"].isDerivedFrom = lambda _t: False
        self.bridge._active = ""
        act = self.bridge._activation
        self.started: list[str] = []
        act._activate_timer = types.SimpleNamespace(
            start=lambda: self.started.append(act._pending_active))
        self.toggled: list[str] = []
        self.bridge.toggleExpanded = self.toggled.append

    def test_an_inactive_body_is_activated_not_opened(self) -> None:
        self.bridge.activate("A")
        self.assertEqual((self.started, self.toggled), (["A"], []))

    def test_the_active_body_opens_and_closes(self) -> None:
        self.bridge._active = "A"
        self.bridge.activate("A")
        self.assertEqual((self.started, self.toggled), ([], ["A"]))

    def test_an_origin_plane_is_left_to_an_open_task(self) -> None:
        plane = DOC.objects["C"]
        plane.InList = [types.SimpleNamespace(
            isDerivedFrom=lambda t: t == "App::Origin")]
        plane.isDerivedFrom = lambda _t: False
        self.addCleanup(delattr, plane, "InList")
        self.addCleanup(delattr, plane, "isDerivedFrom")
        task: list[bool] = [True]
        Gui.Control = types.SimpleNamespace(  # type: ignore[attr-defined]
            activeDialog=lambda: task[0])
        self.addCleanup(delattr, Gui, "Control")
        edits: list[Any] = []
        act = self.bridge._activation
        act._edit_timer = types.SimpleNamespace(
            start=lambda: edits.append(act._pending_edit))
        self.bridge.activate("C")
        self.assertEqual(edits, [])
        task[0] = False
        self.bridge.activate("C")
        self.assertEqual(edits, [("Doc", "C")])

    def test_a_plain_group_opens_and_closes(self) -> None:
        self.bridge.activate("B")
        self.assertEqual((self.started, self.toggled), ([], ["B"]))

    def test_what_opens_itself_on_a_double_click(self) -> None:
        opens = bridge_mod.activation.opens_itself

        class Simulation:
            def doubleClicked(self, _vobj: object) -> bool:  # noqa: N802
                return True

        class Draft(Simulation):
            def setEdit(self, _vobj: object, _mode: int) -> bool:  # noqa: N802
                return True

        def obj(proxy: object, type_id: str = "App::FeaturePython") -> object:
            return types.SimpleNamespace(
                TypeId=type_id, ViewObject=types.SimpleNamespace(Proxy=proxy))

        self.assertTrue(opens(obj(Simulation())))
        self.assertFalse(opens(obj(Draft())))
        self.assertFalse(opens(obj(None, "PartDesign::Pad")))
        self.assertTrue(opens(obj(None, "Image::ImagePlane")))

    def test_the_keys(self) -> None:
        key = bridge_mod.activation.active_key
        part = types.SimpleNamespace(
            TypeId="App::Part", isDerivedFrom=lambda t: t == "App::Part")
        assembly = types.SimpleNamespace(
            TypeId="Assembly::AssemblyObject", isDerivedFrom=lambda t: False)
        self.assertEqual([key(DOC.objects["A"]), key(part), key(assembly),
                          key(DOC.objects["B"])],
                         ["pdbody", "part", "assembly", ""])

    def use_assembly(self) -> None:
        DOC.objects["B"].TypeId = "Assembly::AssemblyObject"
        self.addCleanup(setattr, DOC.objects["B"], "TypeId",
                        "App::DocumentObjectGroup")
        self.bridge._active_part = ""

    def test_an_active_assembly_is_the_outer_mark(self) -> None:
        self.use_assembly()
        self.bridge._active_part = "B"
        self.bridge._active = "A"           # a Body inside it is active
        self.bridge.activate("B")
        self.assertEqual((self.started, self.toggled), ([], ["B"]))

    def test_make_active_activates_then_deactivates(self) -> None:
        self.use_assembly()
        cleared: list[tuple[str, Any]] = []
        view = types.SimpleNamespace(
            setActiveObject=lambda key, obj: cleared.append((key, obj)))
        fc = bridge_mod.activation.fc
        saved = fc.active_view
        fc.active_view = lambda: view
        self.addCleanup(setattr, fc, "active_view", saved)
        self.bridge._sync_active = lambda: None
        act = self.bridge._activation
        act.toggle_active("B")
        self.assertEqual(self.started, ["B"])
        self.bridge._active_part = "B"
        act.toggle_active("B")
        self.assertEqual(cleared, [("assembly", None)])
        self.assertEqual(self.started, ["B"])


#: A stand-in snapshot node's flags: a feature, and a sketch beside one.
FEATURE = {"is_feature": True, "is_lifted": False,
           "is_coordinate_system": False, "after_tip": False}
SKETCH = {"is_feature": False, "is_lifted": True,
          "is_coordinate_system": False, "after_tip": True}


class BarPlacementTests(unittest.TestCase):
    """A Body's bar goes anywhere in it; a new sketch takes it along."""

    def setUp(self) -> None:
        self.bridge = make_bridge()
        rows = self.bridge._tree
        names = "ABCD"      # A: the Body; B: Pad; C: sketch; D: Pocket
        rows.row_index_map = lambda: {n: i for i, n in enumerate(names)}
        rows.name_at = lambda r: names[r] if 0 <= r < len(names) else None
        rows.rowCount = lambda: len(names)
        rows.depth_at = lambda _row: 1
        rows.touch = lambda *_a: None
        node = types.SimpleNamespace
        self.bridge._snapshot.nodes = {
            "A": node(stack=["B", "D"], children=["B", "C", "D"],
                      is_model=False, tip="B", label="A", body=None),
            "B": node(stack=[], children=[], body="A", **FEATURE),
            "C": node(stack=[], children=[], body="A", **SKETCH),
            "D": node(stack=[], children=[], body="A", **FEATURE),
        }
        self.rollback = self.bridge._rollback

    def bar(self) -> dict[str, Any]:
        return self.rollback.bars()[0]

    def test_the_bar_reaches_above_the_first_feature(self) -> None:
        self.assertEqual(self.bar()["minPos"], 0)

    def test_above_the_first_feature_there_is_no_tip(self) -> None:
        self.assertEqual(self.rollback.tip_for_row("A", 0),
                         bridge_mod.rollback.NO_TIP)
        self.assertEqual(self.rollback.tip_for_row("A", 2), "B")

    def test_no_tip_rests_at_the_top(self) -> None:
        self.bridge._snapshot.nodes["A"].tip = None
        self.assertEqual(self.bar()["pos"], 0)

    def test_a_new_sketch_at_the_bar_takes_it_below(self) -> None:
        self.assertEqual(self.bar()["pos"], 1)
        self.rollback.created("C")
        self.assertEqual(self.bar()["pos"], 2)
        self.assertFalse(self.bridge._snapshot.nodes["C"].after_tip)

    def test_an_object_made_past_the_next_feature_leaves_it(self) -> None:
        self.rollback.created("D")      # a feature: the tip moves it
        self.assertEqual(self.bar()["pos"], 1)


class TipBarTests(unittest.TestCase):
    """Every Body has a rollback bar, active or not."""

    def setUp(self) -> None:
        self.bridge = make_bridge()
        rows = self.bridge._tree
        rows.row_index_map = lambda: {n: i for i, n in enumerate("ABCDE")}
        rows.depth_at = lambda _row: 1
        node = types.SimpleNamespace
        # Two Bodies: A holds B, D holds E. C is a Part model's step.
        self.bridge._snapshot.nodes = {
            "A": node(stack=["B"], children=["B"], is_model=False,
                      tip="B", label="A"),
            "D": node(stack=["E"], children=["E"], is_model=False,
                      tip="E", label="D"),
            "B": node(stack=[], children=[], is_model=False, **FEATURE),
            "E": node(stack=[], children=[], is_model=False, **FEATURE),
        }
        self.bridge._active = ""

    def bodies(self) -> list[str]:
        return [bar["body"] for bar in self.bridge.tipBars]

    def test_every_body_without_an_active_one(self) -> None:
        self.assertEqual(self.bodies(), ["A", "D"])

    def test_activating_a_body_keeps_the_others(self) -> None:
        self.bridge._active = "D"
        self.assertEqual(self.bodies(), ["A", "D"])


class BreadcrumbTests(unittest.TestCase):
    """The containers a row is shown inside, outermost first."""

    #: A Part holding a Body, whose Pocket holds a sketch; then a Group.
    ROWS = [("Part", 0), ("Body", 1), ("Pad", 2), ("Pocket", 2),
            ("Sketch", 3), ("Fillet", 2), ("Group", 0), ("Box", 1)]

    def setUp(self) -> None:
        from freecad.nxt.tree import models
        rows = self.ROWS
        tree = types.SimpleNamespace(
            _rows=rows, depth_at=lambda row: rows[row][1],
            name_at=lambda row: rows[row][0])
        tree.ancestor_rows = types.MethodType(
            models.TreeRowModel.ancestor_rows, tree)
        self.bridge = make_bridge()
        self.bridge._tree = tree
        self.bridge._snapshot.nodes = {
            name: types.SimpleNamespace(label=name.upper())
            for name, _depth in rows}

    def crumbs(self, row: int) -> list[tuple[int, str]]:
        return [(c["row"], c["label"]) for c in self.bridge.breadcrumb(row)]

    def test_a_top_level_row_is_inside_nothing(self) -> None:
        self.assertEqual((self.crumbs(0), self.crumbs(6)), ([], []))

    def test_a_nested_row_names_every_container(self) -> None:
        self.assertEqual(self.crumbs(4),
                         [(0, "PART"), (1, "BODY"), (3, "POCKET")])

    def test_a_sibling_above_is_not_a_container(self) -> None:
        self.assertEqual(self.crumbs(5), [(0, "PART"), (1, "BODY")])
        self.assertEqual(self.crumbs(7), [(6, "GROUP")])

    def test_no_row_at_all(self) -> None:
        self.assertEqual(self.crumbs(-1), [])


class UndoToastTests(unittest.TestCase):
    """What the panel does in one gesture goes to the services' toast."""

    def setUp(self) -> None:
        self.bridge = make_bridge()
        self.said: list[tuple[str, Any]] = []
        self.addCleanup(setattr, bridge_mod.services, "toast",
                        bridge_mod.services.toast)
        bridge_mod.services.toast = (
            lambda _doc, message, after_undo=None:
            self.said.append((message, after_undo)))
        self.addCleanup(setattr, DOC.objects["B"], "Label", "B")

    def test_a_rename_is_announced(self) -> None:
        self.bridge.rename("B", "Bracket")
        self.assertEqual(self.said, [("Renamed B to Bracket", None)])

    def test_an_undone_tip_move_shows_the_body_through_its_tip(self) -> None:
        self.bridge._snapshot.nodes = {
            "A": types.SimpleNamespace(stack=["B", "C"], is_model=False)}
        DOC.objects["A"].Tip = DOC.objects["B"]
        self.addCleanup(delattr, DOC.objects["A"], "Tip")
        DOC.objects["B"].ViewObject.Visibility = False
        self.bridge._rollback._toast_tip(DOC, "A", "C")
        (_message, after_undo), = self.said
        after_undo(DOC)
        self.assertTrue(DOC.objects["B"].ViewObject.Visibility)
        self.assertFalse(DOC.objects["C"].ViewObject.Visibility)
        DOC.objects["C"].ViewObject.Visibility = True

    def test_several_objects_are_counted_not_listed(self) -> None:
        named = bridge_mod.TreeBridge._named
        self.assertEqual(named(DOC, ["B"]), "B")
        self.assertEqual(named(DOC, ["B", "C", "D"]), "3 objects")


class AutoDetailTests(unittest.TestCase):
    """A click in the tree opens that row's detail strip, if asked to."""

    def setUp(self) -> None:
        SELECTION.names = []
        self.bridge = make_bridge()
        rows = self.bridge._tree
        rows.open = set()
        rows.toggle_detail = self.toggle
        rows.close_details = lambda names: rows.open.difference_update(
            names)
        self.started = 0
        self.bridge._auto_timer = types.SimpleNamespace(
            start=self.start, stop=lambda: setattr(self, "started", 0))
        self.held: list[int] = []
        self.bridge.rowHeld.connect(self.held.append)
        self.on = True
        original = bridge_mod.settings.get
        self.in_tasks = False
        bridge_mod.settings.get = lambda key: (
            self.on if key == "DetailAutoShow"
            else True if key == "DetailStrip"
            else self.in_tasks if key == "InspectorInTasks"
            else original(key))
        self.addCleanup(setattr, bridge_mod.settings, "get", original)

    def start(self) -> None:
        self.started += 1

    def toggle(self, name: str, open_it: Any = None) -> bool:
        rows = self.bridge._tree
        want = (name not in rows.open) if open_it is None else open_it
        (rows.open.add if want else rows.open.discard)(name)
        return bool(want)

    def click(self, name: str) -> None:
        self.bridge.select(name, False)
        self.bridge._auto_show_detail()

    def test_off_by_default(self) -> None:
        self.assertFalse(bridge_mod.settings.DEFAULTS["DetailAutoShow"])
        self.on = False
        self.click("B")
        self.assertEqual(self.bridge._tree.open, set())

    def test_the_inspector_in_the_tasks_panel_takes_the_strip_over(
            self) -> None:
        self.click("B")
        self.bridge.toggleDetailPin("D")
        self.in_tasks = True
        self.click("C")
        self.assertEqual(self.bridge._tree.open, {"B"})
        self.bridge.refresh_auto_detail()   # the mode turned on
        self.assertEqual(self.bridge._tree.open, set())
        self.assertEqual(self.bridge.pinnedDetails, ["D"])

    def test_a_click_starts_the_wait_and_a_ctrl_click_ends_it(self) -> None:
        self.bridge.select("B", False)
        self.assertEqual(self.started, 1)
        self.bridge.select("C", True)
        self.assertEqual(self.started, 0)

    def test_the_strip_follows_the_click(self) -> None:
        self.click("B")
        self.assertEqual(self.bridge._tree.open, {"B"})
        self.click("D")
        self.assertEqual(self.bridge._tree.open, {"D"})
        self.assertEqual(self.held, [1, 3])

    def test_closed_by_hand_reopens_on_the_next_click(self) -> None:
        self.click("B")
        self.bridge.toggleDetail("B")       # the strip's ×
        self.bridge.select("B", False)      # deselected, then clicked again
        self.bridge._auto_show_detail()
        self.assertEqual(self.bridge._tree.open, {"B"})

    def test_not_for_several_selected(self) -> None:
        self.bridge.select("B", False)
        SELECTION.names = ["B", "C"]
        self.bridge._auto_show_detail()
        self.assertEqual(self.bridge._tree.open, set())

    def test_a_pinned_strip_stays(self) -> None:
        self.click("B")
        self.bridge.toggleDetailPin("B")
        self.click("D")
        self.assertEqual(self.bridge._tree.open, {"B", "D"})
        self.assertEqual(self.bridge.pinnedDetails, ["B"])

    def test_turning_it_off_closes_its_strips_and_pins(self) -> None:
        self.bridge.toggleDetail("E")       # by hand: not auto-show's
        self.click("B")
        self.bridge.toggleDetailPin("B")
        self.click("D")
        self.on = False
        self.bridge.refresh_auto_detail()
        self.assertEqual(self.bridge._tree.open, {"E"})
        self.assertEqual(self.bridge.pinnedDetails, [])

    def test_a_strip_opened_by_hand_is_left_alone(self) -> None:
        self.bridge.toggleDetail("E")
        self.click("B")
        self.click("D")
        self.assertEqual(self.bridge._tree.open, {"D", "E"})

    def test_closing_by_hand_unpins(self) -> None:
        self.click("B")
        self.bridge.toggleDetailPin("B")
        self.bridge.toggleDetail("B")
        self.assertEqual(self.bridge.pinnedDetails, [])

    def test_turning_it_off_unpins(self) -> None:
        self.click("B")
        self.bridge.toggleDetailPin("B")
        self.on = False
        self.bridge.refresh_auto_detail()
        self.assertEqual(self.bridge.pinnedDetails, [])


class FeatureEyeTests(unittest.TestCase):
    """Showing a Body's feature hides the Body's other features."""

    def setUp(self) -> None:
        SELECTION.names = []
        self.bridge = make_bridge()
        node = types.SimpleNamespace
        # A is a Body with the features B, C, D; E stands outside it.
        self.bridge._snapshot.nodes = {
            "A": node(body=None, stack=["B", "C", "D"]),
            "B": node(body="A", stack=[]),
            "C": node(body="A", stack=[]),
            "D": node(body="A", stack=[]),
            "E": node(body=None, stack=[]),
        }
        for name, shown in zip("ABCDE", (True, False, False, True, True)):
            DOC.objects[name].ViewObject.Visibility = shown
        self.addCleanup(lambda: [setattr(
            o.ViewObject, "Visibility", True) for o in DOC.objects.values()])

    def shown(self) -> str:
        return "".join(n for n in "ABCDE"
                       if DOC.objects[n].ViewObject.Visibility)

    def test_the_eye_shows_one_feature_and_hides_the_rest(self) -> None:
        self.bridge.toggleVisibility("B")
        self.assertEqual(self.shown(), "ABE")
        self.bridge.toggleVisibility("C")
        self.assertEqual(self.shown(), "ACE")

    def test_hiding_a_feature_shows_no_other(self) -> None:
        self.bridge.toggleVisibility("D")
        self.assertEqual(self.shown(), "AE")

    def test_space_then_the_eye_leaves_only_the_last_choice(self) -> None:
        SELECTION.names = ["B"]
        self.bridge.toggleSelectedVisibility()
        self.assertEqual(self.shown(), "ABE")
        self.bridge.toggleVisibility("C")
        self.assertEqual(self.shown(), "ACE")

    def test_of_several_shown_at_once_the_latest_stays(self) -> None:
        DOC.objects["D"].ViewObject.Visibility = False
        SELECTION.names = ["C", "B"]
        self.bridge.toggleSelectedVisibility()
        self.assertEqual(self.shown(), "ACE")

    def test_objects_outside_a_body_are_left_alone(self) -> None:
        self.bridge.toggleVisibility("E")
        self.bridge.toggleVisibility("E")
        self.assertEqual(self.shown(), "ADE")


class TipDragTests(unittest.TestCase):
    """The rollback bar shows features as it moves; it sets Tip on release."""

    def setUp(self) -> None:
        self.bridge = make_bridge()
        node = types.SimpleNamespace
        self.bridge._snapshot.nodes = {
            "A": node(body=None, stack=["B", "C", "D"], tip="D",
                      is_model=False),
            "B": node(body="A", stack=[]), "C": node(body="A", stack=[]),
            "D": node(body="A", stack=[]),
        }
        nodes = self.bridge._snapshot.nodes

        def retip(body: str, tip: str | None) -> list[str]:
            nodes[body].tip = tip       # as Snapshot.retip: the tip shown
            return []
        self.bridge._snapshot.retip = retip
        idle = types.SimpleNamespace(start=lambda: None, stop=lambda: None)
        bars = self.bridge._rollback
        bars._drain_timer = bars._finish_timer = idle
        bars.publish = lambda: None
        bars._toast_tip = lambda *_a: None
        self.bridge._tree.touch = lambda *_a: None
        self.applied: list[str] = []

        def apply(_body: str, feature: str) -> bool:
            self.applied.append(feature)
            return True
        bars._apply_tip = apply
        for name in "ABCD":
            DOC.objects[name].ViewObject.Visibility = name in "AD"
        DOC.log.clear()
        self.addCleanup(lambda: [setattr(
            o.ViewObject, "Visibility", True) for o in DOC.objects.values()])

    def shown(self) -> str:
        return "".join(n for n in "BCD"
                       if DOC.objects[n].ViewObject.Visibility)

    def drag_to(self, feature: str) -> None:
        bars = self.bridge._rollback
        self.assertIsNotNone(bars.drag)
        bars.drag["wanted"] = feature
        bars._drain_tip_drag()

    def test_moving_only_shows_and_letting_go_sets_the_tip(self) -> None:
        self.bridge.beginTipDrag("A")
        self.drag_to("C")
        self.drag_to("B")
        self.assertEqual(self.shown(), "B")
        self.assertEqual(self.applied, [])      # no Tip, no recompute
        self.bridge.endTipDrag("A")
        self.assertEqual(self.applied, ["B"])
        self.assertEqual(DOC.log, ["open Move tip", "commit"])

    def test_back_where_it_started_changes_nothing(self) -> None:
        self.bridge.beginTipDrag("A")
        self.drag_to("B")
        self.drag_to("D")
        self.bridge.endTipDrag("A")
        self.assertEqual(self.applied, [])
        self.assertEqual(self.shown(), "D")
        self.assertEqual(DOC.log, ["open Move tip", "abort"])

    def test_cancelling_shows_the_original_tip_again(self) -> None:
        self.bridge.beginTipDrag("A")
        self.drag_to("B")
        self.bridge.cancelTipDrag("A")
        self.assertEqual(self.shown(), "D")
        self.assertEqual(self.applied, [])


class RelatedTests(unittest.TestCase):
    """Selecting lights up related rows, when the preference is on."""

    def setUp(self) -> None:
        SELECTION.names = []
        self.bridge = make_bridge()
        rows = self.bridge._tree
        rows.selected = frozenset()
        rows.lit = None
        rows.selection = lambda: rows.selected
        rows.set_selection = lambda names: setattr(
            rows, "selected", frozenset(names))
        rows.set_highlight = lambda names: setattr(rows, "lit", list(names))
        node = types.SimpleNamespace
        # B reads A; C and D read B.
        self.bridge._snapshot.nodes = {
            "A": node(consumers=[("B", "B", [])], refs=[]),
            "B": node(consumers=[("C", "C", []), ("D", "D", [])],
                      refs=[("A", "A", 0, "")]),
            "C": node(consumers=[], refs=[("B", "B", 0, "")]),
            "D": node(consumers=[], refs=[("B", "B", 0, "")]),
            "E": node(consumers=[], refs=[]),
        }
        self.bridge._origins = []
        self.bridge._arrows_timer = types.SimpleNamespace(start=lambda: None)
        self.bridge.sync_selection = types.MethodType(
            bridge_mod.TreeBridge.sync_selection, self.bridge)
        self.on = False
        original = bridge_mod.settings.get
        bridge_mod.settings.get = lambda key: (
            self.on if key == "HighlightRelated" else original(key))
        self.addCleanup(setattr, bridge_mod.settings, "get", original)

    def select(self, *names: str) -> None:
        SELECTION.names = list(names)
        self.bridge.sync_selection()

    def test_off_nothing_is_touched(self) -> None:
        self.select("B")
        self.assertIsNone(self.bridge._tree.lit)

    def test_on_both_directions_light_up(self) -> None:
        self.on = True
        self.select("B")
        self.assertEqual(sorted(self.bridge._tree.lit), ["A", "C", "D"])

    def test_a_selected_row_is_not_also_lit(self) -> None:
        self.on = True
        self.select("B", "C")
        self.assertEqual(sorted(self.bridge._tree.lit), ["A", "D"])

    def test_cleared_with_the_selection_and_with_the_preference(self) -> None:
        self.on = True
        self.select("B")
        self.select("E")
        self.assertEqual(self.bridge._tree.lit, [])
        self.select("B")
        self.on = False
        self.bridge.refresh_related()
        self.assertEqual(self.bridge._tree.lit, [])


class DragNamesTests(unittest.TestCase):
    """What a drag carries: the selection, when the row is part of one."""

    def setUp(self) -> None:
        SELECTION.names = []
        self.bridge = make_bridge()

    def test_an_unselected_row_goes_alone(self) -> None:
        SELECTION.names = ["B", "C"]
        self.assertEqual(self.bridge.dragNames("D"), ["D"])

    def test_a_single_selection_goes_alone(self) -> None:
        SELECTION.names = ["B"]
        self.assertEqual(self.bridge.dragNames("B"), ["B"])

    def test_a_selected_row_takes_the_selection_in_tree_order(self) -> None:
        SELECTION.names = ["D", "B", "C"]
        self.assertEqual(self.bridge.dragNames("C"), ["B", "C", "D"])

    def test_selected_objects_without_a_row_stay_behind(self) -> None:
        DOC.objects["Hidden"] = Obj("Hidden")
        self.addCleanup(DOC.objects.pop, "Hidden")
        SELECTION.names = ["D", "Hidden", "B"]
        self.assertEqual(self.bridge.dragNames("B"), ["B", "D"])
        SELECTION.names = ["Hidden", "B"]
        self.assertEqual(self.bridge.dragNames("B"), ["B"])


class BranchTests(unittest.TestCase):

    def setUp(self) -> None:
        SELECTION.names = []
        self.bridge = make_bridge()
        self.bridge._tree = Branches()
        self.bridge._snapshot.nodes = {
            n: types.SimpleNamespace(children=Branches.children.get(n, []))
            for n in "ABCDE"}
        self.bridge.select("A")

    def test_right_opens_then_enters(self) -> None:
        self.assertEqual(self.bridge.stepBranch(1), 0)
        self.assertTrue(self.bridge._tree.is_expanded("A"))
        self.assertEqual(self.bridge.stepBranch(1), 1)
        self.assertEqual(SELECTION.names, ["B"])

    def test_left_goes_to_the_parent_then_closes(self) -> None:
        self.bridge.stepBranch(1)
        self.bridge.stepBranch(1)
        self.assertEqual(self.bridge.stepBranch(-1), 0)
        self.assertEqual(SELECTION.names, ["A"])
        self.bridge.stepBranch(-1)
        self.assertFalse(self.bridge._tree.is_expanded("A"))

    def test_a_leaf_at_the_top_stays_put(self) -> None:
        self.bridge.select("D")
        self.assertEqual(self.bridge.stepBranch(1), -1)
        self.assertEqual(self.bridge.stepBranch(-1), -1)
        self.assertEqual(SELECTION.names, ["D"])


class PickTests(unittest.TestCase):
    """Picking in the 3D view scrolls to the row and flashes it."""

    def setUp(self) -> None:
        SELECTION.names = []
        self.bridge = make_bridge()
        rows = self.bridge._tree
        rows.selected = frozenset()
        rows.revealed = []
        rows.selection = lambda: rows.selected
        rows.set_selection = lambda names: setattr(
            rows, "selected", frozenset(names))
        rows.reveal = rows.revealed.append
        self.bridge._snapshot.nodes = dict.fromkeys("ABCDE")
        self.bridge._picked = []
        self.bridge._added = []
        self.bridge._added_timer = types.SimpleNamespace(start=lambda: None)
        self.bridge._origins = []
        self.bridge._reveal_timer = types.SimpleNamespace(start=lambda: None)
        self.bridge._arrows_timer = types.SimpleNamespace(start=lambda: None)
        self.bridge.sync_selection = types.MethodType(
            bridge_mod.TreeBridge.sync_selection, self.bridge)
        self.scrolled: list[int] = []
        self.flashed: list[list[str]] = []
        self.bridge.revealTreeRow.connect(self.scrolled.append)
        self.bridge.flashRows.connect(self.flashed.append)

    def pick(self, *names: str) -> None:
        for name in names:
            SELECTION.addSelection("Doc", name)
            self.bridge.sync_selection(picked=True)
        self.bridge._reveal_picked()

    def test_an_origin_plane_picked_for_a_task_is_not_revealed(self) -> None:
        plane = DOC.objects["D"]
        plane.InList = [types.SimpleNamespace(
            isDerivedFrom=lambda t: t == "App::Origin")]
        plane.isDerivedFrom = lambda _t: False
        self.addCleanup(delattr, plane, "InList")
        self.addCleanup(delattr, plane, "isDerivedFrom")
        task: list[bool] = [True]
        Gui.Control = types.SimpleNamespace(  # type: ignore[attr-defined]
            activeDialog=lambda: task[0])
        self.addCleanup(delattr, Gui, "Control")
        self.pick("D")
        self.assertEqual(
            (self.bridge._tree.revealed, self.scrolled, self.flashed),
            ([], [], []))
        task[0] = False
        SELECTION.names = []
        self.bridge.sync_selection()
        self.pick("D")
        self.assertEqual(self.bridge._tree.revealed, ["D"])

    def test_a_pick_opens_its_path_scrolls_and_flashes(self) -> None:
        self.pick("D")
        self.assertEqual(self.bridge._tree.revealed, ["D"])
        self.assertEqual(self.scrolled, [3])
        self.assertEqual(self.flashed, [["D"]])

    def test_a_box_selection_scrolls_to_the_first_row(self) -> None:
        self.pick("E", "B", "D")
        self.assertEqual(self.scrolled, [1])
        self.assertEqual(self.flashed, [["E", "B", "D"]])

    def test_only_what_was_added_is_revealed(self) -> None:
        self.pick("B")
        self.pick("D")
        self.assertEqual(self.flashed[-1], ["D"])

    def test_the_panels_own_selection_does_not_scroll(self) -> None:
        self.bridge.select("C")
        self.bridge._reveal_picked()
        self.assertEqual(self.scrolled, [])

    def test_the_maker_is_marked_until_the_selection_changes(self) -> None:
        original = bridge_mod.picking.target
        bridge_mod.App.getDocument = lambda _name: DOC
        bridge_mod.picking.target = lambda _doc, _top, _sub: "B"
        try:
            SELECTION.addSelection("Doc", "E")
            self.bridge.added("Doc", "E", "Face1")
            self.bridge._trace_added()
            self.bridge._reveal_picked()
        finally:
            bridge_mod.picking.target = original
        self.assertEqual(self.bridge.pickOrigins, ["B"])
        SELECTION.clearSelection()
        self.bridge.sync_selection()
        self.assertEqual(self.bridge.pickOrigins, [])

    def test_the_selected_object_is_not_marked_as_well(self) -> None:
        SELECTION.addSelection("Doc", "D")
        self.bridge.sync_selection(picked=True)
        self.bridge._reveal_picked()
        self.assertEqual(self.bridge.pickOrigins, [])
        self.assertEqual(self.flashed, [["D"]])

    def test_it_can_be_turned_off(self) -> None:
        original = bridge_mod.settings.get
        bridge_mod.settings.get = lambda key: (
            False if key == "FollowSelection" else original(key))
        try:
            self.pick("D")
        finally:
            bridge_mod.settings.get = original
        self.assertEqual(self.scrolled, [])

    def test_it_is_freecads_auto_expand_setting(self) -> None:
        groups: dict[str, dict[str, Any]] = {}
        original = bridge_mod.settings.App.ParamGet
        bridge_mod.settings.App.ParamGet = lambda group: fakes.Params(
            groups.setdefault(group, {}))
        try:
            bridge_mod.settings.put("FollowSelection", False)
            tree = groups["User parameter:BaseApp/Preferences/TreeView"]
            self.assertIs(tree["SyncSelection"], False)
            tree["SyncSelection"] = True
            self.assertIs(bridge_mod.settings.get("FollowSelection"), True)
        finally:
            bridge_mod.settings.App.ParamGet = original
        self.assertNotIn(bridge_mod.settings.GROUP, groups)


class EditTransactionTests(unittest.TestCase):
    """An edit begun from Nxt runs in an undo step Cancel can abort."""

    def setUp(self) -> None:
        self.log: list[Any] = []
        self.active: str | None = None
        self.editing: Any = None
        App.getActiveTransaction = lambda: self.active
        App.setActiveTransaction = self.open
        App.closeActiveTransaction = lambda abort=False: self.log.append(
            ("close", abort))
        pad = types.SimpleNamespace(Name="Pad", Label="Pad")
        gui_doc = types.SimpleNamespace(
            Document=types.SimpleNamespace(getObject=lambda n: pad),
            getInEdit=lambda: self.editing,
            resetEdit=lambda: None,
            setEdit=self.set_edit)
        Gui.getDocument = lambda _name: gui_doc
        self.bridge = make_bridge()
        self.can_edit = True

    def open(self, name: str, persist: bool = False) -> None:
        self.active = name
        self.log.append(("open", name, persist))

    def set_edit(self, obj: Any) -> None:
        self.log.append(("edit", obj.Name))
        if self.can_edit:
            self.editing = obj

    def test_the_edit_opens_its_own_undo_step_first(self) -> None:
        self.bridge._activation._enter_edit("Doc", "Pad")
        self.assertEqual(self.log, [("open", "Edit Pad", True),
                                    ("edit", "Pad")])

    def test_an_open_step_is_left_to_whoever_opened_it(self) -> None:
        self.active = "Something else"
        self.bridge._activation._enter_edit("Doc", "Pad")
        self.assertEqual(self.log, [("edit", "Pad")])

    def test_no_edit_no_step(self) -> None:
        self.can_edit = False
        self.bridge._activation._enter_edit("Doc", "Pad")
        self.assertEqual(self.log[-1], ("close", True))


class RootDropTests(unittest.TestCase):
    """Dropping a row on the document's name: out of its container."""

    def setUp(self) -> None:
        self.bridge = make_bridge()
        self.bridge._recompute_timer = types.SimpleNamespace(
            start=lambda: None)
        self.dragged: list[str] = []
        self.allow = True
        group = DOC.objects["A"]
        member = DOC.objects["B"]
        group.Group = [member]
        group.ViewObject.canDragObject = lambda _o: self.allow
        group.ViewObject.dragObject = lambda o: self.dragged.append(o.Name)
        member.InList = [group]
        DOC.objects["C"].InList = []
        DOC.log = []

    def tearDown(self) -> None:
        del DOC.objects["A"].Group
        for name in "BC":
            del DOC.objects[name].InList

    def test_a_member_leaves_its_container_in_one_step(self) -> None:
        self.assertTrue(self.bridge.canDropOnRoot(["B"]))
        self.assertTrue(self.bridge.dropOnRoot(["B"]))
        self.assertEqual(self.dragged, ["B"])
        self.assertEqual(DOC.log, ["open Move to top level", "commit"])

    def test_already_at_the_top(self) -> None:
        self.assertFalse(self.bridge.canDropOnRoot(["C"]))

    def test_a_container_that_refuses_keeps_it(self) -> None:
        self.allow = False
        self.assertFalse(self.bridge.canDropOnRoot(["B"]))
        self.assertFalse(self.bridge.dropOnRoot(["B"]))
        self.assertEqual(self.dragged, [])


class BodyDropTests(unittest.TestCase):
    """Out of a Body, whose view provider releases nothing."""

    def setUp(self) -> None:
        self.bridge = make_bridge()
        self.bridge._recompute_timer = types.SimpleNamespace(
            start=lambda: None)
        self.removed: list[str] = []
        body = types.SimpleNamespace(Name="Body", TypeId="PartDesign::Body")
        plane = types.SimpleNamespace(Name="XY_Plane")
        body.Origin = types.SimpleNamespace(Name="Origin",
                                            OriginFeatures=[plane])
        body.ViewObject = types.SimpleNamespace(
            canDragObject=lambda _o: False, dragObject=lambda _o: None)
        body.removeObject = lambda o: self.removed.append(o.Name)

        def member(name: str, solid: bool, needs: list[Any]) -> Any:
            obj = types.SimpleNamespace(
                Name=name, InList=[body], OutList=needs,
                OutListRecursive=needs,
                isDerivedFrom=lambda t: solid and t == "PartDesign::Feature")
            return obj
        pad = member("Pad", True, [])
        self.objects = {
            "VarSet": member("VarSet", False, []),
            "Attached": member("Attached", False, [plane]),
            "Free": member("Free", False, []),
            "Profile": member("Profile", False, []),
            "Pad": pad,
        }
        # Pad reads the VarSet through an expression and is built on Profile.
        self.objects["VarSet"].TypeId = "App::VarSet"
        self.objects["VarSet"].InList = [body, pad]
        self.objects["Profile"].InList = [body, pad]
        body.Group = list(self.objects.values())
        self.saved = DOC.objects
        DOC.objects = dict(self.saved, **self.objects)
        DOC.log = []

    def tearDown(self) -> None:
        DOC.objects = self.saved

    def test_a_varset_or_free_sketch_may_leave(self) -> None:
        self.assertTrue(self.bridge.canDropOnRoot(["VarSet", "Free"]))
        self.assertTrue(self.bridge.dropOnRoot(["VarSet"]))
        self.assertEqual(self.removed, ["VarSet"])

    def test_a_sketch_on_the_bodys_planes_stays(self) -> None:
        self.assertFalse(self.bridge.canDropOnRoot(["Attached"]))

    def test_a_sketch_a_feature_is_built_on_stays(self) -> None:
        self.assertFalse(self.bridge.canDropOnRoot(["Profile"]))

    def test_a_solid_feature_stays(self) -> None:
        self.assertFalse(self.bridge.canDropOnRoot(["Pad"]))
        self.assertFalse(self.bridge.dropOnRoot(["Pad"]))
        self.assertEqual(self.removed, [])

    def test_a_top_level_row_takes_it_out_of_the_body(self) -> None:
        top = DOC.objects["C"]
        top.InList = []
        # As FreeCAD's: takes nothing, yet answers True for any object.
        top.ViewObject.canDropObject = lambda source=None: source is not None
        try:
            self.assertEqual(self.bridge.dropHint(["VarSet"], "C"),
                             "To the top level")
            self.assertFalse(self.bridge.dropHint(["Pad"], "C"))
            self.assertTrue(self.bridge.dropOn(["VarSet"], "C"))
            self.assertEqual(self.removed, ["VarSet"])
        finally:
            del top.InList, top.ViewObject.canDropObject

    def test_into_another_container_it_leaves_the_body_first(self) -> None:
        self.bridge._snapshot.nodes = {
            "VarSet": types.SimpleNamespace(parent="Body")}
        DOC.objects["Body"] = self.objects["Pad"].InList[0]
        self.bridge._drag_drop._detach(DOC, self.objects["VarSet"])
        self.assertEqual(self.removed, ["VarSet"])
        self.bridge._drag_drop._detach(DOC, self.objects["Pad"])
        self.assertEqual(self.removed, ["VarSet"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
