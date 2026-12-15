"""Leaving no trace in user.cfg when Nxt is removed.

Run by uninstall.py when the Addon Manager removes Nxt, and again at the
quit after, since Nxt still running may write its settings once more.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

import FreeCAD as App

from ..core import settings
from ..tools import gizmos

MOD = settings.GROUP.rsplit("/", 1)[0]
NAME = settings.GROUP.rsplit("/", 1)[1]


def remove_all() -> None:
    """Put back FreeCAD's values and delete Nxt's own settings."""
    gizmos.restore_freecads()
    from ..tools import sketch_display
    sketch_display.restore_marker_size()
    with contextlib.suppress(Exception):  # no Qt here: nothing was hushed
        from . import update_check
        update_check.unhush()   # the Report view's settings, if a check
    settings.removed = True
    App.ParamGet(MOD).RemGroup(NAME)


def leaving(root: Path) -> bool:
    """Whether Nxt is disabled or removed, and so leaves at this quit."""
    return (not (root / gizmos.MANIFEST).exists()
            or (root / gizmos.DISABLED).exists())


def before_close(root: Path) -> None:
    """Leaving, show again the stock docks a fresh install hid.

    Called as the window closes, before FreeCAD saves its layout.
    """
    if not leaving(root):
        return
    import FreeCADGui as Gui

    from ..ui import stock_docks
    main = Gui.getMainWindow()
    if main is not None:
        stock_docks.show_hidden(main)


def at_quit(root: Path) -> None:
    """Clean up if Nxt is gone; only restore FreeCAD's if just disabled."""
    if not (root / gizmos.MANIFEST).exists():
        remove_all()
    elif (root / gizmos.DISABLED).exists():
        gizmos.restore_freecads()
