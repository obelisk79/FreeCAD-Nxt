"""Quick Mass's volume: measured once per shape, again when it changes.

Run with: python3 tests/test_quick_mass.py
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

App, Gui = fakes.install()
SELECTED: list[Any] = []
Gui.Selection = types.SimpleNamespace(  # type: ignore[attr-defined]
    getSelection=lambda: list(SELECTED))

from freecad.nxt.ui import quick_mass  # noqa: E402


class Solid:
    """Counts reads of Volume, which FreeCAD integrates on every read."""

    def __init__(self, volume: float) -> None:
        self.volume = volume
        self.reads = 0

    @property
    def Volume(self) -> float:
        self.reads += 1
        return self.volume


class Shape:
    def __init__(self, stamp: int, *volumes: float) -> None:
        self.stamp = stamp
        self.Solids = [Solid(v) for v in volumes]

    def isNull(self) -> bool:
        return False

    def hashCode(self) -> int:
        return self.stamp

    def reads(self) -> int:
        return sum(solid.reads for solid in self.Solids)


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
        self.shape = Shape(1, 2.0, -3.0)
        self.part = Part("Box", self.shape)
        SELECTED[:] = [self.part]

    def test_sums_solids_once_per_shape(self) -> None:
        self.assertEqual(quick_mass.selected_volume(), (5.0, 2))
        self.assertEqual(quick_mass.selected_volume(), (5.0, 2))
        self.assertEqual(self.shape.reads(), 2)

    def test_new_shape_is_measured_again(self) -> None:
        quick_mass.selected_volume()
        self.part.Shape = Shape(2, 7.0)
        self.assertEqual(quick_mass.selected_volume(), (7.0, 1))

    def test_shape_change_forgets_the_volume(self) -> None:
        quick_mass.selected_volume()
        quick_mass.MassBar.slotChangedObject(None, self.part, "Shape")
        quick_mass.selected_volume()
        self.assertEqual(self.shape.reads(), 4)

    def test_other_property_keeps_the_volume(self) -> None:
        quick_mass.selected_volume()
        quick_mass.MassBar.slotChangedObject(None, self.part, "Label")
        quick_mass.selected_volume()
        self.assertEqual(self.shape.reads(), 2)

    def test_deleted_object_is_forgotten(self) -> None:
        quick_mass.selected_volume()
        quick_mass.MassBar.slotDeletedObject(None, self.part)
        self.assertNotIn(("Doc", "Box"), quick_mass._measured)


if __name__ == "__main__":
    unittest.main()
