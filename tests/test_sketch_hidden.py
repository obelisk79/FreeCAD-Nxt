"""Sketcher's constraint drawings kept off, cheaply, before every frame.

Run with: python3 tests/test_sketch_hidden.py   (needs PySide6)
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402

App, Gui = fakes.install()

from freecad.nxt.tools import sketch_overlay as overlay  # noqa: E402


class Field:
    """An SoMFBool: counts writes, as each one redraws in Coin."""

    def __init__(self, values: list[bool]) -> None:
        self.values = list(values)
        self.writes = 0

    def getNum(self) -> int:  # noqa: N802 - Coin's API
        return len(self.values)

    def find(self, value: bool) -> int:
        return self.values.index(value) if value in self.values else -1

    def setValues(self, start: int, count: int,  # noqa: N802
                  values: list[bool]) -> None:
        self.values[start:start + count] = values
        self.writes += 1

    def setNum(self, count: int) -> None:  # noqa: N802
        del self.values[count:]


class Group:
    def __init__(self, drawn: list[bool]) -> None:
        self.enable = Field(drawn)
        self.count = len(drawn)

    def getNumChildren(self) -> int:  # noqa: N802 - Coin's API
        return self.count


class HideTests(unittest.TestCase):

    def setUp(self) -> None:
        self.group = Group([True, False, True])
        self.search = overlay.constraint_group
        overlay.constraint_group = (  # type: ignore[assignment]
            lambda _root: self.group)

    def tearDown(self) -> None:
        overlay.constraint_group = self.search  # type: ignore[assignment]

    def test_drawings_are_switched_off(self) -> None:
        self.assertTrue(overlay.hide_drawn(None))
        self.assertEqual(self.group.enable.values, [False] * 3)

    def test_nothing_is_written_when_all_are_off(self) -> None:
        overlay.hide_drawn(None)
        overlay.hide_drawn(None)
        self.assertEqual(self.group.enable.writes, 1)

    def test_a_new_constraint_is_switched_off_too(self) -> None:
        overlay.hide_drawn(None)
        self.group.count = 4
        overlay.hide_drawn(None)
        self.assertEqual(self.group.enable.values, [False] * 4)

    def test_no_drawings_says_so(self) -> None:
        overlay.constraint_group = (  # type: ignore[assignment]
            lambda _root: None)
        self.assertFalse(overlay.hide_drawn(None))


if __name__ == "__main__":
    unittest.main()
