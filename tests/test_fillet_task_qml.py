"""FilletTask.qml, loaded offscreen against a stub bridge.

Run with: python3 tests/test_fillet_task_qml.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtCore, QtGui, QtQuick, QtTest  # noqa: E402

App, Gui = fakes.install(ParamGet=fakes.params({}))

from freecad.nxt.tools import expressions as ex  # noqa: E402
from freecad.nxt.ui.theme import Theme  # noqa: E402

QML = ROOT / "freecad" / "nxt" / "resources" / "qml"
BAD = ("binding loop", "is not defined", "cannot read property",
       "unable to assign", "typeerror", "referenceerror", "cannot assign",
       "is not a function", "required property")
problems: list[str] = []


def _handler(_mode: object, _context: object, message: str) -> None:
    print(message)
    if any(token in str(message).lower() for token in BAD):
        problems.append(str(message))


QtCore.qInstallMessageHandler(_handler)
app = QtGui.QGuiApplication(sys.argv)
calls: list[tuple[str, object]] = []
EDGES = [{"name": "Edge12", "short": False, "limit": "",
          "colour": "#f2bf00"},
         {"name": "Edge16", "short": True, "limit": "2.53 mm max",
          "colour": "#e62626"}]
SIZES = [{"start": "1 mm", "end": "4 mm"}, {"start": "2 mm", "end": "5 mm"}]


def _value(kind: type, value: object) -> object:
    return QtCore.Property(kind, lambda _self: value, notify=changed)


#: What a slot answers, by name; True unless a text slot is given no text.
answers: dict[str, bool] = {}


def _slot(name: str, *kinds: type) -> object:
    def record(_self: object, *args: object) -> bool:
        calls.append((name, args[0] if len(args) < 2 else args))
        empty = (bool(args) and isinstance(args[-1], str)
                 and not args[-1].strip())
        return not empty and answers.get(name, True)
    # Qt names the slot by the function's name.
    record.__name__ = name
    return QtCore.Slot(*kinds, result=bool)(record)


changed = QtCore.Signal()
#: The chamfer's panel, then the fillet's with its G2 rows shown.
KINDS = (True, False)


def stub(flat: bool, **state: object) -> type:
    values = {"canVary": True, "variable": False, "varying": False,
              "useAllEdges": False, "edges": EDGES, **state}
    return type("Stub", (QtCore.QObject,), {
        "canVary": _value(bool, values["canVary"]),
        "variable": _value(bool, values["variable"]),
        "varying": _value(bool, values["varying"]),
        "startNumber": _value(str, "1"), "endNumber": _value(str, "4"),
        "sizes": _value(list, SIZES),
        "setVariable": _slot("setVariable", bool),
        "setSizeText": _slot("setSizeText", bool, str),
        "setEdgeSize": _slot("setEdgeSize", int, bool, str),
        "swapEdge": _slot("swapEdge", int),
        "changed": changed,
        "radiusText": _value(str, "3 mm"), "radius": _value(float, 3.0),
        "radiusNumber": _value(str, "3"), "radiusUnit": _value(str, "mm"),
        "owner": _value(str, "Doc#Fillet"),
        "radiusExpression": _value(str, ""),
        "fits": _value(float, 2.53),
        "fitsText": _value(str, "2.53 mm"), "failing": _value(int, 1),
        "source": _value(str, "Pad004"),
        "useAllEdges": _value(bool, values["useAllEdges"]),
        "refine": _value(bool, True), "edges": _value(list, values["edges"]),
        "preview": _value(bool, True), "flat": _value(bool, flat),
        "curvature": _value(bool, True),
        "setCurvature": _slot("setCurvature", bool),
        "tangentRatio": _value(str, "0.20"),
        "curvatureRatio": _value(str, "0.60"),
        "ratioStep": _value(float, 0.05),
        "setRatioText": _slot("setRatioText", str, str),
        "previewRatioText": _slot("previewRatioText", str, str),
        "tangentEdges": _value(bool, True),
        "setTangentEdges": _slot("setTangentEdges", bool),
        "triangleCorners": _value(bool, True),
        "setTriangleCorners": _slot("setTriangleCorners", bool),
        "setPreview": _slot("setPreview", bool),
        "setRadiusText": _slot("setRadiusText", str),
        "step": _slot("step", int, bool), "useFits": _slot("useFits"),
        "remove": _slot("remove", str), "clear": _slot("clear"),
        "setUseAllEdges": _slot("setUseAllEdges", bool),
        "setRefine": _slot("setRefine", bool), "hover": _slot("hover", str),
    })


theme = Theme()
views = []


def load(task: QtCore.QObject) -> QtQuick.QQuickView:
    view = QtQuick.QQuickView()
    views.append((view, task))
    view.engine().addImportPath(str(QML))
    view.rootContext().setContextProperty("theme", theme)
    view.rootContext().setContextProperty("task", task)
    view.rootContext().setContextProperty("expressions", ex.helper())
    view.setResizeMode(QtQuick.QQuickView.ResizeMode.SizeRootObjectToView)
    view.resize(340, 640)
    view.setSource(QtCore.QUrl.fromLocalFile(str(QML / "FilletTask.qml")))
    problems.extend(e.toString() for e in view.errors())
    view.show()
    settle()
    root = view.rootObject()
    if root is None or root.property("implicitHeight") <= 0:
        problems.append("the panel has no height")
    return view


def settle(ms: int = 0) -> None:
    for _ in range(20):
        app.processEvents()
    if ms:
        QtTest.QTest.qWait(ms)


def named(view: QtQuick.QQuickView, name: str) -> list[QtQuick.QQuickItem]:
    """Items by objectName down the visual tree, which reaches a Repeater's."""
    found: list[QtQuick.QQuickItem] = []
    pending = [view.rootObject()]
    while pending:
        item = pending.pop(0)
        if item.objectName() == name:
            found.append(item)
        pending += item.childItems()
    return found


def shown(view: QtQuick.QQuickView, name: str) -> bool:
    items = named(view, name)
    return bool(items) and all(i.isVisible() for i in items)


def check(ok: bool, what: str) -> None:
    if not ok:
        problems.append(what)


def type_into(view: QtQuick.QQuickView, field: QtQuick.QQuickItem,
              text: str, key: QtCore.Qt.Key) -> None:
    """Focus the field, type `text` over what it has, then press `key`."""
    view.requestActivate()
    centre = field.mapToScene(
        QtCore.QPointF(field.width() / 2, field.height() / 2))
    QtTest.QTest.mouseClick(view, QtCore.Qt.MouseButton.LeftButton,
                            QtCore.Qt.KeyboardModifier.NoModifier,
                            centre.toPoint())
    settle(50)
    QtTest.QTest.keyClick(view, QtCore.Qt.Key.Key_A,
                          QtCore.Qt.KeyboardModifier.ControlModifier)
    for char in text:
        QtTest.QTest.keyClick(view, char)
    if not text:
        QtTest.QTest.keyClick(view, QtCore.Qt.Key.Key_Delete)
    settle()
    QtTest.QTest.keyClick(view, key)
    settle()


def applied(name: str) -> list[object]:
    return [arg for n, arg in calls if n == name]


for flat in KINDS:
    load(stub(flat)())

# Constant: the switch is there, the single field is, the rows are not.
view = load(stub(False)())
check(shown(view, "variableSwitch"), "constant: the switch is hidden")
check(shown(view, "radiusField"), "constant: the radius field is hidden")
check(not shown(view, "startRowField"), "constant: Start is shown")
check(not named(view, "edgeRow"), "constant: edge rows exist")
check(not shown(load(stub(False, canVary=False)()), "variableSwitch"),
      "a fillet that cannot vary shows the switch")
check(not shown(load(stub(False, useAllEdges=True)()), "variableSwitch"),
      "all edges shows the switch")

# Varying with two edges: a row each replaces Start and End.
view = load(stub(False, variable=True, varying=True)())
check(shown(view, "variableSwitch"), "varying: the switch is hidden")
check(not shown(view, "radiusField"), "varying: the radius field is shown")
check(not shown(view, "startRowField") and not shown(view, "endRowField"),
      "varying, two edges: Start and End are shown")
check(len(named(view, "edgeRow")) == len(EDGES),
      "varying: a row is not shown per edge")
check(len(named(view, "rowStart")) == len(EDGES),
      "varying: no start field per row")
marks = [mark.property("color").name() for mark in named(view, "edgeMark")]
check(marks == [edge["colour"] for edge in EDGES],
      f"varying: each row shows its edge's colour mark: {marks}")
row_top = named(view, "edgeRow")[0].mapToScene(QtCore.QPointF(0, 0)).y()
switch_top = named(view, "variableSwitch")[0].mapToScene(
    QtCore.QPointF(0, 0)).y()
check(row_top < switch_top, "varying: the rows are not in the size area")

swaps = named(view, "swap")
check(len(swaps) == len(EDGES), "varying: no swap button per row")
if swaps:
    centre = swaps[1].mapToScene(QtCore.QPointF(swaps[1].width() / 2,
                                                swaps[1].height() / 2))
    QtTest.QTest.mouseClick(view, QtCore.Qt.MouseButton.LeftButton,
                            QtCore.Qt.KeyboardModifier.NoModifier,
                            centre.toPoint())
    settle(100)
    check(applied("swapEdge") == [1], f"swap: {applied('swapEdge')}")

row_end = named(view, "rowEnd")[1]
calls.clear()
type_into(view, row_end, "3", QtCore.Qt.Key.Key_Return)
check(applied("setEdgeSize") == [(1, False, "3")],
      f"row end: {applied('setEdgeSize')}")

# Varying with one edge, or none: Start and End, the edge a plain chip.
for picked in (EDGES[:1], []):
    view = load(stub(False, variable=True, varying=True, edges=picked)())
    check(shown(view, "startRowField") and shown(view, "endRowField"),
          f"varying, {len(picked)} edges: Start and End are hidden")
    check(not named(view, "edgeRow"),
          f"varying, {len(picked)} edges: rows exist")
    check(shown(view, "variableSwitch"),
          f"varying, {len(picked)} edges: the switch is hidden")

# Typing shows at once, though the bridge answers every key with a change.
task = stub(False)()
view = load(task)
field = named(view, "radiusField")[0]
view.requestActivate()
centre = field.mapToScene(QtCore.QPointF(field.width() / 2,
                                         field.height() / 2))
QtTest.QTest.mouseClick(view, QtCore.Qt.MouseButton.LeftButton,
                        QtCore.Qt.KeyboardModifier.NoModifier,
                        centre.toPoint())
settle(50)
for char in "25":
    QtTest.QTest.keyClick(view, char)
    task.changed.emit()
    settle()
check(field.property("text") == "25", f"typed: {field.property('text')!r}")

view = load(stub(False, variable=True, varying=True, edges=EDGES[:1])())
chip_marks = named(view, "chipMark")
check(len(chip_marks) == 1 and shown(view, "chipMark")
      and chip_marks[0].property("color").name() == EDGES[0]["colour"],
      "varying, one edge: the chip shows its colour mark")
check(not shown(load(stub(False, edges=EDGES[:1])()), "chipMark"),
      "constant: the chip shows a colour mark")
start = named(view, "startRowField")[0]
type_into(view, start, "2,5", QtCore.Qt.Key.Key_Return)
check(applied("setSizeText") == [(True, "2,5")],
      f"Start 2,5: {applied('setSizeText')}")
calls.clear()

type_into(view, start, "=x", QtCore.Qt.Key.Key_Return)
check((True, "=x") in applied("setSizeText"),
      f"Start =x: {applied('setSizeText')}")
calls.clear()

type_into(view, start, "", QtCore.Qt.Key.Key_Return)
check(start.property("text") == "1", "an empty Start did not revert")

answers["setSizeText"] = False
type_into(view, start, "9", QtCore.Qt.Key.Key_Return)
check(start.property("text") == "1", "a refused Start did not revert")
answers.clear()
calls.clear()

type_into(view, start, "7", QtCore.Qt.Key.Key_Escape)
check(not applied("setSizeText") and start.property("text") == "1",
      "Escape did not revert Start")

end = named(view, "endRowField")[0]
type_into(view, end, "6", QtCore.Qt.Key.Key_Return)
check(applied("setSizeText") == [(False, "6")],
      f"End: {applied('setSizeText')}")

# Unloaded before the context goes, so teardown reads nothing from it.
for view, _task in views:
    view.setSource(QtCore.QUrl())

print("FILLET TASK QML PASSED" if not problems else "FILLET TASK QML FAILED")
for p in problems:
    print("  *", p)
sys.exit(1 if problems else 0)
