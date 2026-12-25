"""Sketcher's constraint drawings replaced by Nxt's, drawn in QML.

While a sketch is edited, every constraint drawing of Sketcher's is
switched off in its scene: the constraint group's per-child `enable`,
the switchboard Sketcher's own visibility filter drives, so nothing is
written to the sketch (Sketcher's filter would store `isVisible` in the
file). Nxt draws instead, as Coin nodes on the sketch's plane: the
lines (dimension and extension lines, arrows, the geometry a relation
ties; sketch_lines) and the labels and glyphs, painted once into images
(sketch_labels). The camera moves them with the sketch in the same
frame, with no Python or Qt work; the full layout (pill placement, pixel
sizes) is worked out again once the camera rests. A see-through
QQuickWidget over the 3D view keeps the corner chips, and the labels as
invisible items placed at each layout, so its QML still answers which
label the pointer is on. Together they show:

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
    sketch_labels,
    sketch_lines,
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
#: How often the display settings are followed, the edit's end checked
#: and Sketcher's constraint drawings switched off again, in ms. Each
#: frame switches them off too (the paint hook), so this is a backstop.
KEEP_HIDDEN_MS = 250
#: How long the camera must rest before the drawing is laid out again
#: (pills placed clear of geometry, arrows and gaps sized in pixels), in
#: ms. While it moves, the last layout rides along on the sketch plane.
SETTLE_MS = 120
#: Arrow heads, as the QML overlay drew them: length in pill heights,
#: half width in lengths.
ARROW_LENGTH = 0.45
ARROW_WIDTH = 0.35
#: How much of a faded dimension's lines show.
FADED_OPACITY = 0.35
#: The width of the geometry a hovered or selected relation ties, in px.
TIE_WIDTH = 3.0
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
    to it then, or freeing it from Python, crashes FreeCAD. Remembering
    its child indices instead is no cheaper: pivy casts every child it
    hands back, about 50 µs each, more than the search.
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


def hide_drawn(root: Any) -> bool:
    """Switch every one of Sketcher's constraint drawings off.

    Runs before every frame: when all are off already, one search of
    the field for a True is all it costs. False when they aren't there.
    """
    group = constraint_group(root)
    if group is None:
        return False
    field, count = group.enable, group.getNumChildren()
    if field.getNum() != count or field.find(True) != -1:
        field.setValues(0, count, [False] * count)
        field.setNum(count)
    return True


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


#: The parts of a pill or dimension entry that say where it is drawn
#: (and a pill's fade). They go to QML on their own, so a new layout only
#: moves what is drawn and never rebuilds it. They are in sketch (x, y):
#: a camera move changes none of them, only the bridge's `view`.
PLACE_KEYS = ("sx", "sy", "opacity")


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
    #: A new layout: the plane-to-screen map changed.
    viewChanged = QtCore.Signal()  # noqa: N815 - QML API

    def __init__(self, owner: SketchOverlay) -> None:
        super().__init__(owner)
        self._owner = owner
        self._pills: list[dict[str, Any]] = []
        self._dims: list[dict[str, Any]] = []
        self._pill_places: list[dict[str, Any]] = []
        self._dim_places: list[dict[str, Any]] = []
        self._view_rows: list[float] = []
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
        """Each pill's centre in sketch (x, y), and its opacity."""
        return self._pill_places

    @QtCore.Property(list, notify=moved)
    def dimPlaces(self) -> list[dict[str, Any]]:  # noqa: N802 - QML API
        """Each dimension's label centre, in sketch (x, y)."""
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

    @QtCore.Property(list, notify=viewChanged)
    def view(self) -> list[float]:
        """Sketch (x, y) to overlay pixels: SketchOverlay._view_rows."""
        return self._view_rows

    def set_view(self, rows: list[float]) -> None:
        if rows != self._view_rows:
            self._view_rows = rows
            self.viewChanged.emit()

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


class _PixelSizes:
    """Pill, mark and arrow sizes in pixels, as the QML draws them.

    Read once per layout: the setting is a parameter read each time.
    """

    def __init__(self, theme: Any) -> None:
        scale = pill_scale()
        self.pill_height = float(theme.chipHeight) * scale
        self.font = float(theme.fontRow) * scale
        self.arrow_length = self.pill_height * ARROW_LENGTH
        self.arrow_width = self.arrow_length * ARROW_WIDTH

    def pill(self, text: str) -> tuple[float, float]:
        """A pill's (width, height): its text and round ends."""
        return (len(text) * self.font * CHAR_WIDTH + self.pill_height,
                self.pill_height)

    def mark(self, text: str) -> tuple[float, float]:
        """A relation mark's (width, height): its glyphs only."""
        return len(text) * self.font * CHAR_WIDTH, self.font * MARK_HEIGHT


def _rgb(value: Any) -> sketch_lines.Colour:
    colour = QtGui.QColor(value)
    return colour.redF(), colour.greenF(), colour.blueF()


def _inverse(rows: tuple[tuple[float, float, float], ...]
             ) -> tuple[tuple[float, float, float], ...]:
    """A 3 x 3 matrix's inverse (by its adjugate), up to scale.

    Up to scale is all a homography needs: points are divided by w.
    """
    (a, b, c), (d, e, f), (g, h, i) = rows
    return ((e * i - f * h, c * h - b * i, b * f - c * e),
            (f * g - d * i, a * i - c * g, c * d - a * f),
            (d * h - e * g, b * g - a * h, a * e - b * d))


def _outside(start: tuple[float, float], end: tuple[float, float],
             box: tuple[float, float, float, float]
             ) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The parts of a segment outside `box` (left, top, right, bottom).

    Liang-Barsky: the span of the segment inside the box, cut out.
    """
    (x1, y1), (x2, y2) = start, end
    dx, dy = x2 - x1, y2 - y1
    low, high = 0.0, 1.0
    for p, q in ((-dx, x1 - box[0]), (dx, box[2] - x1),
                 (-dy, y1 - box[1]), (dy, box[3] - y1)):
        if p == 0:
            if q < 0:
                return [(start, end)]
            continue
        t = q / p
        if p < 0:
            low = max(low, t)
        else:
            high = min(high, t)
        if low > high:
            return [(start, end)]

    def at(t: float) -> tuple[float, float]:
        return x1 + dx * t, y1 + dy * t

    parts = []
    if low > 0:
        parts.append((start, at(low)))
    if high < 1:
        parts.append((at(high), end))
    return parts


#: A dimension's lines lifted onto the sketch plane: (segment ends,
#: triangle corners), as SketchOverlay._dim_geometry makes them.
_Geometry = tuple[list[tuple[float, float]], list[tuple[float, float]]]


class _Layout:
    """One layout of the drawing: drawn again as the pointer moves."""

    def __init__(self, project: Any, unproject: Any, sizes: _PixelSizes,
                 picked: tuple[set[int], set[int], set[int]]) -> None:
        self.project, self.unproject = project, unproject
        self.sizes, self.picked = sizes, picked
        #: Each shown dimension: (what QML reads, its lines).
        self.dims: list[tuple[dict[str, Any], _Geometry]] = []
        self.pills: list[sketch_relations.Pill] = []
        self.placed: list[dict[str, Any]] = []
        #: Drawn from the above on first use, kept while they hold: the
        #: dimensions' strokes (without ties) and every label's looks.
        self.strokes: list[sketch_lines.Stroke] | None = None
        self.labels: list[sketch_labels.Label] | None = None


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
        #: The lines, drawn by Coin in the sketch's plane.
        self._lines = sketch_lines.SketchLines()
        #: The labels, drawn by Coin as images on the same plane.
        self._labels = sketch_labels.LabelLayer()
        #: The dimension label under the pointer when last drawn.
        self._drawn_dim = -1
        #: The last layout, drawn again as the pointer changes its looks.
        self._layout: _Layout | None = None
        #: The last pill placement, and what it was worked out from.
        self._placement: tuple[Any, list[dict[str, Any]]] = (None, [])
        #: The relation mark under the pointer when the lines were drawn:
        #: its ties are drawn while it is hovered.
        self._drawn_mark = -1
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
        self._settle_timer = self._timer(self._settled)
        self._compose_timer = self._timer(self._compose)
        self._drag_timer = self._timer(self._dragged)
        self._settle_timer.setInterval(SETTLE_MS)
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
                      self._fade_timer, self._settle_timer,
                      self._compose_timer, self._drag_timer):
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
        self._labels.detach()
        self._lines.detach()
        self._sync_timer.start()

    def sketch_changed(self) -> None:
        self._reread_timer.start()

    def hover(self, sub: str) -> None:
        if sub != self._hovered:
            self._let_go(self._hovered_element())
            self._hovered = sub
            # Only contextual pills follow the pointer's element; the
            # dimensions' looks don't (only the selection highlights).
            (self._draw_timer if self.bridge.mode == "contextual"
             else self._compose_timer).start()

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
            reopened = sketch is not None and self._edit_view is None
            if sketch is not self.sketch or reopened:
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
        if edit_view is None or (self.bridge.nxtStyle and not hide_drawn(
                _scene())):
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
        self._lines.attach(_scene())
        self._labels.attach(self._lines.labels)
        self._camera_sensor = coin.SoNodeSensor(
            lambda *_args: self._camera_moved(), None)
        self._camera_sensor.attach(view.getCameraNode())
        self._draw()

    def _detach_camera(self) -> None:
        self._settle_timer.stop()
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
            hide_drawn(_scene())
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
        self._labels.detach()
        self._lines.detach()
        self._drawn_mark = self._drawn_dim = -1
        self._layout = None
        self._placement = (None, [])
        self.bridge.show([], [])

    def _read_sketch(self) -> None:
        self._relations = sketch_relations.relations(self.sketch)
        self._dimensions = sketch_dimensions.dimensions(self.sketch)
        self._outline = sketch_relations.outline(self.sketch)

    def _gone(self) -> bool:
        """Whether there is no edit to draw for: none, or one that ended.

        A read or a drawing queued before the edit closed runs before
        `_end` does. Closing a document mid-edit deletes the sketch before
        the edit's end reaches us.
        """
        if self.sketch is None or self._edit_view is None:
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

    def _camera_moved(self) -> None:
        """The camera moved: lay out again once it rests.

        Runs for every camera change, so it does nothing else: lines and
        labels are in the scene and move with the sketch on their own.
        """
        self._settle_timer.start()

    def _settled(self) -> None:
        self._draw()

    def _hide_drawing(self) -> None:
        self._lines.show([], 1.0)
        self._labels.show([])
        self.bridge.show([], [])

    def _draw(self) -> None:
        """Lay the whole drawing out for the camera as it is now."""
        if self._gone() or not widgets.alive(self._view):
            return
        try:
            if self._dragging or not self.bridge.nxtStyle:
                self._layout = None
                self._hide_drawing()
                return
            view = fc.active_view()
            rows = self._view_rows(view)
            project, unproject = self._projector(view)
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
            # Sketcher's filter, read once per constraint per layout.
            shown = {index for index in range(len(sketch.Constraints))
                     if sketcher_shows(sketch, index)}
            relations = [r for r in self._relations if r.index in shown]
            pills = self._pills(relations, live | set(fading), chosen)
            sizes = _PixelSizes(self._theme)
            layout = _Layout(project, unproject, sizes,
                             (selected, hovered, chosen))
            for dim in self._dimensions:
                if dim.index in shown:
                    layout.dims.append(self._laid_out(self._laid(dim),
                                                      layout))
            entries = [entry for entry, _geometry in layout.dims]
            key = (id(pills), tuple(rows),
                   tuple((d["sx"], d["sy"], d["text"]) for d in entries),
                   frozenset(selected), frozenset(chosen))
            if self._placement[0] != key:
                self._placement = (key, self._placed_pills(
                    pills, entries, project, unproject, sizes, selected,
                    chosen))
            # Copies: the opacities below are this draw's alone.
            placed = [dict(entry) for entry in self._placement[1]]
            for pill, entry in zip(pills, placed):
                entry["opacity"] = (1.0 if entry["chosen"]
                                    else fading.get(pill.element, 1.0))
            layout.pills, layout.placed = pills, placed
            self._layout = layout
            self._compose()
            self.bridge.set_view(rows)
            self.bridge.show(placed, entries)
        except Exception:  # noqa: BLE001 - called from timers and Coin
            log.error("could not draw the sketch's constraints")

    def _laid_out(self, dim: sketch_dimensions.Dimension, layout: _Layout
                  ) -> tuple[dict[str, Any], _Geometry]:
        return (self._dim_entry(dim, layout.picked),
                self._dim_geometry(dim, layout.project, layout.unproject,
                                   layout.sizes))

    def _compose(self) -> None:
        """Draw the last layout with the pointer as it is now.

        What the pointer changes (a label's pill, a relation's ties) and
        a dragged label need only this: no placement, no projection. The
        dimensions' strokes and the labels' looks are kept on the layout,
        so a hover only adds the ties and swaps one or two labels.
        """
        layout = self._layout
        if layout is None or self._gone() or not widgets.alive(self._view):
            return
        try:
            ratio = self._viewport.devicePixelRatioF()
            if layout.strokes is None:
                layout.strokes = self._dim_strokes(layout)
            dims = [entry for entry, _geometry in layout.dims]
            if layout.labels is None:
                layout.labels = self._label_looks(dims, layout.placed,
                                                  ratio)
            mark, hovered_dim = self._hovered_mark(), self._hovered_dim()
            ties = sketch_lines.Strokes()
            for at, (pill, entry) in enumerate(zip(layout.pills,
                                                   layout.placed)):
                if entry["chosen"] or at == mark:
                    self._stroke_ties(pill.ties, ties)
            self._drawn_mark, self._drawn_dim = mark, hovered_dim
            self._lines.place(fc.editing_transform())
            self._lines.show(layout.strokes + ties.all(), ratio)
            self._labels.set_viewport(*self._view_size(fc.active_view()))
            hovered = {hovered_dim} if hovered_dim >= 0 else set()
            if mark >= 0:
                hovered.add(len(dims) + mark)
            self._labels.show(layout.labels, hovered)
        except Exception:  # noqa: BLE001 - called from timers and Coin
            log.error("could not draw the sketch's constraints")

    def _dim_strokes(self, layout: _Layout) -> list[sketch_lines.Stroke]:
        """The dimensions' lines and arrows, one stroke per look."""
        strokes = sketch_lines.Strokes()
        for entry, (segments, triangles) in layout.dims:
            look = entry["look"]
            stroke = strokes.stroke(
                self._ink(look), FADED_OPACITY if look == FADED else 1.0,
                2.0 if look in (SELECTED, FOCUSED) else 1.0,
                not entry["driving"])
            stroke.segments += segments
            stroke.triangles += triangles
        return strokes.all()

    def _dragged(self) -> None:
        """The dragged label moved: lay out that dimension alone.

        Pills stay where they are until the drop lays everything out.
        """
        layout = self._layout
        if layout is None or self._moving is None or self._gone():
            self._draw()
            return
        index = self._moving[0]
        for at, (entry, _geometry) in enumerate(layout.dims):
            if entry["index"] == index:
                try:
                    dim = next(d for d in self._dimensions
                               if d.index == index)
                    layout.dims[at] = self._laid_out(self._laid(dim),
                                                     layout)
                    layout.strokes = layout.labels = None
                except Exception:  # noqa: BLE001 - called from a timer
                    log.error("could not move the dimension's drawing")
                    return
                self._compose()
                return
        self._draw()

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
            self._drag_timer.start()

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

    def _view_rows(self, view: Any) -> list[float]:
        """Sketch (x, y) to overlay pixels, as QML applies it.

        The sketch plane maps to the screen by one 3 x 3 homography: the
        edit placement times the camera's view volume. As twelve
        numbers: the rows (ax, bx, cx), (ay, by, cy), (aw, bw, cw), then
        half the overlay's width and height and its height, in overlay
        pixels. For sketch (x, y): w = aw x + bw y + cw, and the pixel is
        (((ax x + bx y + cx) / w + 1) * half width,
        height - ((ay x + by y + cy) / w + 1) * half height).
        """
        (ax, bx, cx), (ay, by, cy), (aw, bw, cw) = self._homography(view)
        scale = self._viewport.devicePixelRatioF()
        width, height = self._view_size(view)
        return [ax, bx, cx, ay, by, cy, aw, bw, cw,
                width / 2 / scale, height / 2 / scale,
                float(self._viewport.height())]

    def _projector(self, view: Any) -> tuple[Any, Any]:
        """(sketch (x, y) to overlay pixels, and back), for this camera.

        Worked out once per layout: each point is then a few
        multiplications, not a call into FreeCAD, and keeps its fraction
        of a pixel. Back onto the plane is exact for any point: the map
        is a homography, so a straight line on screen is one in the
        sketch, and an end clipped on screen lifts to the clipped end.
        """
        rows = self._view_rows(view)
        ax, bx, cx, ay, by, cy, aw, bw, cw, half_w, half_h, height = rows
        (ix, jx, kx), (iy, jy, ky), (iw, jw, kw) = _inverse(
            ((ax, bx, cx), (ay, by, cy), (aw, bw, cw)))

        def on_screen(point: sketch_relations.Point
                      ) -> tuple[float, float]:
            x, y = point
            w = aw * x + bw * y + cw
            return (((ax * x + bx * y + cx) / w + 1) * half_w,
                    height - ((ay * x + by * y + cy) / w + 1) * half_h)

        def on_sketch(px: float, py: float) -> tuple[float, float]:
            # Overlay pixels to normalised device coordinates, y up.
            nx, ny = px / half_w - 1, (height - py) / half_h - 1
            w = iw * nx + jw * ny + kw
            return ((ix * nx + jx * ny + kx) / w,
                    (iy * nx + jy * ny + ky) / w)

        return on_screen, on_sketch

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
        rows: list[tuple[float, float, float]] = []
        for j in (0, 1, 3):
            x, y, w = (
                sum(world[i][k] * volume[i][j] for i in range(3))
                + (volume[3][j] if k == 2 else 0.0)
                for k in range(3))
            rows.append((float(x), float(y), float(w)))
        return rows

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

    def _placed_pills(self, pills: list[sketch_relations.Pill],
                      dims: list[dict[str, Any]], project: Any,
                      unproject: Any, sizes: _PixelSizes,
                      selected: set[int], chosen: set[int]
                      ) -> list[dict[str, Any]]:
        """The pills at the places that cover the least geometry.

        Placed on screen, kept in sketch (x, y): while the camera moves
        they ride along until the next layout places them again.
        """
        geometry = pill_placement.Geometry(
            (*project(a), *project(b))
            for line in self._outline.values()
            for a, b in zip(line, line[1:]))
        taken = []
        for dim in dims:
            x, y = project((dim["sx"], dim["sy"]))
            width, height = sizes.pill(dim["text"])
            taken.append(pill_placement.Box(x, y, width / 2, height / 2))
        marks = [sizes.mark(pill.glyphs) for pill in pills]
        spots = []
        for pill, (_width, height) in zip(pills, marks):
            gap = height * PILL_GAP
            candidates = []
            for at, out in pill.spots:
                x, y = project(at)
                dx, dy = self._way(project, at, out)
                candidates += [(x + dx * gap, y + dy * gap),
                               (x - dx * gap, y - dy * gap)]
            spots.append(candidates)
        centres = pill_placement.place(spots, marks, geometry, taken)
        placed = []
        for pill, (x, y) in zip(pills, centres):
            sx, sy = unproject(x, y)
            placed.append({
                "sx": sx, "sy": sy, "glyphs": pill.glyphs,
                "element": pill.element,
                "indices": list(pill.indices), "ties": list(pill.ties),
                "selected": pill.element in selected
                or bool(chosen.intersection(pill.indices)),
                "chosen": bool(chosen.intersection(pill.indices))})
        return placed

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

    @staticmethod
    def _dim_entry(dim: sketch_dimensions.Dimension,
                   picked: tuple[set[int], set[int], set[int]]
                   ) -> dict[str, Any]:
        """What QML draws of a dimension: its label, at sketch (x, y)."""
        selected, hovered, chosen = picked
        on = set(dim.elements)
        look = (SELECTED if dim.index in chosen
                else FOCUSED if selected & on
                else HOVERED if hovered & on
                else PLAIN)
        return {"index": dim.index, "text": dim.text,
                "sx": dim.label[0], "sy": dim.label[1], "look": look,
                "driving": dim.driving, "active": dim.active}

    def _ink(self, look: int) -> sketch_lines.Colour:
        """A look's line colour, as the QML labels' `ink` picks it."""
        name = "dimension" if look in (PLAIN, FADED) else "accent"
        return _rgb(getattr(self._theme, name))

    def _dim_geometry(self, dim: sketch_dimensions.Dimension,
                      project: Any, unproject: Any, sizes: _PixelSizes
                      ) -> _Geometry:
        """A dimension's lines and arrows: (segment ends, triangle corners).

        Laid out on screen, lifted onto the sketch plane. Its lines stop
        at its label's pill, shown or not, so no line runs under its
        value. Its look doesn't change them: only the stroke they are
        drawn with.
        """
        segments: list[sketch_lines.Point] = []
        triangles: list[sketch_lines.Point] = []
        x, y = project(dim.label)
        width, height = sizes.pill(dim.text)
        label = (x - width / 2, y - height / 2,
                 x + width / 2, y + height / 2)

        def add(start: tuple[float, float],
                end: tuple[float, float]) -> None:
            for a, b in _outside(start, end, label):
                segments.extend((unproject(*a), unproject(*b)))

        for a, b in dim.lines:
            add(project(a), project(b))
        for a, b in dim.extensions:
            trimmed = self._trimmed(project(a), project(b))
            if trimmed:
                ax, ay, bx, by = trimmed
                add((ax, ay), (bx, by))
        length, half = sizes.arrow_length, sizes.arrow_width
        for tip, way in dim.arrows:
            tx, ty = project(tip)
            dx, dy = self._way(project, tip, way)
            bx, by = tx - dx * length, ty - dy * length
            triangles.extend((
                unproject(tx, ty),
                unproject(bx - dy * half, by + dx * half),
                unproject(bx + dy * half, by - dx * half)))
        return segments, triangles

    def _stroke_ties(self, elements: Iterable[int],
                     strokes: sketch_lines.Strokes) -> None:
        """The geometry a relation ties, drawn over the sketch.

        Already in sketch space, so nothing to project.
        """
        stroke = strokes.stroke(_rgb(self._theme.accent), 1.0, TIE_WIDTH,
                                False)
        for geo in elements:
            line = self._outline.get(geo, [])
            for a, b in zip(line, line[1:]):
                stroke.segments += [a, b]

    def _label_looks(self, dims: list[dict[str, Any]],
                     pills: list[dict[str, Any]],
                     ratio: float) -> list[sketch_labels.Label]:
        """Each label's place and looks, as the QML items drew them.

        The dimensions', then the pills', in order.

        Each carries its look under the pointer too, so a hover only
        picks the other one.
        """
        theme, sizes = self._theme, _PixelSizes(self._theme)
        font = float(round(sizes.font))
        accent = QtGui.QColor(theme.accent).rgba()
        dimension = QtGui.QColor(theme.dimension)
        halo = (QtGui.QColor(0, 0, 0, 230) if dimension.lightnessF() > 0.5
                else QtGui.QColor(255, 255, 255, 230)).rgba()
        fill = QtGui.QColor(theme.pill)
        fill.setAlphaF(sketch_labels.PILL_FILL_ALPHA)
        border = QtGui.QColor(theme.pillBorder).rgba()
        dim_ink = QtGui.QColor(theme.textDim).rgba()

        def value(dim: dict[str, Any], shown: bool) -> sketch_labels.Look:
            look = dim["look"]
            picked = look not in (PLAIN, FADED)
            return sketch_labels.Look(
                text=dim["text"], kind="value",
                ink=(accent if picked else dimension.rgba()
                     if dim["driving"] else dim_ink),
                fill=fill.rgba() if shown else 0,
                border=(accent if picked else border) if shown else 0,
                border_width=(2.0 if look in (SELECTED, FOCUSED) else 1.0)
                if shown else 0.0,
                halo=0 if shown else halo, bold=picked,
                strike=not dim["active"], font_px=font,
                height_px=sizes.pill_height, pixel_ratio=ratio)

        labels = []
        for dim in dims:
            picked = dim["look"] not in (PLAIN, FADED)
            labels.append(sketch_labels.Label(
                dim["sx"], dim["sy"], value(dim, picked), value(dim, True),
                opacity=FADED_OPACITY if dim["look"] == FADED else 1.0))
        hover = QtGui.QColor(theme.hover).rgba()
        text = QtGui.QColor(theme.text).rgba()

        def glyphs(pill: dict[str, Any], on: bool) -> sketch_labels.Look:
            return sketch_labels.Look(
                text=pill["glyphs"], kind="glyphs",
                ink=accent if pill["selected"] or on else text,
                fill=hover if on else 0, border=accent if on else 0,
                border_width=1.0 if on else 0.0, bold=True, font_px=font,
                height_px=sizes.pill_height, pixel_ratio=ratio)

        for pill in pills:
            labels.append(sketch_labels.Label(
                pill["sx"], pill["sy"], glyphs(pill, False),
                glyphs(pill, True),
                opacity=float(pill.get("opacity", 1.0))))
        return labels

    def _hovered_dim(self) -> int:
        """The dimension label under the pointer, by its place, or -1."""
        root = self._view.rootObject() if widgets.alive(self._view) else None
        return int(root.property("hoveredDim")) if root is not None else -1

    def _hovered_mark(self) -> int:
        """The relation mark under the pointer, by its place, or -1."""
        root = self._view.rootObject() if widgets.alive(self._view) else None
        return int(root.property("hoveredMark")) if root is not None else -1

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
            # frame renders, or they flash between ours. Only that: the
            # display settings follow on the keep-hidden timer.
            if self._edit_view is not None and self.bridge.nxtStyle:
                with contextlib.suppress(Exception):
                    hide_drawn(_scene())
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
                if (self._hovered_mark(), self._hovered_dim()) != (
                        self._drawn_mark, self._drawn_dim):
                    # Its pill or ties show or go.
                    self._compose_timer.start()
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
