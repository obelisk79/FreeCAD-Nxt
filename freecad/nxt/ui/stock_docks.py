"""FreeCAD's own tree and property docks, hidden on a fresh install.

The Nxt panel and the Property Inspector take their place. The docks are
only hidden (the Inspector still borrows FreeCAD's property editor), and
shown again when Nxt is disabled or removed (app/cleanup.py). One that
holds the task view (an older FreeCAD's combo view) is left alone.
"""

from __future__ import annotations

import json
from typing import Any

from ..core import settings
from ..core.qt import QtWidgets

#: FreeCAD's docks for the tree and the properties, across versions.
STOCK = ("Model", "Combo View", "ComboView", "Tree view", "Property view")
#: A dock holding this is the task panel's home: never hidden.
TASK_VIEW = "Gui::TaskView::TaskView"
SETTING = "HiddenStockDocks"


def _docks(main: Any) -> list[Any]:
    return [d for d in main.findChildren(QtWidgets.QDockWidget)
            if d.objectName() in STOCK]


def _holds_tasks(dock: Any) -> bool:
    return any(w.metaObject().className() == TASK_VIEW
               for w in dock.findChildren(QtWidgets.QWidget))


def hide_on_fresh_install(main: Any) -> None:
    """On Nxt's first run here, hide the stock tree and property docks."""
    if not settings.fresh or settings.get(SETTING):
        return
    hidden = []
    for dock in _docks(main):
        if _holds_tasks(dock):
            continue
        dock.hide()
        hidden.append(dock.objectName())
    if hidden:
        settings.put(SETTING, json.dumps(hidden))


def show_hidden(main: Any) -> None:
    """Show again the docks a fresh install hid."""
    try:
        names = set(json.loads(settings.get(SETTING) or "[]"))
    except ValueError:
        names = set()
    for dock in _docks(main):
        if dock.objectName() in names:
            dock.show()
    settings.put(SETTING, "")
