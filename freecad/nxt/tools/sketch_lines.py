"""The sketch overlay's lines, drawn by Coin in the sketch's own plane.

Dimension lines, extension lines, arrows and the geometry a relation
ties (and, in their own group, the labels: sketch_labels) used to be
painted in QML, in pixels, from positions Python worked
out again on every camera move. Painted there they reached the screen a
frame or two after the model did, and cost a full-view repaint each
move. Here they are ordinary scene nodes under the edit placement: the
camera moves them on the GPU in the same frame as the sketch, and Python
rebuilds them only when what they show changes.

Everything sized in pixels (arrow heads, the gaps around labels and
geometry) is worked out on screen when the drawing is laid out and then
lifted onto the sketch plane, so at rest it reads exactly as laid out;
while the camera moves it stays fixed to the sketch until the next
layout.

The nodes sit under an SoAnnotation (drawn last, no depth test, as the
QML overlay was), unpickable, at the front of the scene root: before
the section view's clip group, so its planes never cut them.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

#: The scene node's name, to find it in a scene dump.
NODE_NAME = "NxtSketchLines"
#: A non-driving dimension's dash, as a 16-pixel Coin line pattern:
#: about the QML overlay's 4 on, 3 off.
DASH_PATTERN = 0x7878
SOLID_PATTERN = 0xFFFF

Point = tuple[float, float]
#: (red, green, blue) in 0..1.
Colour = tuple[float, float, float]


@dataclass
class Stroke:
    """Lines and filled triangles of one look, in sketch (x, y)."""

    colour: Colour
    alpha: float = 1.0
    width: float = 1.0
    dashed: bool = False
    #: Pairs of points, one pair per segment.
    segments: list[Point] = field(default_factory=list)
    #: Triples of points, one triple per triangle.
    triangles: list[Point] = field(default_factory=list)


class Strokes:
    """Strokes gathered by look, so each look is one Coin shape."""

    def __init__(self) -> None:
        self._by_look: dict[tuple[Any, ...], Stroke] = {}

    def stroke(self, colour: Colour, alpha: float, width: float,
               dashed: bool) -> Stroke:
        key = (colour, round(alpha, 3), width, dashed)
        found = self._by_look.get(key)
        if found is None:
            found = self._by_look[key] = Stroke(colour, alpha, width,
                                                dashed)
        return found

    def all(self) -> list[Stroke]:
        return [s for s in self._by_look.values()
                if s.segments or s.triangles]


def coin_matrix(matrix: Any) -> Any:
    """A FreeCAD Matrix as an SbMatrix.

    FreeCAD's matrices act on column vectors, Coin's on row vectors:
    one is the other transposed.
    """
    from pivy import coin
    values = matrix.A
    return coin.SbMatrix(*[values[j * 4 + i]
                           for i in range(4) for j in range(4)])


class SketchLines:
    """The overlay's lines in one 3D view's scene, while a sketch is edited.

    Only Nxt's own nodes are held: nothing of Sketcher's.
    """

    def __init__(self) -> None:
        self._root: Any = None
        self._node: Any = None
        self._transform: Any = None
        self._shapes: Any = None
        self._labels: Any = None
        #: What was last built, to skip a rebuild that changes nothing.
        self._shown: Any = None

    @property
    def attached(self) -> bool:
        return self._node is not None

    def attach(self, root: Any) -> None:
        """Add the (empty) drawing to the scene `root`."""
        from pivy import coin
        self.detach()
        node = coin.SoSeparator()
        node.setName(coin.SbName(NODE_NAME))
        annotation = coin.SoAnnotation()
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        light = coin.SoLightModel()
        light.model = coin.SoLightModel.BASE_COLOR
        self._transform = coin.SoMatrixTransform()
        self._shapes = coin.SoSeparator()
        # After the lines, so values sit over them.
        self._labels = coin.SoSeparator()
        for child in (pick, light, self._transform, self._shapes,
                      self._labels):
            annotation.addChild(child)
        node.addChild(annotation)
        root.insertChild(node, 0)
        self._root, self._node, self._shown = root, node, None

    def detach(self) -> None:
        if self._node is not None and self._root is not None:
            with contextlib.suppress(Exception):   # the view is closed
                self._root.removeChild(self._node)
        self._root = self._node = self._transform = self._shapes = None
        self._labels = self._shown = None

    @property
    def labels(self) -> Any:
        """The group the labels go in (sketch_labels), on the plane."""
        return self._labels

    def place(self, matrix: Any) -> None:
        """Put the drawing on the sketch's plane: the edit placement."""
        if self._transform is not None and matrix is not None:
            self._transform.matrix.setValue(coin_matrix(matrix))

    def show(self, strokes: Sequence[Stroke], pixel_ratio: float) -> None:
        """Replace what is drawn by `strokes` (none: nothing drawn).

        One shape per look; only the looks whose lines changed are built
        again, so a hover or a dragged label rebuilds one or two.
        """
        if self._shapes is None:
            return
        shown = self._shown or {}
        wanted = {}
        for stroke in strokes:
            key = (stroke.colour, stroke.alpha, stroke.width, stroke.dashed,
                   pixel_ratio)
            same = key in shown and shown[key][2] is stroke
            wanted[key] = (stroke, None if same else (
                tuple(stroke.segments), tuple(stroke.triangles)))
        for key in list(shown):
            # The same stroke object: unchanged, no need to compare.
            if key in wanted and shown[key][2] is wanted[key][0]:
                continue
            if key not in wanted or shown[key][0] != wanted[key][1]:
                with contextlib.suppress(Exception):
                    self._shapes.removeChild(shown.pop(key)[1])
        for key, (stroke, content) in wanted.items():
            if key not in shown:
                node = self._shape(stroke, pixel_ratio)
                self._shapes.addChild(node)
                shown[key] = (content, node, stroke)
            elif shown[key][2] is not stroke:
                # Same lines from a new stroke object: keep its node.
                shown[key] = (shown[key][0], shown[key][1], stroke)
        self._shown = shown

    @staticmethod
    def _shape(stroke: Stroke, pixel_ratio: float) -> Any:
        from pivy import coin
        group = coin.SoSeparator()
        material = coin.SoMaterial()
        material.diffuseColor.setValue(*stroke.colour)
        material.transparency.setValue(max(0.0, 1.0 - stroke.alpha))
        group.addChild(material)
        if stroke.segments:
            style = coin.SoDrawStyle()
            style.lineWidth = stroke.width * pixel_ratio
            style.linePattern = (DASH_PATTERN if stroke.dashed
                                 else SOLID_PATTERN)
            group.addChild(style)
            group.addChild(_coordinates(stroke.segments))
            lines = coin.SoLineSet()
            lines.numVertices.setValues(
                0, len(stroke.segments) // 2,
                [2] * (len(stroke.segments) // 2))
            group.addChild(lines)
        if stroke.triangles:
            faces = coin.SoSeparator()
            faces.addChild(_coordinates(stroke.triangles))
            face_set = coin.SoFaceSet()
            face_set.numVertices.setValues(
                0, len(stroke.triangles) // 3,
                [3] * (len(stroke.triangles) // 3))
            faces.addChild(face_set)
            group.addChild(faces)
        return group


def _coordinates(points: Iterable[Point]) -> Any:
    from pivy import coin
    coordinates = coin.SoCoordinate3()
    flat = [(x, y, 0.0) for x, y in points]
    coordinates.point.setValues(0, len(flat), flat)
    return coordinates
