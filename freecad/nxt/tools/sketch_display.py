"""Display settings tried out while a sketch is edited (the sketch pill).

Muted model: every other shape is drawn in one grey, its lightness
chosen, so the sketch's own colours stand out against it. It is one
override material that Nxt puts at the top of each shape's view
provider and takes away again when the edit ends; only that node is
kept, never FreeCAD's.

Point size: Sketcher's marker size (View/MarkerSize, which Sketcher
re-reads at once) while Nxt draws the sketch. FreeCAD's own value is
kept in Nxt's settings and put back, at the end of the edit and by
app/cleanup.py if Nxt is removed meanwhile.
"""

from __future__ import annotations

import contextlib
from typing import Any

import FreeCAD as App

from ..core import settings

VIEW = "User parameter:BaseApp/Preferences/View"
MARKER = "MarkerSize"
#: FreeCAD's default marker size.
FREECAD_MARKER = 7
#: Nxt's setting holding FreeCAD's marker size while Nxt's is in use;
#: below 0 when nothing is held.
SAVED_MARKER = "SketchSavedMarkerSize"
#: A muted shape's shading: how much of its grey the ambient light gets.
AMBIENT_SHARE = 0.3


def _is_container(obj: Any) -> bool:
    """A group draws its children: muting it would mute the sketch too."""
    with contextlib.suppress(Exception):
        return bool(obj.hasExtension("App::GroupExtension"))
    return False


class MutedModel:
    """One grey override material, shared by every shape it mutes."""

    def __init__(self) -> None:
        self._node: Any = None
        self._group: Any = None
        self._doc = ""
        self._names: list[str] = []
        self._lightness = -1.0

    def apply(self, doc: Any, sketch: Any, lightness: float) -> None:
        """Mute every shape but `sketch`, in grey of this lightness 0-1."""
        if self._node is None:
            self._mute(doc, sketch)
        if lightness != self._lightness:
            self._lightness = lightness
            grey = (lightness,) * 3
            self._node.diffuseColor = grey
            self._node.ambientColor = tuple(
                value * AMBIENT_SHARE for value in grey)

    def _mute(self, doc: Any, sketch: Any) -> None:
        from pivy import coin
        node = coin.SoMaterial()
        node.setName("NxtMutedModel")
        node.specularColor = (0.0, 0.0, 0.0)
        node.emissiveColor = (0.0, 0.0, 0.0)
        # Colour only: overriding a see-through shape's transparency (or
        # shininess) would make it opaque and hide the sketch behind it.
        node.transparency.setIgnored(True)
        node.shininess.setIgnored(True)
        node.setOverride(True)
        # A shape coloured by face would look up a colour per face in the
        # one grey, and draw whatever lies past it.
        binding = coin.SoMaterialBinding()
        binding.value = coin.SoMaterialBinding.OVERALL
        binding.setOverride(True)
        group = coin.SoGroup()
        group.addChild(node)
        group.addChild(binding)
        self._node, self._group = node, group
        self._doc, self._names = doc.Name, []
        for obj in doc.Objects:
            view = getattr(obj, "ViewObject", None)
            if obj is sketch or view is None or _is_container(obj):
                continue
            with contextlib.suppress(Exception):    # no scene of its own
                view.RootNode.insertChild(group, 0)
                self._names.append(obj.Name)

    def release(self) -> None:
        """Take the material out of every shape it was put in."""
        group, self._group = self._group, None
        self._node = None
        self._lightness = -1.0
        if group is None:
            return
        doc: Any = None
        with contextlib.suppress(Exception):    # the document was closed
            doc = App.getDocument(self._doc)
        for name in self._names if doc is not None else ():
            obj = doc.getObject(name)
            with contextlib.suppress(Exception):    # deleted during the edit
                root = obj.ViewObject.RootNode
                index = root.findChild(group)
                if index >= 0:
                    root.removeChild(index)
        self._names = []


def use_marker_size(size: int) -> None:
    """Draw the sketch's points at `size`, keeping FreeCAD's size first."""
    params = App.ParamGet(VIEW)
    current = params.GetInt(MARKER, FREECAD_MARKER)
    if int(settings.get(SAVED_MARKER)) < 0:
        settings.put(SAVED_MARKER, current)
    if current != size:
        params.SetInt(MARKER, size)


def restore_marker_size() -> None:
    """Put FreeCAD's marker size back, if Nxt holds it."""
    saved = int(settings.get(SAVED_MARKER))
    if saved < 0:
        return
    App.ParamGet(VIEW).SetInt(MARKER, saved)
    settings.put(SAVED_MARKER, -1)


#: The muted model's grey, 0-1, while the setting follows the theme: a
#: light grey against a light theme, a dark one against a dark theme.
LIGHT_THEME_LIGHTNESS = 0.65
DARK_THEME_LIGHTNESS = 0.35


def model_lightness() -> float:
    """The muted model's grey: the setting, or the theme's (below 0)."""
    from ..app import services  # services imports this module
    chosen = float(settings.get("SketchModelLightness"))
    if chosen >= 0:
        return chosen
    theme = services.theme()
    dark = True if theme is None else bool(theme.property("dark"))
    return DARK_THEME_LIGHTNESS if dark else LIGHT_THEME_LIGHTNESS
