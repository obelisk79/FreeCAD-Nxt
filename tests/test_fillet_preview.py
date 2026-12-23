"""When the Nxt fillet panel previews a new value.

Run with: python3 tests/test_fillet_preview.py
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

    def minimumHeight(self) -> int:  # noqa: N802
        return 100

    def rootObject(self) -> Any:  # noqa: N802
        signal = types.SimpleNamespace(connect=lambda _slot: None)
        return types.SimpleNamespace(implicitHeightChanged=signal,
                                     property=lambda _name: 100)


quick_host.make_view = lambda *_args, **_kwargs: Form()  # type: ignore


class Document:
    """Records which features were recomputed."""

    def __init__(self) -> None:
        self.recomputed: list[str] = []

    def openTransaction(self, _name: str) -> None:  # noqa: N802
        return None

    def abortTransaction(self) -> None:  # noqa: N802
        return None

    def recompute(self) -> None:
        self.recomputed.append("document")


class Shape:
    def isSame(self, other: Any) -> bool:  # noqa: N802
        return other is self


class Feature:
    """A fillet that notes each recompute, which makes a new shape."""

    def __init__(self, doc: Document) -> None:
        self.Document, self.Name, self.Label = doc, "Fillet", "Fillet"
        self.BaseFeature = self.ViewObject = None
        self.Edges: list[Any] = []
        self.Proxy = types.SimpleNamespace(editing=False, dragging=False)
        self.Radius = 1.0
        self.Shape = Shape()
        self.State: list[str] = []

    def recompute(self) -> None:
        self.Shape = Shape()
        self.Document.recomputed.append(self.Name)


class PreviewWaitTests(unittest.TestCase):
    """When a new value is previewed."""

    def setUp(self) -> None:
        self.doc = Document()
        self.fillet = Feature(self.doc)
        self.task = fillet_task.FilletTask(self.fillet, False)
        self.addCleanup(self.task._timer.stop)
        self.doc.recomputed.clear()

    def test_a_set_value_is_previewed_at_once(self) -> None:
        self.task.set_radius(2.0)
        self.assertEqual(self.task._timer.interval(), 0)
        app.processEvents()
        self.assertEqual(self.doc.recomputed, ["Fillet"])
        self.assertEqual(self.fillet.Radius, 2.0)

    def test_values_set_together_are_previewed_once(self) -> None:
        for value in (2.0, 3.0, 4.0):
            self.task.set_radius(value)
        app.processEvents()
        self.assertEqual(self.doc.recomputed, ["Fillet"])
        self.assertEqual(self.fillet.Radius, 4.0)

    def test_a_held_handle_previews_in_steps(self) -> None:
        self.task.set_radius(2.0, dragged=True)
        self.assertEqual(self.task._timer.interval(), fillet_task.SETTLE_MS)

    def test_a_slow_preview_leaves_a_drag_its_time(self) -> None:
        self.task._took_ms = 5000
        self.task.set_radius(2.0, dragged=True)
        self.assertEqual(self.task._timer.interval(), 5000)
        self.task._held(False)
        self.task.set_radius(3.0)
        self.assertEqual(self.task._timer.interval(), 0)

    def test_a_value_waiting_when_the_document_closes(self) -> None:
        class Deleted:
            @property
            def Name(self) -> str:  # noqa: N802
                raise ReferenceError("deleted object")

        self.task.set_radius(2.0)
        self.task.obj = Deleted()
        self.task._waited()
        self.assertEqual(self.doc.recomputed, [])

    def test_a_value_waiting_when_cancelled_is_not_previewed(self) -> None:
        self.task.set_radius(2.0)
        self.task.reject()
        app.processEvents()
        self.assertNotIn("Fillet", self.doc.recomputed)


if __name__ == "__main__":
    unittest.main()
