"""A VarSet's variables: renaming, tooltips, adding and deleting.

Run with: python3 tests/test_variables.py
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402

App, Gui = fakes.install()

from freecad.nxt.inspector import variables  # noqa: E402


class Quantity:
    def __init__(self, text: str) -> None:
        self.UserString = text


class FakeDocument:
    def __init__(self) -> None:
        self.log: list[str] = []

    def openTransaction(self, name: str) -> None:
        self.log.append("open " + name)

    def commitTransaction(self) -> None:
        self.log.append("commit")

    def abortTransaction(self) -> None:
        self.log.append("abort")

    def recompute(self) -> None:
        self.log.append("recompute")

    #: The document's objects; tests add expression owners here.
    Objects: list[object] = []


class FakeVarSet:
    """Enough of an App::VarSet: added properties, tooltips, rename."""

    TypeId = "App::VarSet"
    Name = "VarSet"
    BUILT_IN = ("Label",)

    def __init__(self) -> None:
        self.Document = FakeDocument()
        self.Label = "VarSet"
        self.ExpressionEngine: list[tuple[str, str]] = []
        self._types = {"Label": "App::PropertyString"}
        self._docs: dict[str, str] = {}
        self._groups: dict[str, str] = {}

    @property
    def PropertiesList(self) -> list[str]:  # noqa: N802 - FreeCAD API
        return list(self._types)

    def addProperty(self, type_id: str, name: str, group: str = "",
                    doc: str = "") -> None:
        if name in self._types:
            raise NameError("Property VarSet.%s already exists" % name)
        if not name.isidentifier():
            raise NameError("Invalid property name '%s'" % name)
        self._types[name] = type_id
        self._docs[name], self._groups[name] = doc, group
        setattr(self, name, {"App::PropertyFloat": 0.0,
                             "App::PropertyInteger": 0,
                             "App::PropertyBool": False,
                             "App::PropertyString": ""}.get(
                                 type_id, Quantity("0 mm")))

    def renameProperty(self, old: str, new: str) -> None:
        if new in self._types:
            raise NameError("Property VarSet.%s already exists" % new)
        if not new.isidentifier():
            raise NameError("Invalid property name '%s'" % new)
        self._types = {new if k == old else k: v
                       for k, v in self._types.items()}
        self._docs[new] = self._docs.pop(old, "")
        self._groups[new] = self._groups.pop(old, "")
        setattr(self, new, getattr(self, old))

    def getPropertyStatus(self, prop: str) -> list[int]:
        return [] if prop in self.BUILT_IN else [variables.DYNAMIC_STATUS]

    def getTypeIdOfProperty(self, prop: str) -> str:
        return self._types[prop]

    def getDocumentationOfProperty(self, prop: str) -> str:
        return self._docs.get(prop, "")

    def setDocumentationOfProperty(self, prop: str, doc: str) -> None:
        self._docs[prop] = doc

    def getGroupOfProperty(self, prop: str) -> str:
        return self._groups.get(prop, "")

    def getEditorMode(self, prop: str) -> list[str]:
        return []

    def evalExpression(self, expression: str) -> object:
        """Names must be properties; FreeCAD's own check, roughly."""
        if "(" in expression:
            raise SyntaxError("Unbalanced parentheses")
        for name in re.findall(r"[A-Za-z_]\w*", expression):
            if name not in self._types:
                raise NameError("%s not found" % name)
        return 0

    def setExpression(self, prop: str, expression: str | None) -> None:
        """Binds anything, as FreeCAD does: names fail at recompute."""
        self.ExpressionEngine.append((prop, expression or ""))

    def removeProperty(self, prop: str) -> None:
        del self._types[prop]


class Reader:
    """An object with expressions, as Part Design features have."""

    def __init__(self, label: str, expressions: list[tuple[str, str]]
                 ) -> None:
        self.Label = label
        self.ExpressionEngine = expressions


class VariableTests(unittest.TestCase):

    def varset(self) -> FakeVarSet:
        obj = FakeVarSet()
        obj.addProperty("App::PropertyLength", "Width", "Frame", "Across")
        obj.Document.log.clear()
        return obj

    def test_a_rename_and_tooltip_are_one_undo_step(self) -> None:
        obj = self.varset()
        self.assertEqual(variables.edit(obj, "Width", "Span",
                                        "Side to side"), "")
        self.assertIn("Span", obj.PropertiesList)
        self.assertEqual(obj.getDocumentationOfProperty("Span"),
                         "Side to side")
        self.assertEqual(obj.Document.log,
                         ["open Edit variable Width", "commit", "recompute"])

    def test_a_taken_name_is_refused_in_words(self) -> None:
        obj = self.varset()
        why = variables.edit(obj, "Width", "Label", "")
        self.assertIn("already taken", why)
        self.assertIn("Width", obj.PropertiesList)
        self.assertEqual(obj.Document.log[-1], "abort")

    def test_a_bad_name_says_what_a_name_may_be(self) -> None:
        why = variables.edit(self.varset(), "Width", "two words", "")
        self.assertIn("letters, digits and underscores", why)

    def test_an_empty_name_is_refused_before_freecad_sees_it(self) -> None:
        obj = self.varset()
        self.assertEqual(variables.edit(obj, "Width", "  ", ""),
                         "Enter a name.")
        self.assertEqual(obj.Document.log, [])

    def test_a_new_variable_joins_the_others_group(self) -> None:
        obj = self.varset()
        self.assertEqual(variables.add(
            obj, "App::PropertyBool", "Mirrored", tip="Flip it"), "")
        self.assertEqual(obj.getGroupOfProperty("Mirrored"), "Frame")
        self.assertEqual(obj.getTypeIdOfProperty("Mirrored"),
                         "App::PropertyBool")

    def test_a_new_variable_takes_its_value_in_the_same_undo_step(
            self) -> None:
        obj = self.varset()
        self.assertEqual(variables.add(
            obj, "App::PropertyLength", "Depth", " 12 mm "), "")
        self.assertEqual(obj.Depth, "12 mm")
        self.assertEqual(obj.Document.log,
                         ["open Add variable Depth", "commit", "recompute"])

    def test_a_new_variable_can_start_as_an_expression(self) -> None:
        obj = self.varset()
        self.assertEqual(variables.add(
            obj, "App::PropertyLength", "Half", "=Width / 2"), "")
        self.assertIn(("Half", "Width / 2"), obj.ExpressionEngine)

    def test_a_misspelled_name_is_refused_before_binding(self) -> None:
        obj = self.varset()
        why = variables.add(obj, "App::PropertyLength", "Half", "=Widht / 2")
        self.assertIn("Widht not found", why)
        self.assertEqual(obj.ExpressionEngine, [])
        self.assertEqual(obj.Document.log[-1], "abort")

    def test_numbers_read_a_decimal_comma(self) -> None:
        obj = self.varset()
        self.assertEqual(variables.add(
            obj, "App::PropertyFloat", "Ratio", "1,5"), "")
        self.assertEqual(obj.Ratio, 1.5)

    def test_a_bare_number_takes_the_quantity_unit(self) -> None:
        obj = self.varset()
        self.assertEqual(variables.add(
            obj, "App::PropertyLength", "Depth", "12"), "")
        self.assertEqual(obj.Depth, "12 mm")

    def test_yes_no_takes_the_switch(self) -> None:
        obj = self.varset()
        self.assertEqual(variables.add(
            obj, "App::PropertyBool", "Mirrored", True), "")
        self.assertIs(obj.Mirrored, True)

    def test_a_value_the_type_cannot_take_adds_nothing(self) -> None:
        obj = self.varset()
        why = variables.add(obj, "App::PropertyFloat", "Ratio", "lots")
        self.assertIn("Ratio", why)
        self.assertEqual(obj.Document.log[-1], "abort")

    def test_a_broken_expression_says_why(self) -> None:
        obj = self.varset()
        why = variables.add(obj, "App::PropertyLength", "Half", "=(Width")
        self.assertIn("Unbalanced parentheses", why)
        self.assertEqual(obj.Document.log[-1], "abort")

    def test_only_the_offered_types_can_be_added(self) -> None:
        self.assertEqual(variables.add(
            self.varset(), "App::PropertyLink", "Other", ""),
            "Choose a type.")

    def test_an_unused_variable_is_deleted_as_one_undo_step(self) -> None:
        obj = self.varset()
        obj.Document.Objects = [obj]
        self.assertEqual(variables.remove(obj, "Width"), "")
        self.assertNotIn("Width", obj.PropertiesList)
        self.assertEqual(obj.Document.log, [
            "open Delete variable Width", "commit", "recompute"])

    def test_a_variable_in_use_is_kept_and_its_users_named(self) -> None:
        obj = self.varset()
        obj.Document.Objects = [
            obj, Reader("Pad", [(".Length", "VarSet.Width * 2")]),
            Reader("Pocket", [(".Depth", "<<VarSet>>.Width")]),
            Reader("Other", [(".Length", "VarSet.Widths + MyVarSet.Width")])]
        why = variables.remove(obj, "Width")
        self.assertEqual(why, "Used by Pad.Length, Pocket.Depth; "
                              "change those first.")
        self.assertIn("Width", obj.PropertiesList)
        self.assertEqual(obj.Document.log, [])

    def test_a_built_in_property_cannot_be_deleted(self) -> None:
        obj = self.varset()
        obj.Document.Objects = [obj]
        self.assertIn("Only variables", variables.remove(obj, "Label"))
        self.assertIn("Label", obj.PropertiesList)

    def test_only_variables_are_counted_as_added(self) -> None:
        self.assertEqual(variables.added(self.varset()), ("Width",))


if __name__ == "__main__":
    unittest.main(verbosity=2)
