"""Object facts for menu conditions, from the tree snapshot and FreeCAD.

Every read is guarded: an unreadable fact is simply absent.
"""

from __future__ import annotations

import contextlib
from typing import Any

from ..tree import health
from .definitions import ObjectFacts

SKETCH = "Sketcher::SketchObject"
#: Containers hold sketches; they are not built from them.
GROUP = "App::GroupExtension"


def type_chain(type_id: str) -> tuple[str, ...]:
    """`type_id` followed by every type it derives from."""
    chain = [type_id] if type_id else []
    with contextlib.suppress(Exception):
        from FreeCAD import Base
        kind = Base.TypeId.fromName(type_id)
        while True:
            kind = kind.getParent()
            if kind.isBad():
                break
            chain.append(str(kind.Name))
    return tuple(chain)


def of(obj: Any, node: Any = None, nodes: dict[str, Any] | None = None
       ) -> ObjectFacts:
    """The facts for one object, using its snapshot node when given."""
    flags: set[str] = set()
    type_id = str(getattr(obj, "TypeId", ""))

    if node is not None:
        if node.in_error:
            flags.add("failed")
        if node.after_tip:
            flags.add("past_tip")
        body = (nodes or {}).get(node.body or "")
        if body is not None and getattr(body, "tip", None) == node.name:
            flags.add("is_tip")
        if (type_id.startswith("Sketcher::")
                and node.severity >= health.WARNING):
            flags.add("solver_issues")
        if node.consumers:
            flags.add("has_dependents")
        if node.refs or node.inputs:
            flags.add("has_inputs")
        if node.touched:
            flags.add("out_of_date")
    # Sketches and datums too, not only the snapshot's feature stack.
    in_body = bool(node is not None and (node.body or node.is_feature)) \
        or _guard(lambda: obj.getParentGeoFeatureGroup().TypeId
                  == "PartDesign::Body")

    if _guard(lambda: len(obj.ExpressionEngine) > 0):
        flags.add("has_expression")
    if _guard(lambda: _placement_editable(obj)):
        flags.add("editable_placement")
    if _guard(lambda: hasattr(obj, "Suppressed")):
        flags.add("suppressible")
    if _guard(lambda: bool(obj.Suppressed)):
        flags.add("suppressed")
    if _guard(lambda: _linked(obj)):
        flags.add("linked")
    if _guard(lambda: sketches(obj)):
        flags.add("has_sketch")
    if _guard(lambda: hasattr(obj, "Shape")):
        flags.add("has_shape")
    if _guard(lambda: bool(obj.ViewObject.Visibility)):
        flags.add("shown_in_3d")
    if _guard(lambda: _editing(obj)):
        flags.add("editing")
    if _guard(lambda: obj.hasExtension("Part::AttachExtension")):
        flags.add("attachable")

    return ObjectFacts(types=type_chain(type_id),
                       proxy_module=_proxy_module(obj),
                       in_body=in_body, flags=frozenset(flags))


def sketches(obj: Any) -> list[Any]:
    """The sketches `obj` is built from, its profile first.

    A sketch it is only attached to gives no geometry, so is left out;
    so is one a container merely holds.
    """
    if obj.isDerivedFrom(SKETCH) or obj.hasExtension(GROUP):
        return []
    attached = {target.Name for target, _ in
                getattr(obj, "AttachmentSupport", None) or ()}
    found = [o for o in obj.OutList
             if o.isDerivedFrom(SKETCH) and o.Name not in attached]
    profile = getattr(obj, "Profile", None)
    lead = profile[0] if profile else None
    return sorted(found, key=lambda o: o is not lead)


def _linked(obj: Any) -> bool:
    """Some link shows `obj`; a link depends on it, so it is in InList."""
    return any(other.getLinkedObject(True) is obj for other in obj.InList
               if other is not obj)


def _guard(test: Any) -> bool:
    try:
        return bool(test())
    except Exception:
        return False


def _placement_editable(obj: Any) -> bool:
    if "Placement" not in obj.PropertiesList:
        return False
    status = obj.getPropertyStatus("Placement")
    return not {"ReadOnly", "Immutable", "Hidden"} & set(status)


def _editing(obj: Any) -> bool:
    import FreeCADGui as Gui
    doc = Gui.getDocument(obj.Document.Name)
    editing: Any = doc.getInEdit() if doc is not None else None
    return editing is not None and editing.Object is obj


def _proxy_module(obj: Any) -> str:
    proxy = getattr(obj, "Proxy", None)
    if proxy is None:
        return ""
    return str(getattr(type(proxy), "__module__", ""))
