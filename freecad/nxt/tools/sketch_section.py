"""Sketcher's section view, drawn by Nxt's section while a sketch is edited.

Sketcher's section view is the 3D view's global clip plane: drawn
outside the model, it leaves the ambient occlusion's depth pass the whole
shape, which shows as a ghost of the part cut away, and it has no filled
cut. While a sketch with SectionView on is edited, Nxt hides that plane
and cuts the view with its own section on the sketch's plane instead:
each solid clipped in its own view provider, the cut capped and hatched.

The section is temporary: no object in the document, nothing to undo,
no frame or handle (the plane is the sketch's). It keeps the side
Sketcher keeps, behind the sketch. SectionView itself is left as
Sketcher set it, so files and FreeCAD's own behaviour are unchanged.
"""

from __future__ import annotations

import contextlib
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..core import log, settings
from ..core.qt import QtCore
from . import sketch_display

SKETCH_TYPE = "Sketcher::SketchObject"
COMMAND = "Sketcher_ViewSection"
#: How often an edited sketch's SectionView is looked at, in ms: it can
#: change from the property view or a macro as well as the command.
POLL_MS = 150
#: How much of the model behind the cap shows through it, 0-1: enough to
#: see and pick its edges, as for external geometry.
SEE_THROUGH = 0.3


def edited_sketch_view() -> Any:
    """The view provider of the sketch being edited, or None."""
    with contextlib.suppress(Exception):
        gui_doc: Any = Gui.ActiveDocument
        editing: Any = gui_doc.getInEdit() if gui_doc is not None else None
        if editing is not None and editing.Object.isDerivedFrom(SKETCH_TYPE):
            return editing
    return None


def sketch_plane(gui_doc: Any) -> tuple[Any, Any, Any]:
    """The edited sketch's (normal, point, x axis), in world space.

    From the editing transform, which holds the sketch's placement in
    the edit's context: links and nested parts included.
    """
    placement = App.Placement(gui_doc.EditingTransform)
    turn = placement.Rotation
    return (turn.multVec(App.Vector(0, 0, 1)), placement.Base,
            turn.multVec(App.Vector(1, 0, 0)))


def kept_normal(sketch_normal: Any) -> Any:
    """The section's normal: Sketcher keeps the side behind the sketch.

    A section keeps the side its normal points to.
    """
    return App.Vector(sketch_normal) * -1.0


def _new_section(view: Any, doc: Any, gui_doc: Any) -> Any:
    from . import section_view
    normal, point, x_axis = sketch_plane(gui_doc)
    keep = kept_normal(normal)
    section = section_view.Section(view, doc, keep, exact_cut=False)
    section.set_plane(keep, point, x_axis)
    section.set_editing(False)
    section.see_through(SEE_THROUGH)
    return section


class _EditObserver:
    """Gui document signals: a sketch's edit starting or ending.

    Only these two: a Gui observer with slotChangedObject breaks Python
    view providers (see the pitfalls).
    """

    def __init__(self, owner: SketchSection) -> None:
        self.owner = owner

    def slotInEdit(self, _view_provider: Any) -> None:  # noqa: N802
        self.owner.soon()

    def slotResetEdit(self, _view_provider: Any) -> None:  # noqa: N802
        self.owner.soon()


class SketchSection(QtCore.QObject):
    """Nxt's section in place of Sketcher's, for as long as Nxt runs."""

    def __init__(self, parent: QtCore.QObject | None = None,
                 make_section: Any = _new_section) -> None:
        super().__init__(parent)
        self._make_section = make_section
        #: The caps' see-through as last set (_new_section sets it first).
        self._see_through = SEE_THROUGH
        self.section: Any = None
        self.view: Any = None
        self.observer: _EditObserver | None = None
        self._actions: list[Any] = []
        self.poll = QtCore.QTimer(self)
        self.poll.setInterval(POLL_MS)
        self.poll.timeout.connect(self.sync)
        self.prompt = QtCore.QTimer(self)
        self.prompt.setSingleShot(True)
        self.prompt.setInterval(0)
        self.prompt.timeout.connect(self.sync)

    def install(self) -> None:
        self.observer = _EditObserver(self)
        Gui.addDocumentObserver(self.observer)
        self.sync()

    def remove(self) -> None:
        self.poll.stop()
        self.prompt.stop()
        self._unhook_command()
        if self.observer is not None:
            with contextlib.suppress(Exception):
                Gui.removeDocumentObserver(self.observer)
            self.observer = None
        self._end()

    def soon(self) -> None:
        self.prompt.start()

    def sync(self, *_checked: Any) -> None:
        """Bring the section in line with the edited sketch's SectionView."""
        try:
            self._sync()
        except Exception:  # noqa: BLE001 - called from timers and FreeCAD
            log.error("could not follow Sketcher's section view")

    def _sync(self) -> None:
        sketch_view = edited_sketch_view()
        if sketch_view is None:
            self.poll.stop()
            self._unhook_command()
            self._end()
            return
        self._hook_command()
        if not self.poll.isActive():
            self.poll.start()
        if not getattr(sketch_view, "SectionView", False):
            if self.section is not None and self.view.hasClippingPlane():
                # The command toggles Sketcher's plane too: hidden here
                # while the section was on, it came back as that went off.
                self.view.toggleClippingPlane(0)
            self._end()
            return
        gui_doc: Any = Gui.ActiveDocument
        view: Any = gui_doc.ActiveView
        if view.hasClippingPlane():
            view.toggleClippingPlane(0)     # Sketcher's, in its first frame
        if self.section is None:
            self.section = self._make_section(view, gui_doc.Document,
                                              gui_doc)
            self.view = view
        if hasattr(self.section, "set_cap_look"):
            self._follow_display(self.section)

    def _follow_display(self, section: Any) -> None:
        """The sketch pill's display settings, on the section's caps."""
        section.set_cap_look(bool(settings.get("SketchCapHatched")),
                             bool(settings.get("SketchCapShown")))
        grey = sketch_display.model_lightness()
        section.tint_caps((grey,) * 3 if settings.get("SketchModelMuted")
                          else None)
        see_through = (0.0 if settings.get("SketchCapOpaque")
                       else SEE_THROUGH)
        if see_through != self._see_through:
            self._see_through = see_through
            section.see_through(see_through)

    def _end(self) -> None:
        section, self.section = self.section, None
        self._see_through = SEE_THROUGH
        self.view = None
        if section is not None:
            section.remove()

    # Sketcher's command toggles SectionView and clips at once: following
    # its click in the same turn leaves no frame with Sketcher's plane.

    def _hook_command(self) -> None:
        if self._actions:
            return
        with contextlib.suppress(Exception):    # Sketcher not loaded yet
            command: Any = Gui.Command.get(COMMAND)
            actions: list[Any] = list(command.getAction() or ())
            for action in actions:
                action.triggered.connect(self.sync)
                self._actions.append(action)

    def _unhook_command(self) -> None:
        actions, self._actions = self._actions, []
        for action in actions:
            with contextlib.suppress(RuntimeError, TypeError):
                action.triggered.disconnect(self.sync)
