"""Cards whose values change stay; cards that differ are laid out anew.

The real bridge and QML, over a stand-in Pad and Helix.
Run with: python3 tests/test_live_cards.py   (needs PySide6)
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
import shiboken6  # noqa: E402
import test_inspector_templates as pads  # noqa: E402
from PySide6 import QtCore, QtQuick, QtWidgets  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

App, Gui = fakes.install()

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.inspector import bridge as bridge_module  # noqa: E402
from freecad.nxt.inspector import layout, live  # noqa: E402
from freecad.nxt.ui.theme import Theme  # noqa: E402

QML = ROOT / "freecad" / "nxt" / "resources" / "qml"
THEME = Theme()
PROBLEMS: list[str] = []


def _handler(_mode: Any, _context: Any, message: str) -> None:
    if any(word in message.lower() for word in ("error", "cannot", "loop")):
        PROBLEMS.append(message)


QtCore.qInstallMessageHandler(_handler)


def settle(ms: int = 80) -> None:
    end = QtCore.QTime.currentTime().addMSecs(ms)
    while QtCore.QTime.currentTime() < end:
        APP.processEvents()


def cards(obj: Any, number: int = 1) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = layout.describe([obj])
    live.tag(found, number)
    return found


def pad(length: str = "10.00 mm", **changed: Any) -> Any:
    made = pads.modern(Length=pads.Quantity(length), **changed)
    made.Document = types.SimpleNamespace(Name="Doc")
    return made


class ChangesTests(unittest.TestCase):

    def test_nothing_changed(self) -> None:
        self.assertEqual(live.changes(cards(pad()), cards(pad())), {})

    def test_a_value_changes_where_it_stands(self) -> None:
        found = live.changes(cards(pad()), cards(pad("12.00 mm"))) or {}
        self.assertEqual({(f["name"], f["text"]) for f in found.values()
                          if "name" in f}, {("Length", "12.00")})

    def test_other_fields_are_other_cards(self) -> None:
        for changed in ({"SideType": "Two sides"}, {"Type": "UpToFace"}):
            self.assertIsNone(live.changes(cards(pad()),
                                           cards(pad(**changed))))
        self.assertIsNone(live.changes(cards(pad()),
                                       cards(fakes.helix())))

    def test_a_card_opened_elsewhere_is_laid_out(self) -> None:
        opened = cards(pad())
        opened[0]["open"] = not opened[0]["open"]
        self.assertIsNone(live.changes(cards(pad()), opened))

    def test_a_cards_own_text_leaves_its_fields(self) -> None:
        closed = cards(pad())
        closed[0]["summary"] = "12 mm"
        found = live.changes(cards(pad()), closed) or {}
        self.assertEqual(list(found), [closed[0]["at"]])
        self.assertNotIn("items", found[closed[0]["at"]])

    def test_a_steps_fields_have_places_of_their_own(self) -> None:
        def multi(length: str) -> list[dict[str, Any]]:
            step = {"name": "Step", "items": [], "sections":
                    layout.describe([pad(length)])}
            live.tag([step], 4)
            return [step]

        found = live.changes(multi("10.00 mm"), multi("11.00 mm")) or {}
        self.assertEqual([f["text"] for f in found.values()
                          if f.get("name") == "Length"], ["11.00"])
        self.assertTrue(all(at.startswith("4/0/") for at in found))


class CardTests(unittest.TestCase):

    def setUp(self) -> None:
        PROBLEMS.clear()
        self.obj = pad()
        self.bridge = bridge_module.InspectorBridge()
        self.bridge._objects = lambda: [self.obj]  # type: ignore
        self.bridge.refresh()
        self.sent: list[tuple[str, Any]] = []
        self.after: Any = None
        self.bridge._set_value = self.take  # type: ignore
        self.view = QtQuick.QQuickView()
        self.view.engine().addImportPath(str(QML))
        context = self.view.rootContext()
        context.setContextProperty("inspector", self.bridge)
        context.setContextProperty("theme", THEME)
        self.view.setSource(QtCore.QUrl.fromLocalFile(
            str(QML / "Inspector.qml")))
        self.view.resize(340, 900)
        self.view.show()
        settle(150)

    def tearDown(self) -> None:
        self.view.setSource(QtCore.QUrl())
        self.view.close()
        settle()
        self.assertEqual(PROBLEMS, [])

    def take(self, prop: str, value: Any, _unit: str) -> None:
        """The edit; the object is then `after`, or as it was."""
        self.sent.append((prop, value))
        if self.after is not None:
            self.obj = self.after
        self.bridge.refresh()

    def items(self, prefix: str, root: Any = None) -> list[Any]:
        found, stack = [], [root or self.view.rootObject()]
        while stack:
            item = stack.pop()
            if item.metaObject().className().startswith(prefix):
                found.append(item)
            stack.extend(item.childItems())
        return found

    def field(self, path: str = "Length") -> Any:
        return next(f for f in self.items("TextField")
                    if f.property("path") == path)

    def input(self) -> Any:
        return self.items("QQuickTextInput", self.field())[0]

    def show(self, obj: Any) -> None:
        self.obj = obj
        self.bridge.refresh()
        settle()

    def type(self, text: str) -> None:
        self.input().forceActiveFocus()
        settle()
        self.input().setProperty("text", text)

    def test_a_new_value_keeps_every_field(self) -> None:
        before = self.items("LiveField")
        self.show(pad("12.00 mm"))
        self.assertEqual(self.field().property("text"), "12.00")
        self.assertTrue(all(map(shiboken6.isValid, before)))
        self.assertEqual(len(self.items("LiveField")), len(before))

    def test_another_layout_is_built(self) -> None:
        self.show(pad("12.00 mm"))
        self.show(pad("13.00 mm", SideType="Two sides"))
        self.assertEqual(self.field("Length").property("text"), "13.00")
        self.assertEqual(len([f for f in self.items("TextField")
                              if f.property("path") == "Length2"]), 1)
        self.show(pad("14.00 mm", SideType="Two sides"))
        self.assertEqual(self.field("Length").property("text"), "14.00")

    def test_another_object_is_built(self) -> None:
        self.type("99")
        other = pad()
        other.Name = "Pad001"
        self.show(other)
        self.assertEqual(self.field().property("text"), "10.00")

    def test_a_card_opened_later_shows_the_values_of_now(self) -> None:
        def helix(pitch: str) -> Any:
            made = fakes.helix(Pitch=("Helix", "App::PropertyLength",
                                      fakes.Quantity(pitch)))
            made.Document = types.SimpleNamespace(Name="Doc")
            return made

        def toggle() -> None:
            at = title.mapToScene(QtCore.QPointF(4, 4)).toPoint()
            QTest.mouseClick(self.view, QtCore.Qt.MouseButton.LeftButton,
                             QtCore.Qt.KeyboardModifier.NoModifier, at)
            settle()

        def pitches() -> list[str]:
            return [f.property("text") for f in self.items("TextField")
                    if f.property("path") == "Pitch"]

        self.show(helix("5.00 mm"))
        title = next(t for t in self.items("QQuickText")
                     if t.property("text") == "Helix")
        toggle()
        self.assertEqual(pitches(), [])
        self.show(helix("8.00 mm"))
        self.assertTrue(shiboken6.isValid(title))
        toggle()
        self.assertEqual(pitches(), ["8.00"])

    def test_a_refused_value_is_taken_back(self) -> None:
        self.type("-5")
        QTest.keyClick(self.view, QtCore.Qt.Key.Key_Return)
        settle()
        self.assertEqual(self.sent[0], ("Length", "-5"))
        self.assertEqual(self.field().property("text"), "10.00")

    def test_a_value_is_written_as_the_object_has_it(self) -> None:
        self.after = pad("25.40 mm")
        self.type("1 in")
        QTest.keyClick(self.view, QtCore.Qt.Key.Key_Return)
        settle()
        self.assertEqual(self.field().property("text"), "25.40")

    def test_a_stepped_value_is_corrected_under_the_keyboard(self) -> None:
        self.after = pad("10.50 mm")        # no further than this
        self.type("11.00")
        self.field().stepped.emit()
        settle()
        self.assertTrue(self.input().property("activeFocus"))
        self.assertEqual(self.field().property("text"), "10.50")

    def test_a_placements_components_follow(self) -> None:
        def helix(x: float) -> Any:
            place = fakes.Placement()
            place.Base.x = x
            made = fakes.helix(Placement=(
                "Base", "App::PropertyPlacement", place))
            made.Document = types.SimpleNamespace(Name="Doc")
            return made

        def first() -> Any:
            return next(f for f in self.items("TextField")
                        if f.property("path") == "Base.x")

        self.bridge.setGroupOpen("Base", True)
        self.show(helix(1))
        editor = first()
        self.assertEqual(len([f for f in self.items("TextField") if str(
            f.property("path")).startswith(("Base.", "Axis.", "Angle"))]), 7)
        self.show(helix(4))
        self.assertTrue(shiboken6.isValid(editor))
        self.assertEqual(editor.property("text"), "4")

    def test_what_is_being_typed_stays(self) -> None:
        self.type("7")
        self.show(pad("12.00 mm"))
        self.assertEqual(self.field().property("text"), "7")
        self.assertTrue(self.input().property("activeFocus"))

    def test_a_refused_click_is_taken_back(self) -> None:
        toggle = next(t for t in self.items("GlyphToggle")
                      if t.property("visible"))
        before = toggle.property("shown")
        QtCore.QMetaObject.invokeMethod(toggle, "flip")
        self.assertNotEqual(toggle.property("shown"), before)
        settle(150)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(toggle.property("shown"), before)

    def test_an_expressions_value_follows(self) -> None:
        def bound(length: str) -> Any:
            return pad(length, ExpressionEngine=[("Length", "Sketch.Width")])

        self.show(bound("10.00 mm"))
        editor = self.field()
        self.show(bound("12.00 mm"))
        self.assertTrue(shiboken6.isValid(editor))
        self.assertIn("12.00", self.field().property("styled"))
        self.assertTrue(self.field().property("bound"))
        self.show(pad("12.00 mm"))
        self.assertFalse(self.field().property("bound"))
        self.assertEqual(self.field().property("text"), "12.00")


if __name__ == "__main__":
    unittest.main()
