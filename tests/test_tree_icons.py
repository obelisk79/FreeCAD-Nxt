"""A recompute draws again only the icons of rows whose state changed.

Every icon drawn runs its view provider's getIcon, so a new URL for
every row after each recompute re-rendered the whole visible tree.

Run with: python3 tests/test_tree_icons.py   (needs PySide6)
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
from PySide6 import QtGui, QtWidgets  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
App, Gui = fakes.install(getDocument=lambda name: None,
                         listDocuments=lambda: {})

from freecad.nxt.tree import models, scene  # noqa: E402


def snapshot(doc_name: str = "Doc", touched: str = "",
             keyed: dict[str, int] | None = None) -> Any:
    """Pad, Pocket and Fillet, the Fillet's chip showing the Pocket.

    `keyed`: icon keys, as an addon's or a link's icon gives them.
    """
    keyed = keyed or {}
    nodes = {name: scene.Node(name=name, touched=name == touched,
                              icon_key=keyed.get(name, 0))
             for name in ("Pad", "Pocket", "Fillet")}
    nodes["Fillet"].refs.append(("Pocket", "Pocket", 0, ""))
    return scene.Snapshot(doc_name=doc_name, nodes=nodes,
                          roots=list(nodes))


class IconTests(unittest.TestCase):

    def setUp(self) -> None:
        self.model = models.TreeRowModel()
        self.model.set_snapshot(snapshot())
        self.announced: list[int] = []
        self.model.dataChanged.connect(
            lambda first, last, *_: self.announced.extend(
                range(first.row(), last.row() + 1)))

    def urls(self) -> dict[str, Any]:
        model = self.model
        found: dict[str, Any] = {}
        for row in range(model.rowCount()):
            index = model.index(row, 0)
            name = model.data(index, model.NameRole)
            found[name] = model.data(index, model.IconRole)
            for chip in model.data(index, model.RefsRole) or []:
                found[name + " chip"] = chip["iconUrl"]
        return found

    def changed_urls(self, after: Any) -> set[str]:
        before = self.urls()
        self.model.set_snapshot(after, bump_icons=True)
        now = self.urls()
        return {name for name in now if now[name] != before.get(name)}

    def test_recompute_redraws_only_changed_rows(self) -> None:
        self.model.set_snapshot(snapshot(touched="Pad"), bump_icons=True)
        self.assertEqual(self.changed_urls(snapshot()), {"Pad"})

    def test_chip_follows_the_row_it_shows(self) -> None:
        self.assertEqual(self.changed_urls(snapshot(touched="Pocket")),
                         {"Pocket", "Fillet chip"})
        self.assertIn(2, self.announced)

    def test_an_icon_that_changed_alone_is_redrawn(self) -> None:
        self.model.set_snapshot(snapshot(keyed={"Pocket": 1}),
                                bump_icons=True)
        self.assertEqual(self.changed_urls(snapshot(keyed={"Pocket": 2})),
                         {"Pocket", "Fillet chip"})

    def test_nothing_changed_redraws_nothing(self) -> None:
        self.assertEqual(self.changed_urls(snapshot()), set())

    def test_another_document_redraws_all(self) -> None:
        self.assertEqual(self.changed_urls(snapshot("Other")),
                         {"Pad", "Pocket", "Fillet", "Fillet chip"})

    def test_coming_back_to_a_document_redraws_all(self) -> None:
        self.model.set_snapshot(snapshot(touched="Pad"), bump_icons=True)
        before = self.urls()
        self.model.set_snapshot(snapshot("Other"), bump_icons=True)
        self.model.set_snapshot(snapshot(touched="Pad"), bump_icons=True)
        now = self.urls()
        self.assertFalse(set(now.values()) & set(before.values()))


class View:
    """A view object whose icon is `colour`, with an addon's getIcon or not."""

    def __init__(self, colour: Any, addon: bool) -> None:
        pixmap = QtGui.QPixmap(16, 16)
        pixmap.fill(colour)
        self.Icon = QtGui.QIcon(pixmap)
        self.Proxy = types.SimpleNamespace(getIcon=lambda: "") if addon else 0


class IconKeyTests(unittest.TestCase):

    def key(self, colour: Any, addon: bool = True, link: bool = False) -> int:
        obj = types.SimpleNamespace(ViewObject=View(colour, addon))
        if link:
            obj.LinkedObject = None
        return scene._icon_key(obj)

    def test_an_addon_icon_is_keyed_by_how_it_looks(self) -> None:
        red, blue = QtGui.QColor("red"), QtGui.QColor("blue")
        self.assertEqual(self.key(red), self.key(red))
        self.assertNotEqual(self.key(red), self.key(blue))

    def test_a_link_icon_is_keyed(self) -> None:
        self.assertNotEqual(self.key(QtGui.QColor("red"), addon=False,
                                     link=True), 0)

    def test_a_built_in_icon_is_not_read(self) -> None:
        self.assertEqual(self.key(QtGui.QColor("red"), addon=False), 0)


if __name__ == "__main__":
    unittest.main()
