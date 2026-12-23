"""The other shapes muted to one grey while a sketch is edited.

Run with: python3 tests/test_sketch_display.py

Logic with stubs: Coin is stood in for by nodes that only keep their
children and fields, so what is drawn needs a running FreeCAD.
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
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402

App, Gui = fakes.install()

from freecad.nxt.tools import sketch_display  # noqa: E402


class Node:
    """A Coin node: an override flag, children, and any field."""

    def __init__(self) -> None:
        self.children: list[Any] = []
        self.override = False
        self.transparency = mock.Mock()
        self.shininess = mock.Mock()

    def setName(self, _name: str) -> None:
        pass

    def setOverride(self, on: bool) -> None:
        self.override = on

    def addChild(self, node: Any) -> None:
        self.children.append(node)

    def insertChild(self, node: Any, index: int) -> None:
        self.children.insert(index, node)

    def findChild(self, node: Any) -> int:
        return self.children.index(node) if node in self.children else -1

    def removeChild(self, index: int) -> None:
        del self.children[index]


class Material(Node):
    pass


class MaterialBinding(Node):
    OVERALL = "overall"
    value = "per part"


def flat(node: Any) -> list[Any]:
    """The nodes below this one, in the order Coin draws them."""
    return [found for child in node.children
            for found in (child, *flat(child))]


class MutedModelTests(unittest.TestCase):

    def setUp(self) -> None:
        coin = types.SimpleNamespace(
            SoMaterial=Material, SoMaterialBinding=MaterialBinding,
            SoGroup=Node)
        modules = mock.patch.dict(
            sys.modules, {"pivy": types.SimpleNamespace(coin=coin)})
        modules.start()
        self.addCleanup(modules.stop)
        self.sketch, self.shape = self.make("Sketch"), self.make("Pad")
        self.own = Node()
        self.shape.ViewObject.RootNode.addChild(self.own)
        objects = {o.Name: o for o in (self.sketch, self.shape)}
        self.doc = types.SimpleNamespace(
            Name="Doc", Objects=list(objects.values()),
            getObject=objects.get)
        opened = mock.patch.object(
            sketch_display.App, "getDocument", lambda _name: self.doc,
            create=True)
        opened.start()
        self.addCleanup(opened.stop)
        self.muted = sketch_display.MutedModel()

    @staticmethod
    def make(name: str) -> Any:
        return types.SimpleNamespace(
            Name=name, hasExtension=lambda _kind: False,
            ViewObject=types.SimpleNamespace(RootNode=Node()))

    def drawn_first(self, kind: type) -> Any:
        nodes = flat(self.shape.ViewObject.RootNode)
        return next(n for n in nodes[:nodes.index(self.own)]
                    if isinstance(n, kind))

    def test_faces_with_their_own_colours_share_the_grey(self) -> None:
        self.muted.apply(self.doc, self.sketch, 0.5)
        self.assertEqual(self.drawn_first(Material).diffuseColor, (0.5,) * 3)
        binding = self.drawn_first(MaterialBinding)
        self.assertEqual(binding.value, MaterialBinding.OVERALL)
        self.assertTrue(binding.override)

    def test_the_sketch_keeps_its_colours(self) -> None:
        self.muted.apply(self.doc, self.sketch, 0.5)
        self.assertEqual(self.sketch.ViewObject.RootNode.children, [])

    def test_release_leaves_only_the_shapes_own_nodes(self) -> None:
        self.muted.apply(self.doc, self.sketch, 0.5)
        self.muted.release()
        self.assertEqual(
            self.shape.ViewObject.RootNode.children, [self.own])


if __name__ == "__main__":
    unittest.main()
