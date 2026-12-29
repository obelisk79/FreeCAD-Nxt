"""Real-time ambient occlusion in every 3D view (setting: AmbientOcclusion).

The effect's composite (ao_pipeline.py) sits right after the selection
root of each view, and a node first in the view draws its passes. A
poll keeps it in line with what cannot be observed from Python (the
view's size, its camera node), rebuilding only when its signature
changes; document signals mark the model's mirror and the
automatic radius stale. A sensor on each camera pauses the effect, or
drops it to its Interactive level, while the view is navigated.

The depth pass draws the view providers' roots (a "mirror" group per
document), never FreeCAD's on-top or editing roots, and leaves out of
them what ao_scene.py names.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..core import fc, log, settings
from ..core.qt import QtCore
from . import ao_lines, ao_pipeline, ao_scene, ao_temporal

VIEW_TYPE = "Gui::View3DInventor"
SKETCH_TYPE = "Sketcher::SketchObject"
SELECTION_ROOT = "SoFCUnifiedSelection"
#: Children of the selection root that are not the model: FreeCAD's
#: on-top selection, edit mode and dimensions stay clear of the effect.
NOT_MODEL_NAMES = frozenset({"GroupOnTop", "EditingRoot", "RootDimensions"})
NOT_MODEL_TYPES = frozenset({"EventCallback", "TransformSeparator",
                             "Environment", "DirectionalLight", "PointLight",
                             "SpotLight"})
#: FreeCAD 1.2+ keeps the view providers in a group of their own.
OBJECT_GROUP = "ObjectGroup"
#: What a view's size, camera and model are checked for, in ms.
POLL_MS = 400
#: Polls after a document change in which the model is searched again
#: for what the passes leave out: view providers can build their Origin
#: markers a little after the signal. Never on every poll: navigating
#: changes the markers' node ids, and each search costs pivy calls
#: enough to freeze the view for a second on a few bodies.
RECHECK_POLLS = 3
#: The setting AOSpread is a percentage of the model's diagonal.
PERCENT = 100.0
#: Properties whose change moves the model's bounding box.
VISIBILITY = "Visibility"
GEOMETRY_PROPERTIES = frozenset({"Shape", "Placement", VISIBILITY, "Mesh",
                                 "Points"})
#: Camera fields that navigation changes; clipping planes are refitted
#: by FreeCAD on model edits and do not count.
POSE_FIELDS = ("height", "heightAngle")
POSE_DIGITS = 6

#: AOWhileNavigating's values: keep the effect, use the Interactive level,
#: or switch it off until the camera has been still for AOResumeDelay.
KEEP, REDUCE, PAUSE = "keep", "reduce", "pause"
NAVIGATION = (KEEP, REDUCE, PAUSE)
QUALITIES = ("low", "medium", "high")


def display(mode: str, moving: bool) -> tuple[bool, int]:
    """Whether the effect shows, and at which level, for a camera state."""
    if moving and mode == PAUSE:
        return False, ao_pipeline.CHOSEN
    reduced = moving and mode == REDUCE
    return True, ao_pipeline.REDUCED if reduced else ao_pipeline.CHOSEN


def diagonal(box: tuple[float, ...] | None) -> float:
    """The length of the diagonal of bounding `box`; 0 when there is none."""
    if box is None:
        return 0.0
    low, high = box[:3], box[3:]
    return float(sum((b - a) ** 2 for a, b in zip(low, high)) ** 0.5)


def auto_radius(length: float, spread: float) -> float:
    """The radius: `spread` percent of a model's diagonal `length`.

    Two significant digits, so small edits keep the same effect.
    """
    radius = length * spread / PERCENT
    return float("%.1e" % radius) if radius > 0 else 0.0


def look(get: Callable[[str], Any]) -> ao_pipeline.Look:
    """The effect as the settings ask for it and this system can show."""
    quality = str(get("AOQuality"))
    line_px, point_px = ao_lines.widths()
    return ao_pipeline.Look(
        quality=quality if quality in QUALITIES else "medium",
        temporal=bool(get("AOTemporal")) and ao_temporal.available(),
        line_px=line_px, point_px=point_px,
        line_mask=bool(get("AOLineMask")),
        shared_context=bool(get("AOSharedContext")),
        interactive_level=str(get("AOWhileNavigating")) == REDUCE)


def address(node: Any) -> int:
    """The Coin node's C++ address: tells whether two wrappers match."""
    if node is None:
        return 0
    try:
        return int(node.this)
    except (AttributeError, TypeError, ValueError):
        return id(node)


def _type_name(node: Any) -> str:
    return str(node.getTypeId().getName().getString())


def _views() -> list[tuple[Any, Any]]:
    """(document, 3D view) for every 3D view of every open document."""
    views: list[tuple[Any, Any]] = []
    for name in App.listDocuments():
        doc = App.getDocument(name)
        with contextlib.suppress(Exception):
            gui_doc = Gui.getDocument(name)
            views.extend((doc, view)
                         for view in gui_doc.mdiViewsOfType(VIEW_TYPE))
    return views


def _selection_and_parent(view: Any) -> tuple[Any, Any]:
    """The view's selection root and the group holding it, or Nones."""
    from pivy import coin
    scene = view.getSceneGraph()
    root = scene
    if _type_name(scene) == SELECTION_ROOT:
        root = view.getViewer().getSoRenderManager().getSceneGraph()
    search = coin.SoSearchAction()
    search.setType(coin.SoType.fromName(SELECTION_ROOT))
    search.setInterest(coin.SoSearchAction.FIRST)
    search.apply(root)
    path = search.getPath()
    if path is None or path.getLength() < 2:
        return None, None
    return path.getTail(), path.getNodeFromTail(1)


def _sketch_in_edit(doc: Any) -> bool:
    """Whether a sketch of `doc` is being edited."""
    with contextlib.suppress(Exception):
        editing: Any = Gui.getDocument(doc.Name).getInEdit()
        return editing is not None and editing.Object.isDerivedFrom(
            SKETCH_TYPE)
    return False


def _model_roots(selection: Any) -> list[Any]:
    roots = []
    for i in range(selection.getNumChildren()):
        child = selection.getChild(i)
        name = child.getName().getString()
        if name == OBJECT_GROUP:
            roots.extend(_model_roots(child))
        elif (name not in NOT_MODEL_NAMES
              and _type_name(child) not in NOT_MODEL_TYPES):
            roots.append(child)
    return roots


def _viewport(view: Any) -> tuple[int, int]:
    region = view.getViewer().getSoRenderManager().getViewportRegion()
    width, height = region.getViewportSizePixels()
    return int(width), int(height)


def _pose(camera: Any) -> tuple[float, ...]:
    from pivy import coin
    values = list(camera.position.getValue().getValue())
    values += list(camera.orientation.getValue().getValue())
    for name in POSE_FIELDS:
        field = camera.getField(name)
        if field is not None:
            values.append(coin.cast(field, "SoSFFloat").getValue())
    return tuple(round(value, POSE_DIGITS) for value in values)


class Mirror:
    """The view provider roots of one document, as one group to draw."""

    def __init__(self) -> None:
        from pivy import coin
        self.group = coin.SoGroup()
        self.group.ref()
        # Sealed: the model's changes reach the effect's textures only at
        # a frame's start (settle), never mid-frame (FramePass).
        self.group.enableNotify(False)
        #: The selection root's child count when the roots were read:
        #: the section view adds and removes roots of its own there,
        #: without a document change.
        self.count = -1
        #: The model roots and their node ids when last passed on.
        self.mark: tuple[tuple[int, int], ...] | None = None
        self.stale = True
        #: The model's diagonal, measured once until the model changes.
        self.diagonal: float | None = None
        #: Bumped by every change to the model: its lines move too.
        self.version = 0
        #: Polls left in which to search the roots again (RECHECK_POLLS).
        self.recheck_due = 0
        self._drawn = ao_scene.Drawn(coin, address)
        #: The view providers' roots, and what the group draws of them:
        #: kept here, as pivy's getChild costs about 0.1 ms a call.
        self.roots: list[Any] = []
        self.children: list[Any] = []

    def refresh(self, selection: Any) -> bool:
        """Read the roots again; whether the passes draw other nodes."""
        self.count = selection.getNumChildren()
        self.roots = _model_roots(selection)
        self.stale = False
        return self.recheck()

    def recheck(self) -> bool:
        """Search again the roots that changed since they were searched.

        Returns whether the passes draw other nodes now.

        A view provider can build its Origin markers after the document
        signals that made the mirror stale: drawn by the passes, they
        flip their scale every frame and the view redraws without end.
        """
        drawn = self._drawn.of(self.roots)
        kept = [address(n) for n in self.children]
        if [address(n) for n in drawn] == kept:
            return False
        self.group.removeAllChildren()
        for node in drawn:
            self.group.addChild(node)
        self.children = drawn
        return True

    def settle(self) -> bool:
        """Pass the model's changes on to the textures; whether it changed.

        A root's node id changes with any change beneath it.
        """
        mark = tuple((address(child), child.getNodeId())
                     for child in self.children)
        if mark == self.mark:
            return False
        self.mark = mark
        self.group.enableNotify(True)
        self.group.touch()
        self.group.enableNotify(False)
        return True

    def measured_diagonal(self, view: Any) -> float:
        if self.diagonal is None:
            from pivy import coin
            width, height = _viewport(view)
            action = coin.SoGetBoundingBoxAction(
                coin.SbViewportRegion(max(width, 1), max(height, 1)))
            action.apply(self.group)
            box = action.getBoundingBox()
            corners = None if box.isEmpty() else (
                *box.getMin().getValue(), *box.getMax().getValue())
            self.diagonal = diagonal(corners)
        return self.diagonal

    def release(self) -> None:
        self.group.removeAllChildren()
        self.group.unref()
        self._drawn.clear()
        self.roots = []
        self.children = []


class ViewResources:
    """The GL helpers of one view, lent to each rebuild of its effect."""

    def __init__(self) -> None:
        self.accumulators: dict[str, ao_temporal.Accumulator] = {}
        self._lines: ao_lines.LineMask | None = None
        #: The live uniforms' values (ao_pipeline.RADIUS...), and the
        #: shader parameters of the current build that hold them.
        self.values: dict[str, float] = {}
        self.uniforms: dict[str, list[Any]] = {}

    def live(self, parameter: Any) -> Any:
        """Have `parameter` follow its uniform's later values."""
        name = parameter.name.getValue().getString()
        self.uniforms.setdefault(name, []).append(parameter)
        return parameter

    def set(self, name: str, value: float) -> bool:
        """Change a live uniform in place; whether it changed."""
        if self.values.get(name) == value:
            return False
        self.values[name] = value
        for parameter in self.uniforms.get(name, ()):
            parameter.value = value
        return True

    def set_radius(self, value: float) -> None:
        """The radius, and the histories shaded with the old one gone."""
        if self.set(ao_pipeline.RADIUS, value):
            for accumulator in self.accumulators.values():
                accumulator.set_radius(value)
            self.reset()

    @property
    def lines(self) -> ao_lines.LineMask:
        if self._lines is None:
            self._lines = ao_lines.LineMask()
        return self._lines

    def accumulator(self, level: str) -> ao_temporal.Accumulator:
        return self.accumulators.setdefault(level,
                                            ao_temporal.Accumulator())

    def reset(self) -> None:
        """Start the temporal histories over."""
        for accumulator in self.accumulators.values():
            accumulator.reset()

    def release(self) -> None:
        for accumulator in self.accumulators.values():
            accumulator.release()
        if self._lines is not None:
            self._lines.release()


class ViewState:
    """The effect in one view, and the camera it follows."""

    def __init__(self, view: Any, owner: AmbientOcclusion) -> None:
        from pivy import coin
        self.view = view
        self.owner = owner
        self.resources = ViewResources()
        self.effect: ao_pipeline.Effect | None = None
        self.frame: ao_pipeline.FramePass | None = None
        self.parent: Any = None
        self.camera = 0
        self.pose: tuple[float, ...] | None = None
        self.moving = False
        self.sensor = coin.SoNodeSensor(self._camera_changed, None)
        self.resume = QtCore.QTimer(owner)
        self.resume.setSingleShot(True)
        self.resume.timeout.connect(self._stopped)

    def follow(self, camera: Any) -> None:
        if address(camera) == self.camera:
            return
        self.sensor.detach()
        self.camera = address(camera)
        self.pose = _pose(camera)
        self.sensor.attach(camera)

    def _camera_changed(self, data: Any, sensor: Any) -> None:
        if str(settings.get("AOWhileNavigating")) == KEEP:
            return
        pose = _pose(sensor.getAttachedNode())
        if pose == self.pose:
            return
        self.pose = pose
        self.resume.start(int(settings.get("AOResumeDelay")))
        if not self.moving:
            self.moving = True
            self.show()

    def _stopped(self) -> None:
        self.moving = False
        self.show()

    @property
    def root(self) -> Any:
        """The composite in the view, or None."""
        return self.effect.composite if self.effect is not None else None

    def show(self) -> None:
        """Put the effect's switches in the state the camera asks for."""
        if self.effect is None:
            return
        on, level = display(str(settings.get("AOWhileNavigating")),
                            self.moving)
        from pivy import coin
        shown = coin.SO_SWITCH_ALL if on else coin.SO_SWITCH_NONE
        for root in (self.effect.prepass, self.effect.composite):
            switch = ao_pipeline.find(root, ao_pipeline.SWITCH_NAME)
            levels = ao_pipeline.find(switch, ao_pipeline.LEVEL_NAME)
            if switch.whichChild.getValue() != shown:
                switch.whichChild = shown
            if levels.whichChild.getValue() != level:
                levels.whichChild = level

    def place(self, effect: ao_pipeline.Effect, parent: Any,
              look: ao_pipeline.Look, mirror: Mirror) -> None:
        """Put the composite after the selection root, the prepass first."""
        self.take_down()
        if self.frame is None:
            self.frame = ao_pipeline.FramePass()
        self.frame.shared = look.shared_context
        resources = self.resources

        def before() -> None:
            if mirror.settle():
                resources.lines.node.touch()    # the mask redraws them

        self.frame.before = before
        effect.composite.ref()
        parent.addChild(effect.composite)
        parent.insertChild(self.frame.node, 0)
        self.frame.show(effect.prepass)
        self.effect, self.parent = effect, parent
        self.show()

    def take_down(self, view_alive: bool = True) -> None:
        """Take the effect out of the view, and let go of it.

        A closed view's scene graph is already freed: touching its
        group crashes FreeCAD, so only our own references are dropped.
        """
        if self.effect is None:
            return
        if view_alive and self.frame is not None:
            for node in (self.effect.composite, self.frame.node):
                index = self.parent.findChild(node)
                if index >= 0:
                    self.parent.removeChild(index)
        if self.frame is not None:
            self.frame.show(None)
            self.frame.before = None
        self.effect.composite.unref()
        self.effect = None
        self.parent = None

    def release(self, view_alive: bool) -> None:
        self.resume.stop()
        self.sensor.detach()
        self.take_down(view_alive)
        self.resources.release()


class _Observer:
    """Document signals that make the mirrors or radii stale."""

    def __init__(self, owner: AmbientOcclusion) -> None:
        self.owner = owner

    def slotCreatedObject(self, obj: Any) -> None:  # noqa: N802
        self.owner.stale(obj.Document.Name)

    def slotDeletedObject(self, obj: Any) -> None:  # noqa: N802
        self.owner.stale(obj.Document.Name)

    def slotChangedObject(self, obj: Any, prop: str) -> None:  # noqa: N802
        if prop in GEOMETRY_PROPERTIES:
            # only something shown can bring markers to leave out:
            # Sketcher hides a dozen objects entering edit
            shown = prop == VISIBILITY and bool(
                getattr(obj, VISIBILITY, False))
            self.owner.moved(obj.Document.Name, recheck=shown)

    def slotRecomputedDocument(self, doc: Any) -> None:  # noqa: N802
        self.owner.recomputed()

    def slotUndoDocument(self, doc: Any) -> None:  # noqa: N802
        self.owner.stale(doc.Name)

    def slotRedoDocument(self, doc: Any) -> None:  # noqa: N802
        self.owner.stale(doc.Name)

    def slotFinishRestoreDocument(self, doc: Any) -> None:  # noqa: N802
        self.owner.stale(doc.Name)

    def slotDeletedDocument(self, doc: Any) -> None:  # noqa: N802
        self.owner.forget(doc.Name)


class _EditObserver:
    """Edit mode starting and ending: the effect may step aside for it."""

    def __init__(self, owner: AmbientOcclusion) -> None:
        self.owner = owner

    def slotInEdit(self, _view_provider: Any) -> None:  # noqa: N802
        if not settings.get("AOInSketchEdit"):
            self.owner.sync()

    def slotResetEdit(self, _view_provider: Any) -> None:  # noqa: N802
        if not settings.get("AOInSketchEdit"):
            self.owner.sync()


class AmbientOcclusion(QtCore.QObject):
    """The effect in every 3D view, for as long as it is switched on."""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.mirrors: dict[str, Mirror] = {}
        self.views: dict[int, ViewState] = {}
        self.observer: _Observer | None = None
        self.edit_observer = _EditObserver(self)
        #: Views whose update failed once: reported, not every poll.
        self.failed: set[int] = set()
        self.poll = QtCore.QTimer(self)
        self.poll.setInterval(POLL_MS)
        self.poll.timeout.connect(self.sync)
        #: Documents changed since the last redraw: a recompute changes
        #: dozens of objects, and each redraw restarts the shading.
        self.unshaded: set[str] = set()
        self.redraw_timer = QtCore.QTimer(self)
        self.redraw_timer.setSingleShot(True)
        self.redraw_timer.setInterval(0)
        self.redraw_timer.timeout.connect(self._redraw_unshaded)

    def install(self) -> None:
        self.observer = _Observer(self)
        App.addDocumentObserver(self.observer)
        Gui.addDocumentObserver(self.edit_observer)
        self.poll.start()
        self.sync()

    def remove(self) -> None:
        self.poll.stop()
        self.redraw_timer.stop()
        self.unshaded.clear()
        if self.observer is not None:
            with contextlib.suppress(Exception):
                App.removeDocumentObserver(self.observer)
            self.observer = None
        with contextlib.suppress(Exception):
            Gui.removeDocumentObserver(self.edit_observer)
        for state in self.views.values():
            state.release(view_alive=True)
        for mirror in self.mirrors.values():
            mirror.release()
        self.views.clear()
        self.mirrors.clear()

    def stale(self, doc_name: str, recheck: bool = True) -> None:
        """Read the model's roots again.

        `recheck`: new view providers may still build their markers
        (RECHECK_POLLS).
        """
        mirror = self.mirrors.get(doc_name)
        if mirror is not None:
            mirror.stale = True
            mirror.diagonal = None
            mirror.version += 1
            if recheck:
                mirror.recheck_due = RECHECK_POLLS
        self.redraw_soon(doc_name)

    def moved(self, doc_name: str, recheck: bool = False) -> None:
        """The model changed in place; `recheck`: something was shown."""
        mirror = self.mirrors.get(doc_name)
        if mirror is not None:
            mirror.diagonal = None
            mirror.version += 1
            if recheck:
                mirror.recheck_due = RECHECK_POLLS
        self.redraw_soon(doc_name)

    def redraw(self, doc_name: str | None = None) -> None:
        """Shade the model afresh: every pass, and no history.

        For changes that show or hide parts under a still camera (the
        tree's rollback bar): the passes are told the model changed, and
        the temporal filter forgets shading cast by what is gone.
        """
        for name, mirror in self.mirrors.items():
            if doc_name is None or name == doc_name:
                mirror.mark = None
        for state in self.views.values():
            state.resources.reset()
            if state.frame is not None:
                state.frame.node.touch()        # a frame, to settle in

    def redraw_soon(self, doc_name: str) -> None:
        """Redraw `doc_name` once, after this burst of changes."""
        self.unshaded.add(doc_name)
        self.redraw_timer.start()

    def recomputed(self) -> None:
        if self.unshaded:
            self.redraw_timer.start()

    def _redraw_unshaded(self) -> None:
        # The end of the recompute starts the timer again.
        if fc.recomputing():
            return
        # Not left to the next poll: until then the passes would shade
        # parts that are gone, into the history just started over.
        if any(mirror.stale for mirror in self.mirrors.values()):
            self.sync()
            self.redraw_timer.stop()
        unshaded, self.unshaded = self.unshaded, set()
        for doc_name in unshaded:
            self.redraw(doc_name)

    def forget(self, doc_name: str) -> None:
        mirror = self.mirrors.pop(doc_name, None)
        if mirror is not None:
            mirror.release()

    def sync(self) -> None:
        """Bring every 3D view's effect in line with the settings."""
        # FreeCAD hands out Coin nodes only once pivy is loaded ("No SWIG
        # wrapped library loaded"); FreeCAD 1.1 may not have loaded it yet.
        from pivy import coin  # noqa: F401
        seen = set()
        for doc, view in _views():
            key = 0
            try:
                key = address(view.getSceneGraph())
                seen.add(key)
                self._sync_view(doc, view, key)
            except Exception:  # noqa: BLE001 - one view must not stop all
                if key not in self.failed:
                    self.failed.add(key)
                    log.error("could not update the ambient occlusion")
        for key in set(self.views) - seen:
            self.views.pop(key).release(view_alive=False)

    def _sync_view(self, doc: Any, view: Any, key: int) -> None:
        selection, parent = _selection_and_parent(view)
        if selection is None:
            return
        mirror = self.mirrors.get(doc.Name)
        if mirror is None:
            mirror = self.mirrors[doc.Name] = Mirror()
        if selection.getNumChildren() != mirror.count:
            # the section view's own nodes: no view provider to wait for
            self.stale(doc.Name, recheck=False)
        changed = False
        if mirror.stale:
            changed = mirror.refresh(selection)
        elif mirror.recheck_due and not any(
                state.moving for state in self.views.values()):
            mirror.recheck_due -= 1
            changed = mirror.recheck()
        if changed:
            self.moved(doc.Name)
        state = self.views.get(key)
        if state is not None and state.root is not None and address(
                state.parent) != address(parent):
            # a closed view's memory reused by a new one: the old group
            # is gone with the old view
            state.release(view_alive=False)
            state = None
        if state is None:
            state = self.views[key] = ViewState(view, self)
        camera = view.getCameraNode()
        state.follow(camera)
        if not settings.get("AOInSketchEdit") and _sketch_in_edit(doc):
            state.take_down()
            return
        width, height = _viewport(view)
        radius = float(settings.get("AORadius")) or auto_radius(
            mirror.measured_diagonal(view), float(settings.get("AOSpread")))
        if radius <= 0 or width < ao_pipeline.MIN_TEXTURE:
            state.take_down()
            return
        wanted = look(settings.get)
        lines = state.resources.lines
        lines.use(wanted.line_mask, wanted.shared_context)
        lines.refresh(mirror.version)
        resources = state.resources
        resources.set_radius(radius)
        resources.set(ao_pipeline.INTENSITY,
                      float(settings.get("AOIntensity")))
        resources.set(ao_pipeline.EDGE_BLEND,
                      float(settings.get("AOEdgeBlend")))
        signed = ao_pipeline.signature(width, height, address(camera),
                                       address(mirror.group),
                                       address(lines.node), wanted)
        if state.effect is not None and state.effect.signed == signed:
            return
        mask_key = (address(camera), address(mirror.group), wanted)
        state.place(ao_pipeline.build(width, height, camera, mirror.group,
                                      mask_key, wanted, state.resources,
                                      signed),
                    parent, wanted, mirror)
