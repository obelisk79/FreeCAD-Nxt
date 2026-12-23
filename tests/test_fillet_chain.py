"""The edges an Nxt fillet rounds: the tangent chain of those picked.

Run with: python3 tests/test_fillet_chain.py
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402

fakes.install(Vector=fakes.Vector)
part = types.ModuleType("Part")
part.__getattr__ = lambda name: type(name, (), {})  # type: ignore
sys.modules.setdefault("Part", part)

from freecad.nxt.tools import blend_fillet  # noqa: E402


class Shape:
    """A base shape, told from others by identity, as isEqual does."""

    def __init__(self, key: int) -> None:
        self.key = key

    def hashCode(self) -> int:  # noqa: N802
        return self.key

    def isEqual(self, other: Any) -> bool:  # noqa: N802
        return other is self

    def copy(self) -> Shape:
        return Shape(self.key + 1000)


class ChainTests(unittest.TestCase):
    """The tangent chain, worked out once while base and picks stay."""

    def setUp(self) -> None:
        self.asked: list[tuple[Any, list[str], bool]] = []

        def chain(shape: Any, names: list[str], fading: bool) -> list[str]:
            self.asked.append((shape, names, fading))
            return names + ["Edge9"]

        patcher = mock.patch.object(blend_fillet, "tangent_chain", chain)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(blend_fillet._chains_seen.clear)
        self.base = Shape(key=5)
        self.obj = types.SimpleNamespace(
            BaseFeature=types.SimpleNamespace(Shape=self.base),
            Edges=[(None, ["Edge1"])], UseAllEdges=False, TangentEdges=True)

    def names(self, proxy: Any = None) -> list[str]:
        feature = proxy or blend_fillet.BlendFillet.__new__(
            blend_fillet.BlendFillet)
        found = feature.names(self.obj, self.obj.BaseFeature.Shape.copy())
        return list(found)

    def test_unchanged_picks_are_followed_once(self) -> None:
        for _step in range(3):
            self.assertEqual(self.names(), ["Edge1", "Edge9"])
        self.assertEqual(len(self.asked), 1)

    def test_other_picks_are_followed_afresh(self) -> None:
        self.names()
        self.obj.Edges = [(None, ["Edge2"])]
        self.assertEqual(self.names(), ["Edge2", "Edge9"])

    def test_a_new_base_is_followed_afresh(self) -> None:
        self.names()
        self.obj.BaseFeature.Shape = Shape(key=5)
        self.names()
        self.assertEqual(len(self.asked), 2)

    def test_a_chamfer_has_its_own_chain(self) -> None:
        self.names()
        self.names(blend_fillet.BlendChamfer.__new__(
            blend_fillet.BlendChamfer))
        self.assertEqual([fading for _s, _n, fading in self.asked],
                         [True, False])

    def test_the_list_handed_out_can_be_changed(self) -> None:
        self.names().append("Edge3")
        self.assertEqual(self.names(), ["Edge1", "Edge9"])


if __name__ == "__main__":
    unittest.main()
