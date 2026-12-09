"""Expression editing: what is being typed, and what fits there.

Run with: python3 tests/test_expressions.py
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fakes  # noqa: E402

fakes.install()

from freecad.nxt.tools import expressions as ex  # noqa: E402


class TokenTests(unittest.TestCase):

    def token(self, text: str, cursor: int | None = None) -> tuple:
        t = ex.token_at(text, len(text) if cursor is None else cursor)
        return t.start, t.owner, t.prefix

    def test_a_bare_name(self) -> None:
        self.assertEqual(self.token("=Le"), (1, "", "Le"))

    def test_after_an_operator(self) -> None:
        self.assertEqual(self.token("=Length * 2 + Pa"), (14, "", "Pa"))

    def test_a_property_of_an_object(self) -> None:
        self.assertEqual(self.token("=Pad.Len"), (5, "Pad", "Len"))

    def test_a_property_of_a_labelled_object(self) -> None:
        text = "=<<Base plate>>.Th"
        self.assertEqual(self.token(text), (16, "<<Base plate>>", "Th"))

    def test_a_label_being_typed(self) -> None:
        self.assertEqual(self.token("=<<Base pl"), (1, "", "<<Base pl"))

    def test_at_the_cursor_not_the_end(self) -> None:
        self.assertEqual(self.token("=Pad.Length * 2", 8), (5, "Pad", "Len"))

    def test_nothing_typed_yet(self) -> None:
        self.assertEqual(self.token("="), (1, "", ""))
        self.assertEqual(self.token("=Pad."), (5, "Pad", ""))


OBJECTS = [("Pad", "Pad"), ("Sketch", "Base profile"), ("VarSet", "Params")]
PROPS = {"Pad": ["Length", "Length2", "Offset"],
         "Sketch": ["Constraints", "Placement"],
         "Base profile": ["Constraints", "Placement"],
         "Params": ["Thickness", "Width"]}


def properties_of(name: str) -> Any:
    return PROPS.get(name)


class SuggestTests(unittest.TestCase):

    def labels(self, text: str, owner_props: tuple = ("Length",)) -> list:
        token = ex.token_at(text, len(text))
        return [(s.label, s.insert, s.kind) for s in ex.suggest(
            token, OBJECTS, owner_props, properties_of)]

    def test_properties_after_a_dot(self) -> None:
        self.assertEqual(self.labels("=Pad.Len"),
                         [("Length", "Length", "property"),
                          ("Length2", "Length2", "property")])

    def test_through_a_label(self) -> None:
        found = self.labels("=<<Params>>.Th")
        self.assertEqual(found[0], ("Thickness", "Thickness", "property"))

    def test_objects_by_name_or_label_with_the_right_reference(self) -> None:
        found = self.labels("=Ba")
        self.assertIn(("Base profile", "<<Base profile>>.", "object"), found)
        found = self.labels("=Pa")
        self.assertIn(("Params", "<<Params>>.", "object"), found)
        self.assertIn(("Pad", "Pad.", "object"), found)

    def test_the_owners_own_properties_and_functions(self) -> None:
        found = self.labels("=Le")
        self.assertEqual(found[0], ("Length", "Length", "property"))
        found = self.labels("=sq")
        self.assertIn(("sqrt", "sqrt(", "function"), found)

    def test_starts_with_before_contains(self) -> None:
        found = [label for label, _i, _k in self.labels("=Pad.L")]
        self.assertEqual(found, ["Length", "Length2"])
        found = [label for label, _i, _k in self.labels("=Pad.e")]
        self.assertEqual(found, ["Length", "Length2", "Offset"])
        self.assertEqual(self.labels("=Pad.set"),
                         [("Offset", "Offset", "property")])

    def test_an_unknown_object_offers_nothing(self) -> None:
        self.assertEqual(self.labels("=Nothing.L"), [])

    def test_at_most_the_limit(self) -> None:
        token = ex.token_at("=", 1)
        many = [("O%d" % i, "O%d" % i) for i in range(40)]
        self.assertEqual(len(ex.suggest(token, many, (), properties_of)),
                         ex.LIMIT)


class ApplyTests(unittest.TestCase):

    def test_replaces_what_was_typed(self) -> None:
        text = "=Pad.Len * 2"
        token = ex.token_at(text, 8)
        self.assertEqual(ex.apply_suggestion(text, token, 8, "Length"),
                         ("=Pad.Length * 2", 11))

    def test_and_the_rest_of_the_name_under_the_cursor(self) -> None:
        text = "=Pad.Lenxx"
        token = ex.token_at(text, 8)
        self.assertEqual(ex.apply_suggestion(text, token, 8, "Length")[0],
                         "=Pad.Length")

    def test_an_object_leaves_the_cursor_after_its_dot(self) -> None:
        text = "=Ba"
        token = ex.token_at(text, 3)
        self.assertEqual(
            ex.apply_suggestion(text, token, 3, "<<Base profile>>."),
            ("=<<Base profile>>.", 18))


class ValueTests(unittest.TestCase):

    def test_the_marker_comes_off(self) -> None:
        self.assertEqual(ex.strip_marker(" = Pad.Length * 2"),
                         "Pad.Length * 2")
        self.assertEqual(ex.strip_marker("2 mm"), "2 mm")

    def test_a_quantity_shows_as_the_user_writes_it(self) -> None:
        q = types.SimpleNamespace(UserString="20.00 mm")
        self.assertEqual(ex.describe_value(q), "20.00 mm")
        self.assertEqual(ex.describe_value(0.5), "0.5")
        self.assertEqual(ex.describe_value(3), "3")

    def test_references(self) -> None:
        self.assertEqual(ex.reference("Pad", "Pad"), "Pad")
        self.assertEqual(ex.reference("Sketch", "Base"), "<<Base>>")
        self.assertEqual(ex.unreference("<<Base>>"), "Base")
        self.assertEqual(ex.unreference("Doc#Pad"), "Pad")


class LabelTests(unittest.TestCase):
    """A label typed with its "<<", whole or half (#282)."""

    OBJECTS = [("Spreadsheet", "bottom"), ("Pad", "Pad")]

    def found(self, text: str) -> list:
        return ex.suggest(ex.token_at(text, len(text)), self.OBJECTS,
                          ["Length"], lambda _n: None)

    def test_a_half_typed_opening_is_part_of_the_name(self) -> None:
        self.assertEqual(ex.token_at("=<b", 3), ex.Token(1, "", "<b"))
        self.assertEqual(ex.token_at("=<<bo", 5), ex.Token(1, "", "<<bo"))

    def test_less_than_after_a_value_is_not(self) -> None:
        self.assertEqual(ex.token_at("=a<b", 4), ex.Token(3, "", "b"))

    def test_labels_match_without_their_opening(self) -> None:
        for text in ("=<b", "=<<bo"):
            self.assertEqual([s.insert for s in self.found(text)],
                             ["<<bottom>>."])

    def test_a_pick_replaces_the_opening(self) -> None:
        for text in ("=<b", "=<<bo"):
            token = ex.token_at(text, len(text))
            self.assertEqual(ex.apply_suggestion(
                text, token, len(text), "<<bottom>>.")[0], "=<<bottom>>.")

    def test_part_way_expressions(self) -> None:
        for text in ("=", " = ", "=Sheet.", "=<<bot", "=<", "=a+<"):
            self.assertTrue(ex.incomplete(text), text)
        for text in ("=<<bottom>>.standoff", "=2*Length", "12 mm", ""):
            self.assertFalse(ex.incomplete(text), text)


class VariableTests(unittest.TestCase):
    """A VarSet's variable or a sheet alias, by its name alone."""

    VARIABLES = [ex.Variable("pLen", "VarSet", "VarSet", "50 mm"),
                 ex.Variable("pLen", "<<Params>>", "Params", "20 mm"),
                 ex.Variable("width", "Sheet", "Sheet", "12 mm")]

    def found(self, text: str, own: list[str] | None = None) -> list:
        return ex.suggest(ex.token_at(text, len(text)), [("Pad", "Pad")],
                          own or [], lambda _n: None, self.VARIABLES)

    def test_a_variable_goes_in_with_its_owner(self) -> None:
        found = [s for s in self.found("=pL") if s.kind == "variable"]
        self.assertEqual([(s.label, s.insert, s.detail) for s in found],
                         [("pLen", "VarSet.pLen", "VarSet · 50 mm"),
                          ("pLen", "<<Params>>.pLen", "Params · 20 mm")])

    def test_after_the_owners_own_properties(self) -> None:
        found = self.found("=wi", own=["Width"])
        self.assertEqual([s.kind for s in found][:2],
                         ["property", "variable"])

    def test_not_before_a_name_is_typed(self) -> None:
        self.assertNotIn("variable", [s.kind for s in self.found("=")])


class CaseTests(unittest.TestCase):
    """A name typed in the wrong case, as FreeCAD would not take it."""

    OBJECTS = [("VarSet", "VarSet"), ("Sketch", "Base profile"),
               ("Box", "box"), ("Box001", "Box")]
    OWN = {"Length", "Placement"}

    def fixed(self, text: str) -> str:
        return ex.fixed_case(text, self.OBJECTS, self.OWN)

    def test_a_name_in_the_wrong_case(self) -> None:
        self.assertEqual(self.fixed("Varset.foo * 2"), "VarSet.foo * 2")

    def test_a_label_in_the_wrong_case(self) -> None:
        self.assertEqual(self.fixed("<<base profile>>.Placement.Base.x"),
                         "<<Base profile>>.Placement.Base.x")
        self.assertEqual(self.fixed("base profile.x"), "base profile.x")

    def test_right_names_and_own_properties_stay(self) -> None:
        for text in ("VarSet.foo", "Placement.Base.x + 2.5",
                     "<<Base profile>>.Constraints.d"):
            self.assertEqual(self.fixed(text), text)

    def test_only_heads_change(self) -> None:
        self.assertEqual(self.fixed("varset.varset"), "VarSet.varset")

    def test_an_open_choice_stays(self) -> None:
        # "BOX" is Box (name) and Box001 (label) ignoring case.
        self.assertEqual(self.fixed("BOX.Length"), "BOX.Length")
        self.assertIn("Box", ex.unknown_name("BOX.Length", self.OBJECTS,
                                             self.OWN))

    def test_why_a_name_fails(self) -> None:
        self.assertIn("Nothing", ex.unknown_name(
            "Nothing.x", self.OBJECTS, self.OWN))
        self.assertEqual(ex.unknown_name("VarSet.foo", self.OBJECTS,
                                         self.OWN), "")

    def test_suggestions_after_a_wrongly_cased_owner(self) -> None:
        props = {"VarSet": ["foo", "bar"]}
        found = ex.suggest(ex.token_at("=Varset.f", 9), self.OBJECTS, [],
                           lambda n: props.get(ex.resolve(
                               n, self.OBJECTS)[0][0]))
        self.assertEqual([s.label for s in found], ["foo"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
