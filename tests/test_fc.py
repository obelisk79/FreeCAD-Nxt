"""Typed FreeCAD wrappers (core/fc.py).

Run with: python3 tests/test_fc.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402

App, Gui = fakes.install()

from freecad.nxt.core import fc  # noqa: E402


class PartWorkbench:
    """A Python workbench before Initialize(): no C++ side yet."""

    def name(self) -> str:
        raise AttributeError(
            "'PartWorkbench' object has no attribute '__Workbench__'")


class ActiveWorkbench(unittest.TestCase):

    def active(self, workbench: object) -> str:
        with mock.patch.object(Gui, "activeWorkbench", create=True,
                               new=lambda: workbench):
            return fc.active_workbench_name()

    def test_a_loaded_workbench_names_itself(self) -> None:
        loaded = mock.Mock(**{"name.return_value": "SketcherWorkbench"})
        self.assertEqual(self.active(loaded), "SketcherWorkbench")

    def test_one_loading_for_the_first_time_by_its_class(self) -> None:
        self.assertEqual(self.active(PartWorkbench()), "PartWorkbench")

    def test_none_while_there_is_none(self) -> None:
        def raises() -> object:
            raise AssertionError("No active workbench")
        with mock.patch.object(Gui, "activeWorkbench", create=True,
                               new=raises):
            self.assertEqual(fc.active_workbench_name(), "")


if __name__ == "__main__":
    unittest.main()
