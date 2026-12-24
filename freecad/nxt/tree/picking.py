"""Which feature made the thing picked in the 3D view.

A pick on a Body names its tip; the element map's tags (";:H16" is
object 0x16) say which feature made the element. Only the revealed row
changes, not FreeCAD's selection.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterator, Sequence
from typing import Any, NamedTuple, Protocol


class SelectionEntry(Protocol):
    """What `Selected` reads of a Gui.Selection.getSelectionEx entry."""

    @property
    def Object(self) -> Any: ...  # noqa: N802

    @property
    def SubElementNames(self) -> Sequence[str]: ...  # noqa: N802


#: Object tag in a mapped name; the last one is the generating object.
_TAG = re.compile(r";:H(-?[0-9a-fA-F]+)")


def element_of(subname: str) -> str:
    """The indexed element of a subname: "Pad.Face6" -> "Face6"."""
    leaf = subname.rsplit(".", 1)[-1] if subname else ""
    return "" if leaf.startswith(";") else leaf


def mapped_of(subname: str) -> str:
    """The mapped element name in a subname, without its ";" marker."""
    for part in subname.split("."):
        if part.startswith(";"):
            return part[1:]
    return ""


#: A longer chain is a loop.
_MAX_STEPS = 32


def _history(obj: Any, name: str) -> tuple[int, str]:
    """One step back: (owner ID, the owner's input name), or (0, "")."""
    names = [name]
    if name.startswith(";"):
        names.append(name[1:])
    else:
        names.insert(0, ";" + name)
    for candidate in names:
        try:
            history = obj.Shape.getElementHistory(candidate)
        except Exception:  # nosec B112  # not a mapped name
            continue
        if history and isinstance(history[0], int) and history[0] != 0:
            return abs(history[0]), str(history[1] or "")
    return 0, ""


def _tag_in(name: str) -> int:
    """The outermost object tag in a mapped name, or 0."""
    tags = _TAG.findall(name)
    try:
        return abs(int(tags[-1], 16)) if tags else 0
    except ValueError:
        return 0


def _by_id(doc: Any, ident: int) -> Any:
    for candidate in getattr(doc, "Objects", []):
        if getattr(candidate, "ID", None) == ident:
            return candidate
    return None


def _is_feature(obj: Any) -> bool:
    try:
        return bool(obj.isDerivedFrom("PartDesign::Feature")
                    or obj.isDerivedFrom("Part::Feature")
                    and not obj.isDerivedFrom("Part::Part2DObject"))
    except Exception:
        return False


def origin(obj: Any, subname: str) -> Any:
    """The feature that first made the picked element of `obj`, or None.

    Walks the element map back until ";:G" (generated) or a non-solid
    owner; ";:M" (modified) and bare tags continue to the earlier feature.
    """
    mapped = mapped_of(subname)
    name = ";" + mapped if mapped else element_of(subname)
    if not name:
        return None
    doc = obj.Document
    current = obj
    found = None
    seen: set[int] = set()
    for _step in range(_MAX_STEPS):
        owner_id, before = _history(current, name)
        if not owner_id and current is obj:
            owner_id = _tag_in(mapped)
        owner = _by_id(doc, owner_id) if owner_id else None
        if owner is None or not _is_feature(owner) or owner_id in seen:
            break
        seen.add(owner_id)
        found = owner
        earlier = _by_id(doc, _tag_in(before)) if before else None
        if (";:G" in before or earlier is None
                or not _is_feature(earlier) or earlier is owner):
            break
        current, name, found = earlier, before, earlier
    if found is None or found is obj or found.Name == obj.Name:
        return None
    return found


class Selected:
    """A selection by element, for a burst of picks to look up."""

    def __init__(self, selection: Sequence[SelectionEntry]) -> None:
        #: Per element, the newest first: (top object, full subname).
        self._entries: dict[str, list[tuple[str | None, str]]] = {}
        for entry in reversed(list(selection or [])):
            top = getattr(entry.Object, "Name", None)
            for name in reversed(list(entry.SubElementNames or [])):
                if mapped_of(name):
                    self._entries.setdefault(element_of(name), []).append(
                        (top, name))

    def full_pick(self, top_name: str, subname: str) -> tuple[str, str]:
        """The pick as the selection holds it: (top object, full subname).

        Only the selection's subname carries the mapped name; the
        observer's does not.
        """
        for top, name in self._entries.get(element_of(subname), ()):
            if top == top_name or top_name in name.split(".")[:-2]:
                return str(top), name
        return top_name, subname


def target(doc: Any, top_name: str, subname: str,
           makers: Makers | None = None) -> str | None:
    """The name of the row to reveal for one pick, or None.

    `makers` keeps what was read of the features for the next pick.
    """
    top = doc.getObject(top_name) if doc is not None else None
    if top is None:
        return None
    picked = top
    if subname:
        try:
            leaf = top.getSubObject(subname, retType=1)
        except Exception:
            leaf = None
        if leaf is not None:
            picked = leaf
    made_by = origin(picked, subname)
    if made_by is not None:
        made_by = _first_holding(picked, subname, made_by,
                                 makers or Makers())
    return (made_by or picked).Name


#: How far a point may sit off a surface and still lie on it.
_ON_SURFACE = 1e-6


#: How many of a face's corners are looked for in another face.
_CORNERS = 4
#: The surface whose faces' boxes are exact: its mesh cuts no corners.
_PLANE = "Part::GeomPlane"
#: FreeCAD measures a curved face's box on its mesh, which cuts corners:
#: far more than a mesh may stray, as a part of the shape's size.
_MESH_MARGIN = 0.01


#: Least x, y and z, then the greatest.
_Box = tuple[float, float, float, float, float, float]


def _box_of(shape: Any, margin: float = 0.0) -> _Box:
    box = shape.BoundBox
    return (box.XMin - margin, box.YMin - margin, box.ZMin - margin,
            box.XMax + margin, box.YMax + margin, box.ZMax + margin)


class _Part(NamedTuple):
    """A face of a feature, with what a pick is compared to."""

    face: Any
    surface: Any


def _meet(a: _Box, b: _Box) -> bool:
    return (a[0] <= b[3] and a[3] >= b[0] and a[1] <= b[4]
            and a[4] >= b[1] and a[2] <= b[5] and a[5] >= b[2])


class _Row:
    """Faces along x, to find those near a pick without asking each."""

    def __init__(self, parts: list[tuple[_Box, _Part]]) -> None:
        self._parts = sorted(parts, key=lambda part: part[0][0])
        self._starts = [box[0] for box, _part in self._parts]
        self._widest = max((box[3] - box[0] for box, _part in parts),
                           default=0.0)

    def near(self, picked: _Box) -> Iterator[_Part]:
        first = bisect_left(self._starts, picked[0] - self._widest)
        last = bisect_right(self._starts, picked[3])
        for box, part in self._parts[first:last]:
            if _meet(box, picked):
                yield part


class _Picked(NamedTuple):
    face: Any
    kind: type
    box: _Box
    corners: list[Any]
    #: Points on its surface: its corners and its middle.
    points: list[Any]


def _picked_face(face: Any) -> _Picked:
    u0, u1, v0, v1 = face.ParameterRange
    corners = [v.Point for v in face.Vertexes]
    middle = face.Surface.value((u0 + u1) / 2, (v0 + v1) / 2)
    return _Picked(face, type(face.Surface), _box_of(face), corners,
                   [*corners, middle])


def _touches(part: _Part, picked: _Picked) -> bool:
    """Whether two faces on one surface meet; the distance is dear."""
    for corner in picked.corners[:_CORNERS]:
        if part.face.isPartOfDomain(*part.surface.parameter(corner)):
            return True
    return bool(part.face.distToShape(picked.face)[0] < _ON_SURFACE)


def _is_piece(picked: _Picked, part: _Part) -> bool:
    """Whether `picked` is a piece of `part`: on its surface, touching it.

    A later feature may trim a face it did not make; the piece left keeps
    its maker's surface.
    """
    try:
        if any(part.surface.projectPoint(p, "LowerDistance") > _ON_SURFACE
               for p in picked.points):
            return False
        if part.surface.TypeId == _PLANE and not _meet(
                _box_of(part.face, _ON_SURFACE), picked.box):
            return False
        return _touches(part, picked)
    except Exception:
        return False


class _Faces:
    """A feature's faces, read as far as the picks so far need."""

    def __init__(self, shape: Any) -> None:
        self.shape = shape
        self._asked = False
        self._kinds: dict[type, _Row] | None = None

    def near(self, picked: _Picked) -> Iterator[_Part]:
        """The faces on `picked`'s kind of surface that may touch it.

        Boxes are dearer to read than one pick gains by them.
        """
        if self._asked and self._kinds is None:
            self._kinds = self._read()
        self._asked = True
        if self._kinds is not None:
            if picked.kind in self._kinds:
                yield from self._kinds[picked.kind].near(picked.box)
            return
        for face in self.shape.Faces:
            surface = face.Surface
            if type(surface) is picked.kind:
                yield _Part(face, surface)

    def _read(self) -> dict[type, _Row]:
        margin = max(self.shape.BoundBox.DiagonalLength * _MESH_MARGIN,
                     _ON_SURFACE)
        kinds: dict[type, list[tuple[_Box, _Part]]] = {}
        for face in self.shape.Faces:
            surface = face.Surface
            kinds.setdefault(type(surface), []).append(
                (_box_of(face, margin), _Part(face, surface)))
        return {kind: _Row(parts) for kind, parts in kinds.items()}


class Makers:
    """Which features have a face; their faces are read once.

    For one burst of picks: it doesn't notice a recompute.
    """

    def __init__(self) -> None:
        self._faces: dict[tuple[str, str], _Faces] = {}

    def holds(self, feature: Any, face: Any) -> bool:
        """Whether `feature` has `face`, or a face it is a piece of."""
        try:
            key = (str(feature.Document.Name), str(feature.Name))
            if key not in self._faces:
                self._faces[key] = _Faces(feature.Shape)
            faces = self._faces[key]
            if faces.shape.findSubShape(face)[1]:
                return True
            picked = _picked_face(face)
            return any(_is_piece(picked, part)
                       for part in faces.near(picked))
        except Exception:
            return False


def _first_holding(picked: Any, subname: str, found: Any,
                   makers: Makers) -> Any:
    """The earliest feature from `found` that has the face, or a piece of it.

    The element map can trace a face that a later feature made to an
    earlier one: a cut's new faces keep its input's tags. The face's
    geometry settles it.
    """
    element = element_of(subname)
    if not element.startswith("Face"):
        return found
    try:
        face = picked.getSubObject(subname)
    except Exception:
        return found
    if face is None or getattr(face, "ShapeType", "") != "Face" \
            or makers.holds(found, face):
        return found
    chain = []
    current = getattr(picked, "Tip", None) or picked
    for _step in range(_MAX_STEPS * 8):
        if current is None or current is found:
            break
        chain.append(current)
        current = getattr(current, "BaseFeature", None)
    if current is not found:
        return found
    for feature in reversed(chain):
        if _is_feature(feature) and makers.holds(feature, face):
            return feature
    return found
