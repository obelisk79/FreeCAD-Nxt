"""The constraint overlay around the end of a sketch's edit.

Run with: python3 tests/test_sketch_overlay.py   (needs PySide6)
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402
import sketch_fakes  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

App, Gui = fakes.install()
APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.tools import sketch_overlay  # noqa: E402


class EditEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.overlay = sketch_overlay.SketchOverlay(None)
        self.sketch = sketch_fakes.Sketch()
        self.view = mock.Mock(Object=self.sketch)
        self.open: Any = self.view
        for name, value in (("edited_sketch_view", lambda: self.open),
                            ("settings", mock.Mock())):
            patch = mock.patch.object(sketch_overlay, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.begun: list[Any] = []
        begin = mock.patch.object(self.overlay, "_begin", self._begin)
        begin.start()
        self.addCleanup(begin.stop)
        self.overlay._sync()

    def _begin(self, sketch: Any) -> None:
        self.begun.append(sketch)
        self.overlay.sketch = sketch
        self.overlay._edit_view = self.view

    def test_an_open_edit_is_drawn(self) -> None:
        self.assertEqual(self.begun, [self.sketch])
        self.assertFalse(self.overlay._gone())

    def test_nothing_is_drawn_once_the_edit_closed(self) -> None:
        self.overlay.refresh()       # a drawing queued before the end
        self.open = None
        self.overlay.edit_closed()
        with mock.patch.object(sketch_overlay.widgets, "alive",
                               return_value=True), \
                mock.patch.object(self.overlay, "_view_rows") as rows, \
                mock.patch.object(self.overlay, "_read_sketch") as read:
            self.overlay._draw()
            self.overlay._reread()
        rows.assert_not_called()
        read.assert_not_called()

    def test_the_edit_is_let_go_on_the_next_turn(self) -> None:
        self.open = None
        self.overlay.edit_closed()
        self.overlay._sync()
        self.assertIsNone(self.overlay.sketch)
        self.assertEqual(self.begun, [self.sketch])

    def test_the_same_sketch_opened_again_at_once(self) -> None:
        self.overlay.edit_closed()
        self.overlay._sync()         # its edit is open once more
        self.assertEqual(self.begun, [self.sketch, self.sketch])
        self.assertFalse(self.overlay._gone())


if __name__ == "__main__":
    unittest.main()
