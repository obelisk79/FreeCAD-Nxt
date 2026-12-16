"""Filters that see every event in the application.

One filter sits on the application and hands each event only to the
filters that asked for its type: every Python filter on the application
costs a crossing from C++ for each of the dozens of events a mouse move
makes, whatever it then does with the event.
"""

from __future__ import annotations

from typing import Any, ClassVar

from .qt import QtCore, QtWidgets


class ApplicationEventFilter(QtCore.QObject):
    """Application-wide filter; subclasses define eventFilter and EVENTS.

    It sees only events whose type is in EVENTS.
    """

    EVENTS: ClassVar[tuple[Any, ...]] = ()

    def install(self) -> None:
        _DISPATCHER.add(self)

    def remove(self) -> None:
        _DISPATCHER.discard(self)


class _Dispatcher(QtCore.QObject):
    """The one application filter, in front of every ApplicationEventFilter.

    Filters added later see an event first, as Qt orders them.
    """

    def __init__(self) -> None:
        super().__init__()
        self._filters: list[ApplicationEventFilter] = []
        self._by_type: dict[Any, list[ApplicationEventFilter]] = {}

    def add(self, member: ApplicationEventFilter) -> None:
        if member in self._filters:
            return
        self._filters.insert(0, member)
        self._index()

    def discard(self, member: ApplicationEventFilter) -> None:
        if member in self._filters:
            self._filters.remove(member)
            self._index()

    def _index(self) -> None:
        self._by_type = {}
        for member in self._filters:
            for kind in member.EVENTS:
                self._by_type.setdefault(kind, []).append(member)
        app = QtWidgets.QApplication.instance()
        if app is None:
            return
        app.removeEventFilter(self)
        if self._filters:
            app.installEventFilter(self)

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802
        members = self._by_type.get(event.type())
        if not members:
            return False
        # A member may remove itself, or install another, while it runs.
        return any(member.eventFilter(watched, event)
                   for member in tuple(members))


_DISPATCHER = _Dispatcher()
