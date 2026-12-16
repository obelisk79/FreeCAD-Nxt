"""Nxt's number field: wheel, steppers, Up/Down and its scrubbing label.

The wheel steps a field only once it has the keyboard (#265); a hovered
field shows steppers; the label beside it scrubs it. Every change rests
before `stepped`, one recompute and one undo step.

Run with: python3 tests/test_number_field_qml.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtCore, QtGui, QtQuick  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

App, Gui = fakes.install()

from freecad.nxt.ui.theme import Theme  # noqa: E402

QML = ROOT / "freecad" / "nxt" / "resources" / "qml"
HOST = """
import QtQuick
import Nxt.Controls
Rectangle {
    width: 240; height: 120
    property int stepped: 0
    ScrubLabel {
        objectName: "label"
        x: 4; y: 44; width: 30; height: 16
        text: "Size"
        target: field
    }
    TextField {
        id: field
        objectName: "field"
        x: 40; y: 40; width: 120
        text: "5"
        stepFor: function (_modifiers) { return 1; }
        onStepped: parent.stepped += 1
    }
    TextField {
        objectName: "narrow"
        x: 40; y: 80; width: 48
        text: "12.5"
        suffix: "mm"
        stepFor: function (_modifiers) { return 1; }
    }
}
"""
#: Longer than the field's rest before the wheel is taken.
REST_MS = 500
#: A small move of the pointer inside the field.
NUDGE = 6

problems: list[str] = []
app = QtGui.QGuiApplication(sys.argv)
theme = Theme()


def settle(ms: int = 100) -> None:
    end = QtCore.QTime.currentTime().addMSecs(ms)
    while QtCore.QTime.currentTime() < end:
        app.processEvents()


def check(name: str, ok: bool) -> None:
    print("  %-52s %s" % (name, "ok" if ok else "FAIL"))
    if not ok:
        problems.append(name)


def wheel_at(window: QtQuick.QQuickView, at: QtCore.QPoint) -> None:
    event = QtGui.QWheelEvent(
        QtCore.QPointF(at), QtCore.QPointF(window.mapToGlobal(at)),
        QtCore.QPoint(0, 0), QtCore.QPoint(0, 120),
        QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier,
        QtCore.Qt.ScrollPhase.NoScrollPhase, False)
    QtGui.QGuiApplication.sendEvent(window, event)
    settle()


view = QtQuick.QQuickView()
view.engine().addImportPath(str(QML))
view.rootContext().setContextProperty("theme", theme)
with tempfile.TemporaryDirectory() as folder:
    host = Path(folder) / "host.qml"
    host.write_text(HOST, encoding="utf-8")
    view.setSource(QtCore.QUrl.fromLocalFile(str(host)))
problems += [e.toString() for e in view.errors()]
view.show()
settle()
field = view.rootObject().findChild(QtQuick.QQuickItem, "field")
centre = field.mapToScene(QtCore.QPointF(field.width() / 2,
                                         field.height() / 2)).toPoint()

print("TextField: the wheel, by intent")
root = view.rootObject()
QTest.mouseMove(view, centre)
QTest.mouseMove(view, centre + QtCore.QPoint(NUDGE, 0))
settle(REST_MS)
wheel_at(view, centre)
check("hovered, even moved and rested on, it leaves the wheel",
      field.property("text") == "5")

QTest.mouseClick(view, QtCore.Qt.MouseButton.LeftButton,
                 QtCore.Qt.KeyboardModifier.NoModifier, centre)
wheel_at(view, centre)
settle(REST_MS)
check("with the keyboard it steps, and rests once",
      field.property("text") == "6" and root.property("stepped") == 1)

QTest.keyClick(view, QtCore.Qt.Key.Key_Down)
settle(REST_MS)
check("Down steps it back", field.property("text") == "5")

print("TextField: steppers")
right = field.mapToScene(QtCore.QPointF(field.width() - 6,
                                        field.height() / 4)).toPoint()
QTest.mouseMove(view, right)
settle()
QTest.mouseClick(view, QtCore.Qt.MouseButton.LeftButton,
                 QtCore.Qt.KeyboardModifier.NoModifier, right)
settle(REST_MS)
check("the upper stepper steps it up", field.property("text") == "6")

print("ScrubLabel")
label = root.findChild(QtQuick.QQuickItem, "label")
start = label.mapToScene(QtCore.QPointF(label.width() / 2,
                                        label.height() / 2)).toPoint()
before = root.property("stepped")
QTest.mousePress(view, QtCore.Qt.MouseButton.LeftButton,
                 QtCore.Qt.KeyboardModifier.NoModifier, start)
for dx in range(4, 24, 4):
    QTest.mouseMove(view, start + QtCore.QPoint(dx, 0))
    settle(20)
check("dragging the label scrubs the value live",
      field.property("text") == "11"
      and root.property("stepped") == before)
QTest.mouseRelease(view, QtCore.Qt.MouseButton.LeftButton,
                   QtCore.Qt.KeyboardModifier.NoModifier,
                   start + QtCore.QPoint(20, 0))
settle()
check("released, it rests once", root.property("stepped") == before + 1)

print("TextField: narrow, with a unit")
narrow = root.findChild(QtQuick.QQuickItem, "narrow")
unit = next(c for c in narrow.childItems()
            if c.property("text") == "mm")
check("at rest it shows its unit", unit.property("visible"))
middle = narrow.mapToScene(QtCore.QPointF(narrow.width() / 3,
                                          narrow.height() / 2)).toPoint()
QTest.mouseMove(view, middle)
settle()
check("hovered, the unit gives way to the glyphs",
      not unit.property("visible"))
QTest.mouseClick(view, QtCore.Qt.MouseButton.LeftButton,
                 QtCore.Qt.KeyboardModifier.NoModifier, middle)
settle()
typed = next(c for c in narrow.childItems()
             if c.inherits("QQuickTextInput"))
check("a click there gives it the keyboard",
      bool(typed.property("activeFocus")))

print("PROBLEMS: %d" % len(problems))
for problem in problems:
    print("  * %s" % problem)
print("NUMBER FIELD QML %s" % ("FAILED" if problems else "PASSED"))
sys.exit(1 if problems else 0)
