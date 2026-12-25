"""FreeCAD's own tree menu, opened from Nxt's: the window it belongs to.

On Wayland a menu with no parent window, asked for from another that has
just closed, is closed by Qt before it is seen.
Run with: python3 tests/test_native_menu_parent.py   (needs PySide6)
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

App, Gui = fakes.install()

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.core import events  # noqa: E402
from freecad.nxt.menus import runner  # noqa: E402


def _open_menu(self: Any, event: QtGui.QContextMenuEvent) -> None:
    """As FreeCAD's tree does: a menu of no parent, run until it closes."""
    menu = QtWidgets.QMenu()
    menu.addAction("Rename")

    def look() -> None:
        parent = menu.windowHandle().transientParent()
        self.parents.append(parent and parent.winId())
        menu.close()

    QtCore.QTimer.singleShot(0, look)
    menu.exec(event.globalPos())


# The runner finds FreeCAD's tree by its class name
Tree = type("Gui::TreeWidget", (QtWidgets.QTreeWidget,),
            {"contextMenuEvent": _open_menu})


class NativeMenuParentTests(unittest.TestCase):

    def setUp(self) -> None:
        self.window = QtWidgets.QMainWindow()
        self.tree = Tree()
        self.tree.parents = []
        self.window.setCentralWidget(self.tree)
        self.window.show()
        Gui.getMainWindow = lambda: self.window

    def tearDown(self) -> None:
        self.window.close()

    def test_it_belongs_to_the_main_window(self) -> None:
        runner.open_native_menu()
        while not self.tree.parents:
            APP.processEvents()
        self.assertEqual(self.tree.parents[0],
                         self.window.windowHandle().winId())

    def test_only_that_menu_is_given_one(self) -> None:
        before = list(events._DISPATCHER._filters)
        runner.open_native_menu()
        while not self.tree.parents:
            APP.processEvents()
        self.assertEqual(events._DISPATCHER._filters, before)
        other = QtWidgets.QMenu()
        other.addAction("Paste")
        other.popup(QtCore.QPoint(5, 5))
        self.assertIsNone(other.windowHandle().transientParent())
        other.close()


if __name__ == "__main__":
    unittest.main()
