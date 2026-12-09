"""Expression editing for value fields: suggestions and a live result.

Fields name their owner as "Document#Name" or "Name"; parsing is pure
string work and only `Expressions` reads the document.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from ..app.i18n import translate
from ..core.qt import QtCore
from ..ui import quick_host

FUNCTIONS: tuple[str, ...] = (
    "abs", "acos", "asin", "atan", "atan2", "cath", "ceil", "cos", "cosh",
    "exp", "floor", "hypot", "log", "log10", "max", "min", "mod", "pow",
    "round", "sin", "sinh", "sqrt", "tan", "tanh", "trunc",
    "average", "count", "stddev", "sum",
    "create", "list", "matrix", "placement", "rotation", "vector",
)
CONSTANTS: tuple[str, ...] = ("pi", "e")
LIMIT = 12
#: The "<<" that opens a label in an expression.
LABEL_OPEN = 2
VARSET = "App::VarSet"
SHEET = "Spreadsheet::Sheet"
#: FreeCAD's Property::PropDynamic: a property added to the object.
PROP_DYNAMIC = 21

#: Names, <<labels>>, dots and "#"; anything else ends a reference.
_REFERENCE = re.compile(r"(?:<<[^>]*>>|<<[^>]*$|[\w#.])*$")
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*$")
#: The head of a dotted reference: a name, or a <<label>>, before a ".".
_HEAD = re.compile(r"(?<![\w.#>])(?:<<([^<>]*)>>|([A-Za-z_]\w*))(?=\s*\.)")


@dataclass(frozen=True)
class Token:
    """The reference at the cursor: "Pad.Le" -> owner "Pad", prefix "Le"."""

    start: int
    owner: str
    prefix: str


@dataclass(frozen=True)
class Suggestion:
    """One completion entry."""

    label: str
    insert: str
    kind: str           # "object", "property", "variable", "function",
    #                     "constant"
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"label": self.label, "insert": self.insert,
                "kind": self.kind, "detail": self.detail}


@dataclass(frozen=True)
class Variable:
    """A value to use by its name alone: a VarSet's or a sheet alias."""

    name: str
    owner: str          # the owner's reference: "VarSet", "<<Params>>"
    shown: str          # the owner as the user knows it
    value: str


def token_at(text: str, cursor: int) -> Token:
    """The reference being typed just before `cursor`."""
    before = text[:max(0, min(cursor, len(text)))]
    match = _REFERENCE.search(before)
    start = match.start() if match else len(before)
    # A label's "<<" half typed ("=<b"): its opening, not "less than",
    # where no value comes before it.
    head = before[:start]
    opening = len(head) - len(head.rstrip("<"))
    ahead = head[:len(head) - opening][-1:]
    if 0 < opening <= LABEL_OPEN and not ahead.strip("=+-*/^%(,;:?! "):
        start -= opening
    fragment = before[start:]
    if fragment.startswith("="):
        fragment, start = fragment[1:], start + 1
    owner, dot, prefix = fragment.rpartition(".")
    if not dot:
        return Token(start, "", fragment)
    return Token(start + len(owner) + 1, owner, prefix)


def reference(name: str, label: str) -> str:
    """How an expression names an object: its Name, or <<its Label>>."""
    if label and label != name:
        return "<<%s>>" % label
    return name


def resolve(name: str, objects: Sequence[tuple[str, str]]
            ) -> list[tuple[str, str]]:
    """The objects `name` means: by name or label, else ignoring case.

    More than one only when ignoring case leaves it open.
    """
    exact = [o for o in objects if name in o]
    if exact:
        return exact[:1]
    low = name.lower()
    return [o for o in objects
            if o[0].lower() == low or o[1].lower() == low]


def _heads(expression: str) -> Iterable[tuple[re.Match[str], str]]:
    for match in _HEAD.finditer(expression):
        yield match, match.group(1) if match.group(1) is not None \
            else match.group(2)


def fixed_case(expression: str, objects: Sequence[tuple[str, str]],
               own: Collection[str]) -> str:
    """`expression` with each object it names written as FreeCAD wants.

    FreeCAD matches names exactly, and takes one it cannot find for a
    property of the owner ("Varset.foo" in Pad: Pad's "Varset"). A name
    that is not the owner's property and means one object only when case
    is ignored is written as that object's reference.
    """
    out, last = [], 0
    for match, head in _heads(expression):
        if head in own:
            continue
        found = resolve(head, objects)
        if len(found) != 1 or head in found[0]:
            continue
        out.append(expression[last:match.start()])
        out.append(reference(*found[0]))
        last = match.end()
    out.append(expression[last:])
    return "".join(out)


def unknown_name(expression: str, objects: Sequence[tuple[str, str]],
                 own: Collection[str]) -> str:
    """Why a name in `expression` resolves to nothing; "" if all do."""
    for _match, head in _heads(expression):
        if head in own:
            continue
        found = resolve(head, objects)
        if len(found) == 1:
            continue
        if not found:
            return translate("Nxt", "No object or property named '%1'"
                             ).replace("%1", head)
        return translate("Nxt", "'%1' could mean any of: %2").replace(
            "%1", head).replace("%2", ", ".join(
                reference(*o) for o in found))
    return ""


def unreference(text: str) -> str:
    """A reference as written, back to a name or a label."""
    text = text.split("#")[-1]
    if text.startswith("<<") and text.endswith(">>"):
        return text[2:-2]
    return text


def _matches(prefix: str, *names: str) -> int:
    """0 prefix match, 1 substring match, -1 none."""
    want = prefix.lower()
    best = -1
    for name in names:
        low = name.lower()
        if low.startswith(want):
            return 0
        if want and want in low:
            best = 1
    return best


def _ranked(found: Iterable[tuple[int, int, Suggestion]]
            ) -> list[Suggestion]:
    return [s for _rank, _order, s in sorted(found, key=lambda f: f[:2])]


def suggest(token: Token, objects: Sequence[tuple[str, str]],
            owner_properties: Sequence[str],
            properties_of: Any,
            variables: Sequence[Variable] = ()) -> list[Suggestion]:
    """Suggestions for the token, best first.

    A variable is offered by its name alone, and goes in with its owner.
    """
    found: list[tuple[int, int, Suggestion]] = []
    if token.owner:
        props = properties_of(unreference(token.owner))
        for order, prop in enumerate(props or ()):
            rank = _matches(token.prefix, prop)
            if rank >= 0:
                found.append((rank, order, Suggestion(
                    prop, prop, "property", unreference(token.owner))))
        return _ranked(found)[:LIMIT]

    if token.prefix.startswith("<"):
        # A label being typed: only objects, matched without its "<<".
        bare = token.prefix.lstrip("<")
        for order, (name, label) in enumerate(objects):
            rank = _matches(bare, label, name)
            if rank >= 0:
                shown = label if label and label != name else name
                found.append((rank, order, Suggestion(
                    shown, reference(name, label) + ".", "object",
                    name if shown != name else "")))
        return _ranked(found)[:LIMIT]

    for order, prop in enumerate(owner_properties):
        rank = _matches(token.prefix, prop)
        if rank >= 0 and token.prefix:
            found.append((rank, order, Suggestion(prop, prop, "property")))
    base = len(found)
    for order, variable in enumerate(variables):
        rank = _matches(token.prefix, variable.name)
        if rank >= 0 and token.prefix:
            found.append((rank, base + order, Suggestion(
                variable.name, "%s.%s" % (variable.owner, variable.name),
                "variable", "%s · %s" % (variable.shown, variable.value)
                if variable.value else variable.shown)))
    base = len(found)
    for order, (name, label) in enumerate(objects):
        rank = _matches(token.prefix, name, label)
        if rank >= 0:
            shown = label if label and label != name else name
            found.append((rank, base + order, Suggestion(
                shown, reference(name, label) + ".", "object",
                name if shown != name else "")))
    base = len(found)
    for order, name in enumerate(FUNCTIONS):
        rank = _matches(token.prefix, name)
        if rank >= 0 and token.prefix:
            found.append((rank, base + order,
                          Suggestion(name, name + "(", "function")))
    for order, name in enumerate(CONSTANTS):
        if token.prefix and name.startswith(token.prefix):
            found.append((0, base + len(FUNCTIONS) + order,
                          Suggestion(name, name, "constant")))
    return _ranked(found)[:LIMIT]


def apply_suggestion(text: str, token: Token, cursor: int,
                     insert: str) -> tuple[str, int]:
    """The text with the token replaced by `insert`, and the new cursor."""
    end = cursor
    while end < len(text) and re.match(r"[\w]", text[end]):
        end += 1
    new = text[:token.start] + insert + text[end:]
    return new, token.start + len(insert)


def incomplete(text: str) -> bool:
    """Whether "=..." stops part-way: nothing, or a name half typed.

    Such text is not set as the keyboard leaves its field.
    """
    if not text.strip().startswith("="):
        return False
    expression = strip_marker(text)
    return (not expression or expression.endswith((".", "<"))
            or expression.count("<<") > expression.count(">>"))


def strip_marker(text: str) -> str:
    """An expression as typed, without the leading "=" that marks it."""
    text = text.strip()
    return text[1:].strip() if text.startswith("=") else text


def describe_value(value: Any) -> str:
    """A result, as the field would show it."""
    shown = getattr(value, "UserString", None)
    if isinstance(shown, str):
        return shown
    if isinstance(value, float):
        return "%g" % value
    return str(value)


# -- document side --

def _owner(path: str) -> Any:
    """Resolve "Document#Name" or "Name"."""
    import FreeCAD as App
    doc_name, _hash, name = path.rpartition("#")
    try:
        doc = App.getDocument(doc_name) if doc_name else App.ActiveDocument
    except Exception:
        return None
    return doc.getObject(name) if doc is not None and name else None


def _named(doc: Any, skip: Any = None) -> list[tuple[str, str]]:
    return [(str(o.Name), str(getattr(o, "Label", o.Name)))
            for o in getattr(doc, "Objects", ()) if o is not skip]


def prepared(obj: Any, text: str) -> str:
    """An expression as typed, "=" or not, ready to bind on `obj`."""
    expression = strip_marker(text)
    doc = getattr(obj, "Document", None)
    if doc is None or not expression:
        return expression
    return fixed_case(expression, _named(doc, obj),
                      set(getattr(obj, "PropertiesList", ())))


def why(obj: Any, expression: str) -> str:
    """Why a name in `expression` means nothing on `obj`; "" if none."""
    doc = getattr(obj, "Document", None)
    if not hasattr(doc, "Objects"):
        return ""
    return unknown_name(expression, _named(doc, obj),
                        set(getattr(obj, "PropertiesList", ())))


def _aliases(obj: Any) -> list[str]:
    """A sheet's aliases, as its cells are named; none for the rest."""
    if getattr(obj, "TypeId", "") != SHEET:
        return []
    with contextlib.suppress(Exception):
        return [alias for alias in (obj.getAlias(cell)
                                    for cell in obj.getUsedCells())
                if alias]
    return []


def variables(doc: Any, skip: Any = None) -> list[Variable]:
    """The VarSets' added properties and the sheets' aliases in `doc`.

    Not `skip`'s: the field's own object offers them as its properties.
    """
    out: list[Variable] = []
    for obj in getattr(doc, "Objects", ()):
        kind = getattr(obj, "TypeId", "")
        if obj is skip or kind not in (VARSET, SHEET):
            continue
        owner = reference(obj.Name, obj.Label)
        shown = obj.Label
        with contextlib.suppress(Exception):
            if kind == VARSET:
                for prop in obj.PropertiesList:
                    if PROP_DYNAMIC in obj.getPropertyStatus(prop):
                        out.append(Variable(prop, owner, shown,
                                            describe_value(getattr(
                                                obj, prop, ""))))
            else:
                for cell in obj.getUsedCells():
                    alias = obj.getAlias(cell)
                    if alias:
                        out.append(Variable(alias, owner, shown,
                                            describe_value(obj.get(alias))))
    return out


def _visible_properties(obj: Any) -> list[str]:
    out = []
    for prop in getattr(obj, "PropertiesList", ()):
        with contextlib.suppress(Exception):
            if "Hidden" in obj.getPropertyStatus(prop):
                continue
        out.append(prop)
    return out


class Expressions(QtCore.QObject):
    """QML helper for expression fields."""

    @QtCore.Slot(str, str, int, result="QVariantList")
    def suggest(self, owner: str, text: str,  # noqa: N802
                cursor: int) -> list[dict[str, str]]:
        obj = _owner(owner)
        if obj is None:
            return []
        doc = obj.Document
        objects = _named(doc, obj)

        def properties_of(name: str) -> list[str] | None:
            found = resolve(name, objects)
            if len(found) != 1:
                return None
            owner_obj = doc.getObject(found[0][0])
            return _aliases(owner_obj) + _visible_properties(owner_obj)

        token = token_at(text, cursor)
        return [s.as_dict() for s in suggest(
            token, objects, _visible_properties(obj), properties_of,
            variables(doc, obj) if token.prefix and not token.owner
            else ())]

    @QtCore.Slot(str, result=bool)
    def incomplete(self, text: str) -> bool:
        return incomplete(text)

    @QtCore.Slot(str, int, result=bool)
    def naming(self, text: str, cursor: int) -> bool:
        """Whether the letters of a name come right before the cursor."""
        return bool(token_at(text, cursor).prefix)

    @QtCore.Slot(str, int, str, result="QVariantMap")
    def complete(self, text: str, cursor: int,  # noqa: N802
                 insert: str) -> dict[str, Any]:
        """Insert a suggestion: {text, cursor}."""
        new, at = apply_suggestion(text, token_at(text, cursor), cursor,
                                   insert)
        return {"text": new, "cursor": at}

    @QtCore.Slot(QtCore.QObject, result=QtCore.QPointF)
    def anchorOffset(self, item: Any) -> QtCore.QPointF:  # noqa: N802
        """Popup offset; the Wayland workaround lives in quick_host."""
        return quick_host.popup_offset(item)

    @QtCore.Slot(QtCore.QObject)
    def refocus(self, item: Any) -> None:
        """Give the keyboard back to the view holding `item`.

        A click on the suggestions' window can take it, on Windows.
        """
        view = quick_host.view_of(item.window()) if item is not None \
            else None
        if view is not None:
            view.activateWindow()
            view.setFocus()

    @QtCore.Slot(QtCore.QObject, result=QtCore.QRectF)
    def popupRoom(self, item: Any) -> QtCore.QRectF:  # noqa: N802
        """Where a popup may go; empty when no view holds `item`."""
        return quick_host.popup_room(item)

    @QtCore.Slot(str, str, result="QVariantMap")
    def evaluate(self, owner: str, text: str) -> dict[str, Any]:  # noqa: N802
        """{ok, text}: the value, or the first line of the error."""
        obj = _owner(owner)
        expression = prepared(obj, text) if obj is not None else ""
        if obj is None or not expression:
            return {"ok": False, "text": ""}
        try:
            value = obj.evalExpression(expression)
        except Exception as exc:
            message = str(exc).strip().splitlines()
            return {"ok": False, "text": why(obj, expression)
                    or (message[0] if message else "")}
        return {"ok": True, "text": describe_value(value)}


_helper: Expressions | None = None


def helper() -> Expressions:
    """The shared Expressions instance."""
    global _helper
    if _helper is None:
        _helper = Expressions()
    return _helper


def register(context: Any) -> None:
    """Expose `expressions` to a QML context."""
    context.setContextProperty("expressions", helper())
