"""Settings carried forward from the Nxt version last run.

Run with: python3 tests/test_upgrade.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402

STORE: dict[str, Any] = {}
fakes.install(ParamGet=fakes.params(STORE))

from freecad.nxt.app import upgrade  # noqa: E402
from freecad.nxt.core import settings  # noqa: E402


class Upgrade(unittest.TestCase):
    def setUp(self) -> None:
        STORE.clear()

    def test_versions_compare_by_number(self) -> None:
        self.assertLess(upgrade.version_tuple("0.7.9"),
                        upgrade.version_tuple("0.7.31"))
        self.assertEqual(upgrade.version_tuple("0.7.32b"), (0, 7, 32))

    def test_coming_from_0_7_31_or_older_turns_toolbars_on(self) -> None:
        for last in ("", "0.7.31", "0.6.0"):
            STORE.clear()
            settings.put("ToolStrip", False)
            if last:
                settings.put("LastVersion", last)
            upgrade.run("0.7.32")
            self.assertTrue(settings.get("ToolStrip"), last)
            self.assertEqual(settings.get("LastVersion"), "0.7.32")

    def test_a_later_choice_is_kept(self) -> None:
        settings.put("LastVersion", "0.7.32")
        settings.put("ToolStrip", False)
        upgrade.run("0.7.33")
        self.assertFalse(settings.get("ToolStrip"))
        self.assertEqual(settings.get("LastVersion"), "0.7.33")


if __name__ == "__main__":
    unittest.main()
