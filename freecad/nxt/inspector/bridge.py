"""The QObject the Property Inspector's QML talks to."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..app import i18n
from ..core import property_kinds
from ..core.qt import QtCore, QtWidgets
from ..tools import multi_transform, task_sync, variant
from . import layout as inspector
from . import live, variables
from . import templates as inspector_templates

#: An attachment's references: picked as its own editor picks them.
SUPPORT = "AttachmentSupport"

#: Selection and undo counts are polled; both are cheap to read.
POLL_MS = 250


def _in_edit() -> Any:
    """The document object open in a task dialog, if any."""
    try:
        doc = Gui.ActiveDocument
        vp = doc.getInEdit() if doc is not None else None
        return getattr(vp, "Object", None)
    except Exception:
        return None


def _alive(obj: Any) -> bool:
    """Not deleted.

    A closing document takes its objects before its views and panels,
    which may still ask after them.
    """
    try:
        return bool(obj.Name)
    except Exception:
        return False


def _whole_sketches(pairs: list[tuple[Any, str]]) -> list[tuple[Any, str]]:
    """A sketch picked by its elements stands for the whole sketch."""
    from ..tools.editing import is_sketch
    out: list[tuple[Any, str]] = []
    for obj, sub in pairs:
        pair = (obj, "") if is_sketch(obj) else (obj, sub)
        if all(p[0] is not pair[0] or p[1] != pair[1] for p in out):
            out.append(pair)
    return out


BODY = "PartDesign::Body"


def _whole_bodies(pairs: list[tuple[Any, str]],
                  owners: list[Any]) -> list[tuple[Any, str]]:
    """A pick inside a Body stands for the Body; never an owner's own."""
    own = {getattr(getattr(o, "_Body", None), "Name", "") for o in owners}
    out: list[tuple[Any, str]] = []
    for obj, _sub in pairs:
        body = obj if obj.TypeId == BODY else (
            getattr(obj, "_Body", None) or obj)
        if body.Name not in own and all(p[0] is not body for p in out):
            out.append((body, ""))
    return out


def _say(objects: list[Any], message: str) -> None:
    """Tell the user, beside the model, why an edit did not take."""
    from ..app import services
    doc = getattr(objects[0], "Document", None) if objects else None
    services.toast(doc, message, undoable=False)


class InspectorBridge(QtCore.QObject):
    """Serves `inspector.describe` for the selection, and applies edits."""

    changed = QtCore.Signal()
    #: The cards are others, or stand elsewhere: QML builds them anew.
    laidOut = QtCore.Signal()
    #: The cards stand; these of their specs changed, by place (live.py).
    updated = QtCore.Signal("QVariantMap")   # type: ignore[arg-type]
    noticeChanged = QtCore.Signal()
    focusedChanged = QtCore.Signal()
    nativeRequested = QtCore.Signal(str)

    def __init__(self, parent: QtCore.QObject | None = None,
                 task: bool = False,
                 target: Callable[[], Any] | None = None) -> None:
        super().__init__(parent)
        #: In a task of Nxt's own: what it edits, rather than FreeCAD's
        #: object in edit.
        self._target = target
        #: Inside a task dialog (task_layout.py): the object it edits,
        #: never the selection; the Data tab, a template's cards only.
        self._task = task
        self._groups: list[dict[str, Any]] = []
        #: What is wrong with the object, shown above its cards.
        self._notice = ""
        self._focused = ""
        #: The objects last laid out, by name.
        self._shown: tuple[str, ...] = ()
        #: How many times the cards were laid out.
        self._layout = 0
        #: Per panel list picking its reference: the item chosen before,
        #: its "Select reference..." item, and what has been picked.
        self._picks: dict[str, dict[str, str]] = {}
        self._title = ""
        self._tab = inspector.DATA
        self._filter = ""
        self._opened: dict[str, bool] = {}
        self._signature: tuple[Any, ...] = ()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._edits: list[Callable[[], None]] = []
        # Edits run on the next event-loop turn: applying one recomputes
        # and rebuilds the cards, which must not destroy the field whose
        # QML handler is still running (QML aborts).
        self._edit_timer = QtCore.QTimer(self)
        self._edit_timer.setSingleShot(True)
        self._edit_timer.setInterval(0)
        self._edit_timer.timeout.connect(self._apply_edits)
        #: While picking for a link: its property and whose it is.
        self._picking = ""
        self._pick_for: list[Any] = []
        #: A MultiTransform's open step: None for its first, "" for none.
        self._step: str | None = None

    # -- lifetime --

    def start(self) -> None:
        i18n.on_change(self.refresh)
        self._signature = ()
        self._poll()
        self._timer.start()

    def stop(self) -> None:
        self._end_pick()
        self._timer.stop()

    def _objects(self) -> list[Any]:
        return [o for o in self._wanted() if _alive(o)]

    def _wanted(self) -> list[Any]:
        if self._picking:
            return list(self._pick_for)
        if self._task:
            editing = self._target() if self._target else _in_edit()
            return [] if editing is None else [editing]
        try:
            return list(Gui.Selection.getSelection())
        except Exception:
            return []

    def _poll(self) -> None:
        if self._picking:
            self._take_picks()
        objects = self._objects()
        doc = App.ActiveDocument
        signature = (tuple(o.Name for o in objects),
                     getattr(doc, "UndoCount", 0),
                     getattr(doc, "RedoCount", 0))
        if signature != self._signature:
            self._signature = signature
            self.refresh(objects)
        elif self._task:
            # A task dialog changes the feature without an undo step.
            self.refresh(objects, quiet=True)

    def refresh(self, objects: list[Any] | None = None,
                quiet: bool = False) -> None:
        """Show the object as it is; `quiet`: only if something changed.

        Values change where they stand. Cards that are not the same any
        more are laid out again, which takes a field typed in away.
        """
        objects = self._objects() if objects is None else objects
        shown = tuple(str(getattr(o, "Name", "")) for o in objects)
        same = shown == self._shown
        if not same:
            # Another object: no field of the last one's is given back.
            self._shown = shown
            self._set_focused("")
        before = self._groups
        self._groups = inspector.describe(objects, self._tab, self._filter)
        if self._task:
            self._groups = [g for g in self._groups if g.get("template")]
            if len(objects) == 1:
                lists = task_sync.combos(objects[0])
                self._follow_picks(lists)
                task_sync.as_combo(
                    self._groups, lists,
                    {p: pick["picked"] for p, pick in self._picks.items()})
                task_sync.mark_panel_picks(self._groups, objects[0])
                if multi_transform.is_multi(objects[0]):
                    self._groups = multi_transform.compose(
                        objects[0], self._groups,
                        self._open_step(objects[0]),
                        lambda o: inspector.describe(o, inspector.DATA),
                        self._opened)
                self._groups = multi_transform.with_count(objects[0],
                                                          self._groups)
        self._set_notice(objects)
        for group in self._groups:
            if group["name"] in self._opened and not self._filter \
                    and "step" not in group:
                group["open"] = self._opened[group["name"]]
        names = [o.Label for o in objects]
        if not names:
            self._title = ""
        elif len(names) == 1:
            self._title = names[0]
        else:
            self._title = "%s · %d selected" % (", ".join(names[:2]),
                                                len(names))
        live.tag(self._groups, self._layout)
        if quiet and self._groups == before:
            return
        changes = live.changes(before, self._groups) if same else None
        if changes is None:
            self._layout += 1
            live.tag(self._groups, self._layout)
            self.laidOut.emit()
        self.changed.emit()
        if changes is not None:
            self.updated.emit(changes)

    # -- what QML reads --

    def _set_notice(self, objects: list[Any]) -> None:
        notice = ""
        if self._picks:
            wrong = task_sync.not_an_axis()
            if wrong:
                notice = ("%s can't give an axis: pick a straight edge, a "
                          "circle, a flat face or an axis." % wrong)
        if not notice and len(objects) == 1:
            obj = objects[0]
            if "Invalid" in (getattr(obj, "State", None) or ()):
                try:
                    notice = str(obj.getStatusString())
                except Exception:
                    notice = "This feature failed to recompute."
        if notice != self._notice:
            self._notice = notice
            self.noticeChanged.emit()

    def _get_focused(self) -> str:
        return self._focused

    def _set_focused(self, name: str) -> None:
        if name != self._focused:
            self._focused = name
            self.focusedChanged.emit()

    #: The property whose field has the keyboard: a rebuild of the cards
    #: (Two sides adds one) gives it back, so arrows keep working.
    focused = QtCore.Property(str, _get_focused, _set_focused,
                              notify=focusedChanged)

    @QtCore.Property(str, notify=noticeChanged)
    def notice(self) -> str:
        return self._notice

    @QtCore.Property(list, notify=laidOut)
    def groups(self) -> list[dict[str, Any]]:
        return self._groups

    @QtCore.Property(str, notify=changed)
    def title(self) -> str:
        return self._title

    @QtCore.Property(str, notify=changed)
    def tab(self) -> str:
        return self._tab

    @QtCore.Property(str, notify=changed)
    def owner(self) -> str:
        """Expression owner "Document#Name"; empty on the View tab."""
        objects = self._objects()
        if not objects or self._tab != inspector.DATA:
            return ""
        obj = objects[0]
        return "%s#%s" % (obj.Document.Name, obj.Name)

    @QtCore.Property(str, notify=changed)
    def picking(self) -> str:
        """The link property picks in the tree or 3D view go to, if any."""
        return self._picking

    @QtCore.Property(bool, notify=changed)
    def several(self) -> bool:
        return len(self._objects()) > 1

    # -- what QML does --

    @QtCore.Slot(str)
    def setTab(self, tab: str) -> None:
        self._tab = tab
        self.refresh()

    @QtCore.Slot(str)
    def setFilter(self, text: str) -> None:
        self._filter = text
        self.refresh()

    @QtCore.Slot(str, bool)
    def setGroupOpen(self, name: str, opened: bool) -> None:
        if any(g.get("step", {}).get("name") == name for g in self._groups):
            # One step open at a time: opening one closes the rest.
            self._step = name if opened else ""
            self._refresh_later()
            return
        # Keyed by name so a group stays open across selections.
        self._opened[name] = opened
        for group in self._groups:
            for card in (group, *(group.get("sections") or ())):
                if card.get("name") == name:
                    card["open"] = opened       # as it now stands

    def _open_step(self, obj: Any) -> str:
        names = [s.Name for s in multi_transform.steps(obj)]
        if self._step is None or (self._step and self._step not in names):
            return names[0] if names else ""
        return self._step

    # -- a MultiTransform's steps --

    @QtCore.Slot(str, int)
    def moveStep(self, name: str, to: int) -> None:  # noqa: N802
        self._defer(lambda: self._on_multi(
            lambda obj: multi_transform.move_step(obj, name, to)))

    @QtCore.Slot(str)
    def removeStep(self, name: str) -> None:  # noqa: N802
        self._defer(lambda: self._on_multi(
            lambda obj: multi_transform.remove_step(obj, name)))

    def _on_multi(self, change: Callable[[Any], Any]) -> None:
        objects = self._objects()
        if len(objects) == 1 and multi_transform.is_multi(objects[0]):
            change(objects[0])
            self.refresh()

    def _defer(self, edit: Callable[[], None]) -> None:
        self._edits.append(edit)
        self._edit_timer.start()

    def apply_pending(self) -> None:
        """Make the edits still waiting, now: a dialog is about to close."""
        self._edit_timer.stop()
        self._apply_edits()

    def _apply_edits(self) -> None:
        edits, self._edits = self._edits, []
        for edit in edits:
            edit()

    @QtCore.Slot(str, "QVariant", str)
    def setValue(self, prop: str, value: Any, unit: str) -> None:
        self._defer(lambda: self._set_value(prop, value, unit))

    def _set_value(self, prop: str, value: Any, unit: str) -> None:
        objects = self._objects()
        if prop == multi_transform.ADD:
            if value and len(objects) == 1:
                self._step = multi_transform.add_step(
                    objects[0], str(value), self._open_step(objects[0]))
                self.refresh()
            return
        objects, prop = multi_transform.route(objects, prop)
        if prop == inspector_templates.VARIANT:
            if len(objects) == 1:
                variant.choose(objects[0], str(value))
            return
        edits: list[tuple[str, Any]] = [(prop, value)]
        if self._tab == inspector.DATA:
            coupled = inspector_templates.coupled(
                inspector_templates.for_objects(objects), objects, prop,
                value)
            if coupled is not None:
                edits = coupled
            if not edits:
                return
            self._remember_pick(objects, prop, value)
            # Open task panels take the edit so previews follow.
            rest = [(p, v) for p, v in edits
                    if not task_sync.set_in_task(
                        objects, p, v, unit if p == prop else "")]
            if not rest:
                self._recompute(objects)
                self.refresh()
                return
            edits = rest
        problems: list[str] = []
        if inspector.apply_many(
                objects, [(p, v, unit if p == prop else "")
                          for p, v in edits], self._tab, problems=problems,
                in_task=self._task):
            self.refresh()
        elif problems:
            _say(objects, problems[0])
            self.refresh()          # the field shows the value it kept

    # -- a VarSet's variables (templates: variables = true) --

    def _refresh_later(self) -> None:
        # Not while QML is still in the call: the rebuild would destroy
        # the field that asked before it could close its form.
        QtCore.QTimer.singleShot(0, self.refresh)

    def _sole(self) -> Any:
        objects = self._objects()
        return objects[0] if len(objects) == 1 else None

    @QtCore.Slot(str, str, str, result=str)
    def editVariable(self, prop: str, name: str, tip: str) -> str:
        """Rename a variable and set its tooltip; "" or why not."""
        obj = self._sole()
        if obj is None:
            return "Select one variable set."
        why = variables.edit(obj, prop, name, tip)
        if not why:
            self._refresh_later()
        return why

    @QtCore.Slot(str, str, "QVariant", str, result=str)
    def addVariable(self, type_id: str, name: str, value: str | bool,
                    tip: str) -> str:
        """Add a variable to the selected VarSet; "" or why not."""
        obj = self._sole()
        if obj is None:
            return "Select one variable set."
        why = variables.add(obj, type_id, name, value, tip)
        if not why:
            self._refresh_later()
        return why

    @QtCore.Slot(str, result=str)
    def removeVariable(self, prop: str) -> str:
        """Delete a variable from the selected VarSet; "" or why not."""
        obj = self._sole()
        if obj is None:
            return "Select one variable set."
        why = variables.remove(obj, prop)
        if not why:
            from ..app import services
            services.toast(obj.Document, i18n.translate(
                "Nxt", "Deleted %s from %s") % (prop, obj.Label))
            self._refresh_later()
        return why

    @QtCore.Slot(result="QVariantList")
    def variableTypes(self) -> list[dict[str, str]]:
        """The types a new variable may have."""
        return [{"id": t, "label": label, "example": example,
                 "kind": property_kinds.kind_of(t)}
                for t, label, example in variables.TYPES]

    @QtCore.Slot(str, int, result=float)
    def wheelStep(self, unit: str, modifiers: int) -> float:  # noqa: N802
        """One wheel notch on a field of `unit`, as the drag handles step."""
        from ..tools import gizmos
        return gizmos.wheel_step(gizmos.read(), unit, modifiers)

    def _remember_pick(self, objects: list[Any], prop: str,
                       value: Any) -> None:
        """Choosing a list's "Select reference...": keep what it was.

        Any other choice ends its picking.
        """
        if len(objects) != 1:
            return
        lists = task_sync.combos(objects[0])
        if prop not in lists:
            return
        items, current = lists[prop]
        select = task_sync.select_item(items)
        if select and str(value) == select:
            if prop not in self._picks:
                self._picks[prop] = {"before": current, "select": select,
                                     "picked": ""}
        else:
            self._picks.pop(prop, None)

    def _follow_picks(self, lists: dict[str, tuple[list[str], str]]
                      ) -> None:
        """A pick the panel took ends the picking, as in FreeCAD (#264).

        The panel leaves picking once it takes one and lists the pick;
        sent back to "Select reference...", OK would keep no reference.
        """
        for prop, pick in list(self._picks.items()):
            if prop not in lists or lists[prop][1] != pick["select"]:
                self._picks.pop(prop)

    @staticmethod
    def _recompute(objects: list[Any]) -> None:
        """The feature again, as its panel's own preview does."""
        for obj in objects:
            with contextlib.suppress(Exception):
                doc = obj.Document
                if hasattr(doc, "recomputeFeature"):
                    doc.recomputeFeature(obj)
                else:
                    obj.recompute()

    @QtCore.Slot(str, str)
    def openLink(self, prop: str, key: str) -> None:  # noqa: N802
        """A chip double-clicked: a sketch opens for editing."""
        self._defer(lambda: self._open_link(prop, key))

    def _open_link(self, prop: str, key: str) -> None:
        from ..tools import editing
        objects, prop = multi_transform.route(self._objects(), prop)
        if not objects:
            return
        try:
            target = inspector.link_items(
                getattr(objects[0], prop))[int(key)][0]
        except (AttributeError, IndexError, ValueError):
            return
        if editing.is_sketch(target):
            editing.edit_sketch(target)

    @QtCore.Slot(str, str)
    def removeLink(self, prop: str, key: str) -> None:
        if prop.endswith(task_sync.PICKING):
            pick = self._picks.get(prop[:-len(task_sync.PICKING)])
            if pick is not None:
                pick["picked"] = ""
                self.refresh()
            return
        self._defer(lambda: self._remove_link(prop, key))

    def _remove_link(self, prop: str, key: str) -> None:
        objects, prop = multi_transform.route(self._objects(), prop)
        if inspector.edit_links(objects, prop, remove=key,
                                in_task=self._task):
            self._tell_task(objects, prop)
            self.refresh()

    @QtCore.Slot(str)
    def pickLinks(self, prop: str) -> None:
        """Start, or with the same property end, picking for a link.

        A panel list's reference row ends its picking with what it holds,
        or with what the list had before if nothing was picked.
        """
        if prop.endswith(task_sync.PICKING):
            listed = prop[:-len(task_sync.PICKING)]
            pick = self._picks.pop(listed, None)
            objects = self._objects()
            chosen = pick["picked"] or pick["before"] if pick else ""
            if chosen and task_sync.set_in_task(objects, listed, chosen):
                self._recompute(objects)
            self.refresh()
            return
        owners = self._objects()
        objects, real = multi_transform.route(owners, prop)
        if self._task and len(objects) == 1:
            if task_sync.panel_picks(objects[0], real):
                task_sync.stop_panel_pick(objects[0], real)     # its ✓
                self.refresh()
                return
            if task_sync.start_panel_pick(objects[0], real):
                self.refresh()
                return
        if self._picking:
            done = self._picking == prop
            self._end_pick()
            if done:
                return
        if not objects or self._tab != inspector.DATA:
            return
        # Whose cards stay shown; a step's field picks for the step.
        self._picking, self._pick_for = prop, owners
        Gui.Selection.clearSelection()
        self.changed.emit()

    def _take_picks(self) -> None:
        objects, prop = multi_transform.route(self._pick_for, self._picking)
        if prop == SUPPORT and len(objects) == 1:
            self._take_support(objects[0])
            return
        try:
            picked = list(Gui.Selection.getSelectionEx())
        except Exception:
            return
        if not picked:
            return
        Gui.Selection.clearSelection()
        mine = {o.Name for o in [*self._pick_for, *objects]}
        pairs = [(sel.Object, sub) for sel in picked
                 if sel.Object.Name not in mine
                 for sub in (list(sel.SubElementNames) or [""])]
        template = inspector_templates.for_objects(objects)
        item = template.item(prop) if template is not None else None
        if item is not None and item.whole:
            pairs = _whole_sketches(pairs)
        elif item is not None and item.body:
            pairs = _whole_bodies(pairs, objects)
        single = self._task and task_sync.is_reference(objects, prop)
        if pairs and inspector.edit_links(objects, prop,
                                          add=pairs[-1:] if single else pairs,
                                          in_task=self._task, single=single):
            self._tell_task(objects, prop)
            if single:
                self._end_pick()
            self.refresh()

    def _take_support(self, obj: Any) -> None:
        """Picks for an attachment, as its own editor takes them.

        Kept from the object's container down, so the placements of the
        containers between count; a way that has all it takes (Plane
        face: one face) moves to the new pick instead of adding it.
        """
        from ..tools import attach_task
        try:
            picked = list(Gui.Selection.getSelectionEx("", 0))
        except Exception:
            return
        if not picked:
            return
        Gui.Selection.clearSelection()
        pairs = [ref for sel in picked
                 for sub in (list(sel.SubElementNames) or [""])
                 for ref in [attach_task.reference(
                     obj.Document, sel.ObjectName, sub, obj)]
                 if ref is not None]
        if not pairs:
            return
        held = len(inspector.link_items(getattr(obj, SUPPORT)))
        most = attach_task.most_references(attach_task.engine_of(obj),
                                           str(obj.MapMode))
        if 0 < most <= held:
            replaced = inspector.link_items(getattr(obj, SUPPORT))[:-1]
            pairs = replaced + pairs[-1:]
            single = True
        else:
            single = False
        if inspector.edit_links([obj], SUPPORT, add=pairs,
                                in_task=self._task, single=single):
            self._tell_task([obj], SUPPORT)
            self.refresh()

    def _tell_task(self, objects: list[Any], prop: str) -> None:
        """The panel's own field takes the link, or OK writes back its own."""
        if self._task and len(objects) == 1:
            task_sync.reference_to_task(objects[0], prop)
            task_sync.list_to_task(objects[0], prop)

    def _end_pick(self) -> None:
        if not self._picking:
            return
        objects, self._picking, self._pick_for = self._pick_for, "", []
        with contextlib.suppress(Exception):
            Gui.Selection.clearSelection()
            for obj in objects:
                Gui.Selection.addSelection(obj)
        self.changed.emit()

    @QtCore.Slot()
    def endPick(self) -> None:  # noqa: N802 - QML API
        self._end_pick()

    @QtCore.Slot(str, str, str)
    def setPart(self, prop: str, part: str, text: str) -> None:
        self._defer(lambda: self._set_part(prop, part, text))

    @QtCore.Slot(str, "QVariantList")
    def setParts(self, prop: str, parts: list[Any]) -> None:  # noqa: N802
        """Several components typed before one was entered, together."""
        edits = [(str(path), str(text)) for path, text in parts]
        self._defer(lambda: self._set_parts(prop, edits))

    def _set_parts_in_task(self, prop: str,
                           parts: list[tuple[str, str]]) -> bool:
        """An open panel's vector fields take the edit, as OK reads them."""
        objects, prop = multi_transform.route(self._objects(), prop)
        if self._tab != inspector.DATA \
                or not task_sync.set_parts_in_task(objects, prop, parts):
            return False
        self._recompute(objects)
        self.refresh()
        return True

    def _set_parts(self, prop: str, parts: list[tuple[str, str]]) -> None:
        if self._set_parts_in_task(prop, parts):
            return
        objects, prop = multi_transform.route(self._objects(), prop)
        if inspector.apply_parts(objects, prop, parts, self._tab,
                                 in_task=self._task):
            self.refresh()

    def _set_part(self, prop: str, part: str, text: str) -> None:
        if self._set_parts_in_task(prop, [(part, text)]):
            return
        objects, prop = multi_transform.route(self._objects(), prop)
        if inspector.apply(objects, prop, text, self._tab, part=part,
                           in_task=self._task):
            self.refresh()

    @QtCore.Slot(str, str)
    def pickColour(self, prop: str, current: str) -> None:
        from ..core.qt import QtGui
        colour = QtWidgets.QColorDialog.getColor(
            QtGui.QColor(current or "#808080"),
            Gui.getMainWindow(), inspector.label_for(prop))
        if colour.isValid():
            self.setValue(prop, colour.name(), "")

    @QtCore.Slot(str)
    def editNative(self, prop: str) -> None:
        """Hand one property to FreeCAD's own editor."""
        self.nativeRequested.emit(prop)
