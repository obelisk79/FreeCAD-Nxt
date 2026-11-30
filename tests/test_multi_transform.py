"""A MultiTransform's steps as cards: layout, routing, and changes.

Run with: python3 tests/test_multi_transform.py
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

App, Gui = fakes.install()

from freecad.nxt.tools import multi_transform as mt  # noqa: E402


class Doc:
    def __init__(self) -> None:
        self.objects: dict[str, Any] = {}
        self.recomputes = 0
        self.removed: list[str] = []

    def getObject(self, name: str) -> Any:  # noqa: N802
        return self.objects.get(name)

    def removeObject(self, name: str) -> None:  # noqa: N802
        self.removed.append(name)
        self.objects.pop(name, None)

    def recompute(self) -> None:
        self.recomputes += 1


DOC = Doc()


def step(type_id: str, name: str, **values: Any) -> Any:
    obj = types.SimpleNamespace(TypeId=type_id, Name=name, Document=DOC,
                                ViewObject=types.SimpleNamespace(
                                    Visibility=True), **values)
    DOC.objects[name] = obj
    return obj


class Body:
    TypeId = "PartDesign::Body"

    def __init__(self) -> None:
        self.Origin = types.SimpleNamespace(OriginFeatures=[
            types.SimpleNamespace(Role="X_Axis"),
            types.SimpleNamespace(Role="Z_Axis"),
            types.SimpleNamespace(Role="XY_Plane")])

    def newObject(self, kind: str, name: str) -> Any:  # noqa: N802
        made = step(kind, name + "001")
        return made


def multi(*chain: Any, originals: list[Any] | None = None) -> Any:
    return types.SimpleNamespace(
        TypeId=mt.TYPE, Name="MultiTransform", Document=DOC, InList=[],
        _Body=Body(), Transformations=list(chain), Originals=originals or [])


class LayoutTests(unittest.TestCase):

    def test_steps_go_between_what_is_repeated_and_the_result(self) -> None:
        linear = step("PartDesign::LinearPattern", "Linear",
                      Occurrences=2, Occurrences2=1)
        polar = step("PartDesign::PolarPattern", "Polar", Occurrences=8)
        own = [{"key": "Transform", "items": []},
               {"key": "Result", "items": []}]

        def describe(objects: list[Any]) -> list[dict[str, Any]]:
            name = objects[0].Name
            return [{"key": "Transform", "template": "t", "items": [
                        {"name": "TransformMode"}]},
                    {"key": "Direction", "name": "Direction",
                     "template": "t", "after": [], "open": True,
                     "items": [{"name": "Occurrences", "text": "2",
                                "kind": "number",
                                "trail": {"name": "Reversed"}}],
                     "columns": [{"items": [{"name": name + "Col",
                                             "kind": "text",
                                             "text": "x"}]}]},
                    {"key": "Result", "template": "t", "items": [
                        {"name": "Refine"}]}]

        cards = mt.compose(multi(linear, polar), own, "Polar", describe,
                           {"Linear/Direction": False})
        self.assertEqual([c["key"] for c in cards],
                         ["Transform", "Linear", "Polar", mt.ADD_CARD,
                          "Result"])
        first = cards[1]
        self.assertEqual((first["number"], first["title"]),
                         (1, "Linear pattern"))
        self.assertFalse(first["open"])
        self.assertTrue(cards[2]["open"])
        section = first["sections"][0]
        self.assertEqual(len(first["sections"]), 1)   # no shared cards
        self.assertEqual(section["name"], "Linear/Direction")
        self.assertFalse(section["open"])       # as the user left it
        self.assertEqual(section["items"][0]["name"], "Linear/Occurrences")
        self.assertEqual(section["items"][0]["trail"]["name"],
                         "Linear/Reversed")
        self.assertEqual(section["columns"][0]["items"][0]["name"],
                         "Linear/LinearCol")
        self.assertEqual(first["summary"], "2 · x")
        self.assertEqual(first["step"], {"name": "Linear", "index": 0,
                                         "last": 1})
        counted = mt.with_count(multi(linear, polar), cards)
        strip = counted[-2]
        self.assertEqual((strip["key"], strip["hint"], strip["banner"]),
                         (mt.COUNT_CARD, "16 instances", True))
        self.assertEqual(counted[-1]["key"], "Result")

    def test_a_single_pattern_counts_its_instances(self) -> None:
        linear = step("PartDesign::LinearPattern", "Lin",
                      Occurrences=3, Occurrences2=2)
        own = [{"key": "Direction"}, {"key": "Result"}]
        counted = mt.with_count(linear, own)
        self.assertEqual(counted[1]["hint"], "6 instances")
        circular = step("PartDesign::CircularPattern", "Circ")
        self.assertEqual(mt.with_count(circular, own), own)

    def test_an_unknown_count_gives_no_total(self) -> None:
        self.assertEqual(mt.occurrences(
            [step("PartDesign::PointPattern", "Points")]), 0)
        self.assertEqual(mt.occurrences(
            [step("PartDesign::Mirrored", "Mirror")]), 2)


class RouteTests(unittest.TestCase):

    def test_a_steps_field_edits_the_step(self) -> None:
        polar = step("PartDesign::PolarPattern", "Polar")
        owner = multi(polar)
        self.assertEqual(mt.route([owner], "Polar/Angle"),
                         ([polar], "Angle"))
        self.assertEqual(mt.route([owner], "Refine"), ([owner], "Refine"))
        self.assertEqual(mt.split("Polar/Angle"), ("Polar", "Angle"))


class ChangeTests(unittest.TestCase):

    def test_a_step_is_added_after_the_open_one_hidden(self) -> None:
        first = step("PartDesign::Mirrored", "First")
        last = step("PartDesign::Mirrored", "Last")
        owner = multi(first, last)
        name = mt.add_step(owner, "PartDesign::PolarPattern", "First")
        added = DOC.objects[name]
        self.assertEqual([s.Name for s in owner.Transformations],
                         ["First", name, "Last"])
        self.assertEqual((added.Angle, added.Occurrences), (360, 2))
        self.assertEqual(added.Axis[1], [""])     # the body's Z axis
        self.assertFalse(added.ViewObject.Visibility)

    def test_a_new_step_points_at_the_profiles_sketch(self) -> None:
        sketch = types.SimpleNamespace(TypeId="Sketcher::SketchObject")
        pad = types.SimpleNamespace(Profile=(sketch, [""]))
        owner = multi(originals=[pad])
        added = DOC.objects[mt.add_step(owner, "PartDesign::Mirrored")]
        self.assertEqual(added.MirrorPlane, (sketch, ["V_Axis"]))

    def test_an_unknown_kind_adds_nothing(self) -> None:
        self.assertEqual(mt.add_step(multi(), "PartDesign::Pad"), "")

    def test_moving_and_removing(self) -> None:
        a, b, c = (step("PartDesign::Mirrored", n) for n in "ABC")
        owner = multi(a, b, c)
        self.assertTrue(mt.move_step(owner, "C", 0))
        self.assertEqual([s.Name for s in owner.Transformations],
                         ["C", "A", "B"])
        self.assertFalse(mt.move_step(owner, "C", 0))
        mt.remove_step(owner, "A")
        self.assertEqual([s.Name for s in owner.Transformations],
                         ["C", "B"])
        self.assertIn("A", DOC.removed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
