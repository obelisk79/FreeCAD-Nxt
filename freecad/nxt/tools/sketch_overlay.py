"""Sketcher's constraint drawings replaced by Nxt's, drawn in QML.

While a sketch is edited, every constraint drawing of Sketcher's is
switched off in its scene: the constraint group's per-child `enable`,
the switchboard Sketcher's own visibility filter drives, so nothing is
written to the sketch (Sketcher's filter would store `isVisible` in the
file). A see-through QQuickWidget over the 3D view draws instead:

- every dimension Sketcher would show (sketch_dimensions), its label a
  pill; those of the element under the pointer or selected stand out
  and the rest fade;
- the relations of that element as glyph pills (sketch_relations).

A constraint hidden by Sketcher's own filter stays hidden here too. The
overlay never takes the mouse: presses reach the 3D view unless the QML
says a pill is under them (`pressAt`, `doubleAt`, `dimensionAt`). A
dimension's label is dragged to a new place: previewed while moving,
written to the sketch on release as one undo step.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterable
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..app.i18n import QT_TRANSLATE_NOOP, translate
from ..core import fc, log, settings, view3d, widgets
from ..core.qt import QtCore, QtGui, QtWidgets
from ..core.transaction import transaction
from . import (
    pill_placement,
    sketch_dimensions,
    sketch_display,
    sketch_relations,
)
from .sketch_section import edited_sketch_view

SOURCE = "Nxt/Sketch/RelationOverlay.qml"
#: Sketcher's name for the switchboard holding one child per constraint.
CONSTRAINT_GROUP = "ConstraintGroup"
#: What the chip cycles through: relation pills for every element, for
#: the selected ones, or none. A saved value not here reads as the first.
MODES = ("always", "contextual", "off")
#: Saved modes since renamed.
RENAMED_MODES = {"selected": "contextual"}
#: In contextual mode, how long an element's relation glyphs stay after
#: the pointer leaves it, then how long they take to fade: time to reach
#: one and click it.
STAY_S = 0.4
LINGER_S = 0.3
#: How often a fading glyph is redrawn, in ms.
FADE_STEP_MS = 50
#: The sketch properties whose change moves or changes the drawing.
WATCHED = frozenset({"Geometry", "Constraints", "Placement"})
#: Sketcher's command that opens a dimension's value for editing.
EDIT_VALUE = "Sketcher_ChangeDimensionConstraint"
#: How far out from its element a relation mark's centre sits, in mark
#: heights.
PILL_GAP = 0.8
#: A relation mark's height, in font sizes (it draws no pill around it).
MARK_HEIGHT = 1.3
#: Extension lines stop this short of the geometry and run this far
#: past the dimension line, in pixels.
EXTENSION_GAP_PX = 4.0
EXTENSION_OVERRUN_PX = 6.0
#: A glyph's or a digit's width in a pill, as a share of the font size:
#: enough to size pills for placement before QML lays them out.
CHAR_WIDTH = 0.62
#: The least span, in pixels, a direction is measured across on screen,
#: and how many times the span is widened to reach it.
WAY_SPAN_PX = 100.0
WAY_ATTEMPTS = 4
#: How often Sketcher's constraint drawings are switched off again, in ms.
KEEP_HIDDEN_MS = 50
#: The undo step a dragged dimension label makes.
MOVE_LABEL = QT_TRANSLATE_NOOP("Nxt", "Move dimension")
#: A dimension's look: plain, of the focused element, faded, selected.
#: Focused is on selected geometry, hovered on the geometry under the
#: pointer; the selection's stays whatever the pointer is over.
PLAIN, FOCUSED, FADED, SELECTED, HOVERED = range(5)


def constraint_group(root: Any) -> Any:
    """Sketcher's switchboard of constraint drawings under `root`, or None.

    Looked up for each use and never kept: a handle held past the edit
    keeps Sketcher's node alive after Sketcher let go of it, and writing
    to it then, or freeing it from Python, crashes FreeCAD.
    """
    from pivy import coin
    search = coin.SoSearchAction()
    search.setSearchingAll(True)
    search.setName(coin.SbName(CONSTRAINT_GROUP))
    search.apply(root)
    path = search.getPath()
    node = path.getTail() if path is not None else None
    return node if hasattr(node, "enable") else None


def _scene() -> Any:
    """The active 3D view's scene, where Sketcher hangs its edit nodes.

    Not under the sketch's view provider: its RootNode doesn't hold them.
    """
    return fc.active_view().getSceneGraph()


def set_drawn(root: Any, drawn: Any) -> bool:
    """Switch Sketcher's constraint drawings on or off, one per child.

    `drawn(index)` says which; False when the drawings aren't there.
    """
    group = constraint_group(root)
    if group is None:
        return False
    wanted = [bool(drawn(i)) for i in range(group.getNumChildren())]
    field = group.enable
    # One read of the whole field: item by item costs a call into Coin
    # for each constraint, and this runs on every frame drawn.
    now = [bool(v) for v in field.getValues(0)] if field.getNum() else []
    if now != wanted:
        field.setValues(wanted)
    return True


def pill_scale() -> float:
    """How much larger than a chip the overlay draws pills and values."""
    return float(settings.get("SketchPillScale"))


def sketcher_shows(sketch: Any, index: int) -> bool:
    """Whether Sketcher would draw constraint `index`: its own filter."""
    try:
        return bool(sketch.getVisibility(index)) \
            and not bool(sketch.getVirtualSpace(index))
    except Exception:  # noqa: BLE001 - a FreeCAD without these
        return True


#: The parts of a pill or dimension entry that follow the camera (and a
#: pill's fade). They go to QML on their own, so moving the view only
#: moves what is drawn and never rebuilds it.
PLACE_KEYS = ("x", "y", "lines", "arrows", "paths", "opacity")


def _split(entries: list[dict[str, Any]]
           ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Entries as (what they are, where they are drawn)."""
    kinds = [{k: v for k, v in e.items() if k not in PLACE_KEYS}
             for e in entries]
    places = [{k: e[k] for k in PLACE_KEYS if k in e} for e in entries]
    return kinds, places


class RelationBridge(QtCore.QObject):
    """What the overlay's QML reads, and what it may ask."""

    changed = QtCore.Signal()
    #: Only the places changed: the view moved, or a pill faded.
    moved = QtCore.Signal()

    def __init__(self, owner: SketchOverlay) -> None:
        super().__init__(owner)
        self._owner = owner
        self._pills: list[dict[str, Any]] = []
        self._dims: list[dict[str, Any]] = []
        self._pill_places: list[dict[str, Any]] = []
        self._dim_places: list[dict[str, Any]] = []
        self._mode = str(settings.get("SketchRelations"))
        self._mode = RENAMED_MODES.get(self._mode, self._mode)
        if self._mode not in MODES:
            self._mode = MODES[0]
        self._nxt_style = bool(settings.get("SketchNxtStyle"))

    @QtCore.Property(list, notify=changed)
    def pills(self) -> list[dict[str, Any]]:
        return self._pills

    @QtCore.Property(list, notify=changed)
    def dims(self) -> list[dict[str, Any]]:
        return self._dims

    @QtCore.Property(list, notify=moved)
    def pillPlaces(self) -> list[dict[str, Any]]:  # noqa: N802 - QML API
        """Each pill's x, y, opacity and tied geometry, in pixels."""
        return self._pill_places

    @QtCore.Property(list, notify=moved)
    def dimPlaces(self) -> list[dict[str, Any]]:  # noqa: N802 - QML API
        """Each dimension's label x, y, lines and arrows, in pixels."""
        return self._dim_places

    @QtCore.Property(str, notify=changed)
    def mode(self) -> str:
        return self._mode

    @QtCore.Property(bool, notify=changed)
    def nxtStyle(self) -> bool:  # noqa: N802 - QML API
        """Whether Nxt draws the constraints; Sketcher does otherwise."""
        return self._nxt_style

    @QtCore.Slot()
    def toggleStyle(self) -> None:  # noqa: N802 - QML API
        self._nxt_style = not self._nxt_style
        settings.put("SketchNxtStyle", self._nxt_style)
        self.changed.emit()
        self._owner.style_changed()

    @QtCore.Property(float, notify=changed)
    def scale(self) -> float:
        return pill_scale()

    def drawn_pills(self) -> list[dict[str, Any]]:
        """The relation pills on screen, for Python to read."""
        return self._pills

    def show(self, pills: list[dict[str, Any]],
             dims: list[dict[str, Any]]) -> None:
        pill_kinds, pill_places = _split(pills)
        dim_kinds, dim_places = _split(dims)
        rebuilt = (pill_kinds, dim_kinds) != (self._pills, self._dims)
        if not rebuilt and (pill_places, dim_places) == (
                self._pill_places, self._dim_places):
            return
        self._pill_places, self._dim_places = pill_places, dim_places
        if rebuilt:
            self._pills, self._dims = pill_kinds, dim_kinds
            self.changed.emit()
        self.moved.emit()

    @QtCore.Slot()
    def cycleMode(self) -> None:  # noqa: N802 - QML API
        self._mode = MODES[(MODES.index(self._mode) + 1) % len(MODES)]
        settings.put("SketchRelations", self._mode)
        self.changed.emit()
        self._owner.refresh()

    @QtCore.Slot("QVariantList")
    def selectConstraints(self, indices: list[Any]) -> None:  # noqa: N802
        self._owner.select(int(index) for index in indices)

    @QtCore.Slot("QVariantList")
    def selectRelation(self, indices: list[Any]) -> None:  # noqa: N802
        """Select a relation's constraints only, so Delete removes them.

        The geometry they tie is shown by the overlay, not selected.
        """
        self._owner.select(int(index) for index in indices)

    @QtCore.Slot(int)
    def editValue(self, index: int) -> None:  # noqa: N802 - QML API
        self._owner.edit_value(index)


class _EditObserver:
    """Gui document signals: an edit starting or ending (only these two).

    A Gui observer with slotChangedObject breaks Python view providers.
    """

    def __init__(self, owner: SketchOverlay) -> None:
        self.owner = owner

    def slotInEdit(self, _view_provider: Any) -> None:  # noqa: N802
        self.owner.soon()

    def slotResetEdit(self, _view_provider: Any) -> None:  # noqa: N802
        self.owner.edit_closed()


class _SketchObserver:
    """App document signals: the edited sketch's geometry or constraints."""

    def __init__(self, owner: SketchOverlay) -> None:
        self.owner = owner

    def slotChangedObject(self, obj: Any, prop: str) -> None:  # noqa: N802
        if prop in WATCHED and obj is self.owner.sketch:
            self.owner.sketch_changed()


class _SelectionObserver:
    """Preselection and selection of the edited sketch's elements."""

    def __init__(self, owner: SketchOverlay) -> None:
        self.owner = owner

    def setPreselection(self, _doc: str, _obj: str,  # noqa: N802
                        sub: str) -> None:
        self.owner.hover(sub)

    def removePreselection(self, *_args: Any) -> None:  # noqa: N802
        self.owner.hover("")

    def addSelection(self, _doc: str, _obj: str,  # noqa: N802
                     sub: str, *_point: Any) -> None:
        self.owner.picked(sub, True)

    def removeSelection(self, _doc: str, _obj: str,  # noqa: N802
                        sub: str) -> None:
        self.owner.picked(sub, False)

    def setSelection(self, *_args: Any) -> None:  # noqa: N802
        self.owner.reread_selection()

    def clearSelection(self, *_args: Any) -> None:  # noqa: N802
        self.owner.reread_selection()


class SketchOverlay(QtCore.QObject):
    """Nxt's constraint drawing over the 3D view while a sketch is edited."""

    def __init__(self, theme: Any,
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self.bridge = RelationBridge(self)
        self.sketch: Any = None
        self._view: Any = None
        self._viewport: Any = None
        #: The edited sketch's view provider, while its edit is open.
        self._edit_view: Any = None
        self._muted = sketch_display.MutedModel()
        self._camera_sensor: Any = None
        self._relations: list[sketch_relations.Relation] = []
        self._dimensions: list[sketch_dimensions.Dimension] = []
        self._outline: dict[int, list[sketch_relations.Point]] = {}
        #: The last pills worked out, and what they were worked out from:
        #: they live in sketch space, so a camera move reuses them.
        self._pill_cache: tuple[Any, list[sketch_relations.Pill]] = (
            None, [])
        self._hovered = ""
        #: Selection names inside the sketch, kept from the observer's
        #: calls: reading the selection back during an edit can miss.
        self._selected: set[str] = set()
        self._dragging = False
        self._taken = False
        self._editing = -1
        #: The dimension whose label a press is on, and where it began.
        self._grab: tuple[int, QtCore.QPointF] | None = None
        #: While its label is dragged: (index, distance, position).
        self._moving: tuple[int, float, float | None] | None = None
        self._observers: tuple[Any, Any, Any] | None = None
        self._hover_timer = self._timer(self._check_hover)
        #: Element -> when its relation glyphs stop lingering (monotonic).
        self._linger: dict[int, float] = {}
        #: The element whose glyph the pointer is on, held fully shown.
        self._held: int | None = None
        self._fade_timer = QtCore.QTimer(self)
        self._fade_timer.setInterval(FADE_STEP_MS)
        self._fade_timer.timeout.connect(self._fade_step)
        #: Sketcher redraws its constraints after many changes: switch
        #: them off again this often.
        self._keep_timer = QtCore.QTimer(self)
        self._keep_timer.setInterval(KEEP_HIDDEN_MS)
        self._keep_timer.timeout.connect(self._keep_hidden)
        self._sync_timer = self._timer(self._sync)
        self._reread_timer = self._timer(self._reread)
        self._labels_timer = self._timer(self._reread_labels)
        self._draw_timer = self._timer(self._draw)
        self._edit_timer = self._timer(self._open_value)

    def _timer(self, slot: Any) -> QtCore.QTimer:
        timer = QtCore.QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(0)
        timer.timeout.connect(slot)
        return timer

    def install(self) -> None:
        edits, sketch, picks = (_EditObserver(self), _SketchObserver(self),
                                _SelectionObserver(self))
        Gui.addDocumentObserver(edits)
        App.addDocumentObserver(sketch)
        Gui.Selection.addObserver(picks)
        self._observers = (edits, sketch, picks)
        self._sync()

    def remove(self) -> None:
        for timer in (self._sync_timer, self._reread_timer,
                      self._labels_timer,
                      self._draw_timer, self._edit_timer,
                      self._hover_timer, self._keep_timer,
                      self._fade_timer):
            timer.stop()
        if self._observers is not None:
            edits, sketch, picks = self._observers
            with contextlib.suppress(Exception):
                Gui.removeDocumentObserver(edits)
            with contextlib.suppress(Exception):
                App.removeDocumentObserver(sketch)
            with contextlib.suppress(Exception):
                Gui.Selection.removeObserver(picks)
            self._observers = None
        self._end()

    # -- signals from FreeCAD, each answered on a later turn --

    def soon(self) -> None:
        self._sync_timer.start()

    def edit_closed(self) -> None:
        """The edit ended: drop every hold on its scene before anything runs.

        Sketcher has torn its edit nodes down; nothing may touch them.
        """
        self._edit_view = None
        self._keep_timer.stop()
        self._detach_camera()
        self._sync_timer.start()

    def sketch_changed(self) -> None:
        self._reread_timer.start()

    def hover(self, sub: str) -> None:
        if sub != self._hovered:
            self._let_go(self._hovered_element())
            self._hovered = sub
            self._draw_timer.start()

    def _hovered_element(self) -> int | None:
        if not self._hovered or self.sketch is None:
            return None
        return sketch_relations.element_of(self.sketch, self._hovered)

    def _let_go(self, geo: int | None) -> None:
        """Start an element's glyphs fading, once the pointer has left it."""
        if geo is None or self.bridge.mode != "contextual":
            return
        self._linger[geo] = time.monotonic() + STAY_S + LINGER_S
        self._fade_timer.start()

    def _fade_step(self) -> None:
        now = time.monotonic()
        self._linger = {geo: end for geo, end in self._linger.items()
                        if end > now}
        if not self._linger:
            self._fade_timer.stop()
        self._draw_timer.start()

    def _hold(self, geo: int | None) -> None:
        """The pointer reached a glyph of `geo`, or left the one it was on."""
        if geo == self._held:
            return
        self._let_go(self._held)
        self._held = geo
        self._draw_timer.start()

    def refresh(self) -> None:
        self._draw_timer.start()

    def picked(self, sub: str, on: bool) -> None:
        name = sketch_relations.element_name(sub)
        if name:
            (self._selected.add if on else self._selected.discard)(name)
        self._draw_timer.start()

    def reread_selection(self) -> None:
        self._selected = set()
        with contextlib.suppress(Exception):
            for picked in Gui.Selection.getSelectionEx("", 0):
                self._selected.update(sketch_relations.element_name(name)
                                      for name in picked.SubElementNames)
        self._draw_timer.start()

    def _check_hover(self) -> None:
        """Read the preselection again: its removal isn't always signalled.

        Sketcher can move the preselection off an edge without the
        observers hearing it, which left that edge's pills showing.
        """
        sub = ""
        with contextlib.suppress(Exception):
            picked = Gui.Selection.getPreselection()
            names = list(picked.SubElementNames) if picked else []
            sub = names[0] if names else ""
        self.hover(sub)

    # -- the edit --

    def _sync(self) -> None:
        try:
            view_provider = (edited_sketch_view()
                             if settings.get("SketchRelationOverlay")
                             else None)
            sketch = view_provider.Object if view_provider else None
            if sketch is not self.sketch:
                self._end()
                if sketch is not None:
                    self._begin(sketch)
        except Exception:  # noqa: BLE001 - called from a timer
            log.error("could not set up the sketch constraint overlay")
            self._end()

    def _begin(self, sketch: Any) -> None:
        from pivy import coin

        from ..ui import quick_host
        viewport = view3d.active_viewport()
        view = fc.active_view()
        if viewport is None:
            return
        edit_view = edited_sketch_view()
        if edit_view is None or (self.bridge.nxtStyle and not set_drawn(
                _scene(), lambda _i: False)):
            # Drawing ours over Sketcher's would show every one twice.
            App.Console.PrintWarning(
                "Nxt: Sketcher's constraint drawings not found; the "
                "constraint overlay is off for this sketch.\n")
            return
        self.sketch, self._viewport = sketch, viewport
        self.reread_selection()
        self._edit_view = edit_view
        self._keep_timer.start()
        self._read_sketch()
        self._view = quick_host.make_view(
            viewport, SOURCE, {"theme": self._theme,
                               "relations": self.bridge})
        self._view.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        # Needed to see the 3D view through it (without, the view is
        # black); lowered, it still composites under Nxt's other stacked
        # views in the 3D view (the sketch pill and its settings).
        self._view.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_AlwaysStackOnTop, True)
        self._view.setClearColor(QtGui.QColor(0, 0, 0, 0))
        self._view.setGeometry(viewport.rect())
        self._view.show()
        self._view.lower()
        viewport.installEventFilter(self)
        self._camera_sensor = coin.SoNodeSensor(
            lambda *_args: self._draw_timer.start(), None)
        self._camera_sensor.attach(view.getCameraNode())
        self._draw()

    def _detach_camera(self) -> None:
        if self._camera_sensor is not None:
            with contextlib.suppress(Exception):
                self._camera_sensor.detach()
            self._camera_sensor = None

    def style_changed(self) -> None:
        """Hand the drawing to Sketcher, or take it back."""
        if self._edit_view is None:
            return
        if self.bridge.nxtStyle:
            self._keep_hidden()
        else:
            sketch = self.sketch
            with contextlib.suppress(Exception):
                set_drawn(_scene(), lambda i: sketcher_shows(sketch, i))
        self._draw_timer.start()

    def _sync_display(self) -> None:
        """Follow the sketch pill's display settings."""
        if settings.get("SketchModelMuted"):
            self._muted.apply(self.sketch.Document, self.sketch,
                              sketch_display.model_lightness())
        else:
            self._muted.release()
        if self.bridge.nxtStyle:
            sketch_display.use_marker_size(
                int(settings.get("SketchPointSize")))
        else:
            sketch_display.restore_marker_size()

    def _keep_hidden(self) -> None:
        if self._edit_view is None:
            return
        if edited_sketch_view() is not self._edit_view:
            self.edit_closed()
            return
        try:
            self._sync_display()
        except Exception:  # noqa: BLE001 - called from timers and paints
            log.error("could not follow the sketch display settings")
        if not self.bridge.nxtStyle:
            return
        try:
            set_drawn(_scene(), lambda _i: False)
        except Exception:  # noqa: BLE001 - called from a timer
            log.error("could not keep Sketcher's constraints hidden")

    def _end(self) -> None:
        self._keep_timer.stop()
        self._detach_camera()
        with contextlib.suppress(Exception):
            self._muted.release()
        with contextlib.suppress(Exception):
            sketch_display.restore_marker_size()
        if self._edit_view is not None and self.bridge.nxtStyle \
                and edited_sketch_view() is self._edit_view:
            # Still editing, the overlay turned off: Sketcher's back.
            sketch = self.sketch
            with contextlib.suppress(Exception):
                set_drawn(_scene(), lambda i: sketcher_shows(sketch, i))
        self._edit_view = None
        if widgets.alive(self._viewport):
            self._viewport.removeEventFilter(self)
        if widgets.alive(self._view):
            self._view.hide()
            self._view.deleteLater()
        self._view = self._viewport = self.sketch = None
        self._relations, self._dimensions, self._outline = [], [], {}
        self._hovered, self._dragging, self._taken = "", False, False
        self._linger, self._held = {}, None
        self._selected = set()
        self._grab = self._moving = None
        self.bridge.show([], [])

    def _read_sketch(self) -> None:
        self._relations = sketch_relations.relations(self.sketch)
        self._dimensions = sketch_dimensions.dimensions(self.sketch)
        self._outline = sketch_relations.outline(self.sketch)

    def _gone(self) -> bool:
        """Whether there is no sketch to read: none, or one deleted.

        Closing a document mid-edit deletes the sketch before the edit's
        end reaches us; a read queued meanwhile finds it gone.
        """
        if self.sketch is None:
            return True
        try:
            self.sketch.Name
        except (ReferenceError, RuntimeError):
            self._sync_timer.start()       # the edit's end, on its turn
            return True
        return False

    def _reread(self) -> None:
        if self._gone():
            return
        try:
            self._read_sketch()
            self._keep_hidden()
        except Exception:  # noqa: BLE001 - called from a timer
            log.error("could not read the sketch's constraints")
        self._draw()

    def _reread_labels(self) -> None:
        """Only the dimensions: what a tool moving a label changes."""
        if self._gone():
            return
        try:
            self._dimensions = sketch_dimensions.dimensions(self.sketch)
        except Exception:  # noqa: BLE001 - called from a timer
            log.error("could not read the sketch's dimensions")
            return
        self._draw()

    # -- drawing --

    def _elements(self, names: Iterable[str]) -> set[int]:
        found = set()
        for name in names:
            geo = sketch_relations.element_of(self.sketch, name)
            if geo is not None:
                found.add(geo)
        return found

    def _picked(self) -> tuple[set[int], set[int], set[int]]:
        """(selected elements, hovered elements, selected constraints)."""
        constraints = {int(name[10:]) - 1 for name in self._selected
                       if name.startswith("Constraint")
                       and name[10:].isdigit()}
        hovered = self._elements([self._hovered] if self._hovered else [])
        return self._elements(self._selected), hovered, constraints

    def _draw(self) -> None:
        if self._gone() or not widgets.alive(self._view):
            return
        try:
            if self._dragging or not self.bridge.nxtStyle:
                self.bridge.show([], [])
                return
            selected, _hovered, chosen = self._picked()
            # Trial: only the selection highlights, the pointer doesn't.
            hovered: set[int] = set()
            live = selected | {geo for geo in (self._hovered_element(),
                                               self._held)
                               if geo is not None}
            now = time.monotonic()
            fading = {geo: min(1.0, (end - now) / LINGER_S)
                      for geo, end in self._linger.items()
                      if end > now and geo not in live}
            sketch = self.sketch

            def shown(index: int) -> bool:
                return sketcher_shows(sketch, index)

            relations = [r for r in self._relations if shown(r.index)]
            pills = self._pills(relations, live | set(fading), chosen)
            project = self._projector()
            dims = [self._placed_dim(self._laid(dim), project,
                                     (selected, hovered, chosen))
                    for dim in self._dimensions if shown(dim.index)]
            placed = self._placed_pills(pills, dims, project, selected,
                                        chosen)
            for pill, mark in zip(pills, placed):
                mark["opacity"] = (1.0 if mark["chosen"]
                                   else fading.get(pill.element, 1.0))
            self.bridge.show(placed, dims)
        except Exception:  # noqa: BLE001 - called from timers and Coin
            log.error("could not draw the sketch's constraints")

    def _pills(self, relations: list[sketch_relations.Relation],
               focus: set[int], chosen: set[int]
               ) -> list[sketch_relations.Pill]:
        """The relation pills to draw, in sketch space.

        Reused while nothing they depend on changed: working them out is
        the slowest part of a draw, and a camera move doesn't change them.
        """
        mode = self.bridge.mode
        if mode == "off":
            return []
        key = (id(self._relations), tuple(r.index for r in relations),
               mode, None if mode == "always" else frozenset(focus),
               frozenset(chosen))
        if self._pill_cache[0] == key:
            return self._pill_cache[1]
        pills = sketch_relations.pills(
            self.sketch, relations, None if mode == "always" else focus)
        # A selected relation stays shown, whatever the pointer does.
        shown_pills = {(p.indices, p.element) for p in pills}
        pills += [p for p in sketch_relations.pills(
            self.sketch, [r for r in relations if r.index in chosen],
            None) if (p.indices, p.element) not in shown_pills]
        self._pill_cache = (key, pills)
        return pills

    def _laid(self, dim: sketch_dimensions.Dimension
              ) -> sketch_dimensions.Dimension:
        """`dim`, or as it reads with its label where it is being dragged."""
        if self._moving is None or self._moving[0] != dim.index:
            return dim
        _index, distance, position = self._moving
        return sketch_dimensions.dimension(
            self.sketch, dim.index, sketch_dimensions.Moved(
                self.sketch.Constraints[dim.index], distance, position))

    def _on_sketch(self, point: QtCore.QPointF
                   ) -> sketch_relations.Point | None:
        """Where the pointer meets the sketch's plane, in sketch (x, y)."""
        view = fc.active_view()
        scale = self._viewport.devicePixelRatioF()
        # projectPointToLine counts device pixels up from the bottom.
        near, far = view.projectPointToLine(
            (int(point.x() * scale),
             int((self._viewport.height() - point.y()) * scale)))
        to_sketch = App.Placement(
            fc.editing_transform()).inverse()
        a, b = to_sketch.multVec(near), to_sketch.multVec(far)
        if abs(b.z - a.z) < 1e-12:
            return None
        t = -a.z / (b.z - a.z)
        return a.x + t * (b.x - a.x), a.y + t * (b.y - a.y)

    def _drag_label(self, point: QtCore.QPointF) -> None:
        if self._grab is None:
            return
        index = self._grab[0]
        to = self._on_sketch(point)
        dropped = (sketch_dimensions.dropped_label(
            self.sketch, self.sketch.Constraints[index], to)
            if to is not None else None)
        if dropped is not None:
            self._moving = (index, *dropped)
            self._draw_timer.start()

    def _drop_label(self) -> None:
        """Write the dragged label's place to the sketch: one undo step."""
        moving, self._moving = self._moving, None
        if moving is None or self.sketch is None:
            return
        index, distance, position = moving
        try:
            with transaction(self.sketch.Document,
                             translate("Nxt", MOVE_LABEL)):
                self.sketch.setLabelDistance(index, distance)
                if position is not None:
                    self.sketch.setLabelPosition(index, position)
        except Exception:  # noqa: BLE001 - FreeCAD refused the label
            log.error("could not move the dimension")
        self._reread_timer.start()

    def _projector(self) -> Any:
        """Sketch (x, y) to the overlay's pixels.

        The sketch plane maps to the screen by one 3 x 3 homography: the
        edit placement times the camera's view volume, worked out once
        per draw. Each point is then a few multiplications, not a call
        into FreeCAD, and keeps its fraction of a pixel.
        """
        view = fc.active_view()
        scale = self._viewport.devicePixelRatioF()
        height = self._viewport.height()
        try:
            rows = self._homography(view)
        except Exception:  # noqa: BLE001 - a FreeCAD or pivy without these
            return self._point_by_point(view, scale, height)
        (ax, bx, cx), (ay, by, cy), (aw, bw, cw) = rows
        width, view_height = self._view_size(view)
        half_w, half_h = width / 2, view_height / 2

        def on_screen(point: sketch_relations.Point
                      ) -> tuple[float, float]:
            x, y = point
            w = aw * x + bw * y + cw
            # Normalised device coordinates, y up, to overlay pixels.
            px = ((ax * x + bx * y + cx) / w + 1) * half_w
            py = ((ay * x + by * y + cy) / w + 1) * half_h
            return px / scale, height - py / scale

        return on_screen

    @staticmethod
    def _view_size(view: Any) -> tuple[float, float]:
        """The 3D view's size in device pixels."""
        region = view.getViewer().getSoRenderManager().getViewportRegion()
        width, height = region.getViewportSizePixels().getValue()
        return float(width), float(height)

    @classmethod
    def _homography(cls, view: Any) -> list[tuple[float, float, float]]:
        """Rows giving clip x, y and w from sketch (x, y, 1)."""
        width, height = cls._view_size(view)
        camera = view.getCameraNode()
        # Coin's matrices take row vectors: clip = world * M.
        volume = camera.getViewVolume(width / height).getMatrix().getValue()
        edit = App.Placement(fc.editing_transform()).toMatrix()
        # World = edit * (x, y, 0, 1), as columns: x, y and the offset.
        world = [(edit.A11, edit.A12, edit.A14),
                 (edit.A21, edit.A22, edit.A24),
                 (edit.A31, edit.A32, edit.A34)]

        def cell(j: int, k: int) -> float:
            return float(
                sum(world[i][k] * volume[i][j] for i in range(3))
                + (volume[3][j] if k == 2 else 0.0))

        return [(cell(j, 0), cell(j, 1), cell(j, 2)) for j in (0, 1, 3)]

    @staticmethod
    def _point_by_point(view: Any, scale: float, height: float) -> Any:
        """The projection asked of FreeCAD one point at a time."""
        to_world = App.Placement(fc.editing_transform())

        def on_screen(point: sketch_relations.Point
                      ) -> tuple[float, float]:
            # getPointOnViewport counts device pixels up from the bottom.
            px, py = view.getPointOnViewport(
                to_world.multVec(App.Vector(point[0], point[1], 0)))
            return px / scale, height - py / scale

        return on_screen

    @staticmethod
    def _way(project: Any, at: sketch_relations.Point,
             way: sketch_relations.Point) -> tuple[float, float]:
        """A sketch direction at `at`, on screen.

        Measured across at least WAY_SPAN_PX: getPointOnViewport rounds
        to whole pixels, so over one sketch unit (a pixel or two when
        zoomed out) the direction could be off by tens of degrees.
        """
        x, y = project(at)
        step = 1.0
        for _attempt in range(WAY_ATTEMPTS):
            ox, oy = project((at[0] + way[0] * step, at[1] + way[1] * step))
            span = abs(ox - x) + abs(oy - y)
            if span >= WAY_SPAN_PX:
                break
            step *= WAY_SPAN_PX / max(span, 1.0) * 2
        return sketch_relations.unit(ox - x, oy - y)

    def _pill_size(self, text: str) -> tuple[float, float]:
        """A pill's (width, height) in pixels, as the QML will draw it."""
        scale = pill_scale()
        height = float(self._theme.chipHeight) * scale
        font = float(self._theme.fontRow) * scale
        return len(text) * font * CHAR_WIDTH + height, height

    def _mark_size(self, text: str) -> tuple[float, float]:
        """A relation mark's (width, height) in pixels: its glyphs only."""
        font = float(self._theme.fontRow) * pill_scale()
        return len(text) * font * CHAR_WIDTH, font * MARK_HEIGHT

    def _placed_pills(self, pills: list[sketch_relations.Pill],
                      dims: list[dict[str, Any]], project: Any,
                      selected: set[int], chosen: set[int]
                      ) -> list[dict[str, Any]]:
        """The pills at the places that cover the least geometry."""
        geometry = pill_placement.Geometry(
            (*project(a), *project(b))
            for line in self._outline.values()
            for a, b in zip(line, line[1:]))
        taken = []
        for dim in dims:
            width, height = self._pill_size(dim["text"])
            taken.append(pill_placement.Box(dim["x"], dim["y"],
                                            width / 2, height / 2))
        sizes = [self._mark_size(pill.glyphs) for pill in pills]
        spots = []
        for pill, (_width, height) in zip(pills, sizes):
            gap = height * PILL_GAP
            candidates = []
            for at, out in pill.spots:
                x, y = project(at)
                dx, dy = self._way(project, at, out)
                candidates += [(x + dx * gap, y + dy * gap),
                               (x - dx * gap, y - dy * gap)]
            spots.append(candidates)
        centres = pill_placement.place(spots, sizes, geometry, taken)
        return [{"x": x, "y": y, "glyphs": pill.glyphs,
                 "element": pill.element,
                 "indices": list(pill.indices), "ties": list(pill.ties),
                 "paths": self._paths(pill.ties, project),
                 "selected": pill.element in selected
                 or bool(chosen.intersection(pill.indices)),
                 "chosen": bool(chosen.intersection(pill.indices))}
                for pill, (x, y) in zip(pills, centres)]

    def _paths(self, elements: Iterable[int], project: Any
               ) -> list[list[float]]:
        """Elements as flat x, y pixel lists, to draw one highlighted."""
        return [[value for point in self._outline[geo]
                 for value in project(point)]
                for geo in elements if geo in self._outline]

    @staticmethod
    def _trimmed(start: tuple[float, float], end: tuple[float, float]
                 ) -> tuple[float, ...]:
        """An extension line in pixels, trimmed off the geometry.

        It runs just past the dimension line; nothing when shorter than
        its gap.
        """
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = (dx * dx + dy * dy) ** 0.5
        if length <= EXTENSION_GAP_PX:
            return ()
        ux, uy = dx / length, dy / length
        return (start[0] + ux * EXTENSION_GAP_PX,
                start[1] + uy * EXTENSION_GAP_PX,
                end[0] + ux * EXTENSION_OVERRUN_PX,
                end[1] + uy * EXTENSION_OVERRUN_PX)

    def _placed_dim(self, dim: sketch_dimensions.Dimension, project: Any,
                    picked: tuple[set[int], set[int], set[int]]
                    ) -> dict[str, Any]:
        lines: list[float] = []
        for a, b in dim.lines:
            lines.extend((*project(a), *project(b)))
        for a, b in dim.extensions:
            lines.extend(self._trimmed(project(a), project(b)))
        arrows: list[float] = []
        for tip, way in dim.arrows:
            arrows.extend((*project(tip), *self._way(project, tip, way)))
        x, y = project(dim.label)
        selected, hovered, chosen = picked
        on = set(dim.elements)
        look = (SELECTED if dim.index in chosen
                else FOCUSED if selected & on
                else HOVERED if hovered & on
                else PLAIN)
        return {"index": dim.index, "text": dim.text, "x": x, "y": y,
                "lines": lines, "arrows": arrows, "look": look,
                "driving": dim.driving, "active": dim.active}

    # -- acting on a pill --

    def select(self, indices: Iterable[int]) -> None:
        """Select constraints, as a click on Sketcher's drawing does."""
        if self.sketch is None:
            return
        doc, name = self.sketch.Document.Name, self.sketch.Name
        Gui.Selection.clearSelection()
        for index in indices:
            Gui.Selection.addSelection(doc, name, "Constraint%d"
                                       % (index + 1))

    def edit_value(self, index: int) -> None:
        """Open a dimension's value, as a double-click on Sketcher's does.

        Deferred: Sketcher's dialog runs its own event loop.
        """
        self.select([index])
        self._editing = index
        self._edit_timer.start()

    def _open_value(self) -> None:
        if self.sketch is None or self._editing < 0:
            return
        self._editing = -1
        try:
            Gui.runCommand(EDIT_VALUE)
        except Exception:  # noqa: BLE001 - FreeCAD without the command
            log.error("could not open the dimension's value")

    # -- the mouse --

    def _ask(self, method: str, event: Any) -> Any:
        point = event.position()
        return self._ask_at(method, point.x(), point.y())

    def _ask_at(self, method: str, x: float, y: float) -> Any:
        root = self._view.rootObject() if widgets.alive(self._view) else None
        if root is None:
            return None
        return QtCore.QMetaObject.invokeMethod(
            root, method, QtCore.Qt.ConnectionType.DirectConnection,
            QtCore.Q_RETURN_ARG("QVariant"), QtCore.Q_ARG("QVariant", x),
            QtCore.Q_ARG("QVariant", y))

    def _glyph_element(self) -> int | None:
        """The element of the relation glyph under the pointer, if any."""
        root = self._view.rootObject() if widgets.alive(self._view) else None
        index = int(root.property("hoveredMark")) if root is not None else -1
        pills = self.bridge.drawn_pills()
        return int(pills[index]["element"]) if 0 <= index < len(pills) \
            else None

    def _tool_running(self) -> bool:
        """Whether a Sketcher tool (line, dimension ...) has the mouse.

        Every one sets its own bitmap cursor on the viewport; its clicks
        and hover belong to it, not to the overlay's pills.
        """
        shape = self._viewport.cursor().shape()
        return shape == QtCore.Qt.CursorShape.BitmapCursor

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802
        if watched is not self._viewport:
            return False
        try:
            return self._filter(event)
        except Exception:  # noqa: BLE001 - a Qt event handler
            log.error("sketch constraint overlay: event failed")
            return False

    def _filter(self, event: Any) -> bool:
        kind, types = event.type(), QtCore.QEvent.Type
        left = QtCore.Qt.MouseButton.LeftButton
        if kind == types.Paint:
            # Sketcher switches its drawings back on as it redraws (every
            # move while a dimension is placed): off again before this
            # frame renders, or they flash between ours.
            self._keep_hidden()
            return False
        if kind == types.Leave:
            self.hover("")
            self._ask_at("hoverAt", -1.0, -1.0)
        elif kind == types.MouseMove and not event.buttons():
            self._hover_timer.start()
            on_glyph = False
            if self._tool_running():
                self._ask_at("hoverAt", -1.0, -1.0)
                # A dimension being placed follows the pointer: Sketcher
                # moves its label in place (moveConstraint), with no
                # change signal, so read the labels again each move.
                self._labels_timer.start()
            else:
                on_glyph = bool(self._ask("hoverAt", event))
            self._hold(self._glyph_element() if on_glyph else None)
        if kind == types.Resize and widgets.alive(self._view):
            self._view.setGeometry(self._viewport.rect())
            self._draw_timer.start()
        elif kind in (types.MouseButtonPress, types.MouseButtonDblClick) \
                and self._tool_running():
            self._taken = False
            return False
        elif kind == types.MouseButtonDblClick and event.button() == left:
            self._grab = None
            self._taken = bool(self._ask("doubleAt", event))
            return self._taken
        elif kind == types.MouseButtonPress and event.button() == left:
            index = self._ask("dimensionAt", event)
            if index is not None and int(index) >= 0:
                self._grab = (int(index), event.position())
                self.select([int(index)])
                self._taken = True
            else:
                self._taken = bool(self._ask("pressAt", event))
            return self._taken
        elif kind == types.MouseMove and event.buttons() & left:
            if self._grab is not None:
                travel = (event.position() - self._grab[1]).manhattanLength()
                if self._moving is not None or travel >= \
                        QtWidgets.QApplication.startDragDistance():
                    self._viewport.setCursor(
                        QtCore.Qt.CursorShape.ClosedHandCursor)
                    self._drag_label(event.position())
                return True
            if self._taken:
                return True
            if not self._dragging:
                self._dragging = True
                self._draw_timer.start()
        elif kind == types.MouseButtonRelease and event.button() == left:
            if self._grab is not None:
                self._grab = None
                self._viewport.unsetCursor()
                self._drop_label()
            taken, self._taken = self._taken, False
            if self._dragging:
                self._dragging = False
                self._draw_timer.start()
            return taken
        return False
