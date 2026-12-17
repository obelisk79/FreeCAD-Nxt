"""The tree waits for a recompute to end before it rebuilds.

FreeCAD's progress bar runs the event loop during a recompute, so the
deferred rebuild would otherwise read a half-recomputed document.

Run with: python3 tests/test_tree_rebuild.py   (needs PySide6)
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
DOC = types.SimpleNamespace(Name="Doc", Recomputing=False)
App, Gui = fakes.install(listDocuments=lambda: {"Doc": DOC})

from freecad.nxt.tree import bridge as bridge_mod  # noqa: E402


class RebuildTests(unittest.TestCase):

    def setUp(self) -> None:
        DOC.Recomputing = False
        self.rebuilds = 0
        self.bridge = bridge_mod.TreeBridge.__new__(bridge_mod.TreeBridge)
        self.bridge._dirty = True
        self.bridge._changed = None
        self.bridge._icons_dirty = False
        self.bridge._rollback = types.SimpleNamespace(drag=None)
        self.bridge._rebuild_timer = types.SimpleNamespace(
            start=lambda: None)
        self.changed: list[set[str] | None] = []
        self.bridge.rebuild = self.count  # type: ignore[method-assign]

    def count(self, changed: set[str] | None = None) -> None:
        self.rebuilds += 1
        self.changed.append(changed)

    def test_rebuilds_when_dirty(self) -> None:
        self.bridge._rebuild_if_dirty()
        self.assertEqual(self.rebuilds, 1)

    def test_waits_while_recomputing(self) -> None:
        DOC.Recomputing = True
        self.bridge._rebuild_if_dirty()
        self.assertEqual(self.rebuilds, 0)
        self.assertTrue(self.bridge._dirty)

    def test_clean_tree_is_left_alone(self) -> None:
        self.bridge._dirty = False
        self.bridge._rebuild_if_dirty()
        self.assertEqual(self.rebuilds, 0)


class ChangedTests(unittest.TestCase):
    """What changed decides between a refresh and a full capture."""

    count = RebuildTests.count

    def setUp(self) -> None:
        RebuildTests.setUp(self)  # type: ignore[arg-type]
        self.bridge._dirty = False
        self.bridge._changed = set()

    def test_property_edits_gather_into_one_refresh(self) -> None:
        self.bridge.invalidate(changed=("Pad",))
        self.bridge.invalidate(changed=("Sketch",))
        self.bridge._rebuild_if_dirty()
        self.assertEqual(self.changed, [{"Pad", "Sketch"}])

    def test_any_structural_change_captures_in_full(self) -> None:
        self.bridge.invalidate(changed=("Pad",))
        self.bridge.invalidate()
        self.bridge.invalidate(changed=("Sketch",))
        self.bridge._rebuild_if_dirty()
        self.assertEqual(self.changed, [None])


if __name__ == "__main__":
    unittest.main()
