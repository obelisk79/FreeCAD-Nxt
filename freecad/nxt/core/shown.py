"""Whether an object is shown, and showing it, as FreeCAD's tree does.

A Link Group draws each member by a visibility of its own for it (its
VisibilityList), not by the member's own Visibility (#281).
"""

from __future__ import annotations

import contextlib
from typing import Any


def _holders(obj: Any) -> list[Any]:
    """The groups that show `obj` by a visibility of their own for it.

    A Link Group draws each member by its VisibilityList, not by the
    member's own Visibility; isElementVisible is -1 where none is kept.
    """
    name = getattr(obj, "Name", "")
    found: list[Any] = []
    for parent in getattr(obj, "InList", ()) or ():
        if parent in found:
            continue
        with contextlib.suppress(Exception):
            if parent.isElementVisible(name) >= 0:
                found.append(parent)
    return found


def is_shown(obj: Any) -> bool:
    """Whether `obj` is shown: as its holding group draws it, if any."""
    holders = _holders(obj)
    if holders:
        return bool(holders[0].isElementVisible(obj.Name))
    return bool(getattr(getattr(obj, "ViewObject", None), "Visibility",
                        True))


def set_shown(obj: Any, on: bool) -> None:
    """Show or hide `obj` as FreeCAD's tree does.

    In a Link Group, by the group's visibility for it alone: FreeCAD keeps
    a member's own Visibility off while the group draws it.
    """
    holders = _holders(obj)
    for holder in holders:
        holder.setElementVisible(obj.Name, on)
    if holders:
        return
    view = getattr(obj, "ViewObject", None)
    if view is not None and bool(view.Visibility) != on:
        view.Visibility = on
