"""Cancel in the Nxt fillet panel, against a document that undoes as 26.3.

FreeCAD's abort puts back each property the panel's previews changed,
the shape among them, and leaves the restored feature touched.

Run with: python3 tests/test_fillet_cancel.py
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
from PySide6 import QtCore, QtWidgets  # noqa: E402

App, Gui = fakes.install(ParamGet=fakes.params({}), Vector=fakes.Vector)
part = types.ModuleType("Part")
part.__getattr__ = lambda name: type(name, (), {})  # type: ignore
sys.modules.setdefault("Part", part)
Gui.ActiveDocument = None
Gui.Selection = types.SimpleNamespace(
    clearSelection=lambda: None, addObserver=lambda _o: None,
    removeObserver=lambda _o: None, clearPreselection=lambda: None)
Gui.Control = types.SimpleNamespace(closeDialog=lambda: None)

from freecad.nxt.tools import fillet_task  # noqa: E402
from freecad.nxt.ui import quick_host  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)


class Form(QtCore.QObject):
    def setWindowTitle(self, _title: str) -> None:  # noqa: N802
        return None

    def rootObject(self) -> Any:  # noqa: N802
        signal = types.SimpleNamespace(connect=lambda _slot: None)
        return types.SimpleNamespace(implicitHeightChanged=signal)


quick_host.make_view = lambda *_args, **_kwargs: Form()  # type: ignore

#: What a recompute writes, which neither touches nor is restored as input.
OUTPUTS = ("Shape",)


class Document:
    """Records changes in an open transaction; recomputes what is touched."""

    def __init__(self) -> None:
        self.objects: list[Feature] = []
        self.undo: dict[tuple[Feature, str], Any] | None = None
        self.recomputed: list[str] = []

    def openTransaction(self, _name: str) -> None:  # noqa: N802
        self.undo = {}

    def commitTransaction(self) -> None:  # noqa: N802
        self.undo = None

    def abortTransaction(self) -> None:  # noqa: N802
        for (obj, prop), value in (self.undo or {}).items():
            object.__setattr__(obj, prop, value)
            if prop not in OUTPUTS:
                obj.touched = True
        self.undo = None

    def recompute(self) -> None:
        stale: set[Feature] = set()
        for obj in self.objects:
            if obj.touched or (obj.BaseFeature in stale):
                obj.recompute()
                stale.add(obj)


class Feature:
    """A feature whose recompute makes a new shape."""

    def __init__(self, doc: Document, name: str,
                 base: Feature | None = None) -> None:
        self.Document, self.Name, self.BaseFeature = doc, name, base
        self.Label, self.ViewObject, self.Edges = name, None, []
        self.Proxy = types.SimpleNamespace(editing=False, dragging=False)
        self.Radius = 1.0
        self.Shape = object()
        self.touched = False
        doc.objects.append(self)

    def __setattr__(self, name: str, value: Any) -> None:
        doc = self.__dict__.get("Document")
        if doc is not None and doc.undo is not None:
            doc.undo.setdefault((self, name), getattr(self, name))
            if name not in OUTPUTS:
                self.__dict__["touched"] = True
        object.__setattr__(self, name, value)

    @property
    def State(self) -> list[str]:  # noqa: N802
        return ["Touched"] if self.touched else []

    def purgeTouched(self) -> None:  # noqa: N802
        self.touched = False

    def recompute(self) -> None:
        self.Shape = Shape()
        self.touched = False
        self.Document.recomputed.append(self.Name)


class Shape:
    def isSame(self, other: Any) -> bool:  # noqa: N802
        return other is self


class CancelTests(unittest.TestCase):

    def setUp(self) -> None:
        self.doc = Document()
        self.fillet = Feature(self.doc, "Fillet")
        self.after = Feature(self.doc, "After", self.fillet)
        self.fillet.Shape = Shape()

    def edited(self, created: bool = False) -> fillet_task.FilletTask:
        task = fillet_task.FilletTask(self.fillet, created)
        task.set_radius(2.0)
        task._recompute()
        self.doc.recomputed.clear()
        return task

    def test_cancel_leaves_the_features_after_alone(self) -> None:
        self.edited().reject()
        self.assertEqual(self.doc.recomputed, [])
        self.assertEqual(self.fillet.Radius, 1.0)
        self.assertNotIn("Touched", self.fillet.State)

    def test_cancel_recomputes_a_fillet_touched_before_its_panel(
            self) -> None:
        self.fillet.touched = True
        self.edited().reject()
        self.assertEqual(self.doc.recomputed, ["Fillet", "After"])


if __name__ == "__main__":
    unittest.main()
