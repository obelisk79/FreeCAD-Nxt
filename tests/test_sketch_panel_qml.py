"""The experimental sketch task panel: its bridge and both QML views.

The real bridge reads a stand-in sketch; the cards and the pill are
shown offscreen. Checks what each state shows, that a click reaches the
sketch in one undo step, and that nothing is read while the setting is
off.

Run with: python3 tests/test_sketch_panel_qml.py
"""

from __future__ import annotations

import importlib
import os
import sys
import types
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtCore, QtGui, QtQuick, QtWidgets  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from sketch_fakes import Constraint, LineSegment, Sketch  # noqa: E402

store: dict[str, Any] = {}
App, Gui = fakes.install(ParamGet=fakes.params(store))

from freecad.nxt.core import settings  # noqa: E402
from freecad.nxt.tools import sketch_contents, sketch_panel  # noqa: E402
from freecad.nxt.ui.theme import Theme  # noqa: E402

QML = ROOT / "freecad" / "nxt" / "resources" / "qml"
BAD = ("binding loop", "is not defined", "cannot read property",
       "unable to assign", "typeerror", "referenceerror", "cannot assign",
       "is not a function", "required property", "cannot override")
problems: list[str] = []


def _handler(_mode: Any, _context: Any, message: str) -> None:
    if any(token in str(message).lower() for token in BAD):
        problems.append(str(message))
        print(message)


QtCore.qInstallMessageHandler(_handler)

app = QtWidgets.QApplication(sys.argv)
sketch = Sketch()
selected: list[str] = []
commands: list[str] = []
Gui.ActiveDocument = types.SimpleNamespace(
    getInEdit=lambda: sketch.ViewObject)


def _add(*args: Any) -> None:
    """FreeCAD's two forms: (doc, object, name) or (object, [names])."""
    if len(args) == 3:
        selected.append(args[2])
    elif isinstance(args[1], (list, tuple)) and not isinstance(args[0], str):
        selected.extend(args[1])
    else:
        raise ValueError("type must be 'DocumentObject, list of subnames'")


Gui.Selection = types.SimpleNamespace(
    getSelectionEx=lambda: [types.SimpleNamespace(
        ObjectName="Sketch", SubElementNames=selected)],
    clearSelection=selected.clear, addSelection=_add)
Gui.runCommand = commands.append
Gui.Command = types.SimpleNamespace(get=lambda _name: types.SimpleNamespace(
    isActive=lambda: True))


def settle(seconds: float = 0.15) -> None:
    end = QtCore.QTime.currentTime().addMSecs(int(seconds * 1000))
    while QtCore.QTime.currentTime() < end:
        app.processEvents()


def check(name: str, condition: bool) -> None:
    print("  %-58s %s" % (name, "ok" if condition else "FAIL"))
    if not condition:
        problems.append(name)


def items_of(item: Any) -> list[Any]:
    out, stack = [], [item]
    while stack:
        current = stack.pop()
        out.append(current)
        stack.extend(current.childItems())
    return out


def shown(item: Any) -> bool:
    while item is not None:
        if not item.property("visible"):
            return False
        item = item.parentItem()
    return True


def texts(view: QtQuick.QQuickView) -> list[str]:
    return [str(i.property("text")) for i in items_of(view.contentItem())
            if i.inherits("QQuickText") and shown(i)
            and i.property("text")]


def text_item(view: QtQuick.QQuickView, text: str) -> Any:
    return next(i for i in items_of(view.contentItem())
                if i.property("text") == text and shown(i))


def click(view: QtQuick.QQuickView, item: Any) -> None:
    point = item.mapToScene(QtCore.QPointF(item.property("width") / 2,
                                           item.property("height") / 2)
                            ).toPoint()
    QTest.mouseClick(view, QtCore.Qt.MouseButton.LeftButton,
                     QtCore.Qt.KeyboardModifier.NoModifier, point)
    settle()


def pick(*names: str) -> None:
    selected[:] = names
    bridge.touch()
    settle()


def load(source: str) -> QtQuick.QQuickView:
    view = QtQuick.QQuickView()
    view.engine().addImportPath(str(QML))
    view.rootContext().setContextProperty("theme", theme)
    view.rootContext().setContextProperty("sketch", bridge)
    view.setResizeMode(QtQuick.QQuickView.ResizeMode.SizeViewToRootObject)
    view.setSource(QtCore.QUrl.fromLocalFile(str(QML / source)))
    for error in view.errors():
        problems.append(error.toString())
    view.show()
    settle()
    return view


theme = Theme()
bridge = sketch_panel.SketchBridge()

print("always on")
check("no setting turns it off", "SketchPanel" not in settings.DEFAULTS)
bridge.refresh()
check("the edited sketch is read", bridge.active)

cards = load("SketchPanel.qml")
pill = load("SketchPill.qml")

print("quiet")
check("the cards show only the closed Contents card",
      sorted(texts(cards)) == ["4 elements · 4 constraints", "Contents",
                               "Show FreeCAD's lists"])
check("the pill links the degrees of freedom", "3 DoF" in texts(pill))
click(pill, text_item(pill, "3 DoF"))
check("the link selects what is free: points and edges",
      selected == ["Vertex6", "Edge4"] and not commands)
check("and lists it in Contents", bridge.contents.open
      and bridge.contents.filters == ["free"])


def close_contents() -> None:
    """Back to the quiet panel: Contents closed, unfiltered, nothing picked."""
    settle(0.2)
    bridge.contents.toggleFilter("free")
    bridge.contents.setOpen(False)
    selected.clear()
    settle()


close_contents()
quiet_height = cards.rootObject().property("implicitHeight")


def accepted_press(view: QtQuick.QQuickView, item: Any) -> bool:
    """Whether a press on `item` stays in the view, not the 3D view."""
    point = item.mapToScene(QtCore.QPointF(2, 2))
    press = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress, point, point,
        QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier)
    press.setAccepted(False)
    QtCore.QCoreApplication.sendEvent(view, press)
    accepted = press.isAccepted()
    release = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease, point, point,
        QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier)
    QtCore.QCoreApplication.sendEvent(view, release)
    settle(0.5)
    return accepted


check("a press on the link stays in the pill",
      accepted_press(pill, text_item(pill, "3 DoF")))
check("so does one on its plain parts",
      accepted_press(pill, pill.rootObject()))
commands.clear()
close_contents()     # the press on the link opened it
quiet_height = cards.rootObject().property("implicitHeight")

print("an element")
pick("Edge1")
check("its card names it", "Line 1" in texts(cards))
check("and its constraints as chips",
      {"Constraints on it", "1  Horizontal", "3  Coincident"}
      <= set(texts(cards)))
click(cards, text_item(cards, "3  Coincident"))
settle(0.6)         # a single tap waits out the double-click interval
check("a chip selects its constraint", selected == ["Constraint3"])
check("whose card shows its geometry as chips",
      {"Coincident 3", "Geometry", "Line 1", "Line 2"} <= set(texts(cards)))
click(cards, text_item(cards, "Line 2"))
settle(0.6)
check("a geometry chip selects it", selected == ["Edge2"])
pick("Edge1")
check("the cards grow to hold it",
      cards.rootObject().property("implicitHeight") > quiet_height)
bridge.setConstruction(0, True)
settle()
check("Construction is set in one undo step",
      0 in sketch.construction and sketch.Document.steps
      == ["Toggle construction geometry", "commit"])
check("and the sketch is solved, so it redraws", sketch.solved == 1)

print("a constraint")
pick("Constraint2")
check("its card shows what it is, and its value",
      {"Distance 2", "32.00 mm", "Driving", "Active"} <= set(texts(cards)))
pick("Constraint1")
check("Driving is offered for a dimension only",
      "Driving" not in texts(cards) and "Active" in texts(cards))
bridge.rename(0, " Level ")
settle()
check("a name is kept, trimmed", sketch.Constraints[0].Name == "Level")

print("a problem")
pick()
sketch.ConflictingConstraints = [2, 4]
bridge.touch()
settle()
check("the cards list the conflicting constraints",
      {"Over-constrained", "2", "4"} <= set(texts(cards)))
check("the pill names the problem and links them",
      {"Over-constrained", "2, 4"} <= set(texts(pill)))
click(pill, text_item(pill, "2, 4"))
check("the link selects them",
      commands[-1] == "Sketcher_SelectConflictingConstraints")
bridge.setDriving(1, False)
settle()
check("a dimension can be made a reference",
      sketch.Constraints[1].Driving is False)
bridge.remove(3)
sketch.ConflictingConstraints = []
settle()
check("a constraint can be deleted", len(sketch.Constraints) == 3)
check("and the cards go quiet again",
      "Over-constrained" not in texts(cards))

print("settings")
pill.rootObject().setProperty("open", True)
settle()
check("the pill opens the settings above itself",
      {"Grid", "Snap", "Auto constraints", "Normal", "Construction",
       "External"} <= set(texts(pill)))
bridge.turn("grid", False)
bridge.turn("snapToGrid", True)
bridge.setSnapAngle("15°")
bridge.drawAbove(1)
settle()
check("a view setting reaches the sketch's view",
      sketch.ViewObject.ShowGrid is False)
check("a parameter setting reaches FreeCAD's parameters",
      store.get("SnapToGrid") is True and store.get("SnapAngle") == 15.0)
check("the render order swaps two places",
      [store.get(name) for name in sketch_panel.ORDER] == [2, 1, 3])
check("and the pill shows the new order",
      bridge.switches["order"] == [2, 1, 3])

print("lists")
bridge.browse("constraints", True)
check("a list can be asked for", bridge.shows("constraints")
      and not bridge.shows("elements"))

print("contents")
App.Units = types.SimpleNamespace(Quantity=fakes.Quantity)
pick()
model = bridge.contents
reads: list[int] = []
original_read = sketch_contents.read


def counted_read(target: Any) -> Any:
    reads.append(1)
    return original_read(target)


sketch_contents.read = counted_read
check("closed, the list reads nothing", model.rowCount() == 0)
click(cards, text_item(cards, "Contents"))
check("open, it lists the elements",
      {"Line 1", "Line 2", "Circle 4", "External 1"} <= set(texts(cards)))
check("with a ring on what can move", any(
    i.inherits("QQuickItem") and i.property("level") == 1 and shown(i)
    for i in items_of(cards.contentItem())))
click(cards, text_item(cards, "Line 2"))
settle(0.2)
check("a row selects what it names", selected == ["Edge2"])
bridge.touch()
settle()
check("and opens its strip", "Construction" in texts(cards))
click(cards, text_item(cards, "2  Width"))
settle(0.6)         # a single tap waits out the double-click interval
bridge.touch()
settle(0.3)
check("a constraint chip opens the constraints tab on it",
      model.tab == "constraints" and selected == ["Constraint2"]
      and "Width" in texts(cards))
click(cards, text_item(cards, "Line 2"))
settle(0.6)
bridge.touch()
settle(0.3)
check("and a geometry chip goes back to the elements",
      model.tab == "elements" and selected == ["Edge2"])
sketch.Constraints[1].Driving = True     # made a reference above
bridge.edited()
model.setTab("constraints")
settle(0.4)
check("the constraints tab leads with dimensions",
      {"Dimensions  1", "Width"} <= set(texts(cards)))
field = next(i for i in items_of(cards.contentItem())
             if i.inherits("QQuickTextInput") and shown(i)
             and i.property("text") == "32.00 mm")
cards.requestActivate()
field.forceActiveFocus()
field.setProperty("text", "40 mm")
field.setProperty("cursorPosition", 5)
QTest.keyClick(cards, QtCore.Qt.Key.Key_Space)
QTest.keyClick(cards, QtCore.Qt.Key.Key_Backspace)
QTest.keyClick(cards, QtCore.Qt.Key.Key_Return)
settle()
check("a typed value is set in one undo step",
      sketch.Constraints[1].Value == 40.0
      and sketch.Document.steps[-2:]
      == ["Modify sketch constraints", "commit"])
toasts: list[tuple[Any, str, bool]] = []
services_module = importlib.import_module("freecad.nxt.app.services")
services_module.toast = (
    lambda doc, message, after_undo=None, undoable=True, actions=(),
    sticky=False: toasts.append((doc, message, undoable)))
sketch.ExpressionEngine = [(".Constraints.Width", "Sheet.w")]
cards.rootObject().forceActiveFocus()     # leave the value field
bridge.edited()
settle(0.4)
check("a value an expression sets shows marked fx",
      "<i>f</i>x" in "".join(str(i.property("text")) for i in items_of(
          cards.contentItem()) if i.inherits("QQuickText") and shown(i)))
field = next(i for i in items_of(cards.contentItem())
             if i.inherits("QQuickTextInput")
             and i.property("text") == "Sheet.w")
check("and the field holds the expression to edit",
      field.parentItem().property("text") == "= Sheet.w")
cards.requestActivate()
field.forceActiveFocus()
field.parentItem().setProperty("text", "45 mm")
QTest.keyClick(cards, QtCore.Qt.Key.Key_Space)
QTest.keyClick(cards, QtCore.Qt.Key.Key_Backspace)
QTest.keyClick(cards, QtCore.Qt.Key.Key_Return)
settle()
check("a value typed over it replaces the expression",
      sketch.Constraints[1].Value == 45.0
      and sketch.ExpressionEngine == [])
check("and a toast says so, with Undo",
      toasts and toasts[-1][1] == "Removed the expression on Width"
      and toasts[-1][2])
bridge.setExpression(1, "= Sheet.h")
settle()
check("an expression typed after = binds it",
      sketch.ExpressionEngine == [("Constraints.Width", "Sheet.h")])
sketch.ExpressionEngine = []
bridge.edited()
settle(0.3)
reads.clear()
for _ in range(5):
    bridge.edited()
    app.processEvents()
settle(0.4)
# The first change is read at once; the rest once they stop, as a drag.
check("a burst of changes is read at its start and end", len(reads) == 2)
model.setOpen(False)
settle()
bridge.edited()
settle(0.3)
check("while closed nothing is read", len(reads) == 2)
sketch_contents.read = original_read

print("large")
big = Sketch()
big.Geometry = [LineSegment() for _ in range(3000)]
big.construction = set()
big.Constraints = [Constraint("Coincident", i, i + 1) for i in range(2999)]
Gui.ActiveDocument = types.SimpleNamespace(getInEdit=lambda: big.ViewObject)
model.setOpen(True)
model.setTab("elements")
bridge.edited()
settle(0.4)
made = [i for i in items_of(cards.contentItem())
        if i.property("kind") == "element"]
check("3000 rows make only the delegates on screen",
      model.rowCount() > 3000 and 0 < len(made) < 60)

print("click away")
from freecad.nxt.ui import quick_host  # noqa: E402


class Viewport(QtWidgets.QWidget):
    """The 3D view under the pill: records the mouse events it is given."""

    def __init__(self) -> None:
        super().__init__()
        self.got: list[Any] = []

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802
        self.got.append(event.type())

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802
        self.got.append(event.type())

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
        self.got.append(event.type())


holder = Viewport()
holder.resize(600, 400)
elsewhere = QtWidgets.QWidget(holder)
elsewhere.setGeometry(0, 300, 600, 100)
Gui.ActiveDocument = types.SimpleNamespace(
    getInEdit=lambda: sketch.ViewObject)
bridge.refresh()
floating = quick_host.make_view(holder, "SketchPill.qml",
                                {"theme": theme, "sketch": bridge},
                                floating=True)
away = sketch_panel._ClickAway(floating)
shield = sketch_panel._Shield(floating, holder)
holder.show()
settle()
link = next(i for i in items_of(floating.rootObject())
            if i.property("text") == "3 DoF")
at = link.mapToScene(QtCore.QPointF(4, 4)).toPoint()
outside = QtCore.QPoint(floating.width() + 40, floating.height() + 40)
selected.clear()
QTest.mousePress(floating, QtCore.Qt.MouseButton.LeftButton,
                 QtCore.Qt.KeyboardModifier.NoModifier, at)
QTest.mouseMove(floating, outside)
QTest.mouseRelease(floating, QtCore.Qt.MouseButton.LeftButton,
                   QtCore.Qt.KeyboardModifier.NoModifier, outside)
settle(0.3)
check("a quick press on DoF still selects what is free",
      selected == ["Vertex6", "Edge4"])
check("and its release never reaches the sketch view", not holder.got)
# As some Qt versions do: the pill's press handed on to the view too.
under = floating.geometry().center()
for kind, buttons in ((QtCore.QEvent.Type.MouseButtonPress,
                       QtCore.Qt.MouseButton.LeftButton),
                      (QtCore.QEvent.Type.MouseMove,
                       QtCore.Qt.MouseButton.LeftButton),
                      (QtCore.QEvent.Type.MouseButtonRelease,
                       QtCore.Qt.MouseButton.NoButton)):
    at_view = QtCore.QPointF(under if kind != QtCore.QEvent.Type.MouseMove
                             else outside + floating.pos())
    QtWidgets.QApplication.sendEvent(holder, QtGui.QMouseEvent(
        kind, at_view, QtCore.QPointF(holder.mapToGlobal(
            at_view.toPoint())), QtCore.Qt.MouseButton.LeftButton
        if kind != QtCore.QEvent.Type.MouseMove
        else QtCore.Qt.MouseButton.NoButton, buttons,
        QtCore.Qt.KeyboardModifier.NoModifier))
check("a press on the pill handed to the view is kept from it, drag "
      "and release too", not holder.got)
QTest.mouseClick(holder, QtCore.Qt.MouseButton.LeftButton)
settle()
check("a click on the view itself still does",
      QtCore.QEvent.Type.MouseButtonRelease in holder.got)
bridge.contents.toggleFilter("free")
bridge.contents.setOpen(False)
settle()
top = floating.rootObject()
top.setProperty("open", True)
settle()
QTest.mouseClick(elsewhere, QtCore.Qt.MouseButton.LeftButton)
settle()
check("a press elsewhere closes the settings", not top.property("open"))
top.setProperty("open", True)
settle()
QTest.mouseClick(floating, QtCore.Qt.MouseButton.LeftButton,
                 QtCore.Qt.KeyboardModifier.NoModifier,
                 QtCore.QPoint(5, int(top.property("height")) - 5))
settle()
check("a press inside leaves them open", bool(top.property("open")))
escape = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress,
                         QtCore.Qt.Key.Key_Escape,
                         QtCore.Qt.KeyboardModifier.NoModifier)
kept = QtCore.QCoreApplication.sendEvent(elsewhere, escape)
settle()
check("Escape closes them, and is kept from Sketcher",
      not top.property("open") and kept)
check("once closed, nothing else is watched",
      not away.eventFilter(elsewhere, QtGui.QKeyEvent(
          QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_A,
          QtCore.Qt.KeyboardModifier.NoModifier))
      and not away._watching)
holder.close()

print("leaving")
Gui.ActiveDocument = types.SimpleNamespace(getInEdit=lambda: None)
bridge.touch()
settle()
check("the bridge goes idle with the edit", not bridge.active)

for view in (cards, pill):
    view.setSource(QtCore.QUrl())
print("PROBLEMS: %d" % len(problems))
for problem in problems:
    print("  *", problem)
print("SKETCH PANEL QML PASSED" if not problems
      else "SKETCH PANEL QML FAILED")
sys.exit(1 if problems else 0)
