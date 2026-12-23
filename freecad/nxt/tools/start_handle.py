"""The start handle of a Pad or Pocket that starts at its profile plane.

FreeCAD shows that handle for an offset start only. Shown on the profile
plane too, the feature stays as it is until the handle is moved: moving it
makes the start an offset, inside the edit, so Cancel takes it back.
"""

from __future__ import annotations

import contextlib
from typing import Any

from ..core import widgets
from ..core.qt import QtCore
from . import task_sync
from .handles import LINEAR, handle_paths

#: Its place among the arrows: after the two lengths'.
PLACE = 2


class StartHandle(QtCore.QObject):
    """Shows the edited feature's start handle, and follows its first move."""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._obj: Any = None
        self._field: Any = None
        self._node: Any = None
        self._sensor: Any = None

    def offer(self, obj: Any, view: Any) -> bool:
        """Offer `obj` its start handle; False until its panel is built."""
        self.release()
        if not task_sync.wants_offset_start(obj):
            return True
        field = task_sync.field_of(obj, "StartOffset")
        if field is None:
            return False
        self._obj, self._field = obj, field
        QtCore.QObject.connect(field, QtCore.SIGNAL("valueChanged(double)"),
                               self._moved)
        paths = handle_paths(view, LINEAR)
        if paths.getLength() > PLACE:
            from pivy import coin
            self._node = paths[PLACE].getTail()
            # FreeCAD hides it again each time it places its handles.
            self._sensor = coin.SoFieldSensor(self._show, None)
            self._sensor.attach(self._node.visible)
            self._show()
        return True

    def release(self) -> None:
        """Let go of the last edit's handle."""
        if self._sensor is not None:
            self._sensor.detach()
        if widgets.alive(self._field):
            with contextlib.suppress(RuntimeError, TypeError):
                QtCore.QObject.disconnect(
                    self._field, QtCore.SIGNAL("valueChanged(double)"),
                    self._moved)
        self._obj = self._field = self._node = self._sensor = None

    def _show(self, *_args: Any) -> None:
        if self._node is not None and not self._node.visible.getValue() \
                and task_sync.at_profile_plane(self._obj):
            self._node.visible.setValue(True)

    def _moved(self, _value: float) -> None:
        if task_sync.wants_offset_start(self._obj):
            task_sync.start_with_offset(self._obj)
