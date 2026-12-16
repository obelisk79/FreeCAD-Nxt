"""Expression help in a field (ExpressionAssist.qml), driven for real.

A TextField with an owner, and an `expressions` that knows a small fake
document: "=", fx or Shift+Enter opens the expression card, which lists
suggestions (the field lists none) and shows the result; the arrows and
Tab pick and put one in, Return applies, Escape hides the list then
cancels. Inline, with the card off: Backspace at the start leaves the
mode, typing over the whole expression replaces it, and the text reads
back as it came. A field with no owner stays plain.

Run with: python3 tests/test_expression_assist_qml.py   (needs PySide6)
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402
from PySide6 import QtCore, QtGui, QtQml, QtQuick, QtWidgets  # noqa: E402,F401
from PySide6.QtTest import QTest  # noqa: E402

App, Gui = fakes.install()

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.tools import expressions as ex  # noqa: E402
from freecad.nxt.ui.theme import Theme  # noqa: E402

QML = ROOT / "freecad" / "nxt" / "resources" / "qml"
#: Every view made, kept to the end of the run: torn down mid-run, the
#: fields' bindings would read a `theme` that had already gone.
KEEP: list[Any] = []
PROPS = {"Pad": ["Length", "Length2"], "Params": ["Thickness"]}


class FakeExpressions(ex.Expressions):
    """Expressions over a document of a Pad and a VarSet."""

    @QtCore.Slot(str, str, int, result="QVariantList")
    def suggest(self, owner: str, text: str,  # noqa: N802
                cursor: int) -> list[dict[str, str]]:
        token = ex.token_at(text, cursor)
        return [s.as_dict() for s in ex.suggest(
            token, [("Pad", "Pad"), ("VarSet", "Params")], ["Length"],
            PROPS.get)]

    @QtCore.Slot(str, str, result="QVariantMap")
    def evaluate(self, owner: str, text: str) -> dict[str, Any]:  # noqa: N802
        expression = ex.strip_marker(text)
        if expression == "Params.Thickness * 2":
            return {"ok": True, "text": "6.00 mm"}
        return {"ok": False, "text": "Unknown name" if expression else ""}


def settle(ms: int = 60) -> None:
    deadline = QtCore.QDeadlineTimer(ms)
    while not deadline.hasExpired():
        APP.processEvents()


PROBLEMS: list[str] = []


class AssistTests(unittest.TestCase):
    """One window for every test: focus goes to the active window only."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.view = QtQuick.QQuickView()
        cls.view.engine().addImportPath(str(QML))
        cls.view.engine().warnings.connect(
            lambda ws: PROBLEMS.extend(w.toString() for w in ws))
        context = cls.view.rootContext()
        cls.theme = Theme()
        context.setContextProperty("theme", cls.theme)
        cls.helper = FakeExpressions()
        context.setContextProperty("expressions", cls.helper)
        cls.component = QtQml.QQmlComponent(cls.view.engine())
        cls.component.setData(b"""
import QtQuick
import Nxt.Controls
import Nxt.Tree
import Nxt.Inspector
Item {
    width: 320; height: 200
    TextField { objectName: "f"; x: 10; y: 10; width: 280
                owner: "Doc#Pad" }
    TextField { objectName: "g"; x: 10; y: 60; width: 200 }
}""", QtCore.QUrl("file:///assist.qml"))
        cls.root = cls.component.create(context)
        PROBLEMS.extend(e.toString() for e in cls.component.errors())
        cls.root.setParentItem(cls.view.contentItem())
        cls.view.resize(320, 200)
        cls.view.show()
        cls.view.requestActivate()
        settle(150)
        cls.field = cls.root.findChild(QtCore.QObject, "f")
        cls.input = cls.part(cls.field, "QQuickTextInput")
        cls.assist = cls.part(cls.field, "ExpressionAssist")
        KEEP.extend((cls.view, cls.root, cls.theme, cls.helper,
                     cls.component))

    def tearDown(self) -> None:
        card = self.field.property("card")
        if card is not None:
            QtCore.QMetaObject.invokeMethod(card, "cancel")
            settle(120)
        self.assertEqual(PROBLEMS, [])

    @staticmethod
    def part(item: Any, kind: str) -> Any:
        return next(c for c in item.childItems()
                    if c.metaObject().className().startswith(kind))

    def on(self, item: Any, signal: str, slot: Any) -> None:
        """Connect to a signal declared in QML."""
        QtCore.QObject.connect(item, QtCore.SIGNAL(signal + "()"), slot)

    def key(self, key: Any) -> None:
        QTest.keyClick(self.view, key)
        settle()

    def keys(self, text: str) -> None:
        """Type `text` key by key, as a user would."""
        for char in text:
            QTest.keyClick(self.view, char)
        settle(150)

    def focus(self) -> None:
        self.input.forceActiveFocus()
        settle()
        self.assertTrue(self.input.property("activeFocus"))

    def card(self) -> Any:
        return self.field.property("card")

    def in_card(self, name: str) -> Any:
        # Held: dropping the card's wrapper first would strand the child's.
        self.held = self.card()
        self.assertIsNotNone(self.held, "the card is open")
        return self.held.findChild(QtCore.QObject, name)

    def editor(self) -> Any:
        return self.in_card("cardEditor")

    def card_assist(self) -> Any:
        return self.in_card("cardAssist")

    def edit_key(self, key: Any, modifier: Any = None) -> None:
        QTest.keyClick(self.editor().window(), key,
                       modifier or QtCore.Qt.KeyboardModifier.NoModifier)
        settle(120)

    def write(self, text: str) -> None:
        """Start an expression in the field and type `text` in its card."""
        self.focus()
        self.keys("=")
        editor = self.editor()
        editor.setProperty("text", text)
        editor.setProperty("cursorPosition", len(text))
        settle()

    def suggestions(self) -> list[str]:
        found = self.card_assist().property("suggestions")
        if hasattr(found, "toVariant"):
            found = found.toVariant()
        return [s["label"] for s in found]

    def inline(self, text: str) -> None:
        """`text` in the field itself, its card switched off."""
        self.field.setProperty("cardOnEdit", False)
        self.focus()
        self.input.setProperty("text", text)
        self.input.setProperty("cursorPosition", len(text))
        settle()

    def setUp(self) -> None:
        self.view.requestActivate()
        self.field.setProperty("cardOnEdit", True)
        self.field.setProperty("cardDismissed", False)
        self.field.setProperty("text", "")
        self.root.findChild(QtCore.QObject, "g").setProperty("text", "")
        settle()

    def fx(self) -> Any:
        return next(c for c in self.field.childItems()
                    if c.property("text") == "<i>f</i>x")

    # -- the field --

    def test_a_plain_value_opens_no_card(self) -> None:
        self.focus()
        self.keys("12")
        self.assertIsNone(self.card())

    def test_equals_opens_the_card_and_the_field_lists_nothing(self) -> None:
        self.focus()
        self.keys("=")
        self.assertTrue(self.field.property("expressing"))
        self.assertEqual(self.editor().property("text"), "")
        self.assertFalse(self.assist.property("holding"))
        self.assertFalse(self.assist.property("listed"))

    def test_fx_opens_the_card(self) -> None:
        self.field.setProperty("text", "12")
        fx = self.fx()
        centre = fx.mapToScene(QtCore.QPointF(fx.width() / 2,
                                              fx.height() / 2)).toPoint()
        QTest.mouseClick(self.view, QtCore.Qt.MouseButton.LeftButton,
                         QtCore.Qt.KeyboardModifier.NoModifier, centre)
        settle(150)
        self.assertTrue(self.field.property("expressing"))
        self.assertEqual(self.editor().property("text"), "")

    def test_no_owner_no_card(self) -> None:
        other = self.root.findChild(QtCore.QObject, "g")
        self.part(other, "QQuickTextInput").forceActiveFocus()
        settle()
        self.keys("=Pa")
        self.assertIsNone(other.property("card"))
        self.assertFalse(other.property("expressing"))
        self.assertEqual(other.property("text"), "=Pa")

    def test_shift_enter_opens_the_card_with_the_expression(self) -> None:
        self.field.setProperty("text", "=Pad.Length")
        self.focus()
        self.assertIsNone(self.card(), "a value set is not an edit")
        QTest.keyClick(self.view, QtCore.Qt.Key.Key_Return,
                       QtCore.Qt.KeyboardModifier.ShiftModifier)
        settle(150)
        self.assertEqual(self.editor().property("text"), "Pad.Length")

    # -- the card --

    def test_an_expression_lists_what_fits(self) -> None:
        self.write("Pa")
        self.assertTrue(self.card_assist().property("typing"))
        self.assertIn("Pad", self.suggestions())
        self.assertIn("Params", self.suggestions())

    def test_tab_puts_the_pick_in(self) -> None:
        self.write("Para")
        self.edit_key(QtCore.Qt.Key.Key_Tab)
        self.assertEqual(self.editor().property("text"), "<<Params>>.")
        self.assertEqual(self.suggestions(), ["Thickness"])

    def test_arrows_pick_and_return_puts_it_in(self) -> None:
        self.write("Pad.Len")
        self.edit_key(QtCore.Qt.Key.Key_Down)
        self.edit_key(QtCore.Qt.Key.Key_Return)
        self.assertEqual(self.editor().property("text"), "Pad.Length2")

    def test_return_finishes_a_name_still_being_typed(self) -> None:
        accepted: list[bool] = []
        self.on(self.field, "accepted", lambda: accepted.append(True))
        self.write("Pad.Len")
        self.edit_key(QtCore.Qt.Key.Key_Return)
        self.assertEqual(accepted, [])
        self.assertEqual(self.editor().property("text"), "Pad.Length")

    def test_return_in_a_valid_expression_applies_it(self) -> None:
        accepted: list[bool] = []
        self.on(self.field, "accepted", lambda: accepted.append(True))
        self.write("Params.Thickness * 2")
        self.edit_key(QtCore.Qt.Key.Key_Return)
        self.assertIsNone(self.card())
        self.assertEqual(accepted, [True])
        self.assertEqual(self.field.property("text"),
                         "=Params.Thickness * 2")

    def test_return_after_an_operator_applies_it(self) -> None:
        accepted: list[bool] = []
        self.on(self.field, "accepted", lambda: accepted.append(True))
        self.write("Params.Thickness * ")
        self.assertIn("Pad", self.suggestions())
        self.edit_key(QtCore.Qt.Key.Key_Return)
        self.assertEqual(accepted, [True])
        self.assertEqual(self.field.property("text"), "=Params.Thickness *")

    def test_shift_enter_in_the_card_is_a_new_line(self) -> None:
        accepted: list[bool] = []
        self.on(self.field, "accepted", lambda: accepted.append(True))
        self.write("Params.Thickness *\n2")
        self.edit_key(QtCore.Qt.Key.Key_Return)
        self.assertEqual(self.field.property("text"), "=Params.Thickness * 2")
        self.assertEqual(accepted, [True])

    def test_the_result_shows(self) -> None:
        self.write("Params.Thickness * 2")
        result = self.card_assist().property("result")
        if hasattr(result, "toVariant"):
            result = result.toVariant()
        self.assertEqual(result, {"ok": True, "text": "6.00 mm"})

    def test_escape_hides_the_list_then_cancels(self) -> None:
        self.write("Pa")
        self.edit_key(QtCore.Qt.Key.Key_Escape)
        self.assertIsNotNone(self.card())
        self.edit_key(QtCore.Qt.Key.Key_Escape)
        self.assertIsNone(self.card())

    def test_cancelled_the_field_edits_inline(self) -> None:
        self.field.setProperty("text", "=Pad.Length")
        self.focus()
        QTest.keyClick(self.view, QtCore.Qt.Key.Key_Return,
                       QtCore.Qt.KeyboardModifier.ShiftModifier)
        settle(150)
        self.edit_key(QtCore.Qt.Key.Key_Escape)     # the suggestions first
        self.edit_key(QtCore.Qt.Key.Key_Escape)
        self.assertIsNone(self.card())
        self.view.requestActivate()     # offscreen, closing gives it no focus
        settle()
        self.input.setProperty("cursorPosition", len("Pad.Length"))
        self.keys("2")
        self.assertIsNone(self.card())
        self.assertEqual(self.field.property("text"), "=Pad.Length2")

    # -- expression mode, inline --

    def test_typing_equals_enters_expression_mode(self) -> None:
        self.inline("")
        self.keys("=Pa")
        self.assertTrue(self.field.property("expressing"))
        self.assertEqual(self.input.property("text"), "Pa")
        self.assertEqual(self.field.property("text"), "=Pa")

    def test_backspace_at_the_start_leaves_the_mode(self) -> None:
        self.inline("=12")
        self.input.setProperty("cursorPosition", 0)
        self.key(QtCore.Qt.Key.Key_Backspace)
        self.assertFalse(self.field.property("expressing"))
        self.assertEqual(self.field.property("text"), "12")

    def test_typing_over_the_whole_expression_replaces_it(self) -> None:
        self.inline("=Params.Thickness * 2")
        self.input.selectAll()
        settle()
        self.assertTrue(self.field.property("wholeSelected"))
        self.keys("5")
        self.assertFalse(self.field.property("expressing"))
        self.assertEqual(self.field.property("text"), "5")

    def test_the_text_reads_back_as_it_came(self) -> None:
        self.field.setProperty("text", "= Pad.Length")
        settle()
        self.assertTrue(self.field.property("expressing"))
        self.assertEqual(self.input.property("text"), "Pad.Length")
        self.assertEqual(self.field.property("text"), "= Pad.Length")

    def test_no_owner_keeps_the_equals_as_text(self) -> None:
        other = self.root.findChild(QtCore.QObject, "g")
        other.setProperty("text", "=Pa")
        settle()
        self.assertFalse(other.property("expressing"))
        self.assertEqual(self.part(other, "QQuickTextInput")
                         .property("text"), "=Pa")


class ReferenceTests(unittest.TestCase):

    def test_dotted_references_are_found(self) -> None:
        text = "Sheet.Width * 2 + <<My Params>>.Gap - sin(pi) + Doc#Pad.Length"
        self.assertEqual([r[2] for r in ex.references(text)],
                         ["Sheet.Width", "<<My Params>>.Gap",
                          "Doc#Pad.Length"])

    def test_numbers_and_functions_are_not(self) -> None:
        self.assertEqual(ex.references("2.5 mm + sqrt(4) + pi"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
