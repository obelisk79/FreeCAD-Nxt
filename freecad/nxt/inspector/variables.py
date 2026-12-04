"""A VarSet's variables: the properties added to it, and editing them.

FreeCAD can't change a property's type, so a variable's type is chosen
once, when it is added.
"""

from __future__ import annotations

import contextlib
import re
import traceback
from collections.abc import Callable
from typing import Any

import FreeCAD as App

from ..core import property_kinds, units
from ..core.transaction import transaction
from . import layout

#: In getPropertyStatus: a property added to the object, not built in.
DYNAMIC_STATUS = 21
#: Types a new variable may have: (type id, label, an example value
#: shown in the add form's empty Value field).
TYPES = (
    ("App::PropertyLength", "Length", "20 mm"),
    ("App::PropertyAngle", "Angle", "45 °"),
    ("App::PropertyArea", "Area", "100 mm^2"),
    ("App::PropertyVolume", "Volume", "1000 mm^3"),
    ("App::PropertyFloat", "Number", "1.5"),
    ("App::PropertyInteger", "Integer", "3"),
    ("App::PropertyBool", "Yes/no", ""),
    ("App::PropertyString", "Text", "Steel"),
)
LABELS = {type_id: label for type_id, label, _example in TYPES}
#: FreeCAD's group for a VarSet's variables.
GROUP = "Base"


class RefusedError(Exception):
    """Why a change was refused, in words for the user."""


def added(obj: Any) -> tuple[str, ...]:
    """The properties added to an object (a VarSet's variables)."""
    found = []
    for prop in getattr(obj, "PropertiesList", ()) or ():
        with contextlib.suppress(Exception):
            if DYNAMIC_STATUS in obj.getPropertyStatus(prop):
                found.append(prop)
    return tuple(found)


def type_label(type_id: str) -> str:
    return LABELS.get(type_id, type_id.replace("App::Property", ""))


def tip_of(obj: Any, prop: str) -> str:
    try:
        return str(obj.getDocumentationOfProperty(prop) or "")
    except Exception:
        return ""


def _why_not(exc: Exception) -> str:
    text = str(exc)
    if "already exists" in text:
        return "That name's already taken. Try another."
    if "Invalid property name" in text:
        return "Start with a letter; use letters, digits and underscores."
    return text


def _changed(obj: Any, what: str, change: Callable[[], None]) -> str:
    """Run `change` as one undo step; "" if it took, else why not."""
    doc = getattr(obj, "Document", None)
    if doc is None:
        return "The object is gone."
    try:
        with transaction(doc, what):
            change()
    except NameError as exc:
        return _why_not(exc)
    except RefusedError as exc:
        return str(exc)
    except Exception as exc:
        App.Console.PrintError(traceback.format_exc())
        return str(exc)
    doc.recompute()
    return ""


def edit(obj: Any, prop: str, name: str, tip: str) -> str:
    """Rename a variable and set its tooltip; "" or why not.

    FreeCAD's rename updates expressions that use it, and undoes; a
    tooltip change is not undone (FreeCAD keeps no history for it).
    """
    name = name.strip()
    if not name:
        return "Enter a name."

    def change() -> None:
        if name != prop:
            obj.renameProperty(prop, name)
        if tip != tip_of(obj, name):
            obj.setDocumentationOfProperty(name, tip)
    return _changed(obj, "Edit variable %s" % prop, change)


def users(obj: Any, prop: str) -> list[str]:
    """"Object.Property" of each expression that reads this variable."""
    owners = {re.escape(obj.Name), re.escape("<<%s>>" % obj.Label)}
    if re.fullmatch(r"\w+", obj.Label):
        owners.add(re.escape(obj.Label))
    used = re.compile(r"(?<![\w.])(?:%s)\.%s\b"
                      % ("|".join(owners), re.escape(prop)))
    found = []
    for other in obj.Document.Objects:
        for path, expression in getattr(other, "ExpressionEngine", ()) or ():
            if used.search(expression):
                found.append("%s.%s" % (other.Label, path.lstrip(".")))
    return found


def remove(obj: Any, prop: str) -> str:
    """Delete a variable as one undo step; "" or why not.

    Not while an expression reads it: that would break silently.
    """
    if prop not in added(obj):
        return "Only variables added to the set can be deleted."
    readers = users(obj, prop)
    if readers:
        return "Used by %s; change those first." % ", ".join(readers)
    return _changed(obj, "Delete variable %s" % prop,
                    lambda: obj.removeProperty(prop))


def add(obj: Any, type_id: str, name: str, value: str | bool = "",
        tip: str = "") -> str:
    """Add a variable, with its first value or "=expression" if given.

    One undo step, in the variables' group; "" or why not.
    """
    name = name.strip()
    if isinstance(value, str):
        value = value.strip()
    if not name:
        return "Enter a name."
    if type_id not in LABELS:
        return "Choose a type."
    group = next((obj.getGroupOfProperty(p) for p in added(obj)), GROUP)

    def change() -> None:
        obj.addProperty(type_id, name, group, tip)
        if value:
            _set_first(obj, name, value)
    return _changed(obj, "Add variable %s" % name, change)


def _set_first(obj: Any, prop: str, value: str | bool) -> None:
    """Set a new variable as the inspector sets a value typed into it."""
    unit = ""
    if property_kinds.kind_of(obj.getTypeIdOfProperty(prop)) == "quantity":
        shown = getattr(obj, prop)
        unit = units.split_number_and_unit(
            getattr(shown, "UserString", str(shown)))[1]
    try:
        layout.assign(obj, obj, prop, value, unit)
    except Exception as exc:
        raise RefusedError(layout.problem(obj, prop, value, exc)) from exc
