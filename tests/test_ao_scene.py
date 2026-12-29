"""What the ambient occlusion's passes leave out of the model.

Run with: python3 tests/test_ao_scene.py

Coin stood in for by a few plain classes: the search for scaled kits and
annotations needs a running FreeCAD and is not exercised here.
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from freecad.nxt.tools import ao_scene  # noqa: E402


class Field:
    def __init__(self) -> None:
        self.source: Field | None = None

    def connectFrom(self, other: Field) -> None:  # noqa: N802
        self.source = other


class Group:
    kinds: tuple[str, ...] = ("group",)

    def __init__(self, *children: Any) -> None:
        self.children = list(children)
        self.node_id = 1

    @classmethod
    def getClassTypeId(cls) -> str:  # noqa: N802
        return cls.kinds[0]

    def isOfType(self, kind: str) -> bool:  # noqa: N802
        return kind in self.kinds

    def getNumChildren(self) -> int:  # noqa: N802
        return len(self.children)

    def getChild(self, i: int) -> Any:  # noqa: N802
        return self.children[i]

    def getChildren(self) -> list[Any]:  # noqa: N802
        return self.children

    def addChild(self, child: Any) -> None:  # noqa: N802
        self.children.append(child)

    def getNodeId(self) -> int:  # noqa: N802
        return self.node_id

    refs = 0

    def ref(self) -> None:
        self.refs += 1

    def unref(self) -> None:
        self.refs -= 1


class Separator(Group):
    kinds = ("separator", "group")


class Switch(Group):
    kinds = ("switch", "group")

    def __init__(self, *children: Any) -> None:
        super().__init__(*children)
        self.whichChild = Field()


class Shape:
    pass


COIN = types.SimpleNamespace(SoGroup=Group, SoSeparator=Separator,
                             SoSwitch=Switch, SoNodeList=list)


class ChainTest(unittest.TestCase):
    def test_whole_path_without_kit(self) -> None:
        self.assertEqual(ao_scene.chain([0, 2, 1], [False] * 3), (0, 2, 1))

    def test_cut_at_first_kit(self) -> None:
        self.assertEqual(ao_scene.chain([0, 2, 1, 3],
                                        [False, True, False, True]), (0, 2))


class WithoutTest(unittest.TestCase):
    def test_shares_all_but_the_path(self) -> None:
        kept, scaled, other = Shape(), Shape(), Separator(Shape())
        inner = Separator(kept, scaled)
        root = Separator(other, inner)
        copy = ao_scene.without(COIN, root, {(1, 1)})
        self.assertIsNot(copy, root)
        self.assertIs(copy.children[0], other)
        self.assertIsNot(copy.children[1], inner)
        self.assertIs(copy.children[1].children[0], kept)
        self.assertNotIn(scaled, copy.children[1].children)

    def test_left_out_child_keeps_its_place(self) -> None:
        first, second = Shape(), Shape()
        root = Separator(first, second)
        copy = ao_scene.without(COIN, root, {(0,)})
        self.assertEqual(len(copy.children), 2)
        self.assertIsInstance(copy.children[0], Group)
        self.assertIs(copy.children[1], second)

    def test_copied_switch_follows_original(self) -> None:
        switch = Switch(Shape(), Shape())
        copy = ao_scene.without(COIN, Separator(switch), {(0, 1)})
        self.assertIsInstance(copy.children[0], Switch)
        self.assertIs(copy.children[0].whichChild.source, switch.whichChild)

    def test_group_types_kept(self) -> None:
        copy = ao_scene.without(COIN, Group(Shape()), {(0,)})
        self.assertNotIsInstance(copy, Separator)
        self.assertIsInstance(ao_scene.without(
            COIN, Separator(Shape()), {(0,)}), Separator)


class DrawnTest(unittest.TestCase):
    def setUp(self) -> None:
        self.found: dict[int, set[ao_scene.Chain]] = {}
        self.searches = 0
        original = ao_scene.left_out

        def left_out(_coin: Any, root: Any) -> set[ao_scene.Chain]:
            self.searches += 1
            return self.found.get(id(root), set())

        ao_scene.left_out = left_out  # type: ignore[assignment]
        self.addCleanup(setattr, ao_scene, "left_out", original)
        self.drawn = ao_scene.Drawn(COIN, id)

    def test_root_without_left_out_is_shared(self) -> None:
        root = Separator(Shape())
        self.assertEqual(self.drawn.of([root]), [root])

    def test_root_with_left_out_is_copied(self) -> None:
        root = Separator(Shape(), Shape())
        self.found[id(root)] = {(1,)}
        drawn = self.drawn.of([root])[0]
        self.assertIsNot(drawn, root)

    def test_unchanged_root_not_searched_again(self) -> None:
        root = Separator(Shape())
        self.found[id(root)] = {(0,)}
        first = self.drawn.of([root])[0]
        self.assertIs(self.drawn.of([root])[0], first)
        self.assertEqual(self.searches, 1)

    def test_changed_root_searched_again(self) -> None:
        root = Separator(Shape())
        self.drawn.of([root])
        root.node_id += 1
        self.drawn.of([root])
        self.assertEqual(self.searches, 2)

    def test_copy_kept_when_only_a_shared_part_changed(self) -> None:
        root = Separator(Shape(), Shape())
        self.found[id(root)] = {(1,)}
        first = self.drawn.of([root])[0]
        root.node_id += 1               # a hovered face, say
        self.assertIs(self.drawn.of([root])[0], first)

    def test_copy_made_again_when_its_groups_changed(self) -> None:
        root = Separator(Shape(), Shape())
        self.found[id(root)] = {(1,)}
        first = self.drawn.of([root])[0]
        root.children.append(Shape())
        root.node_id += 1
        self.assertIsNot(self.drawn.of([root])[0], first)

    def test_copy_made_again_when_a_child_took_anothers_place(self) -> None:
        rib, peg = Shape(), Shape()
        features = Separator(Shape(), rib)
        root = Separator(Shape(), features)
        self.found[id(root)] = {(1, 0)}   # a sketch's grid, say
        self.drawn.of([root])
        features.children[1] = peg      # an undo, then another feature
        root.node_id += 1
        drawn = self.drawn.of([root])[0]
        self.assertIs(drawn.children[1].children[1], peg)

    def test_copy_kept_after_navigation_alone(self) -> None:
        root = Separator(Separator(Shape(), Shape()), Shape())
        self.found[id(root)] = {(0, 1)}   # an Origin's scaled kit, say
        first = self.drawn.of([root])[0]
        root.node_id += 1               # the kit rescaled for the camera
        self.assertIs(self.drawn.of([root])[0], first)

    def test_root_itself_left_out_draws_nothing(self) -> None:
        root = Switch(Shape())          # the section view's quick fill
        self.found[id(root)] = {()}
        drawn = self.drawn.of([root])[0]
        self.assertIsNot(drawn, root)
        self.assertEqual(drawn.getNumChildren(), 0)

    def test_copied_groups_held_while_kept(self) -> None:
        inner = Separator(Shape(), Shape())
        root = Separator(inner)
        self.found[id(root)] = {(0, 1)}   # an annotation, say
        self.drawn.of([root])
        self.assertEqual((root.refs, inner.refs), (1, 1))
        self.drawn.of([])               # the object was deleted
        self.assertEqual((root.refs, inner.refs), (0, 0))

    def test_copied_groups_released_when_copied_again(self) -> None:
        root = Separator(Shape(), Shape())
        self.found[id(root)] = {(1,)}
        self.drawn.of([root])
        root.children.append(Shape())
        root.node_id += 1
        self.drawn.of([root])
        self.assertEqual(root.refs, 1)
        self.drawn.clear()
        self.assertEqual(root.refs, 0)

    def test_gone_root_forgotten(self) -> None:
        root = Separator(Shape())
        self.drawn.of([root])
        self.drawn.of([])
        self.drawn.of([root])
        self.assertEqual(self.searches, 2)


if __name__ == "__main__":
    unittest.main()
