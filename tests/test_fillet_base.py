"""The shape an Nxt fillet rounds: its base, checked once while unchanged.

Run with: python3 tests/test_fillet_base.py
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402

fakes.install(Vector=fakes.Vector)
part = types.ModuleType("Part")
part.__getattr__ = lambda name: type(name, (), {})  # type: ignore
sys.modules.setdefault("Part", part)

from freecad.nxt.tools import blend_fillet  # noqa: E402


class Shape:
    """A shape whose copies share its checks, counted in `checks`."""

    def __init__(self, valid: bool, key: int) -> None:
        self.valid = valid
        self.key = key
        self.checks: list[Shape] = []
        self.fixed = False

    def hashCode(self) -> int:  # noqa: N802
        return self.key

    def isEqual(self, other: Any) -> bool:  # noqa: N802
        return other is self

    def copy(self) -> Shape:
        twin = Shape(self.valid, self.key + 1000)
        twin.checks = self.checks
        twin.fixed = self.fixed
        return twin

    def isValid(self) -> bool:  # noqa: N802
        self.checks.append(self)
        return self.valid or self.fixed

    def fix(self, *_tolerances: float) -> None:
        self.fixed = True


class BaseTests(unittest.TestCase):

    def test_unchanged_base_is_checked_once(self) -> None:
        base = Shape(valid=True, key=1)
        for _step in range(3):
            blend_fillet._usable(base)
        self.assertEqual(len(base.checks), 1)

    def test_other_shape_with_the_same_hash_is_checked(self) -> None:
        blend_fillet._usable(Shape(valid=True, key=2))
        later = Shape(valid=False, key=2)
        self.assertTrue(blend_fillet._usable(later).fixed)

    def test_invalid_base_is_still_repaired(self) -> None:
        base = Shape(valid=False, key=3)
        for _step in range(2):
            self.assertTrue(blend_fillet._usable(base).fixed)
        self.assertFalse(base.fixed)


if __name__ == "__main__":
    unittest.main()
