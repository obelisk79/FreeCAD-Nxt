"""A MultiTransform's steps, as cards in its task panel.

Each step is one of its Transformations: a pattern feature of its own,
laid out by that pattern's template, less what the MultiTransform holds
for every step (what is repeated, and the result). One step is open at
a time; the others show a summary. Steps are added, removed and
reordered here, inside the task's undo step: Cancel takes them back.

A step's fields are named "<step>/<property>" (STEP), so the one
inspector bridge serves the MultiTransform and every step.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..app.i18n import QT_TRANSLATE_NOOP, translate
from ..inspector import templates

TYPE = "PartDesign::MultiTransform"
STEP = "/"
#: The add-a-step list's name; its choices are KINDS' types.
ADD = ":add-step"
ADD_CARD = "Add step"
#: (type, its name) for each kind of step, in FreeCAD's menu order.
KINDS: tuple[tuple[str, str], ...] = (
    ("PartDesign::Mirrored", QT_TRANSLATE_NOOP("Nxt", "Mirror")),
    ("PartDesign::LinearPattern", QT_TRANSLATE_NOOP("Nxt", "Linear pattern")),
    ("PartDesign::PolarPattern", QT_TRANSLATE_NOOP("Nxt", "Polar pattern")),
    ("PartDesign::CircularPattern",
     QT_TRANSLATE_NOOP("Nxt", "Circular pattern")),
    ("PartDesign::PathPattern", QT_TRANSLATE_NOOP("Nxt", "Path pattern")),
    ("PartDesign::PointPattern", QT_TRANSLATE_NOOP("Nxt", "Point pattern")),
    ("PartDesign::Scaled", QT_TRANSLATE_NOOP("Nxt", "Scale")),
)
#: A step template's cards the MultiTransform holds for all its steps.
SHARED_CARDS = frozenset({"Transform", "Result", "Operation"})
#: What FreeCAD gives a new step (TaskMultiTransformParameters).
DEFAULTS: dict[str, dict[str, Any]] = {
    "PartDesign::LinearPattern": {"Length": 100, "Occurrences": 2},
    "PartDesign::PolarPattern": {"Angle": 360, "Occurrences": 2},
    "PartDesign::Scaled": {"Factor": 2, "Occurrences": 2},
}
#: Where a new step points: (property, its profile sketch's axis, the
#: body origin's feature when there is no sketch).
REFERENCES: dict[str, tuple[str, str, str]] = {
    "PartDesign::Mirrored": ("MirrorPlane", "V_Axis", "XY_Plane"),
    "PartDesign::LinearPattern": ("Direction", "H_Axis", "X_Axis"),
    "PartDesign::PolarPattern": ("Axis", "N_Axis", "Z_Axis"),
    "PartDesign::CircularPattern": ("Axis", "N_Axis", "Z_Axis"),
}
ENTRY = {"label": "", "wide": True, "unit": "", "checked": False,
         "links": [], "parts": [], "expression": "", "readOnly": False,
         "mixed": False, "tip": "", "chips": []}


def is_multi(obj: Any) -> bool:
    return str(getattr(obj, "TypeId", "")) == TYPE


def split(prop: str) -> tuple[str, str]:
    """("<step>", "<property>") for a step's field, ("", prop) else."""
    step, sep, rest = prop.partition(STEP)
    return (step, rest) if sep else ("", prop)


def steps(obj: Any) -> list[Any]:
    return [s for s in (getattr(obj, "Transformations", None) or ()) if s]


def route(objects: list[Any], prop: str) -> tuple[list[Any], str]:
    """The objects a field edits, and its own property name."""
    step, rest = split(prop)
    if not step or len(objects) != 1 or not is_multi(objects[0]):
        return objects, prop
    found = objects[0].Document.getObject(step)
    return ([found], rest) if found is not None else ([], rest)


def kind_name(type_id: str) -> str:
    return next((translate("Nxt", name) for kind, name in KINDS
                 if kind == type_id), type_id.split("::")[-1])


def _prefixed(entry: dict[str, Any], step: str) -> dict[str, Any]:
    out: dict[str, Any] = dict(entry, name=step + STEP + str(entry["name"]))
    for key in ("lead", "trail"):
        if isinstance(out.get(key), dict):
            out[key] = _prefixed(out[key], step)
    if out.get("beside"):
        out["beside"] = [_prefixed(e, step) for e in out["beside"]]
    return out


def _sections(cards: list[dict[str, Any]], step: str,
              opened: dict[str, bool]) -> list[dict[str, Any]]:
    """A step template's own cards, as they are on their own feature.

    Their fields are the step's ("<step>/<property>"), and each card is
    opened or closed by its own name ("<step>/<card>"), as headed cards
    are: a Linear step's second direction stays closed while unused.
    """
    out = []
    for card in cards:
        if not card.get("template") or card.get("key") in SHARED_CARDS:
            continue
        name = step + STEP + str(card.get("key", card["name"]))
        section = dict(card, name=name, title=card["name"],
                       items=[_prefixed(e, step) for e in card["items"]],
                       after=[_prefixed(e, step)
                              for e in card.get("after", ())],
                       columns=[dict(c, items=[_prefixed(e, step)
                                               for e in c["items"]])
                                for c in card.get("columns", ())])
        if name in opened and card.get("heading", True):
            section["open"] = opened[name]
        out.append(section)
    return out


def _entries(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for s in sections
            for e in (*s["items"], *(i for c in s["columns"]
                                     for i in c["items"]), *s["after"])]


def compose(obj: Any, own: list[dict[str, Any]], opened: str,
            describe: Callable[[list[Any]], list[dict[str, Any]]],
            sections_opened: dict[str, bool] | None = None
            ) -> list[dict[str, Any]]:
    """The MultiTransform's cards with a card per step, and one to add."""
    chain = steps(obj)
    cards = []
    for index, step in enumerate(chain):
        sections = _sections(describe([step]), step.Name,
                             sections_opened or {})
        entries = _entries(sections)
        cards.append({
            "name": step.Name, "key": step.Name,
            "title": kind_name(step.TypeId), "number": index + 1,
            "open": step.Name == opened, "heading": True, "items": [],
            "sections": sections, "columns": [], "after": [],
            "count": len(entries), "first": True, "hint": "",
            "template": "multi-step",
            "summary": templates.summary(entries),
            "step": {"name": step.Name, "index": index,
                     "last": len(chain) - 1}})
    cards.append({
        "name": translate("Nxt", ADD_CARD), "key": ADD_CARD, "open": True,
        "heading": False, "columns": [], "after": [], "count": 1,
        "first": True, "summary": "", "template": "multi-step",
        "hint": "",
        "items": [dict(ENTRY, name=ADD, kind="enum", editor="dropdown",
                       text="", options=["", *(k for k, _n in KINDS)],
                       optionLabels=[translate("Nxt", "Add a step…"),
                                     *(translate("Nxt", n)
                                       for _k, n in KINDS)])]})
    at = next((i for i, c in enumerate(own) if c.get("key") == "Result"),
              len(own))
    return own[:at] + cards + own[at:]


#: Patterns whose instances can be counted from their own settings.
COUNTED = frozenset({"PartDesign::Mirrored", "PartDesign::LinearPattern",
                     "PartDesign::PolarPattern", "PartDesign::Scaled",
                     "PartDesign::PathPattern", TYPE})
COUNT_CARD = "Instances"


def instances(obj: Any) -> int:
    """How many instances a pattern makes, the original included.

    0 if its settings don't say (a circular or point pattern's).
    """
    if is_multi(obj):
        return occurrences(steps(obj))
    return occurrences([obj])


def with_count(obj: Any, groups: list[dict[str, Any]]
               ) -> list[dict[str, Any]]:
    """`groups`, with a strip above the result: how many instances.

    The count multiplies as fast as a pattern's settings do.
    """
    if str(getattr(obj, "TypeId", "")) not in COUNTED:
        return groups
    total = instances(obj)
    if not total:
        return groups
    strip = {"name": translate("Nxt", COUNT_CARD), "key": COUNT_CARD,
             "open": True, "heading": False, "items": [], "columns": [],
             "after": [], "count": 0, "first": True, "summary": "",
             "template": "count", "banner": True,
             "hint": translate("Nxt", "%1 instances").replace(
                 "%1", str(total))}
    at = next((i for i, g in enumerate(groups) if g.get("key") == "Result"),
              len(groups))
    return groups[:at] + [strip] + groups[at:]


def _count(step: Any) -> int:
    """How many copies one step makes of what it is given; 0 if unknown."""
    kind = str(step.TypeId)
    if kind == "PartDesign::Mirrored":
        return 2
    if kind == "PartDesign::LinearPattern":
        return int(step.Occurrences) * int(getattr(step, "Occurrences2", 1))
    if kind in ("PartDesign::PolarPattern", "PartDesign::Scaled"):
        return int(step.Occurrences)
    if kind == "PartDesign::PathPattern" and hasattr(step, "Count"):
        return int(step.Count)
    return 0


def occurrences(chain: list[Any]) -> int:
    """Every step's copies multiplied; 0 when a step's count is unknown."""
    total = 1
    for step in chain:
        try:
            count = _count(step)
        except (AttributeError, TypeError, ValueError):
            count = 0
        if not count:
            return 0
        total *= count
    return total if chain else 0


def _profile_sketch(obj: Any) -> Any:
    for original in getattr(obj, "Originals", None) or ():
        profile = getattr(original, "Profile", None)
        target = profile[0] if isinstance(profile, tuple) else profile
        if getattr(target, "TypeId", "") == "Sketcher::SketchObject":
            return target
    return None


def _origin_feature(body: Any, role: str) -> Any:
    origin = getattr(body, "Origin", None)
    for feature in getattr(origin, "OriginFeatures", None) or ():
        if getattr(feature, "Role", "") == role:
            return feature
    return None


def _body(obj: Any) -> Any:
    body = getattr(obj, "_Body", None)
    if body is not None:
        return body
    return next((o for o in obj.InList if o.TypeId == "PartDesign::Body"),
                None)


def add_step(obj: Any, kind: str, after: str = "") -> str:
    """A new step of `kind` after the step `after` (else last); its name.

    Made as FreeCAD's own panel makes it: in the body, hidden, pointing at
    the profile's sketch, or the body's origin.
    """
    body = _body(obj)
    if body is None or kind not in dict(KINDS):
        return ""
    step = body.newObject(kind, kind.split("::")[-1])
    reference = REFERENCES.get(kind)
    if reference is not None:
        prop, axis, role = reference
        sketch = _profile_sketch(obj)
        if sketch is not None:
            setattr(step, prop, (sketch, [axis]))
        else:
            feature = _origin_feature(body, role)
            if feature is not None:
                setattr(step, prop, (feature, [""]))
    for prop, value in DEFAULTS.get(kind, {}).items():
        setattr(step, prop, value)
    chain = steps(obj)
    names = [s.Name for s in chain]
    at = names.index(after) + 1 if after in names else len(chain)
    obj.Transformations = chain[:at] + [step] + chain[at:]
    if step.ViewObject is not None:
        step.ViewObject.Visibility = False
    obj.Document.recompute()
    return str(step.Name)


def remove_step(obj: Any, name: str) -> None:
    chain = steps(obj)
    obj.Transformations = [s for s in chain if s.Name != name]
    if obj.Document.getObject(name) is not None:
        obj.Document.removeObject(name)
    obj.Document.recompute()


def move_step(obj: Any, name: str, to: int) -> bool:
    """Put the step `name` at position `to`; False if nothing moved."""
    chain = steps(obj)
    names = [s.Name for s in chain]
    if name not in names:
        return False
    to = max(0, min(len(chain) - 1, to))
    step = chain.pop(names.index(name))
    if names.index(name) == to:
        return False
    chain.insert(to, step)
    obj.Transformations = chain
    obj.Document.recompute()
    return True
