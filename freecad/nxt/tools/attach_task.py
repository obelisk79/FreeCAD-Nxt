"""Nxt's attachment task panel.

AttachTask.qml shows a card per
step: what the object is attached to, the way, the offset. Picks in the
3D view or the tree fill the next reference. Each change is written to
the object at once, which is the preview.

It shows in two places. Nxt's "Edit attachment" opens it as a task of
its own (AttachTask), one undo step that OK keeps and Cancel takes back.
FreeCAD's own attachment dialog, which new datums and Part Design's new
sketches open, keeps its OK, Cancel and undo step; its attachment box is
swapped for the cards (AttachPanels, EmbeddedAttachment).
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..app.i18n import translate
from ..core import log, units, widgets
from ..core.qt import QtCore, QtWidgets
from . import attach_ways, expressions
from .attach_ways import DETACHED, MOST_REFERENCES
from .editing import DATUMS
from .task_layout import RENEW_MS, TaskLayout, fitted_view, tab_in_order
from .task_sync import SWAPPED

#: Offset fields in panel order: move X Y Z, then turn about X Y Z.
MOVES = 3
OFFSET = "AttachmentOffset"
#: Each offset field's part of the offset, as an expression names it:
#: turns about X, Y and Z are roll, pitch and yaw.
OFFSET_PARTS = ("Base.x", "Base.y", "Base.z",
                "Rotation.Roll", "Rotation.Pitch", "Rotation.Yaw")
PATH = "MapPathParameter"
ANGLE = "°"
LENGTH = "mm"
#: FreeCAD's attachment box, in its dialog for a datum or a new sketch.
STOCK_BOX = "PartGui::TaskAttacher"
#: How long after an object is made its dialog may still be opening, s.
NEW_FOR_S = 5.0
#: Binders take an attachment only when asked: FreeCAD's editor adds it.
ATTACHES_ON_ASK = ("PartDesign::SubShapeBinder",)
ADDED_EXTENSION = "Part::AttachExtensionPython"
BODY = "PartDesign::Body"
#: View provider switches turned on while the attachment is edited: the
#: object itself, as Part's editor shows it (the plane and axes are drawn
#: only while it is), a sketch's plane, and the placement's axes.
GUIDES = ("Visibility", "ShowPlane", "ShowPlacement")
#: What a Body's history is made of, and its tip may be set to.
SOLID = "PartDesign::Feature"


#: The engine for an object whose Python side has no Attacher (a Part
#: Design primitive's), when it names none.
ENGINE_3D = "Attacher::AttachEngine3D"


def attachable(obj: Any) -> bool:
    """`obj` has an attachment.

    A primitive's Python side lacks the extension's Attacher and
    positionBySupport, but not its properties.
    """
    return obj is not None and hasattr(obj, "AttachmentSupport") \
        and hasattr(obj, "MapMode")


def engine_of(obj: Any) -> Any:
    engine = getattr(obj, "Attacher", None)
    if engine is None:
        import Part
        engine = Part.AttachEngine(
            str(getattr(obj, "AttacherType", "") or ENGINE_3D))
    engine.readParametersFromFeature(obj)
    return engine


def place(obj: Any) -> bool:
    """Put `obj` where its attachment says; True if it is attached.

    Without positionBySupport a recompute places it, as FreeCAD does.
    """
    if hasattr(obj, "positionBySupport"):
        return bool(obj.positionBySupport())
    obj.recompute()
    if "Invalid" in (getattr(obj, "State", None) or ()):
        raise RuntimeError(str(obj.getStatusString()))
    return str(obj.MapMode) != DETACHED


def make_attachable(obj: Any) -> bool:
    """Give a binder an attachment, as FreeCAD's editor does; True if done."""
    if not attachable(obj) and obj is not None and any(
            obj.isDerivedFrom(kind) for kind in ATTACHES_ON_ASK):
        try:
            obj.addExtension(ADDED_EXTENSION)
        except Exception:  # noqa: BLE001 - FreeCAD refuses it
            log.error("could not make %s attachable" % obj.Name)
    return attachable(obj)


def reference(doc: Any, name: str, sub: str,
              own: Any) -> tuple[Any, str] | None:
    """A pick as an attachment reference: (object, subname) or None.

    As FreeCAD's own editor keeps it: from the container `own` is in, so
    the placements of the containers between count (a sketch at the top
    of the document, on a face in a Body in a Part, names the Part and
    "Body.Fillet.Face3"). Datums are referenced whole.
    """
    top = doc.getObject(name)
    if top is None:
        return None
    target, element, path = top, "", [top]
    if sub:
        try:
            target, _mapped, element = top.resolveSubElement(sub)
            path = list(top.getSubObjectList(sub)) or [top]
        except Exception:  # noqa: BLE001 - a pick on something gone
            return None
        element = (element or "").lstrip("?")
    if target is None or target is own:
        return None
    if any(target.isDerivedFrom(kind) for kind in DATUMS):
        element = ""
    start = _below_container_of(own, path)
    between = [str(o.Name) for o in path[start + 1:]]
    subname = ".".join(between + [element]) if element \
        else "".join(n + "." for n in between)
    return path[start], subname


def _below_container_of(own: Any, path: list[Any]) -> int:
    """Where `path` leaves the container `own` is in; 0 if it never enters.

    The reference starts there: placements above it are `own`'s too.
    """
    group = own.getParentGeoFeatureGroup() if own is not None else None
    for index, item in enumerate(path[:-1]):
        if item is group:
            return index + 1
    return 0


def most_references(engine: Any, mode: str) -> int:
    """The most references `mode` takes; 0 if FreeCAD doesn't say."""
    if mode == DETACHED:
        return 0
    try:
        combinations = engine.getModeInfo(mode)["ReferenceCombinations"]
    except Exception:  # noqa: BLE001 - a mode this engine lacks
        return 0
    return max((len(c) for c in combinations), default=0)


def _quantity(value: float, unit: str) -> str:
    try:
        return str(App.Units.Quantity("%.12g %s" % (value, unit)).UserString)
    except Exception:  # noqa: BLE001 - a build without units
        return "%g %s" % (value, unit)


class Attachment:
    """One object's attachment as the cards edit it.

    Changes go to an AttachEngine copy, then all at once to the object.
    """

    def __init__(self, obj: Any) -> None:
        self.obj = obj
        self.doc = obj.Document
        self.engine = engine_of(obj)
        self.suggestion: dict[str, Any] = {}
        #: A way chosen before the picks it needs: its mode.
        self.wanted = ""
        self.error = ""
        self.attached = False
        self.picking = not self.engine.References
        self.bridge = AttachBridge(self)
        self.form: Any = None

    def start(self) -> None:
        """Listen for picks and show the attachment as it stands."""
        self._selectable = self._set_selectable(False)
        Gui.Selection.clearSelection()
        Gui.Selection.addObserver(self)
        self._apply(suggest=True)

    def finish(self) -> None:
        with contextlib.suppress(Exception):
            Gui.Selection.removeObserver(self)
        with contextlib.suppress(Exception):    # the object may be gone
            self._set_selectable(self._selectable)

    def synced(self) -> None:
        """The object was written: whoever else holds it may follow."""

    # -- picks --

    def addSelection(self, doc: str, name: str, sub: str,  # noqa: N802
                     _point: Any = None) -> None:
        if not self.picking or doc != self.doc.Name:
            return
        picked = reference(self.doc, name, sub, self.obj)
        if picked is None:
            return
        self.bridge.later(lambda: self.add(picked))
        QtCore.QTimer.singleShot(0, Gui.Selection.clearSelection)

    def add(self, picked: tuple[Any, str]) -> None:
        references = list(self.engine.References)
        if picked in references:
            return
        # A way that has all it takes (Plane face: one face) moves to the
        # new pick: its last reference is replaced, and picking goes on.
        full = 0 < most_references(self.engine, self.engine.Mode) \
            <= len(references) and not self.wanted
        if full:
            self.engine.References = references[:-1] + [picked]
            self._apply()
            self.picking = True
        else:
            self.engine.References = references + [picked]
            self._apply(suggest=True)
            # As FreeCAD's editor: on to the next while more would fit.
            self.picking = bool(self.suggestion.get("nextRefTypeHint")) \
                and len(references) + 1 < MOST_REFERENCES
        self.bridge.changed.emit()

    def stop_picking(self) -> None:
        self.picking = False
        self.wanted = ""
        self.bridge.changed.emit()

    def remove(self, index: int) -> None:
        references = list(self.engine.References)
        if 0 <= index < len(references):
            del references[index]
            self.engine.References = references
            self.picking = not references or self.picking
            self._apply(suggest=True)

    # -- the way --

    def choose_mode(self, mode: str) -> None:
        if mode in (self.suggestion.get("allApplicableModes") or ()):
            self.wanted = ""
            self.engine.Mode = mode
        else:
            # Its picks come next; until then the attachment stays.
            self.wanted = mode
            self.picking = True
        self._apply()

    def choose_way(self, key: str) -> None:
        way = next((attach_ways.way_of(mode)
                    for mode in self.engine.ImplementedModes
                    if attach_ways.way_of(mode).key == key), None)
        if way is not None:
            self.choose_mode(attach_ways.mode_for_way(
                way, self.engine.Mode,
                self.suggestion.get("allApplicableModes") or ()))

    def detach(self) -> None:
        self.engine.References = []
        self.engine.Mode = DETACHED
        self.wanted = ""
        self.picking = True
        self._apply()

    # -- offset and the rest --

    def set_flipped(self, on: bool) -> None:
        self.engine.Reverse = on
        self._apply()

    def set_path(self, text: str) -> bool:
        if self._bound(PATH, "", text):
            return True
        value = units.internal_value(text)
        if value is None:
            return False
        self.engine.Parameter = value
        self._apply()
        return True

    def offset(self) -> list[float]:
        placement = self.engine.AttachmentOffset
        yaw, pitch, roll = placement.Rotation.toEuler()
        base = placement.Base
        return [base.x, base.y, base.z, roll, pitch, yaw]

    def set_offset(self, index: int, text: str) -> bool:
        if self._bound(OFFSET, OFFSET_PARTS[index], text):
            return True
        value = units.internal_value(
            text, LENGTH if index < MOVES else ANGLE)
        if value is None:
            return False
        values = self.offset()
        values[index] = value
        self._write_offset(values)
        return True

    def _bound(self, prop: str, path: str, text: str) -> bool:
        """Bind "=..." to a part of the attachment; a value unbinds it.

        The expression is the object's: worked out, it is read back into
        the engine, whose next write would otherwise undo it.
        """
        from ..inspector import layout
        if not layout.bind_part(self.obj, prop, path, text):
            return False
        self.obj.recompute()
        self.engine.readParametersFromFeature(self.obj)
        self._apply()
        return True

    def expression_of(self, prop: str, path: str) -> str:
        from ..inspector import layout
        return layout.part_expression(self.obj, prop, path)

    def reset_offset(self) -> None:
        self._write_offset([0.0] * (2 * MOVES))

    def _write_offset(self, values: list[float]) -> None:
        x, y, z, roll, pitch, yaw = values
        self.engine.AttachmentOffset = App.Placement(
            App.Vector(x, y, z), App.Rotation(yaw, pitch, roll))
        self._apply()

    # -- applying --

    def _apply(self, suggest: bool = False) -> None:
        """Write the engine to the object, place it, and say how it went."""
        try:
            self.suggestion = dict(self.engine.suggestModes())
        except Exception:  # noqa: BLE001 - a reference that is gone
            self.suggestion = {}
        if suggest:
            self.engine.Mode = attach_ways.mode_after_picks(
                self.engine.Mode, self.wanted, self.suggestion)
            if self.engine.Mode == self.wanted:
                self.wanted = ""
        self.error = ""
        try:
            self.engine.writeParametersToFeature(self.obj)
            self.attached = place(self.obj)
        except Exception as err:  # noqa: BLE001 - FreeCAD says why
            self.error = str(err) or type(err).__name__
            self.attached = False
        self.synced()
        self.bridge.changed.emit()

    def _set_selectable(self, on: bool) -> bool:
        """The object itself can't be picked as its own reference."""
        view: Any = getattr(self.obj, "ViewObject", None)
        before = bool(getattr(view, "Selectable", True))
        with contextlib.suppress(Exception):
            view.Selectable = on
        return before


class Rollback:
    """A Body's tip moved to just before an object while it is edited.

    Attached to a feature after it in the history, a sketch would depend
    on what is built from it. Rolled back, only what came before shows
    and can be picked. The tip is set outside the edit's undo step, and
    put back once it is closed.
    """

    def __init__(self, obj: Any) -> None:
        self.body: Any = next((parent for parent in obj.InList
                               if parent.isDerivedFrom(BODY)), None)
        self._tip: Any = None
        self._shown = False
        self.moved = False
        group = list(getattr(self.body, "Group", ()))
        tip = getattr(self.body, "Tip", None)
        if obj not in group or tip not in group \
                or group.index(tip) < group.index(obj):
            return
        before = [feature for feature in group[:group.index(obj)]
                  if feature.isDerivedFrom(SOLID)]
        self._tip = tip
        self._shown = _visible(tip)
        self._set(before[-1] if before else None)
        self.moved = True

    def restore(self) -> None:
        if not self.moved:
            return
        self.moved = False
        try:
            self._set(self._tip, self._shown)
        except Exception:  # noqa: BLE001 - the Body went with an undo
            log.error("could not put the tip back after the attachment")

    def _set(self, feature: Any, shown: bool = True) -> None:
        """Set the tip and show it alone, as FreeCAD's Move Tip does."""
        body = self.body
        previous = body.Tip
        body.Tip = feature
        _show(previous, False)
        _show(feature, shown)
        try:
            body.Document.recompute([body])
        except TypeError:
            body.Document.recompute()   # older signature, no object list


def _visible(obj: Any) -> bool:
    return bool(getattr(getattr(obj, "ViewObject", None), "Visibility",
                        False))


def _show(obj: Any, shown: bool) -> None:
    view = getattr(obj, "ViewObject", None)
    if view is not None and bool(view.Visibility) != shown:
        view.Visibility = shown


class Guides:
    """The object's plane and axes, shown while its attachment is edited.

    As FreeCAD's own attachment dialog shows them; each switch is put
    back as it was. Set and put back outside the edit's undo step: inside
    it, Cancel would undo the putting back.
    """

    def __init__(self, obj: Any) -> None:
        self._view: Any = getattr(obj, "ViewObject", None)
        self._before: dict[str, bool] = {}
        for name in GUIDES:
            if hasattr(self._view, name):
                self._before[name] = bool(getattr(self._view, name))
                setattr(self._view, name, True)

    def restore(self) -> None:
        before, self._before = self._before, {}
        for name, shown in before.items():
            with contextlib.suppress(Exception):    # the object is gone
                setattr(self._view, name, shown)


class AttachTask(Attachment):
    """Nxt's own task dialog for one object's attachment."""

    def __init__(self, obj: Any) -> None:
        super().__init__(obj)
        # Fitted as the other task panels are: it takes the keyboard and
        # repaints in FreeCAD's overlay mode.
        self.form = fitted_view(None, "AttachTask.qml",
                                {"attach": self.bridge})
        self.form.setWindowTitle(translate("Nxt", "Attachment"))
        self.bridge.setParent(self.form)
        self.rollback = Rollback(obj)
        # FreeCAD's dialog, which the cards stand in for elsewhere, shows
        # these itself and puts them back as it closes.
        self.guides = Guides(obj)
        try:
            self.doc.openTransaction(translate("Nxt", "Edit attachment"))
            self.start()
        except Exception:
            self.doc.abortTransaction()
            self.guides.restore()
            self.rollback.restore()
            raise

    # -- FreeCAD task dialog --

    def getStandardButtons(self) -> int:  # noqa: N802 - FreeCAD API
        buttons = QtWidgets.QDialogButtonBox.StandardButton
        return int((buttons.Ok | buttons.Cancel).value)

    def accept(self) -> bool:
        if self.error:
            return False    # the notice says what to fix
        self.finish()
        self.doc.recompute()
        self.doc.commitTransaction()
        self.guides.restore()
        self.rollback.restore()
        Gui.Control.closeDialog()
        return True

    def reject(self) -> bool:
        self.finish()
        self.doc.abortTransaction()
        self.guides.restore()
        self.rollback.restore()
        self.doc.recompute()
        Gui.Control.closeDialog()
        return True


class EmbeddedAttachment(Attachment):
    """The cards in FreeCAD's own attachment dialog, in place of its box.

    The dialog owns the undo step and writes the object's properties back
    on OK, which the cards have kept current. Its box stays, hidden, and
    is kept in step: a datum's OK reads the mode from its list.
    """

    def __init__(self, obj: Any, box: Any) -> None:
        super().__init__(obj)
        self._box = box
        # FreeCAD's box takes picks too while one of its buttons is down.
        for index in range(1, MOST_REFERENCES + 1):
            button = box.findChild(QtWidgets.QPushButton,
                                   "buttonRef%d" % index)
            if button is not None and button.isChecked():
                button.click()

    def synced(self) -> None:
        """FreeCAD's box lists its modes again, then is told the mode."""
        box = self._box
        if not widgets.alive(box):
            return
        count = len(self.engine.References)
        if count < MOST_REFERENCES:
            # An empty line past the last reference removes nothing, and
            # makes the box read the references and list its modes again.
            line = box.findChild(QtWidgets.QLineEdit,
                                 "lineRef%d" % (count + 1))
            if line is not None:
                line.textEdited.emit("")
        modes = box.findChild(QtWidgets.QListWidget, "listOfModes")
        if modes is None:
            return
        mode = str(self.engine.Mode)
        wanted = "" if mode == DETACHED else str(
            self.engine.getModeInfo(mode).get("UserFriendlyName", ""))
        for row in range(modes.count()):
            if (row == 0) if not wanted else modes.item(row).text() == wanted:
                if modes.currentRow() != row:
                    modes.setCurrentRow(row)
                return


class _Made:
    """Remembers the last object made: a new sketch's dialog is for it."""

    def __init__(self) -> None:
        self.last: tuple[str, str, float] | None = None

    def slotCreatedObject(self, obj: Any) -> None:  # noqa: N802
        self.last = (obj.Document.Name, obj.Name, time.monotonic())


class AttachPanels(TaskLayout):
    """Swaps FreeCAD's attachment box for the cards while the setting is on."""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._made = _Made()

    def install(self) -> None:
        with contextlib.suppress(Exception):    # already registered
            App.addDocumentObserver(self._made)
        super().install()

    def remove(self) -> None:
        with contextlib.suppress(Exception):
            App.removeDocumentObserver(self._made)
        super().remove()

    def _swap(self) -> None:
        view = self._view
        if not widgets.alive(view):
            return
        self._busy = True
        try:
            for box in view.findChildren(QtWidgets.QWidget):
                if box.inherits(STOCK_BOX) and not box.property(SWAPPED):
                    box.setProperty(SWAPPED, True)
                    self._replace(box)
        except Exception:  # noqa: BLE001 - called from a Qt timer
            log.error("could not lay out the attachment dialog")
        finally:
            self._busy = False

    def _target(self) -> Any:
        """The open dialog's object: the one in edit, else the one just made.

        A datum's dialog edits it; a new sketch's dialog opens on the sketch
        the command has just made.
        """
        gui_doc = Gui.ActiveDocument
        editing = gui_doc.getInEdit() if gui_doc is not None else None
        obj = getattr(editing, "Object", None)
        if attachable(obj):
            return obj
        made = self._made.last
        if made is None or time.monotonic() - made[2] > NEW_FOR_S:
            return None
        doc = App.getDocument(made[0]) if made[0] in App.listDocuments() \
            else None
        obj = doc.getObject(made[1]) if doc is not None else None
        return obj if attachable(obj) else None

    def _replace(self, box: Any) -> None:
        obj = self._target()
        holder = box.parentWidget()
        layout = holder.layout() if holder is not None else None
        if obj is None or not isinstance(layout, QtWidgets.QBoxLayout):
            App.Console.PrintLog("Nxt: attachment dialog left as "
                                 "FreeCAD's, its object not found\n")
            return
        attachment = EmbeddedAttachment(obj, box)
        cards = fitted_view(holder, "AttachTask.qml",
                            {"attach": attachment.bridge})
        attachment.bridge.setParent(cards)
        attachment.form = cards
        layout.insertWidget(layout.indexOf(box), cards)
        box.hide()
        attachment.start()
        for delay in RENEW_MS:
            QtCore.QTimer.singleShot(delay, cards,
                                     lambda: tab_in_order(cards))
        box.destroyed.connect(lambda *_: _discard(attachment, cards))


def _discard(attachment: Attachment, cards: Any) -> None:
    attachment.finish()
    if widgets.alive(cards):
        cards.hide()
        cards.setParent(None)
        cards.deleteLater()


class AttachBridge(QtCore.QObject):
    """What AttachTask.qml shows and does.

    QML's calls are queued: a change may rebuild the very row clicked.
    """

    changed = QtCore.Signal()

    def __init__(self, task: Attachment) -> None:
        super().__init__()
        self._task = task
        self._jobs: list[Callable[[], Any]] = []
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._run)

    def later(self, job: Callable[[], Any]) -> None:
        self._jobs.append(job)
        self._timer.start()

    def _run(self) -> None:
        jobs, self._jobs = self._jobs, []
        for job in jobs:
            try:
                job()
            except Exception:  # noqa: BLE001 - from a Qt timer
                log.error("could not change the attachment")

    # -- what is shown --

    @QtCore.Property(bool, notify=changed)
    def attached(self) -> bool:
        return self._task.attached

    @QtCore.Property(bool, notify=changed)
    def picking(self) -> bool:
        return self._task.picking

    @QtCore.Property(str, notify=changed)
    def hint(self) -> str:
        """What the next pick would add, if anything."""
        task = self._task
        if task.wanted:
            reachable = task.suggestion.get("reachableModes") or {}
            needs = (reachable.get(task.wanted) or [[]])[0]
        else:
            needs = list(task.suggestion.get("nextRefTypeHint") or ())[:1]
        if not needs:
            return ""
        return translate("Nxt", "Next: %1").replace(
            "%1", attach_ways.needs_text(needs, self._word))

    @QtCore.Property(list, notify=changed)
    def references(self) -> list[dict[str, Any]]:
        task = self._task
        types = list(task.suggestion.get("references_Types") or ())
        rows = []
        for index, (obj, element) in enumerate(task.engine.References):
            kind = types[index] if index < len(types) else "Object"
            name = getattr(obj, "Label", "?")
            rows.append({
                "word": self._word(attach_ways.pick_word(kind)),
                "shape": attach_ways.pick_shape(kind),
                "text": "%s · %s" % (name, element) if element else name,
                "faulty": bool(task.error) and
                index == len(task.engine.References) - 1})
        return rows

    @QtCore.Property(str, notify=changed)
    def problem(self) -> str:
        return self._word(attach_ways.problem(self._task.error)[0]) \
            if self._task.error else ""

    @QtCore.Property(str, notify=changed)
    def fix(self) -> str:
        return self._word(attach_ways.problem(self._task.error)[1]) \
            if self._task.error else ""

    @QtCore.Property(str, notify=changed)
    def wayLabel(self) -> str:  # noqa: N802 - QML API
        mode = self._task.wanted or self._task.engine.Mode
        if mode == DETACHED:
            return ""
        return self._label(self._mode_way(mode))

    @QtCore.Property(str, notify=changed)
    def choice(self) -> str:
        return self._word(self._way().choice)

    @QtCore.Property(list, notify=changed)
    def variants(self) -> list[dict[str, str]]:
        found = attach_ways.variants(self._way(),
                                     self._task.engine.ImplementedModes)
        if len(found) < 2:
            return []
        return [{"value": v["value"], "label": self._word(v["label"])}
                for v in found]

    @QtCore.Property(str, notify=changed)
    def variant(self) -> str:
        return self._task.wanted or str(self._task.engine.Mode)

    @QtCore.Property(bool, notify=changed)
    def flipped(self) -> bool:
        return bool(self._task.engine.Reverse)

    @QtCore.Property(bool, notify=changed)
    def alongPath(self) -> bool:  # noqa: N802 - QML API
        return self._task.attached and self._way().along_path

    @QtCore.Property(str, notify=changed)
    def pathText(self) -> str:  # noqa: N802 - QML API
        return "%g" % float(self._task.engine.Parameter)

    @QtCore.Property(str, constant=True)
    def owner(self) -> str:
        """The object, for its fields' expressions: "Document#Name"."""
        obj = self._task.obj
        return "%s#%s" % (obj.Document.Name, obj.Name)

    @QtCore.Property(str, notify=changed)
    def pathExpression(self) -> str:  # noqa: N802 - QML API
        return self._task.expression_of(PATH, "")

    @QtCore.Property(list, notify=changed)
    def offsetExpressions(self) -> list[str]:  # noqa: N802 - QML API
        return [self._task.expression_of(OFFSET, part)
                for part in OFFSET_PARTS]

    @QtCore.Property(list, notify=changed)
    def offset(self) -> list[str]:
        return [_quantity(value, LENGTH if index < MOVES else ANGLE)
                for index, value in enumerate(self._task.offset())]

    @QtCore.Property(bool, notify=changed)
    def offsetUsed(self) -> bool:  # noqa: N802 - QML API
        return any(abs(v) > 1e-9 for v in self._task.offset())

    @QtCore.Property(bool, notify=changed)
    def turns(self) -> bool:
        """The way sets the orientation, so a turn has an effect."""
        return self._task.engine.Mode != "Translate"

    # -- what may be done --

    @QtCore.Slot()
    def pick(self) -> None:
        def start() -> None:
            self._task.picking = True
            self.changed.emit()
        self.later(start)

    @QtCore.Slot()
    def stopPicking(self) -> None:  # noqa: N802 - QML API
        self.later(self._task.stop_picking)

    @QtCore.Slot(int)
    def removeReference(self, index: int) -> None:  # noqa: N802
        self.later(lambda: self._task.remove(index))

    @QtCore.Slot(str)
    def chooseVariant(self, mode: str) -> None:  # noqa: N802 - QML API
        self.later(lambda: self._task.choose_mode(mode))

    @QtCore.Slot(bool)
    def setFlipped(self, on: bool) -> None:  # noqa: N802 - QML API
        self.later(lambda: self._task.set_flipped(on))

    @QtCore.Slot(str, result=bool)
    def setPath(self, text: str) -> bool:  # noqa: N802 - QML API
        if not self._readable(text, None):
            return False
        self.later(lambda: self._task.set_path(text))
        return True

    @QtCore.Slot(int, str, result=bool)
    def setOffset(self, index: int, text: str) -> bool:  # noqa: N802
        if not self._readable(text, LENGTH if index < MOVES else ANGLE):
            return False
        self.later(lambda: self._task.set_offset(index, text))
        return True

    def _readable(self, text: str, unit: str | None) -> bool:
        """A value in `unit`, or "=..." that works out on the object."""
        if text.strip().startswith("="):
            obj = self._task.obj
            try:
                obj.evalExpression(expressions.prepared(obj, text))
            except Exception:  # noqa: BLE001 - the field reverts
                return False
            return True
        if unit is None:
            return units.internal_value(text) is not None
        return units.internal_value(text, unit) is not None

    @QtCore.Slot()
    def resetOffset(self) -> None:  # noqa: N802 - QML API
        self.later(self._task.reset_offset)

    @QtCore.Slot()
    def detach(self) -> None:
        self.later(self._task.detach)

    @QtCore.Slot(float, float, float)
    def openWays(self, x: float, y: float, width: float) -> None:  # noqa: N802
        """The ways as a menu under the field: it may reach past the panel.

        Shown on a later turn: QML's handler must have returned first.
        """
        self.later(lambda: self._menu(x, y, width))

    def _menu(self, x: float, y: float, width: float) -> None:
        task = self._task
        view = task.form
        menu = QtWidgets.QMenu(view)
        menu.setMinimumWidth(int(width))
        chosen: dict[Any, str] = {}
        rows = attach_ways.ways(task.engine.ImplementedModes,
                                task.suggestion, task.engine.Mode)
        heading = ""
        for row in rows:
            section = translate("Nxt", "Fits your picks") if row["fits"] \
                else translate("Nxt", "Needs other picks")
            if task.engine.References and section != heading:
                menu.addSection(section)
                heading = section
            label = self._label(attach_ways.way_by_key(row["key"]))
            if row["needs"]:
                label = "%s    (%s)" % (label, translate("Nxt", "add %1")
                                        .replace("%1", attach_ways.needs_text(
                                            row["needs"], self._word)))
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(row["current"])
            chosen[action] = row["key"]
        picked = menu.exec(view.mapToGlobal(QtCore.QPoint(int(x), int(y))))
        menu.deleteLater()
        key = chosen.get(picked, "")
        if key:
            task.choose_way(key)

    # -- helpers --

    @staticmethod
    def _word(text: str) -> str:
        return translate("Nxt", text) if text else ""

    def _label(self, way: attach_ways.Way) -> str:
        """Nxt's name for the way, else FreeCAD's translated mode name.

        FreeCAD's for a mode Nxt doesn't group: a datum line's or point's.
        """
        if attach_ways.named(way):
            return self._word(way.label)
        try:
            info = self._task.engine.getModeInfo(way.key)
            return str(info.get("UserFriendlyName") or way.label)
        except Exception:  # noqa: BLE001 - no Gui strings: FreeCAD's name
            return way.label

    @staticmethod
    def _mode_way(mode: str) -> attach_ways.Way:
        return attach_ways.way_of(mode)

    def _way(self) -> attach_ways.Way:
        return self._mode_way(self._task.wanted or self._task.engine.Mode)


def open_for(obj: Any) -> bool:
    """Show the panel for `obj`; False if another task is open or fails."""
    if Gui.Control.activeDialog() or not make_attachable(obj):
        return False
    try:
        task = AttachTask(obj)
    except Exception:  # noqa: BLE001 - FreeCAD's editor is the fallback
        log.error("could not open the attachment panel")
        with contextlib.suppress(Exception):
            obj.Document.abortTransaction()
        return False
    Gui.Control.showDialog(task)
    return True
