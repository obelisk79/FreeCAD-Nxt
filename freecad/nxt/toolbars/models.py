"""The strip's rows: one per entry, described for QML.

A new entry list resets the model only when it differs from the last
(a workbench switch); otherwise each row updates in place when its
action changes, so the view keeps its delegates.
"""

from __future__ import annotations

import contextlib
import functools
from collections.abc import Callable
from typing import Any

from ..core.qt import QtCore, QtWidgets
from ..core.widgets import alive
from . import icons
from .source import Entry, Kind

#: How a command's dropdown opens: by its arrow, or by any click.
SPLIT = "split"
INSTANT = "instant"

ROLES: dict[str, Any] = {
    "kind": "", "text": "", "tip": "", "enabled": True,
    "checkable": False, "checked": False, "icon": "", "dropdown": "",
    "choices": [], "current": -1, "editable": False, "members": 0,
    "style": "", "more": False,
}
_ROLE_IDS = {QtCore.Qt.ItemDataRole.UserRole.value + i: name
             for i, name in enumerate(ROLES)}

_POPUP_MODE = QtWidgets.QToolButton.ToolButtonPopupMode


def plain(text: str) -> str:
    """A label without its mnemonic ampersands."""
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


def _dropdown(button: Any) -> str:
    if button is None:
        return ""
    return (SPLIT if button.popupMode() == _POPUP_MODE.MenuButtonPopup
            else INSTANT)


def _command(entry: Entry, size: int) -> dict[str, Any]:
    action = entry.action
    # FreeCAD deletes some actions as workbenches switch (group commands'
    # members), and they may signal on the way: drawn as nothing until
    # the strip is read again.
    if action is None or not alive(action):
        return {}
    return {"text": plain(action.text()), "tip": action.toolTip(),
            "enabled": action.isEnabled(),
            "checkable": action.isCheckable(),
            "checked": action.isChecked(),
            "icon": icons.url(action.icon(), size),
            "dropdown": _dropdown(entry.widget)}


def _button(entry: Entry, size: int) -> dict[str, Any]:
    button = entry.widget
    if not alive(button):
        return {}
    has_menu = getattr(button, "menu", lambda: None)() is not None
    return {"text": plain(button.text()), "tip": button.toolTip(),
            "enabled": button.isEnabled(),
            "checkable": button.isCheckable(),
            "checked": button.isChecked(),
            "icon": icons.url(button.icon(), size),
            "dropdown": INSTANT if has_menu else ""}


#: How FreeCAD's workbench selector looks, by its preference.
TABS = "tabs"
COMBO = "combo"
#: FreeCAD's preference for the selector's look: 0 a combo box, 1 tabs.
#: FreeCAD reads it only as it builds its toolbars (a restart); the strip
#: draws whichever it names now, from either widget.
SELECTOR_PARAMS = "User parameter:BaseApp/Preferences/Workbenches"
SELECTOR_TYPE = "WorkbenchSelectorType"


def selector_style() -> str | None:
    """The look FreeCAD's preference asks for; None outside FreeCAD."""
    try:
        import FreeCAD as App
        kind = App.ParamGet(SELECTOR_PARAMS).GetInt(SELECTOR_TYPE, 0)
    except Exception:  # noqa: BLE001 - no FreeCAD
        return None
    return TABS if kind == 1 else COMBO


def is_workbench_selector(widget: Any) -> bool:
    """Whether `widget` is (in) FreeCAD's workbench selector."""
    while widget is not None:
        name = widget.metaObject().className()
        if "WorkbenchTabWidget" in name or "WorkbenchComboBox" in name:
            return True
        widget = widget.parentWidget()
    return False


def choice_at(chooser: Any, index: int) -> tuple[Any, str]:
    """(icon, label) of a tab bar's tab or a combo box's item."""
    if isinstance(chooser, QtWidgets.QTabBar):
        return chooser.tabIcon(index), plain(chooser.tabText(index))
    return chooser.itemIcon(index), plain(chooser.itemText(index))


def more_button(entry: Entry) -> Any:
    """The selector's own + button beside its tabs, if it has one."""
    if not isinstance(entry.action, QtWidgets.QWidgetAction):
        return None
    holder = entry.action.defaultWidget()
    if holder is None or holder is entry.widget:
        return None
    # The tab bar's own scroll arrows are tool buttons too.
    return next((b for b in holder.findChildren(QtWidgets.QToolButton)
                 if not entry.widget.isAncestorOf(b)), None)


def _choice(entry: Entry, size: int) -> dict[str, Any]:
    chooser = entry.widget
    if not alive(chooser):
        return {}
    choices = []
    for index in range(chooser.count()):
        icon, text = choice_at(chooser, index)
        choices.append({"text": text, "icon": icons.url(icon, size)})
    own = TABS if isinstance(chooser, QtWidgets.QTabBar) else COMBO
    style = (selector_style() or own) if is_workbench_selector(chooser) \
        else own
    return {"enabled": chooser.isEnabled(), "choices": choices,
            "current": chooser.currentIndex(), "style": style,
            "more": style == TABS and more_button(entry) is not None}


def last_member(entry: Entry) -> Entry | None:
    """The member a group's button runs and shows."""
    state = entry.group
    if not entry.members or state is None:
        return None
    return entry.members[min(state.last, len(entry.members) - 1)]


def _group(entry: Entry, size: int) -> dict[str, Any]:
    state = entry.group
    name = state.name if state is not None else ""
    shown = last_member(entry)
    if shown is None or not alive(shown.action):
        shown = next((m for m in entry.members if alive(m.action)), None)
    row = {} if shown is None else _command(shown, size)
    tip = row.get("tip") or row.get("text", "")
    return {**row, "checkable": False, "checked": False,
            "text": row.get("text", name), "dropdown": SPLIT,
            "tip": "%s: %s" % (name, tip) if name and tip else name or tip,
            "editable": state is not None and state.editable,
            "members": len(entry.members)}


def _search(_entry: Entry, _size: int) -> dict[str, Any]:
    return {"enabled": True}


_DESCRIBE: dict[Kind, Callable[[Entry, int], dict[str, Any]]] = {
    Kind.COMMAND: _command, Kind.BUTTON: _button, Kind.CHOICE: _choice,
    Kind.GROUP: _group, Kind.SEARCH: _search,
}


def describe(entry: Entry, icon_size: int) -> dict[str, Any]:
    """Every role's value for `entry`."""
    row = dict(ROLES, kind=entry.kind.value)
    if entry.kind in _DESCRIBE:
        row.update(_DESCRIBE[entry.kind](entry, icon_size))
    return row


def _signature(entries: list[Entry]) -> list[tuple[Any, ...]]:
    return [(e.kind, id(e.action), id(e.widget), e.key,
             tuple(id(m.action) for m in e.members),
             None if e.group is None else (e.group.name, tuple(e.group.keys)))
            for e in entries]


class ToolModel(QtCore.QAbstractListModel):
    """The strip's entries as a flat list model."""

    def __init__(self, icon_size: Callable[[], int],
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._icon_size = icon_size
        self._entries: list[Entry] = []
        self._rows: list[dict[str, Any]] = []
        self._watched: list[tuple[Any, Callable[..., None]]] = []

    def entry(self, row: int) -> Entry | None:
        return self._entries[row] if 0 <= row < len(self._entries) else None

    def entries(self) -> list[Entry]:
        return list(self._entries)

    def has(self, kind: Kind) -> bool:
        return any(e.kind is kind for e in self._entries)

    def set_entries(self, entries: list[Entry]) -> None:
        """Show `entries`; a reset only if they are not the ones shown."""
        if _signature(entries) == _signature(self._entries):
            self.refresh_all()
            return
        self._unwatch()
        self.beginResetModel()
        self._entries = list(entries)
        size = self._icon_size()
        self._rows = [describe(e, size) for e in self._entries]
        self.endResetModel()
        self._watch()

    def move(self, row: int, to: int) -> bool:
        """Move row `row` to index `to`, as a drag passes over items."""
        count = len(self._entries)
        if row == to or not (0 <= row < count and 0 <= to < count):
            return False
        # Qt's destination counts the row being moved while it is above.
        self.beginMoveRows(QtCore.QModelIndex(), row, row,
                           QtCore.QModelIndex(), to + 1 if to > row else to)
        self._entries.insert(to, self._entries.pop(row))
        self._rows.insert(to, self._rows.pop(row))
        self.endMoveRows()
        return True

    def insert(self, row: int, entry: Entry) -> int:
        """Put `entry` at `row` (the end if out of range); its row."""
        row = row if 0 <= row <= len(self._entries) else len(self._entries)
        self.beginInsertRows(QtCore.QModelIndex(), row, row)
        self._entries.insert(row, entry)
        self._rows.insert(row, describe(entry, self._icon_size()))
        self.endInsertRows()
        self._watch_entry(entry)
        return row

    def keys(self) -> set[str]:
        """Every key shown, groups' members included."""
        found: set[str] = set()
        for entry in self._entries:
            if entry.kind is not Kind.SEPARATOR:
                found.add(entry.key)
            if entry.group is not None:
                found.update(entry.group.keys)
        return found

    def replace(self, row: int, entry: Entry) -> None:
        """Show `entry` at `row` instead (a group that changed)."""
        if self.entry(row) is None:
            return
        self._entries[row] = entry
        self._rows[row] = describe(entry, self._icon_size())
        self._watch_entry(entry)
        index = self.index(row)
        self.dataChanged.emit(index, index)

    def remove(self, row: int) -> bool:
        if self.entry(row) is None:
            return False
        self.beginRemoveRows(QtCore.QModelIndex(), row, row)
        del self._entries[row], self._rows[row]
        self.endRemoveRows()
        return True

    def refresh(self, row: int, *_args: Any) -> None:
        """Announce row `row` if what it shows has changed."""
        entry = self.entry(row)
        if entry is None:
            return
        fresh = describe(entry, self._icon_size())
        if fresh == self._rows[row]:
            return
        self._rows[row] = fresh
        index = self.index(row)
        self.dataChanged.emit(index, index)

    def refresh_all(self, kind: Kind | None = None) -> None:
        for row, entry in enumerate(self._entries):
            if kind is None or entry.kind is kind:
                self.refresh(row)

    def _refresh_entry(self, entry: Entry, *_args: Any) -> None:
        # By identity: rows move while editing; a removed entry is gone.
        for row, shown in enumerate(self._entries):
            if shown is entry:
                # a Qt object deleted mid-signal: the next read replaces it
                with contextlib.suppress(RuntimeError):
                    self.refresh(row)
                return

    def _watch(self) -> None:
        for entry in self._entries:
            self._watch_entry(entry)

    def _watch_entry(self, entry: Entry) -> None:
        slot = functools.partial(self._refresh_entry, entry)
        if entry.kind is Kind.GROUP:
            for member in entry.members:
                if member.action is not None:
                    member.action.changed.connect(slot)
                    self._watched.append((member.action.changed, slot))
            return
        if entry.kind is Kind.COMMAND and entry.action is not None:
            signal = entry.action.changed
        elif entry.kind is Kind.CHOICE:
            signal = entry.widget.currentIndexChanged \
                if isinstance(entry.widget, QtWidgets.QComboBox) \
                else entry.widget.currentChanged
        else:
            return
        signal.connect(slot)
        self._watched.append((signal, slot))

    def _unwatch(self) -> None:
        for signal, slot in self._watched:
            with contextlib.suppress(RuntimeError, TypeError):
                signal.disconnect(slot)
        self._watched = []

    def clear(self) -> None:
        self.set_entries([])

    # -- QAbstractListModel -- #

    def rowCount(self, parent: Any = None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() \
            else len(self._rows)

    def data(self, index: Any, role: int = 0) -> Any:
        name = _ROLE_IDS.get(role)
        if name is None or not index.isValid():
            return None
        return self._rows[index.row()][name]

    def roleNames(self) -> dict[int, QtCore.QByteArray]:  # noqa: N802
        return {role: QtCore.QByteArray(name.encode())
                for role, name in _ROLE_IDS.items()}


CATALOG_ROLES = ("key", "text", "tip", "icon", "placed")
_CATALOG_IDS = {QtCore.Qt.ItemDataRole.UserRole.value + i: name
                for i, name in enumerate(CATALOG_ROLES)}


class CatalogModel(QtCore.QAbstractListModel):
    """The drawer's commands; icons drawn only for rows a view asks for."""

    def __init__(self, icon_size: Callable[[], int],
                 icon_of: Callable[[str, str], Any],
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._icon_size = icon_size
        self._icon_of = icon_of
        self._commands: list[Any] = []
        self._placed: set[str] = set()
        self._icon_urls: dict[str, str] = {}

    def forget_icons(self) -> None:
        """Draw icons afresh, at a new size."""
        self._icon_urls.clear()
        if self._commands:
            self.dataChanged.emit(self.index(0),
                                  self.index(len(self._commands) - 1))

    def set_commands(self, commands: list[Any]) -> None:
        self.beginResetModel()
        self._commands = list(commands)
        self.endResetModel()

    def set_placed(self, keys: set[str]) -> None:
        """Mark the commands already on the strip."""
        changed = keys ^ self._placed
        self._placed = set(keys)
        for row, command in enumerate(self._commands):
            if command.key in changed:
                index = self.index(row)
                self.dataChanged.emit(index, index)

    def _icon(self, command: Any) -> str:
        if getattr(command, "cached", False):
            return str(getattr(command, "icon_url", ""))
        url = self._icon_urls.get(command.key)
        if url is None:
            url = icons.url(self._icon_of(command.key, command.pixmap),
                            self._icon_size())
            self._icon_urls[command.key] = url
        return url

    def rowCount(self, parent: Any = None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() \
            else len(self._commands)

    def data(self, index: Any, role: int = 0) -> Any:
        name = _CATALOG_IDS.get(role)
        if name is None or not index.isValid():
            return None
        command = self._commands[index.row()]
        if name == "icon":
            return self._icon(command)
        if name == "placed":
            return command.key in self._placed
        return getattr(command, name)

    def roleNames(self) -> dict[int, QtCore.QByteArray]:  # noqa: N802
        return {role: QtCore.QByteArray(name.encode())
                for role, name in _CATALOG_IDS.items()}
