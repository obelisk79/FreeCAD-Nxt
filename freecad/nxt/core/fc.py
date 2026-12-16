"""Typed wrappers for FreeCAD calls missing from or too narrow in the stubs."""

from __future__ import annotations

from typing import Any

import FreeCAD as App
import FreeCADGui as Gui


def active_view() -> Any:
    """The active document's view, or None.

    Any: the real API is wider than the stubs, and it may be any MDI view.
    """
    gui_doc = Gui.ActiveDocument
    return gui_doc.ActiveView if gui_doc is not None else None


def editing_transform() -> Any:
    """The placement of the object in edit, as a matrix, or None.

    Any: the stubs type the active document as possibly None.
    """
    gui_doc = Gui.ActiveDocument
    return gui_doc.EditingTransform if gui_doc is not None else None


def active_workbench_name() -> str:
    """The active workbench's name, or "" while there is none.

    FreeCAD raises then ("No active workbench"), not returns None: early
    in startup, before the first workbench is activated (#295).
    """
    try:
        workbench = Gui.activeWorkbench()
    except Exception:  # noqa: BLE001 - AssertionError in FreeCAD 1.1+
        return ""
    if workbench is None:
        return ""
    try:
        return str(workbench.name())
    except AttributeError:
        # A Python workbench being activated for the first time: its C++
        # side (__Workbench__) is attached only once Initialize() has run,
        # and FreeCAD signals before that. Its class name is the name it
        # was registered under.
        return type(workbench).__name__


def set_edit(gui_doc: Any, obj: Any, mode: int = 0) -> Any:
    """Edit `obj` from its path in the document, as FreeCAD's tree does.

    By the object alone, the edit ignores the placements of what holds
    it: a sketch in a moved Body or Part is edited where it would be at
    the origin (#298). The path from the top object carries them.
    Returns what setEdit does.
    """
    top, path = obj, ""
    try:
        for parent, sub in obj.Parents or ():
            if parent.Document is obj.Document:
                top, path = parent, sub
                break
    except Exception:  # noqa: BLE001 - no Parents: edit it alone
        top, path = obj, ""
    if path:
        return gui_doc.setEdit(top, mode, path)
    return gui_doc.setEdit(obj, mode) if mode else gui_doc.setEdit(obj)


def object_of(view_provider: Any) -> Any:
    """The document object a view provider shows, or None.

    Not every view provider's Python type has `Object`: Assembly's
    (AssemblyGui.ViewProviderAssembly) does not, yet it enters and
    leaves edit like any other.
    """
    return getattr(view_provider, "Object", None)


def list_commands() -> list[str]:
    """Every registered command's name (not in the stubs)."""
    return list(getattr(Gui, "listCommands")())


def recomputing() -> bool:
    """Whether a document is recomputing (`Recomputing` is not in the stubs).

    FreeCAD's progress bar runs the event loop during a recompute, so a
    zero timer can fire while the document is half done.
    """
    return any(getattr(doc, "Recomputing", False)
               for doc in App.listDocuments().values())
