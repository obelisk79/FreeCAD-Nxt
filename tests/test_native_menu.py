"""FreeCAD's own tree menu, opened from Nxt's.

Checks that the menu is asked for at the selected object's row, also when
that row is inside a collapsed one.
Run with: python3 tests/test_native_menu.py   (needs PySide6)
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

App, Gui = fakes.install()

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.menus import runner  # noqa: E402


def _context_menu_event(self: QtWidgets.QTreeWidget,
                        event: QtGui.QContextMenuEvent) -> None:
    item = self.itemAt(event.pos())
    self.asked.append(item.text(0) if item else None)


# The runner finds FreeCAD's tree by its class name
Tree = type("Gui::TreeWidget", (QtWidgets.QTreeWidget,),
            {"contextMenuEvent": _context_menu_event})


class NativeMenuTests(unittest.TestCase):

    def setUp(self) -> None:
        self.window = QtWidgets.QMainWindow()
        self.tree = Tree()
        self.tree.asked = []
        self.window.setCentralWidget(self.tree)
        self.document = QtWidgets.QTreeWidgetItem(self.tree, ["Document"])
        self.document.setExpanded(True)
        self.part = QtWidgets.QTreeWidgetItem(self.document, ["Part"])
        self.body = QtWidgets.QTreeWidgetItem(self.part, ["Body"])
        self.window.resize(200, 150)
        self.window.show()
        Gui.getMainWindow = lambda: self.window

    def tearDown(self) -> None:
        self.window.close()

    def ask_for(self, item: QtWidgets.QTreeWidgetItem) -> list[str | None]:
        item.setSelected(True)
        runner.open_native_menu()
        QtCore.QCoreApplication.processEvents()
        return self.tree.asked

    def test_a_row_in_view(self) -> None:
        self.assertEqual(self.ask_for(self.part), ["Part"])

    def test_a_row_inside_a_collapsed_one(self) -> None:
        self.assertFalse(self.part.isExpanded())
        self.assertEqual(self.ask_for(self.body), ["Body"])


if __name__ == "__main__":
    unittest.main()
