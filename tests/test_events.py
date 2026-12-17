"""Application-wide filters share one filter on the application.

Each sees only the event types it declares, in Qt's order: the filter
installed last sees an event first.

Run with: python3 tests/test_events.py   (needs PySide6)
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

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from freecad.nxt.core import events  # noqa: E402

_Type = QtCore.QEvent.Type


class Recorder(events.ApplicationEventFilter):
    """Notes what it sees; takes the event if `takes`."""

    def __init__(self, kinds: tuple[Any, ...], seen: list[str], name: str,
                 takes: bool = False) -> None:
        super().__init__()
        self.EVENTS = kinds
        self._seen, self._name, self._takes = seen, name, takes

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802
        self._seen.append(self._name)
        return self._takes


def key_press() -> QtGui.QKeyEvent:
    return QtGui.QKeyEvent(_Type.KeyPress, QtCore.Qt.Key.Key_A,
                           QtCore.Qt.KeyboardModifier.NoModifier)


def mouse_move() -> QtGui.QMouseEvent:
    at = QtCore.QPointF(1, 1)
    return QtGui.QMouseEvent(_Type.MouseMove, at, at,
                             QtCore.Qt.MouseButton.NoButton,
                             QtCore.Qt.MouseButton.NoButton,
                             QtCore.Qt.KeyboardModifier.NoModifier)


class DispatchTests(unittest.TestCase):

    def setUp(self) -> None:
        self.seen: list[str] = []
        self.widget = QtWidgets.QWidget()
        self.installed: list[Recorder] = []

    def tearDown(self) -> None:
        for member in self.installed:
            member.remove()

    def install(self, kinds: tuple[Any, ...], name: str,
                takes: bool = False) -> Recorder:
        member = Recorder(kinds, self.seen, name, takes)
        member.install()
        self.installed.append(member)
        return member

    def test_each_sees_only_its_types(self) -> None:
        self.install((_Type.KeyPress,), "keys")
        self.install((_Type.MouseMove,), "moves")
        QtWidgets.QApplication.sendEvent(self.widget, mouse_move())
        QtWidgets.QApplication.sendEvent(self.widget, key_press())
        self.assertEqual(self.seen, ["moves", "keys"])

    def test_last_installed_sees_first_and_can_take(self) -> None:
        self.install((_Type.KeyPress,), "first")
        self.install((_Type.KeyPress,), "second", takes=True)
        QtWidgets.QApplication.sendEvent(self.widget, key_press())
        self.assertEqual(self.seen, ["second"])

    def test_removed_filter_sees_nothing(self) -> None:
        self.install((_Type.KeyPress,), "keys").remove()
        QtWidgets.QApplication.sendEvent(self.widget, key_press())
        self.assertEqual(self.seen, [])

    def test_installing_twice_delivers_once(self) -> None:
        self.install((_Type.KeyPress,), "keys").install()
        QtWidgets.QApplication.sendEvent(self.widget, key_press())
        self.assertEqual(self.seen, ["keys"])


class Target(QtCore.QObject):
    """A plain object with its own eventFilter, as the tools have."""

    def __init__(self, seen: list[str], name: str) -> None:
        super().__init__()
        self._seen, self._name = seen, name

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802
        self._seen.append(self._name)
        return False


class WatchTests(unittest.TestCase):
    """An object's filter joins the dispatcher, for its types only."""

    def setUp(self) -> None:
        self.seen: list[str] = []
        self.widget = QtWidgets.QWidget()
        self.watches: list[events.Watch] = []

    def tearDown(self) -> None:
        for watch in self.watches:
            watch.remove()

    def watch(self, name: str, kinds: tuple[Any, ...]) -> events.Watch:
        watch = events.Watch(Target(self.seen, name), kinds)
        watch.install()
        self.watches.append(watch)
        return watch

    def test_target_sees_only_the_watched_types(self) -> None:
        self.watch("keys", (_Type.KeyPress,))
        QtWidgets.QApplication.sendEvent(self.widget, mouse_move())
        QtWidgets.QApplication.sendEvent(self.widget, key_press())
        self.assertEqual(self.seen, ["keys"])

    def test_installing_again_puts_it_first(self) -> None:
        first = self.watch("first", (_Type.KeyPress,))
        self.watch("second", (_Type.KeyPress,))
        first.install()
        QtWidgets.QApplication.sendEvent(self.widget, key_press())
        self.assertEqual(self.seen, ["first", "second"])

    def test_removed_watch_sees_nothing(self) -> None:
        self.watch("keys", (_Type.KeyPress,)).remove()
        QtWidgets.QApplication.sendEvent(self.widget, key_press())
        self.assertEqual(self.seen, [])


if __name__ == "__main__":
    unittest.main()
