"""A Pad's start handle: shown at the profile plane, an offset once moved.

Run with: python3 tests/test_start_handle.py   (needs PySide6)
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

import fakes  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

App, Gui = fakes.install()

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.tools import start_handle  # noqa: E402

STARTS = ["Profile plane", "Offset", "Reference"]


class Visible:
    """An SoSFBool that tells its sensor, as the delay queue would."""

    def __init__(self) -> None:
        self.value = False
        self.sensor: Any = None

    def getValue(self) -> bool:  # noqa: N802
        return self.value

    def setValue(self, value: bool) -> None:  # noqa: N802
        self.value = value
        if self.sensor is not None:
            self.sensor.told(None)


class Sensor:
    def __init__(self, told: Any, _data: Any) -> None:
        self.told = told
        self.field: Any = None

    def attach(self, field: Visible) -> None:
        self.field = field
        field.sensor = self

    def detach(self) -> None:
        self.field.sensor = None


class Paths(list):
    def getLength(self) -> int:  # noqa: N802
        return len(self)


class Pad:
    TypeId = "PartDesign::Pad"
    Name = "Pad"
    Document = types.SimpleNamespace(Name="Doc")

    def __init__(self, start: str = "Profile plane",
                 offset: float = 0.0) -> None:
        self.StartType = start
        self.StartOffset = types.SimpleNamespace(Value=offset)
        self.ExpressionEngine: list[tuple[str, str]] = []

    def getEnumerationsOfProperty(self, _prop: str) -> list[str]:  # noqa: N802
        return STARTS


class StartHandleTests(unittest.TestCase):

    def setUp(self) -> None:
        self.main = QtWidgets.QWidget()
        self.handles = [Visible() for _ in range(3)]
        paths = Paths(types.SimpleNamespace(
            getTail=lambda shown=shown: types.SimpleNamespace(visible=shown))
            for shown in self.handles)
        coin = types.SimpleNamespace(SoFieldSensor=Sensor)
        for patch in (
                mock.patch.object(start_handle, "handle_paths",
                                  lambda _view, _kind: paths),
                mock.patch.dict(sys.modules, {
                    "pivy": types.SimpleNamespace(coin=coin)})):
            patch.start()
            self.addCleanup(patch.stop)
        self.handle = start_handle.StartHandle()

    def edit(self, pad: Pad) -> bool:
        """Open `pad`'s panel: its start list and its offset field."""
        self.mode = QtWidgets.QComboBox(self.main)
        self.mode.setObjectName("startMode")
        self.mode.addItems(STARTS)
        self.mode.setCurrentText(pad.StartType)
        self.mode.currentTextChanged.connect(
            lambda text: setattr(pad, "StartType", text))
        self.offset = QtWidgets.QDoubleSpinBox(self.main)
        self.offset.setObjectName("startOffsetEdit")
        self.offset.setRange(-100, 100)
        self.offset.setValue(pad.StartOffset.Value)
        Gui.getMainWindow = lambda: self.main
        Gui.getDocument = lambda _n: types.SimpleNamespace(
            getInEdit=lambda: types.SimpleNamespace(Object=pad))
        Gui.Control = types.SimpleNamespace(activeDialog=lambda: True)
        return self.handle.offer(pad, None)

    @property
    def shown(self) -> list[bool]:
        return [handle.value for handle in self.handles]

    def test_opening_shows_the_handle_and_changes_nothing(self) -> None:
        pad = Pad()
        self.assertTrue(self.edit(pad))
        self.assertEqual(self.shown, [False, False, True])
        self.assertEqual(pad.StartType, "Profile plane")
        self.assertEqual(self.mode.currentIndex(), 0)

    def test_moving_it_makes_the_start_an_offset(self) -> None:
        pad = Pad()
        self.edit(pad)
        self.offset.setValue(2)
        self.assertEqual(pad.StartType, "Offset")

    def test_it_stays_when_freecad_places_its_handles_again(self) -> None:
        self.edit(Pad())
        self.handles[2].setValue(False)
        self.assertTrue(self.handles[2].value)

    def test_an_offset_start_is_left_to_freecad(self) -> None:
        for start in ("Offset", "Reference"):
            with self.subTest(start=start):
                self.assertTrue(self.edit(Pad(start)))
                self.assertEqual(self.shown, [False] * 3)

    def test_an_offset_kept_from_before_gets_no_handle(self) -> None:
        # The solid ignores it: a handle moved from there would jump.
        self.edit(Pad(offset=3.0))
        self.assertEqual(self.shown, [False] * 3)

    def test_a_bound_offset_gets_no_handle(self) -> None:
        pad = Pad()
        pad.ExpressionEngine = [(".StartOffset", "Sheet.start")]
        self.edit(pad)
        self.assertEqual(self.shown, [False] * 3)

    def test_it_waits_for_the_panel(self) -> None:
        pad = Pad()
        self.edit(pad)
        self.offset.setObjectName("")
        self.assertFalse(self.handle.offer(pad, None))

    def test_a_finished_edit_is_let_go(self) -> None:
        pad = Pad()
        self.edit(pad)
        self.handle.release()
        self.offset.setValue(2)
        self.handles[2].setValue(False)
        self.assertEqual(pad.StartType, "Profile plane")
        self.assertFalse(self.handles[2].value)

    def test_a_panel_closed_with_its_document_is_let_go(self) -> None:
        import shiboken6
        self.edit(Pad())
        shiboken6.delete(self.offset)
        self.handle.release()
        self.assertIsNone(self.handles[2].sensor)


if __name__ == "__main__":
    unittest.main(verbosity=2)
