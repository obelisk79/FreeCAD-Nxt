"""Looking up and running FreeCAD commands and edit modes for the menu."""

from __future__ import annotations

import importlib
import re
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..core import fc
from .definitions import EDIT_MODES
from .present import CommandInfo

#: A workbench's commands exist only once its Gui module is imported,
#: so import it on first use.
_GUI_MODULES = {
    "Sketcher": "SketcherGui",
    "PartDesign": "PartDesignGui",
    "Part": "PartGui",
}


def _command(name: str) -> Any:
    try:
        command = Gui.Command.get(name)
    except Exception:
        command = None
    module = _GUI_MODULES.get(name.split("_", 1)[0])
    if command is None and module:
        try:
            importlib.import_module(module)
            command = Gui.Command.get(name)
        except Exception:
            command = None
    return command


#: Never offered: Std_Expressions' isActive() crashes FreeCAD until its
#: submenu has been shown. Nxt has its own expression actions.
UNSAFE = frozenset({"Std_Expressions"})


#: A menu accelerator: "&Copy", or "复制(&C)" where the key is added.
_ACCELERATOR = re.compile(r"\(&\w\)|&")


def _action_text(command: Any) -> str:
    """The command's menu text as FreeCAD shows it, translated."""
    try:
        actions = command.getAction()
        text = str(actions[0].text() or "") if actions else ""
    except Exception:
        return ""
    return _ACCELERATOR.sub("", text).strip()


def lookup(name: str) -> CommandInfo | None:
    """What FreeCAD says about a command; None if unregistered or UNSAFE."""
    if name in UNSAFE:
        return None
    command = _command(name)
    if command is None:
        return None
    try:
        info = command.getInfo()
    except Exception:
        return None
    active = is_active(command)
    label = _action_text(command) or str(
        info.get("menuText", name)).replace("&", "")
    return CommandInfo(label=label,
                       shortcut=str(info.get("shortcut", "") or ""),
                       active=active,
                       icon=name if info.get("pixmap") else "")


def is_active(command: Any) -> bool:
    """Whether FreeCAD would enable a command now; True when unsure.

    isActive() can segfault before the command's action is built.
    """
    try:
        if not command.getAction():
            return True
        return bool(command.isActive())
    except Exception:
        return True


def command_icon(name: str) -> Any:
    """A command's icon as a QIcon, or None; for the icon provider."""
    command = _command(name)
    if command is None:
        return None
    try:
        pixmap = command.getInfo().get("pixmap", "")
    except Exception:
        return None
    if not pixmap:
        return None
    if hasattr(Gui, "getIcon"):
        return Gui.getIcon(pixmap)
    from ..core.qt import QtGui
    return QtGui.QIcon(":/icons/%s.svg" % pixmap)


def run_command(name: str) -> bool:
    """Run a FreeCAD command on the current selection."""
    if name in UNSAFE:
        App.Console.PrintError("Nxt menu: %s is not run from here\n" % name)
        return False
    try:
        from ..tools import outside_binder
        outside_binder.before(name)
        Gui.runCommand(name)
        return True
    except Exception as exc:
        App.Console.PrintError("Nxt menu: %s failed: %s\n" % (name, exc))
        return False


def run_edit(obj: Any, command: str) -> bool:
    """Start one of an object's edit modes, as its own menu entry would."""
    mode = EDIT_MODES.get(command.split(":", 1)[1], 0)
    gui_doc = Gui.ActiveDocument
    if gui_doc is None:
        return False
    try:
        fc.set_edit(gui_doc, obj, mode)
        return True
    except Exception as exc:
        App.Console.PrintError("Nxt menu: could not edit %s: %s\n"
                               % (getattr(obj, "Name", obj), exc))
        return False


def _parent_next_menu(owner: Any) -> Any:
    """Make `owner` the parent window of the next QMenu; returns the filter.

    On Wayland a menu needs one, and FreeCAD's tree menu names none. Qt
    then takes the window last clicked, which is Nxt's own menu, already
    gone, and closes FreeCAD's before it is seen.
    """
    from ..core.events import ApplicationEventFilter
    from ..core.qt import QtCore, QtWidgets

    class Parent(ApplicationEventFilter):
        EVENTS = (QtCore.QEvent.Type.PlatformSurface,)

        def eventFilter(self, watched: Any,  # noqa: N802 - Qt API
                        _event: Any) -> bool:
            # Its window is made by now, and not shown yet.
            if isinstance(watched, QtWidgets.QMenu):
                window = watched.windowHandle()
                if window is not None and window.transientParent() is None:
                    window.setTransientParent(owner.windowHandle())
                self.remove()
            return False

    parent = Parent(owner)
    parent.install()
    return parent


def open_native_menu() -> None:
    """Open FreeCAD's own tree menu at the pointer.

    Deferred so the Nxt menu has closed first.
    """
    from ..core.qt import QtCore, QtGui, QtWidgets

    def show() -> None:
        trees = [w for w in Gui.getMainWindow().findChildren(
            QtWidgets.QTreeWidget)
            if w.metaObject().className() == "Gui::TreeWidget"]
        if not trees:
            App.Console.PrintError("Nxt menu: FreeCAD's Model tree was "
                                   "not found\n")
            return
        tree = ([w for w in trees if w.isVisible()] or trees)[0]
        items = tree.selectedItems()
        point = (tree.visualItemRect(items[0]).center() if items
                 else QtCore.QPoint(1, 1))
        event = QtGui.QContextMenuEvent(
            QtGui.QContextMenuEvent.Reason.Mouse, point, QtGui.QCursor.pos())
        parent = _parent_next_menu(Gui.getMainWindow())
        try:
            QtWidgets.QApplication.sendEvent(tree.viewport(), event)
        finally:
            parent.remove()
            parent.deleteLater()

    QtCore.QTimer.singleShot(0, show)
