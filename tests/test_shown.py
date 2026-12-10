"""Showing and hiding an object held by a Link Group (#281)."""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from freecad.nxt.core import shown  # noqa: E402

#: isElementVisible for a name a parent keeps no visibility for.
NOT_KEPT = -1


class LinkGroup:
    """Keeps a visibility for each member, as App::LinkGroup does."""

    def __init__(self, names: list[str]) -> None:
        self.visible = {name: 1 for name in names}

    def isElementVisible(self, name: str) -> int:  # noqa: N802
        return self.visible.get(name, NOT_KEPT)

    def setElementVisible(self, name: str, on: bool) -> None:  # noqa: N802
        self.visible[name] = int(on)


class Plain:
    """A parent that keeps none: a Body, Part, Group or plain Link."""

    def isElementVisible(self, _name: str) -> int:  # noqa: N802
        return NOT_KEPT


def member(name: str, *parents: object, visible: bool = True) -> object:
    return types.SimpleNamespace(
        Name=name, InList=list(parents),
        ViewObject=types.SimpleNamespace(Visibility=visible))


class ShownTests(unittest.TestCase):

    def test_a_link_group_decides(self) -> None:
        group = LinkGroup(["Body"])
        body = member("Body", group, visible=False)
        self.assertTrue(shown.is_shown(body))
        group.visible["Body"] = 0
        body.ViewObject.Visibility = True
        self.assertFalse(shown.is_shown(body))

    def test_a_link_group_member_is_hidden_by_the_group(self) -> None:
        group = LinkGroup(["Body"])
        body = member("Body", group, Plain(), visible=False)
        shown.set_shown(body, False)
        self.assertEqual(group.visible["Body"], 0)
        shown.set_shown(body, True)
        self.assertEqual(group.visible["Body"], 1)
        # FreeCAD keeps it off: the group draws the member.
        self.assertFalse(body.ViewObject.Visibility)

    def test_elsewhere_its_own_visibility(self) -> None:
        box = member("Box", Plain(), visible=False)
        self.assertFalse(shown.is_shown(box))
        shown.set_shown(box, True)
        self.assertTrue(box.ViewObject.Visibility)

    def test_a_parent_twice_is_one_holder(self) -> None:
        group = LinkGroup(["Cube"])
        cube = member("Cube", group, group)
        self.assertEqual(shown._holders(cube), [group])


if __name__ == "__main__":
    unittest.main(verbosity=2)
