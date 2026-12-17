"""The sketch overlay's labels, drawn by Coin in the sketch's plane.

Dimension values and relation glyphs used to be QML items, each moved
to its new place in pixels on every camera move. Drawn by a separate
QQuickWidget, they reached the screen a frame after the model did: the
drag-lag. Here each label is painted once into an RGBA image (QPainter),
the images are packed into one atlas texture, and every label is a quad
of one mesh, anchored at its point in the sketch plane. A vertex shader
puts each quad's corners a fixed number of pixels around its projected
anchor, so labels stay upright and pixel sized at any angle: the whole
layer is one draw call, in the same frame as the sketch, with nothing
for Python or Qt to do while the camera moves.

Each label carries two looks, as it is and under the pointer, both in
the atlas: hovering swaps a quad's texture coordinates, and a fade
changes its opacity (a vertex value), so neither repaints the atlas.
Images are cached by look; the atlas is packed again only when the set
of looks changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NamedTuple

from ..core.qt import QtCore, QtGui

#: The images kept, at most; cleared whole when it is reached.
CACHE_LIMIT = 4000
#: Sketcher's Tangent relation, as sketch_relations.GLYPHS names it:
#: drawn, no font has the symbol.
TANGENT_GLYPH = "⌒"
#: A pill's fill opacity under a hovered or picked value, as in QML.
PILL_FILL_ALPHA = 0.88
#: The halo around a value drawn without its pill: stroke widths in
#: font sizes and their opacities, widest first, for a soft edge.
HALO = ((0.20, 0.15), (0.12, 0.35), (0.06, 0.6))


@dataclass(frozen=True)
class Look:
    """Everything a label's image depends on: the cache key."""

    text: str
    #: "value" (a dimension) or "glyphs" (a relation mark).
    kind: str
    ink: int            # QColor.rgba()
    #: Pill fill and border (0 for none), and the border's width.
    fill: int = 0
    border: int = 0
    border_width: float = 0.0
    #: The halo colour around a value without a pill (0 for none).
    halo: int = 0
    bold: bool = False
    strike: bool = False
    font_px: float = 12.0
    height_px: float = 20.0
    pixel_ratio: float = 1.0


class Images:
    """Look to its painted image, painted on first use."""

    def __init__(self) -> None:
        self._images: dict[Look, QtGui.QImage] = {}

    def clear(self) -> None:
        self._images.clear()

    def image(self, look: Look) -> QtGui.QImage:
        found = self._images.get(look)
        if found is None:
            if len(self._images) >= CACHE_LIMIT:
                self._images.clear()
            found = self._images[look] = paint(look)
        return found


def _font(look: Look) -> QtGui.QFont:
    font = QtGui.QGuiApplication.font()
    font.setPixelSize(max(1, round(look.font_px * look.pixel_ratio)))
    if look.bold:
        font.setWeight(QtGui.QFont.Weight.DemiBold)
    font.setStrikeOut(look.strike)
    return font


def size_of(look: Look) -> tuple[float, float]:
    """The label's (width, height) in logical pixels, as painted."""
    metrics = QtGui.QFontMetricsF(_font(look))
    ratio = look.pixel_ratio
    if look.kind == "glyphs":
        width = sum(_glyph_width(metrics, glyph, look)
                    for glyph in look.text) + len(look.text) - 1
        height = max(metrics.height(), look.font_px * ratio * 1.3)
        return (width + height * 0.6) / ratio, height / ratio
    height = look.height_px * ratio
    return (metrics.horizontalAdvance(look.text) + height) / ratio, \
        height / ratio


def _glyph_width(metrics: QtGui.QFontMetricsF, glyph: str,
                 look: Look) -> float:
    if glyph == TANGENT_GLYPH:
        return look.font_px * look.pixel_ratio * 1.05
    return metrics.horizontalAdvance(glyph)


def paint(look: Look) -> QtGui.QImage:
    """A label as an RGBA image, in device pixels."""
    ratio = look.pixel_ratio
    width, height = (v * ratio for v in size_of(look))
    pad = look.font_px * ratio * HALO[0][0] if look.halo else 1.0
    image = QtGui.QImage(max(1, int(width + 2 * pad + 0.5)),
                         max(1, int(height + 2 * pad + 0.5)),
                         QtGui.QImage.Format.Format_RGBA8888)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
    box = QtCore.QRectF(pad, pad, width, height)
    if look.fill or look.border:
        _pill(painter, box, look)
    font = _font(look)
    if look.kind == "glyphs":
        _glyphs(painter, box, font, look)
    else:
        _value(painter, box, font, look)
    painter.end()
    return image


def _pill(painter: QtGui.QPainter, box: QtCore.QRectF, look: Look) -> None:
    inset = look.border_width * look.pixel_ratio / 2
    shape = box.adjusted(inset, inset, -inset, -inset)
    radius = shape.height() / 2
    painter.setBrush(QtGui.QColor.fromRgba(look.fill) if look.fill
                     else QtCore.Qt.BrushStyle.NoBrush)
    if look.border and look.border_width > 0:
        pen = QtGui.QPen(QtGui.QColor.fromRgba(look.border))
        pen.setWidthF(look.border_width * look.pixel_ratio)
        painter.setPen(pen)
    else:
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.drawRoundedRect(shape, radius, radius)


def _value(painter: QtGui.QPainter, box: QtCore.QRectF,
           font: QtGui.QFont, look: Look) -> None:
    if look.halo:
        path = QtGui.QPainterPath()
        metrics = QtGui.QFontMetricsF(font)
        x = box.center().x() - metrics.horizontalAdvance(look.text) / 2
        y = box.center().y() + (metrics.ascent() - metrics.descent()) / 2
        path.addText(QtCore.QPointF(x, y), font, look.text)
        halo = QtGui.QColor.fromRgba(look.halo)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        for share, alpha in HALO:
            colour = QtGui.QColor(halo)
            colour.setAlphaF(halo.alphaF() * alpha)
            pen = QtGui.QPen(colour, share * font.pixelSize() * 2)
            pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)
    painter.setFont(font)
    painter.setPen(QtGui.QColor.fromRgba(look.ink))
    painter.drawText(box, QtCore.Qt.AlignmentFlag.AlignCenter, look.text)


def _glyphs(painter: QtGui.QPainter, box: QtCore.QRectF,
            font: QtGui.QFont, look: Look) -> None:
    metrics = QtGui.QFontMetricsF(font)
    ink = QtGui.QColor.fromRgba(look.ink)
    total = sum(_glyph_width(metrics, g, look) for g in look.text) \
        + len(look.text) - 1
    x = box.center().x() - total / 2
    painter.setFont(font)
    for glyph in look.text:
        width = _glyph_width(metrics, glyph, look)
        if glyph == TANGENT_GLYPH:
            _tangent(painter, QtCore.QRectF(
                x, box.center().y() - look.font_px * look.pixel_ratio
                * 0.55, width, look.font_px * look.pixel_ratio * 1.1), ink)
        else:
            painter.setPen(ink)
            painter.drawText(QtCore.QRectF(x, box.top(), width,
                                           box.height()),
                             QtCore.Qt.AlignmentFlag.AlignCenter, glyph)
        x += width + 1


def _tangent(painter: QtGui.QPainter, box: QtCore.QRectF,
             ink: QtGui.QColor) -> None:
    """CAD's tangency mark, a circle on a line, as the QML drew it."""
    height = box.height()
    stroke = max(1.3, height * 0.11)
    radius = height * 0.3
    base = box.bottom() - stroke
    pen = QtGui.QPen(ink, stroke)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QtCore.QPointF(box.center().x(), base - radius),
                        radius, radius)
    painter.drawLine(QtCore.QPointF(box.left() + stroke, base),
                     QtCore.QPointF(box.right() - stroke, base))


class Label(NamedTuple):
    """One label to draw: its anchor in sketch (x, y) and its looks."""

    x: float
    y: float
    look: Look
    #: How it reads under the pointer.
    hover: Look
    opacity: float = 1.0


#: The atlas's width in texels; its height is the power of two it needs.
#: Powers of two: Coin may scale any other size, blurring the text.
ATLAS_WIDTH = 2048
ATLAS_MAX = 8192
#: Texels kept clear around each image, so none samples its neighbour.
ATLAS_GAP = 1

#: Each quad's corners sit at its anchor; its normal carries the corner's
#: offset in device pixels (x, y) and the label's opacity (z).
VERTEX = """#version 120
uniform vec2 viewport;
varying float opacity;
void main() {
    vec4 clip = gl_ModelViewProjectionMatrix * gl_Vertex;
    // The anchor snapped to a whole pixel: texels then fall on pixels
    // one to one and the text stays crisp.
    vec2 pixel = floor((clip.xy / clip.w * 0.5 + 0.5) * viewport + 0.5);
    pixel += gl_Normal.xy;
    clip.xy = (pixel / viewport * 2.0 - 1.0) * clip.w;
    gl_Position = clip;
    gl_TexCoord[0] = gl_MultiTexCoord0;
    opacity = gl_Normal.z;
}
"""
FRAGMENT = """#version 120
uniform sampler2D atlas;
varying float opacity;
void main() {
    vec4 colour = texture2D(atlas, gl_TexCoord[0].xy);
    colour.a *= opacity;
    if (colour.a < 0.004)
        discard;
    gl_FragColor = colour;
}
"""


class _Atlas:
    """Images packed in shelves into one texture image."""

    def __init__(self, images: dict[Look, QtGui.QImage]) -> None:
        #: Look to (left, top, width, height) in texels, top-down.
        self.places: dict[Look, tuple[int, int, int, int]] = {}
        order = sorted(images, key=lambda look: -images[look].height())
        width = ATLAS_WIDTH
        x = y = shelf = 0
        for look in order:
            w, h = images[look].width(), images[look].height()
            if x + w > width:
                x, y, shelf = 0, y + shelf + ATLAS_GAP, 0
            self.places[look] = (x, y, w, h)
            x += w + ATLAS_GAP
            shelf = max(shelf, h)
        height = 1
        while height < y + shelf:
            height *= 2
        self.width, self.height = width, min(height, ATLAS_MAX)
        self.image = QtGui.QImage(self.width, self.height,
                                  QtGui.QImage.Format.Format_RGBA8888)
        self.image.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(self.image)
        painter.setCompositionMode(
            QtGui.QPainter.CompositionMode.CompositionMode_Source)
        for look, (left, top, _w, _h) in self.places.items():
            painter.drawImage(left, top, images[look])
        painter.end()

    def corners(self, look: Look) -> tuple[tuple[float, float], ...]:
        """Texture coordinates of the look's corners.

        Bottom left, bottom right, top right, top left: the texture's
        rows run bottom up.
        """
        left, top, w, h = self.places[look]
        u0, u1 = left / self.width, (left + w) / self.width
        v0 = 1.0 - (top + h) / self.height
        v1 = 1.0 - top / self.height
        return (u0, v0), (u1, v0), (u1, v1), (u0, v1)

    def texels(self) -> tuple[int, int, bytes]:
        rows = self.image.mirrored(False, True)
        size = self.width * self.height * 4
        return self.width, self.height, bytes(rows.constBits())[:size]


def _offsets(look_image: QtGui.QImage) -> tuple[tuple[float, float], ...]:
    """A quad's corner offsets around its anchor, in device pixels.

    Whole pixels, y up: bottom left, bottom right, top right, top left.
    """
    w, h = look_image.width(), look_image.height()
    left, bottom = -(w // 2), -(h // 2)
    return ((left, bottom), (left + w, bottom), (left + w, bottom + h),
            (left, bottom + h))


class LabelLayer:
    """Every label as one quad of one mesh, textured from one atlas.

    Built under the lines' annotation (sketch_lines). A draw that keeps
    the labels' looks and places only rewrites what changed: texture
    coordinates for a hover, opacities for a fade.
    """

    def __init__(self) -> None:
        self.images = Images()
        self._group: Any = None
        self._viewport: Any = None
        self._texture: Any = None
        self._coordinates: Any = None
        self._normals: Any = None
        self._uvs: Any = None
        self._faces: Any = None
        self._atlas: _Atlas | None = None
        self._looks: frozenset[Look] = frozenset()
        self._shown: tuple[list[Any], list[Any], list[Any]] = ([], [], [])
        #: The labels last drawn, which of them under the pointer, and
        #: each one's quad (-1: not drawn).
        self._labels: list[Label] = []
        self._hovered: set[int] = set()
        self._quads: list[int] = []

    def attach(self, group: Any) -> None:
        from pivy import coin
        self.detach()
        vertex = coin.SoVertexShader()
        vertex.sourceType = coin.SoShaderObject.GLSL_PROGRAM
        vertex.sourceProgram = VERTEX
        self._viewport = coin.SoShaderParameter2f()
        self._viewport.name = "viewport"
        self._viewport.value = coin.SbVec2f(1.0, 1.0)
        vertex.parameter.set1Value(0, self._viewport)
        fragment = coin.SoFragmentShader()
        fragment.sourceType = coin.SoShaderObject.GLSL_PROGRAM
        fragment.sourceProgram = FRAGMENT
        sampler = coin.SoShaderParameter1i()
        sampler.name = "atlas"
        sampler.value = 0
        fragment.parameter.set1Value(0, sampler)
        program = coin.SoShaderProgram()
        program.shaderObject.set1Value(0, vertex)
        program.shaderObject.set1Value(1, fragment)
        # Marked see-through, so Coin blends the quads' soft edges.
        material = coin.SoMaterial()
        material.transparency.setValue(0.01)
        complexity = coin.SoComplexity()
        complexity.textureQuality = 0.3      # no mipmaps: drawn 1:1
        self._texture = coin.SoTexture2()
        self._texture.wrapS = coin.SoTexture2.CLAMP
        self._texture.wrapT = coin.SoTexture2.CLAMP
        self._coordinates = coin.SoCoordinate3()
        self._normals = coin.SoNormal()
        binding = coin.SoNormalBinding()
        binding.value = coin.SoNormalBinding.PER_VERTEX
        self._uvs = coin.SoTextureCoordinate2()
        hints = coin.SoShapeHints()
        hints.shapeType = coin.SoShapeHints.UNKNOWN_SHAPE_TYPE
        hints.vertexOrdering = coin.SoShapeHints.UNKNOWN_ORDERING
        self._faces = coin.SoFaceSet()
        self._faces.numVertices.setNum(0)
        for node in (material, complexity, self._texture, program, hints,
                     self._coordinates, binding, self._normals, self._uvs,
                     self._faces):
            group.addChild(node)
        self._group = group

    def detach(self) -> None:
        self._group = self._viewport = self._texture = None
        self._coordinates = self._normals = self._uvs = self._faces = None
        self._atlas, self._looks = None, frozenset()
        self._shown = ([], [], [])
        self._labels, self._hovered, self._quads = [], set(), []
        self.images.clear()

    def set_viewport(self, width: float, height: float) -> None:
        """The 3D view's size in device pixels: the shader's pixel grid."""
        if self._viewport is not None:
            from pivy import coin
            value = coin.SbVec2f(width, height)
            if self._viewport.value.getValue() != value:
                self._viewport.value = value

    def show(self, labels: list[Label],
             hovered: set[int] | None = None) -> None:
        """Draw `labels`, those at `hovered` places as under the pointer.

        Given the list it was last given (the same object), only the
        labels whose hover changed are written: four corners each.
        """
        if self._group is None:
            return
        hovered = hovered or set()
        if labels is self._labels and self._atlas is not None:
            for at in hovered ^ self._hovered:
                self._swap(at, at in hovered)
            self._hovered = set(hovered)
            return
        looks = frozenset(look for label in labels
                          for look in (label.look, label.hover))
        if looks != self._looks or self._atlas is None:
            self._pack(looks)
        atlas = self._atlas
        if atlas is None:
            return
        points: list[tuple[float, float, float]] = []
        normals: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        self._quads = []
        for at, label in enumerate(labels):
            look = label.hover if at in hovered else label.look
            if look not in atlas.places:
                self._quads.append(-1)        # past the largest atlas
                continue
            self._quads.append(len(points) // 4)
            points += [(label.x, label.y, 0.0)] * 4
            normals += self._corners(label, look)
            uvs += atlas.corners(look)
        shown_points, shown_normals, shown_uvs = self._shown
        if points != shown_points:
            count = len(points) // 4
            _fill(self._coordinates.point, points)
            _fill(self._faces.numVertices, [4] * count)
        if normals != shown_normals:
            _fill(self._normals.vector, normals)
        if uvs != shown_uvs:
            _fill(self._uvs.point, uvs)
        self._shown = (points, normals, uvs)
        self._labels, self._hovered = labels, set(hovered)

    def _corners(self, label: Label, look: Look
                 ) -> list[tuple[float, float, float]]:
        """A quad's normals: corner offsets in pixels, and opacity."""
        return [(dx, dy, label.opacity)
                for dx, dy in _offsets(self.images.image(look))]

    def _swap(self, at: int, on: bool) -> None:
        """Show label `at` as under the pointer, or not.

        Its corners only: the two looks' images can differ in size.
        """
        if self._atlas is None or not 0 <= at < len(self._quads) \
                or self._quads[at] < 0:
            return
        label = self._labels[at]
        look = label.hover if on else label.look
        first = self._quads[at] * 4
        _points, normals, uvs = self._shown
        for k, (normal, uv) in enumerate(zip(
                self._corners(label, look), self._atlas.corners(look))):
            self._normals.vector.set1Value(first + k, normal)
            self._uvs.point.set1Value(first + k, uv)
            normals[first + k], uvs[first + k] = normal, uv

    def _pack(self, looks: frozenset[Look]) -> None:
        from pivy import coin
        atlas = _Atlas({look: self.images.image(look) for look in looks})
        # Looks that fell past the largest atlas are left out, not drawn.
        atlas.places = {look: place for look, place in atlas.places.items()
                        if place[1] + place[3] <= atlas.height}
        width, height, data = atlas.texels()
        self._texture.image.setValue(coin.SbVec2s(width, height), 4, data)
        self._atlas, self._looks = atlas, looks
        self._shown = ([], [], [])      # every texture coordinate moved


def _fill(field: Any, values: list[Any]) -> None:
    """Set a multiple-value field to exactly `values`."""
    if values:
        field.setValues(0, len(values), values)
    field.setNum(len(values))
