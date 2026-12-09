"""Command search on its own: Ctrl+Space and what it finds.

The floating search (Ctrl+Space, at the top of the 3D view) works with
or without Nxt's dynamic toolbars; the strips' search field and side
button use the same list, ranking and runner. Commands are read as a
search first needs them, again after a workbench loads (its commands
register then), and merged with those of earlier sessions
(command_cache.py).
"""

from __future__ import annotations

import contextlib
from typing import Any

import FreeCADGui as Gui

from ..app.i18n import translate
from ..core import log
from ..core.qt import QtCore, QtGui, QtWidgets
from . import catalog, icons, search

#: Opens the floating command search, anywhere in the main window.
SHORTCUT = "Ctrl+Space"
#: Its share of the 3D view's width, within limits, and its gap below the
#: view's top edge, in pixels.
SHARE = 0.35
LEAST, MOST = 360, 720
MARGIN = 12
#: The size icons are kept at in the command cache.
CACHE_ICON_PX = 24

_shared: CommandSearch | None = None


def shared(main: QtWidgets.QWidget | None = None) -> CommandSearch:
    """The one command search, made on first use."""
    global _shared
    if _shared is None:
        _shared = CommandSearch(main or Gui.getMainWindow())
    return _shared


def forget() -> None:
    """Drop the shared search (Nxt unloading)."""
    global _shared
    if _shared is not None:
        _shared.remove()
    _shared = None


class CommandSearch(QtCore.QObject):
    """Every command, searched and run; the floating search's popup."""

    def __init__(self, main: QtWidgets.QWidget) -> None:
        super().__init__(main)
        from . import command_cache
        self._main = main
        self._cached = command_cache.load()
        self._stand_ins = catalog.StandIns(
            self, lambda key: self._cached.get(key))
        self._commands: list[catalog.Command] | None = None
        self._labels: dict[str, str] = {}
        self._unindexed: frozenset[str] = frozenset()
        #: Workbenches loaded this session (all their commands are live).
        self._seen: set[str] = set()
        self._popup: search.SearchPopup | None = None
        self._key: Any = None

    # -- the shortcut -- #

    def install(self) -> None:
        """Ctrl+Space opens the floating search, in the main window."""
        if self._key is not None:
            return
        self._key = QtGui.QShortcut(QtGui.QKeySequence(SHORTCUT),
                                    self._main)
        self._key.setContext(QtCore.Qt.ShortcutContext.WindowShortcut)
        self._key.activated.connect(self.open_floating)
        signal = getattr(self._main, "workbenchActivated", None)
        if signal is not None:
            signal.connect(self._workbench_loaded)

    def remove(self) -> None:
        if self._key is not None:
            with contextlib.suppress(RuntimeError):
                self._key.setEnabled(False)
                self._key.deleteLater()
            self._key = None
        signal = getattr(self._main, "workbenchActivated", None)
        if signal is not None:
            with contextlib.suppress(RuntimeError, TypeError):
                signal.disconnect(self._workbench_loaded)
        if self._popup is not None:
            with contextlib.suppress(RuntimeError):
                self._popup.hide()
                self._popup.deleteLater()
            self._popup = None

    def _workbench_loaded(self, *_args: Any) -> None:
        with contextlib.suppress(Exception):
            active = Gui.activeWorkbench()
            name = active.name() if active is not None else ""
            if name and name not in self._seen:
                self._seen.add(name)
                self.invalidate()

    # -- the list -- #

    def invalidate(self) -> None:
        """Read the commands again at the next search."""
        self._commands = None

    def seen(self, names: set[str]) -> None:
        """Workbenches loaded meanwhile (the strip's indexing)."""
        self._seen |= names
        self.invalidate()

    def _load(self) -> list[catalog.Command]:
        if self._commands is not None:
            return self._commands
        try:
            live, groups = catalog.read()
        except Exception:  # noqa: BLE001 - FreeCAD's command list
            log.error("could not read FreeCAD's commands")
            live, groups = [], []
        try:
            merged = catalog.with_cache(
                live, groups, lambda c: icons.url(
                    catalog.icon(c.key, c.pixmap), CACHE_ICON_PX),
                self._cached, done=catalog.indexed_now() | self._seen)
            self._commands, groups = merged.commands, merged.groups
            self._cached, self._unindexed = merged.cached, merged.unindexed
        except Exception:  # noqa: BLE001 - the cache is only a help
            log.error("could not update Nxt's command cache")
            self._commands = live
        self._labels = dict(groups)
        return self._commands

    def unindexed(self) -> frozenset[str]:
        self._load()
        return self._unindexed

    def _origin(self, command: catalog.Command) -> str:
        names = sorted(self._labels.get(g, g) for g in command.groups
                       if g not in (catalog.ALL, catalog.GLOBAL))
        return names[0] if len(names) == 1 else ""

    def results(self, text: str) -> list[search.Result]:
        """The commands matching `text`, best first, as the list shows."""
        found = catalog.search(self._load(), text, catalog.ALL)
        return [search.Result(
            c.key, catalog.icon_from_url(c.icon_url) if c.cached
            else catalog.icon(c.key, c.pixmap), c.text, self._origin(c))
            for c in found[:search.MOST]]

    def note(self) -> str:
        """What the list says when some workbenches are not known yet."""
        return "" if not self._unindexed else translate(
            "Nxt", "Some workbenches are not searched yet: load them once "
                   "from the toolbar editor (the pencil)")

    def run(self, key: str) -> None:
        """Run the command `key`, loading its workbench if need be."""
        action = self._stand_ins.action(key)
        if action is None:
            return
        try:
            from ..tools import outside_binder
            outside_binder.before(action.objectName())
            action.trigger()
        except Exception:  # noqa: BLE001 - must not reach Qt's event loop
            log.error("could not run %s" % key)

    # -- the popup -- #

    def popup(self) -> search.SearchPopup:
        if self._popup is None:
            self._popup = search.SearchPopup(self._main, self.results,
                                             self.run, self.note)
        return self._popup

    def open_at(self, at: QtCore.QPoint, width: int) -> None:
        """The search with its own field at `at` (screen)."""
        self.popup().open_at(at, width)

    def open_floating(self) -> None:
        """The floating search, centred at the top of the 3D view."""
        central = getattr(self._main, "centralWidget", lambda: None)()
        area = central if central is not None else self._main
        top_left = area.mapToGlobal(QtCore.QPoint(0, 0))
        width = max(LEAST, min(MOST, round(area.width() * SHARE)))
        self.open_at(QtCore.QPoint(
            top_left.x() + (area.width() - width) // 2,
            top_left.y() + MARGIN), width)
