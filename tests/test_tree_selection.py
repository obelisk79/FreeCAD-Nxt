"""The tree traces a burst of picks with one read of the selection.

Each trace reads the whole selection, so one per pick made a box
selection of many faces quadratic.

Run with: python3 tests/test_tree_selection.py   (needs PySide6)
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
from PySide6 import QtWidgets  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
App, Gui = fakes.install(getDocument=lambda name: None)

from freecad.nxt.tree import bridge as bridge_mod  # noqa: E402
from freecad.nxt.tree import observers  # noqa: E402


class Selection:
    """Counts reads of the selection."""

    def __init__(self) -> None:
        self.reads = 0

    def getSelectionEx(self, doc_name: str, resolve: int) -> list[Any]:
        self.reads += 1
        return []


class BurstTests(unittest.TestCase):

    def setUp(self) -> None:
        Gui.Selection = self.selection = Selection()
        self.syncs = 0
        self.bridge = bridge_mod.TreeBridge.__new__(bridge_mod.TreeBridge)
        self.bridge._pushing_selection = False
        self.bridge._added = []
        self.bridge._added_timer = types.SimpleNamespace(start=lambda: None)
        self.bridge.sync_selection = self.sync  # type: ignore[method-assign]
        self.observer = observers._SelectionObserver(self.bridge)

    def sync(self, picked: bool = False) -> None:
        self.syncs += 1

    def pick(self, faces: int) -> None:
        for face in range(1, faces + 1):
            self.observer.addSelection("Doc", "Body", "Face%d" % face, None)

    def test_burst_reads_the_selection_once(self) -> None:
        self.pick(400)
        self.assertEqual((self.syncs, self.selection.reads), (0, 0))
        self.bridge._trace_added()
        self.assertEqual((self.syncs, self.selection.reads), (1, 1))

    def test_picks_the_panel_makes_are_not_traced(self) -> None:
        self.bridge._pushing_selection = True
        self.pick(3)
        self.assertEqual(self.bridge._added, [])

    def test_trace_empties_the_queue(self) -> None:
        self.pick(2)
        self.bridge._trace_added()
        self.assertEqual(self.bridge._added, [])


if __name__ == "__main__":
    unittest.main()
