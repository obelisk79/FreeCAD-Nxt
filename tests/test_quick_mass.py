"""Quick Mass's volume: measured once per shape, never from sub-shapes.

Measured again when the shape changes.

Run with: python3 tests/test_quick_mass.py
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

App, Gui = fakes.install()
SELECTED: list[Any] = []
Gui.Selection = types.SimpleNamespace(  # type: ignore[attr-defined]
    getSelection=lambda: list(SELECTED))

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.ui import quick_mass, view_notice  # noqa: E402


class Shape:
    """Counts reads of Volume, which FreeCAD integrates on every read.

    No Solids: Quick Mass must not read sub-shapes (see solid_volume).
    """

    def __init__(self, stamp: int, volume: float,
                 kind: str = "Compound") -> None:
        self.stamp = stamp
        self.volume = volume
        self.ShapeType = kind
        self.reads = 0

    @property
    def Volume(self) -> float:
        self.reads += 1
        return self.volume

    def isNull(self) -> bool:
        return False

    def hashCode(self) -> int:
        return self.stamp


class Part:
    def __init__(self, name: str, shape: Shape) -> None:
        self.Name = name
        self.Document = types.SimpleNamespace(Name="Doc")
        self.Shape = shape

    def getParentGeoFeatureGroup(self) -> None:
        return None


class VolumeTests(unittest.TestCase):

    def setUp(self) -> None:
        quick_mass._measured.clear()
        self.shape = Shape(1, -5.0)
        self.part = Part("Box", self.shape)
        SELECTED[:] = [self.part]

    def test_sums_solids_once_per_shape(self) -> None:
        self.assertEqual(quick_mass.selected_volume(), (5.0, 1))
        self.assertEqual(quick_mass.selected_volume(), (5.0, 1))
        self.assertEqual(self.shape.reads, 1)

    def test_new_shape_is_measured_again(self) -> None:
        quick_mass.selected_volume()
        self.part.Shape = Shape(2, 7.0, "Solid")
        self.assertEqual(quick_mass.selected_volume(), (7.0, 1))

    def test_shape_change_forgets_the_volume(self) -> None:
        quick_mass.selected_volume()
        quick_mass.MassBar.slotChangedObject(None, self.part, "Shape")
        quick_mass.selected_volume()
        self.assertEqual(self.shape.reads, 2)

    def test_other_property_keeps_the_volume(self) -> None:
        quick_mass.selected_volume()
        quick_mass.MassBar.slotChangedObject(None, self.part, "Label")
        quick_mass.selected_volume()
        self.assertEqual(self.shape.reads, 1)

    def test_no_solid_weighs_nothing(self) -> None:
        self.part.Shape = Shape(3, 4.0, "Shell")
        self.assertEqual(quick_mass.selected_volume(), (0.0, 0))
        self.part.Shape = Shape(4, 0.0)
        self.assertEqual(quick_mass.selected_volume(), (0.0, 0))

    def test_deleted_object_is_forgotten(self) -> None:
        quick_mass.selected_volume()
        quick_mass.MassBar.slotDeletedObject(None, self.part)
        self.assertNotIn(("Doc", "Box"), quick_mass._measured)


class Root(QtCore.QObject):
    widthChanged = QtCore.Signal()  # noqa: N815 - QML's names
    heightChanged = QtCore.Signal()  # noqa: N815

    def width(self) -> int:
        return 100

    height = width


class View(QtWidgets.QWidget):
    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self._root = Root(self)

    def rootObject(self) -> Root:  # noqa: N802 - QQuickWidget's API
        return self._root


class FakeMass(quick_mass.QuickMass):
    """Without the units and materials of a FreeCAD."""

    def __init__(self, parent: QtCore.QObject) -> None:
        QtCore.QObject.__init__(self, parent)
        self._mass = ""


class BarTests(unittest.TestCase):
    """The bar goes along when another document's view is active."""

    def setUp(self) -> None:
        self.main = QtWidgets.QWidget()
        self.main.show()
        self.host = self._view_of(self.main)
        self.made: list[View] = []
        for owner, name, value in (
                (quick_mass, "QuickMass", FakeMass),
                (view_notice.quick_host, "make_view", self._make),
                (quick_mass.settings, "get", lambda _key: True),
                (quick_mass, "active_viewport", lambda: self.host)):
            patch = mock.patch.object(owner, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.main.close)
        self.bar = quick_mass.MassBar(None)
        self.bar._sync()

    @staticmethod
    def _view_of(window: QtWidgets.QWidget) -> QtWidgets.QWidget:
        host = QtWidgets.QWidget(window)
        host.resize(400, 300)
        host.show()
        return host

    def _make(self, host: QtWidgets.QWidget, *_args: object,
              **_options: object) -> View:
        self.made.append(View(host))
        return self.made[-1]

    def test_moves_to_another_view_of_the_window(self) -> None:
        old, self.host = self.host, self._view_of(self.main)
        self.bar._sync()
        self.assertEqual(len(self.made), 1)
        self.assertIs(self.made[0].parentWidget(), self.host)
        self.assertTrue(self.made[0].isVisible())
        at = self.made[0].pos()
        old.resize(900, 900)
        self.assertEqual(self.made[0].pos(), at)
        self.host.resize(600, 500)
        self.assertEqual(self.made[0].pos(), QtCore.QPoint(
            250, 400 - quick_mass.BOTTOM_MARGIN))

    def test_another_window_gets_its_own(self) -> None:
        window = QtWidgets.QWidget()
        window.show()
        self.addCleanup(window.close)
        self.host = self._view_of(window)
        self.bar._sync()
        self.assertEqual(len(self.made), 2)


if __name__ == "__main__":
    unittest.main()
