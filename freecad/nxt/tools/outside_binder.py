"""Geometry from outside the active Body, for a feature, through a binder.

With a Body active, Pad, Pocket and the other profile features refuse a
face, edge or sketch from outside it. Started with one selected, each
outside object is first bound into the Body by a SubShapeBinder, the
binder selected in its place, and FreeCAD's own command then runs on it.
Shift starts the command on the selection as it is. A binder no feature
took up, the command cancelled, is taken out again.

Master-sketch modelling picks the same regions of one sketch (its
InternalFaceN, with MakeInternals) for feature after feature: a binder
the Body already has for exactly that geometry is picked again rather
than a second made.

FreeCAD runs a command on its action's `triggered`, before any slot Nxt
could add, so the selection is changed as the click, key or shortcut that
triggers it arrives; Nxt's own buttons call `before` themselves.
"""

from __future__ import annotations

import contextlib
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..app.i18n import translate
from ..core.events import ApplicationEventFilter
from ..core.qt import QtCore, QtGui, QtWidgets
from ..core.transaction import transaction

#: The features that take their profile from the selection.
COMMANDS = frozenset({
    "PartDesign_Pad", "PartDesign_Pocket", "PartDesign_Revolution",
    "PartDesign_Groove", "PartDesign_AdditiveHelix",
    "PartDesign_SubtractiveHelix", "PartDesign_AdditivePipe",
    "PartDesign_SubtractivePipe", "PartDesign_AdditiveLoft",
    "PartDesign_SubtractiveLoft",
})
BINDER = "PartDesign::SubShapeBinder"
ACTIVE_BODY = "pdbody"
#: How often a binder's task is looked at, to know when it has closed.
WATCH_MS = 250
_Event = QtCore.QEvent.Type
_Key = QtCore.Qt.Key
MENU_KEYS = frozenset({_Key.Key_Return, _Key.Key_Enter})

#: The binder in use, while Nxt runs.
_instance: OutsideBinder | None = None


def before(command: str) -> None:
    """Bind the outside selection, if `command` is about to take it."""
    if _instance is not None and command in COMMANDS:
        _instance.prepare()


def _active_body() -> Any:
    view = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
    if view is None or not hasattr(view, "getActiveObject"):
        return None
    return view.getActiveObject(ACTIVE_BODY)


def _bindable(body: Any, obj: Any) -> bool:
    """Whether `obj` lies outside the Body and has a shape to bind."""
    origin = getattr(body, "Origin", None)
    if obj is None or obj == body or body.hasObject(obj, True) or (
            origin is not None and obj in origin.OriginFeatures):
        return False
    shape = getattr(obj, "Shape", None)
    return shape is not None and not shape.isNull()


def _plain(sub: str) -> str:
    """A sub-element path without its toponaming segment.

    ";#c:1;;:Hb8f:1,F.InternalFace1" is "InternalFace1": FreeCAD stores a
    binder's support so.
    """
    return ".".join(p for p in sub.split(".") if not p.startswith(";"))


def _existing(body: Any, top: Any, subs: list[str]) -> Any:
    """The Body's binder of exactly `subs` of `top`, or None."""
    wanted = sorted(_plain(s) for s in subs)
    for obj in body.Group:
        if obj.isDerivedFrom(BINDER) and len(obj.Support) == 1:
            owner, held = obj.Support[0]
            if owner == top and sorted(_plain(s) for s in held) == wanted:
                return obj
    return None


def _holds(container: Any, body: Any) -> bool:
    has = getattr(container, "hasObject", None)
    return container != body and has is not None and bool(has(body, True))


def _rooted(body: Any, top: Any, sub: str) -> tuple[Any, str]:
    """`top` and `sub`, started below any container that holds the Body.

    A binder may not point up at a Part its Body is in: FreeCAD calls it
    a cyclic reference. Such a container moves the Body and the geometry
    alike, so leaving it out of the path places nothing differently.
    """
    path = sub.split(".")
    while len(path) > 1 and not path[0].startswith(";") \
            and _holds(top, body):
        child = top.getSubObject(path[0] + ".", 1)
        if child is None:
            break
        top, path = child, path[1:]
    return top, ".".join(path)


def _picked() -> list[tuple[Any, str]]:
    """(top object, sub-element path) of each picked thing, in order."""
    return [(pick.Object, sub)
            for pick in Gui.Selection.getSelectionEx("", 0)
            for sub in (pick.SubElementNames or ("",))]


class OutsideBinder(ApplicationEventFilter):
    """Binds outside geometry as a profile feature is started."""

    EVENTS = (_Event.MouseButtonRelease, _Event.KeyPress, _Event.Shortcut)

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._watched: list[tuple[str, list[str], str, int]] = []
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(WATCH_MS)
        self._timer.timeout.connect(self._check)

    def install(self) -> None:
        global _instance
        super().install()
        _instance = self

    def remove(self) -> None:
        global _instance
        super().remove()
        self._timer.stop()
        if _instance is self:
            _instance = None

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802
        kind = event.type()
        if kind not in (_Event.MouseButtonRelease, _Event.KeyPress,
                        _Event.Shortcut):
            return False
        action = self._triggered(watched, event, kind)
        if action is not None and action.isEnabled() \
                and action.objectName() in COMMANDS:
            self.prepare()
        return False

    @staticmethod
    def _triggered(watched: Any, event: Any, kind: Any) -> Any:
        """The action this event is about to trigger, or None."""
        if kind == _Event.Shortcut:
            return watched if isinstance(watched, QtGui.QAction) else None
        if kind == _Event.KeyPress:
            return watched.activeAction() if isinstance(
                watched, QtWidgets.QMenu) and event.key() in MENU_KEYS \
                else None
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return None
        at = event.position().toPoint()
        if isinstance(watched, QtWidgets.QToolButton):
            return watched.defaultAction() \
                if watched.rect().contains(at) else None
        if isinstance(watched, QtWidgets.QMenu):
            return watched.actionAt(at)
        return None

    def prepare(self) -> None:
        """The outside picks bound into the active Body and picked instead."""
        shift = QtCore.Qt.KeyboardModifier.ShiftModifier
        if QtWidgets.QApplication.queryKeyboardModifiers() & shift:
            return
        body = _active_body()
        if body is None:
            return
        picked = _picked()
        rooted = [_rooted(body, top, sub) for top, sub in picked]
        outside = [(top, sub) for top, sub in rooted
                   if not _holds(top, body) and _bindable(
                       body, top.getSubObject(sub, 1) if sub else top)]
        if not outside:
            return
        # One binder per object, holding all that was picked of it.
        held: dict[str, tuple[Any, list[str]]] = {}
        for top, sub in outside:
            held.setdefault(top.Name, (top, []))[1].extend(
                [sub] if sub else [])
        doc = body.Document
        name = translate("Nxt", "Bind outside geometry")
        binders = {key: _existing(body, top, subs)
                   for key, (top, subs) in held.items()}
        made = [key for key, binder in binders.items() if binder is None]
        if made:
            try:
                with transaction(doc, name):
                    for key in made:
                        top, subs = held[key]
                        binders[key] = body.newObject(BINDER, "Binder")
                        binders[key].Support = [(top, tuple(subs))]
                doc.recompute()
            except Exception as exc:  # noqa: BLE001 - FreeCAD refuses then
                App.Console.PrintWarning(
                    "Nxt: could not bind the outside geometry: %s\n" % exc)
                return
        Gui.Selection.clearSelection()
        done: set[str] = set()
        for (top, sub), (owner, element) in zip(picked, rooted):
            binder = binders.get(owner.Name) \
                if (owner, element) in outside else None
            if binder is None:
                Gui.Selection.addSelection(doc.Name, top.Name, sub)
            elif binder.Name not in done:
                done.add(binder.Name)
                Gui.Selection.addSelection(doc.Name, binder.Name)
        if made:
            self._watched.append((doc.Name, [binders[k].Name for k in made],
                                  name, doc.UndoCount))
            self._timer.start()

    def _check(self) -> None:
        """Once the task closes, take out any binder no feature took up."""
        if Gui.Control.activeDialog():
            return
        self._timer.stop()
        watched, self._watched = self._watched, []
        for doc_name, names, name, undo_count in watched:
            with contextlib.suppress(Exception):    # the document closed
                self._tidy(App.getDocument(doc_name), names, name,
                           undo_count)

    @staticmethod
    def _tidy(doc: Any, names: list[str], name: str, undo_count: int) -> None:
        binders = [b for b in (doc.getObject(n) for n in names)
                   if b is not None]
        unused = [b for b in binders
                  if not any(o != b.getParentGeoFeatureGroup()
                             for o in b.InList)]
        if not unused:
            return
        # Nothing done since: the binding's own undo step goes, whole.
        if len(unused) == len(binders) and doc.UndoCount == undo_count \
                and doc.UndoNames and doc.UndoNames[0] == name:
            doc.undo()
            return
        with transaction(doc, name):
            for binder in unused:
                doc.removeObject(binder.Name)
