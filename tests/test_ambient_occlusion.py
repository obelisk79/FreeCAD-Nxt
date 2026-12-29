"""Ambient occlusion: its settings, what navigation does, the page.

Run with: python3 tests/test_ambient_occlusion.py   (needs PySide6)

Logic with stubs: the Coin node tree and the GL callbacks need a running
FreeCAD and are not exercised here.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import types  # noqa: E402

import fakes  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
STORE: dict[str, Any] = {}
App, Gui = fakes.install(ParamGet=fakes.params(STORE))

from freecad.nxt.core import pyopengl, rawgl, settings  # noqa: E402
from freecad.nxt.tools import ambient_occlusion as ao  # noqa: E402
from freecad.nxt.tools import (  # noqa: E402
    ao_lines,
    ao_pipeline,
    ao_temporal,
)
from freecad.nxt.ui import prefs  # noqa: E402


class NavigationTests(unittest.TestCase):

    def test_still_camera_shows_the_chosen_level(self) -> None:
        for mode in ao.NAVIGATION:
            self.assertEqual(ao.display(mode, False), (True, 0))

    def test_moving_camera(self) -> None:
        self.assertEqual(ao.display(ao.KEEP, True), (True, 0))
        self.assertEqual(ao.display(ao.REDUCE, True), (True, 1))
        self.assertEqual(ao.display(ao.PAUSE, True), (False, 0))

    def test_every_mode_is_offered(self) -> None:
        self.assertEqual(prefs.CHOICES["AOWhileNavigating"], ao.NAVIGATION)
        self.assertIn(settings.DEFAULTS["AOWhileNavigating"], ao.NAVIGATION)


class LookTests(unittest.TestCase):

    def setUp(self) -> None:
        STORE.clear()
        self.saved = ao_temporal.available
        ao_temporal.available = lambda: True  # type: ignore[assignment]

    def tearDown(self) -> None:
        ao_temporal.available = self.saved  # type: ignore[assignment]

    def test_defaults(self) -> None:
        look = ao.look(settings.get)
        self.assertEqual(look, ao_pipeline.Look("medium", True))
        self.assertTrue(settings.DEFAULTS["AmbientOcclusion"])

    def test_unknown_quality_falls_back(self) -> None:
        STORE["AOQuality"] = "ultra"
        self.assertEqual(ao.look(settings.get).quality, "medium")

    def test_every_quality_has_passes(self) -> None:
        for quality in (*ao.QUALITIES, ao_pipeline.INTERACTIVE):
            self.assertIn(quality, ao_pipeline.QUALITY)
        self.assertEqual(prefs.CHOICES["AOQuality"], ao.QUALITIES)

    def test_temporal_budget_is_lighter_for_every_level(self) -> None:
        for level, (dirs, steps, *scales) in ao_pipeline.QUALITY.items():
            t_dirs, t_steps, *t_scales = ao_pipeline.TEMPORAL_QUALITY[level]
            self.assertLess(t_dirs * t_steps, dirs * steps, level)
            self.assertEqual(t_scales, scales, level)

    def test_interactive_level_only_when_navigation_reduces(self) -> None:
        for mode in ao.NAVIGATION:
            STORE["AOWhileNavigating"] = mode
            self.assertEqual(ao.look(settings.get).interactive_level,
                             mode == ao.REDUCE, mode)

    def test_passes_draw_the_model_at_the_view_size(self) -> None:
        # smaller, the model's SoShapeScale kits rescale every frame
        for table in (ao_pipeline.QUALITY, ao_pipeline.TEMPORAL_QUALITY):
            for level, (_d, _s, depth_scale, _a) in table.items():
                self.assertEqual(depth_scale, 1.0, level)

    def test_temporal_failure_falls_back(self) -> None:
        ao_temporal.available = self.saved  # type: ignore[assignment]
        self.addCleanup(setattr, ao_temporal, "failed", False)
        ao_temporal.failed = True
        self.assertFalse(ao.look(settings.get).temporal)

    def test_temporal_needs_raw_gl(self) -> None:
        ao_temporal.available = lambda: False  # type: ignore[assignment]
        self.assertFalse(ao.look(settings.get).temporal)

    def test_a_built_effect_keeps_its_signature(self) -> None:
        signed = ao_pipeline.signature(10, 10, 1, 2, 3,
                                       ao.look(settings.get))
        effect = ao_pipeline.Effect(object(), object(), signed)
        self.assertEqual(effect.signed, signed)

    def test_a_new_look_is_a_new_signature(self) -> None:
        a = ao.look(settings.get)
        STORE["AOQuality"] = "high"
        b = ao.look(settings.get)
        self.assertNotEqual(ao_pipeline.signature(10, 10, 1, 2, 3, a),
                            ao_pipeline.signature(10, 10, 1, 2, 3, b))

    def test_live_settings_do_not_rebuild(self) -> None:
        a = ao.look(settings.get)
        STORE.update(AOIntensity=3.0, AORadius=50.0, AOEdgeBlend=1.0)
        self.assertEqual(ao.look(settings.get), a)

    def test_live_uniforms_change_in_place(self) -> None:
        class Parameter:
            def __init__(self, name: str) -> None:
                self.name = types.SimpleNamespace(getValue=lambda: (
                    types.SimpleNamespace(getString=lambda: name)))
                self.value = 0.0

        resources = ao.ViewResources()
        built = [resources.live(Parameter(ao_pipeline.INTENSITY))
                 for _ in range(2)]
        self.assertTrue(resources.set(ao_pipeline.INTENSITY, 2.0))
        self.assertFalse(resources.set(ao_pipeline.INTENSITY, 2.0))
        self.assertEqual([p.value for p in built], [2.0, 2.0])

    def test_hidden_objects_need_no_search(self) -> None:
        effect = ao.AmbientOcclusion()
        mirror = types.SimpleNamespace(stale=False, diagonal=1.0,
                                       version=0, mark=None,
                                       recheck_due=0)
        effect.mirrors["Doc"] = mirror  # type: ignore[assignment]
        observer = ao._Observer(effect)
        doc = types.SimpleNamespace(Name="Doc")
        observer.slotChangedObject(
            types.SimpleNamespace(Document=doc, Visibility=False),
            "Visibility")
        self.assertEqual(mirror.recheck_due, 0)
        self.assertEqual(mirror.version, 1)     # still redrawn
        observer.slotChangedObject(
            types.SimpleNamespace(Document=doc, Visibility=True),
            "Visibility")
        self.assertEqual(mirror.recheck_due, ao.RECHECK_POLLS)

    def test_model_searched_again_only_after_a_change(self) -> None:
        effect = ao.AmbientOcclusion()
        mirror = types.SimpleNamespace(stale=False, diagonal=1.0,
                                       version=0, mark=None,
                                       recheck_due=0)
        effect.mirrors["Doc"] = mirror  # type: ignore[assignment]
        effect.moved("Doc")             # a shape edit: nothing new shown
        self.assertEqual(mirror.recheck_due, 0)
        effect.moved("Doc", recheck=True)
        self.assertEqual(mirror.recheck_due, ao.RECHECK_POLLS)
        mirror.recheck_due = 0
        effect.stale("Doc")
        self.assertEqual(mirror.recheck_due, ao.RECHECK_POLLS)
        mirror.recheck_due = 0
        effect.stale("Doc", recheck=False)   # the section view's nodes
        self.assertEqual(mirror.recheck_due, 0)
        self.assertTrue(mirror.stale)

    def test_a_burst_of_changes_redraws_once(self) -> None:
        effect = ao.AmbientOcclusion()
        drawn: list[str | None] = []
        effect.redraw = drawn.append  # type: ignore[method-assign]
        doc = types.SimpleNamespace(Name="Doc", Recomputing=False)
        with mock.patch.object(App, "listDocuments", create=True,
                               return_value={"Doc": doc}):
            for _ in range(40):
                effect.moved("Doc")
            effect.stale("Doc")
            self.assertEqual(drawn, [])
            effect._redraw_unshaded()
        self.assertEqual(drawn, ["Doc"])

    def test_a_recompute_is_redrawn_when_it_ends(self) -> None:
        effect = ao.AmbientOcclusion()
        drawn: list[str | None] = []
        effect.redraw = drawn.append  # type: ignore[method-assign]
        doc = types.SimpleNamespace(Name="Doc", Recomputing=True)
        with mock.patch.object(App, "listDocuments", create=True,
                               return_value={"Doc": doc}):
            effect.moved("Doc")
            effect._redraw_unshaded()   # the progress bar's event loop
            self.assertEqual(drawn, [])
            doc.Recomputing = False
            ao._Observer(effect).slotRecomputedDocument(doc)
            self.assertTrue(effect.redraw_timer.isActive())
            effect._redraw_unshaded()
        self.assertEqual(drawn, ["Doc"])

    def test_a_new_radius_restarts_the_histories(self) -> None:
        resources = ao.ViewResources()
        calls = []
        accumulator = types.SimpleNamespace(
            set_radius=lambda r: calls.append(("radius", r)),
            reset=lambda: calls.append(("reset",)))
        resources.accumulators["medium"] = accumulator  # type: ignore
        resources.set_radius(4.0)
        resources.set_radius(4.0)
        self.assertEqual(calls, [("radius", 4.0), ("reset",)])


class SizeTests(unittest.TestCase):

    def test_auto_radius(self) -> None:
        self.assertEqual(ao.diagonal(None), 0.0)
        self.assertEqual(ao.auto_radius(ao.diagonal((0,) * 6), 6.0), 0.0)
        cube = ao.diagonal((0, 0, 0, 100, 100, 100))    # 173.2 mm
        # 6 % and 12 % of it, to two digits
        self.assertEqual(ao.auto_radius(cube, 6.0), 10.0)
        self.assertEqual(ao.auto_radius(cube, 12.0), 21.0)

    def test_spread_counts_only_with_an_automatic_radius(self) -> None:
        page = prefs.NxtVisualizationPage()
        STORE.update(AmbientOcclusion=True, AORadius=0.0)
        page.loadSettings()
        self.assertTrue(page._spread.isEnabled())
        page._radius.setValue(5.0)
        self.assertFalse(page._spread.isEnabled())

    def test_texture_size(self) -> None:
        self.assertEqual(ao_pipeline.texture_size(1000, 500, 0.5),
                         (500, 250))
        self.assertEqual(ao_pipeline.texture_size(2, 2, 0.5),
                         (ao_pipeline.MIN_TEXTURE, ao_pipeline.MIN_TEXTURE))
        width, _ = ao_pipeline.texture_size(20000, 100, 1.0)
        self.assertEqual(width, ao_pipeline.MAX_TEXTURE)


class PreferencesTests(unittest.TestCase):

    def setUp(self) -> None:
        STORE.clear()
        self.applied: list[set[str]] = []
        self.saved = prefs.apply
        prefs.apply = self.applied.append  # type: ignore[assignment]

    def tearDown(self) -> None:
        prefs.apply = self.saved  # type: ignore[assignment]

    def test_quick_switch(self) -> None:
        self.assertIn("AmbientOcclusion", prefs.QUICK)
        quick = prefs.Preferences()
        quick.set("AmbientOcclusion", False)
        self.assertFalse(STORE["AmbientOcclusion"])
        self.assertEqual(self.applied, [{"AmbientOcclusion"}])

    def test_page_round_trip(self) -> None:
        STORE.update(AOQuality="high", AOIntensity=1.5, AORadius=4.0,
                     AOSpread=12.0, AOEdgeBlend=2.5,
                     AOWhileNavigating="reduce", AOResumeDelay=500,
                     AOTemporal=False)
        page = prefs.NxtVisualizationPage()
        page.loadSettings()
        STORE.clear()
        page.saveSettings()
        self.assertEqual(STORE["AOQuality"], "high")
        self.assertEqual(STORE["AOWhileNavigating"], "reduce")
        self.assertAlmostEqual(STORE["AOIntensity"], 1.5)
        self.assertAlmostEqual(STORE["AORadius"], 4.0)
        self.assertAlmostEqual(STORE["AOSpread"], 12.0)
        self.assertAlmostEqual(STORE["AOEdgeBlend"], 2.5)
        self.assertEqual(STORE["AOResumeDelay"], 500)
        self.assertFalse(STORE["AOTemporal"])
        self.assertEqual(self.applied[-1], set(prefs.OCCLUSION))

    def test_edge_blend_applies_live(self) -> None:
        page = prefs.NxtVisualizationPage()
        page.loadSettings()
        self.applied.clear()
        page._edge_blend.setValue(2.0)
        self.assertAlmostEqual(STORE["AOEdgeBlend"], 2.0)
        self.assertEqual(self.applied, [{"AOEdgeBlend"}])

    def test_page_reset(self) -> None:
        STORE.update(AmbientOcclusion=False, AOQuality="low")
        page = prefs.NxtVisualizationPage()
        page.loadSettings()
        page._reset()
        page.saveSettings()
        for key in prefs.OCCLUSION:
            self.assertEqual(STORE[key], settings.DEFAULTS[key], key)

    def test_switched_off_greys_the_fields(self) -> None:
        STORE["AmbientOcclusion"] = False
        page = prefs.NxtVisualizationPage()
        page.loadSettings()
        self.assertFalse(page._intensity.isEnabled())

    def test_page_says_what_is_missing(self) -> None:
        page = prefs.NxtVisualizationPage()
        missing = rawgl.missing() is not None
        self.assertEqual(page._needs.isVisibleTo(page.form), missing)
        self.assertEqual(page._temporal.isEnabled(), not missing)


class SketchPageTests(unittest.TestCase):
    """Edit > Preferences > FreeCAD-Nxt > Sketch edit."""

    def setUp(self) -> None:
        STORE.clear()

    def test_round_trip(self) -> None:
        STORE.update(SketchCapOpaque=False, SketchRelations="off",
                     SketchPillScale=2.0, SketchPointSize=7,
                     SketchModelLightness=0.5)
        page = prefs.NxtSketchPage()
        page.loadSettings()
        STORE.clear()
        page.saveSettings()
        self.assertFalse(STORE["SketchCapOpaque"])
        self.assertEqual(STORE["SketchRelations"], "off")
        self.assertAlmostEqual(STORE["SketchPillScale"], 2.0)
        self.assertEqual(STORE["SketchPointSize"], 7)
        self.assertAlmostEqual(STORE["SketchModelLightness"], 0.5)

    def test_lightness_by_theme_by_default(self) -> None:
        page = prefs.NxtSketchPage()
        page.loadSettings()
        self.assertEqual(page._lightness.text(), "By theme")
        page.saveSettings()
        self.assertEqual(STORE["SketchModelLightness"], -1.0)

    def test_no_cap_greys_its_look(self) -> None:
        page = prefs.NxtSketchPage()
        page.loadSettings()
        page._switches["SketchCapShown"].setChecked(False)
        self.assertFalse(page._switches["SketchCapHatched"].isEnabled())


class Node:
    """A Coin node whose group must not be touched once freed."""

    def __init__(self, freed: bool = False) -> None:
        self.freed = freed
        self.refs = 0
        self.children: list[Node] = []

    def ref(self) -> None:
        self.refs += 1

    def unref(self) -> None:
        self.refs -= 1

    def addChild(self, child: Node) -> None:  # noqa: N802 - Coin's API
        self._alive()
        self.children.append(child)

    def findChild(self, child: Node) -> int:  # noqa: N802 - Coin's API
        self._alive()
        return self.children.index(child) if child in self.children else -1

    def removeChild(self, index: int) -> None:  # noqa: N802 - Coin's API
        self._alive()
        del self.children[index]

    def insertChild(self, child: Node,  # noqa: N802 - Coin's API
                    index: int) -> None:
        self._alive()
        self.children.insert(index, child)

    def _alive(self) -> None:
        if self.freed:
            raise AssertionError("touched a freed scene graph")


class Frame:
    """ao_pipeline.FramePass, without Coin."""

    def __init__(self) -> None:
        self.node = Node()
        self.prepass: Node | None = None

    def show(self, prepass: Node | None) -> None:
        self.prepass = prepass


class Sensor:
    def __init__(self, *_args: Any) -> None:
        self.attached = True

    def detach(self) -> None:
        self.attached = False


class ClosedViewTests(unittest.TestCase):
    """Closing a document freed its view's scene graph under the effect."""

    def setUp(self) -> None:
        coin = types.SimpleNamespace(SoNodeSensor=Sensor)
        self.saved = sys.modules.get("pivy")
        sys.modules["pivy"] = types.SimpleNamespace(  # type: ignore
            coin=coin)
        self.effect = ao.AmbientOcclusion()
        self.state = ao.ViewState(object(), self.effect)
        self.state.show = lambda: None  # type: ignore[method-assign]
        self.root, self.parent = Node(), Node()
        self.prepass = Node()
        self.frame = mock.patch.object(ao_pipeline, "FramePass", Frame)
        self.frame.start()
        self.state.place(ao_pipeline.Effect(self.prepass, self.root),
                         self.parent,
                         ao_pipeline.Look("medium", True),
                         types.SimpleNamespace(settle=lambda: None))

    def tearDown(self) -> None:
        self.frame.stop()
        if self.saved is not None:
            sys.modules["pivy"] = self.saved
        else:
            sys.modules.pop("pivy", None)

    def test_prepass_comes_first_composite_last(self) -> None:
        self.parent.children[1:1] = [Node()]   # the selection root
        self.assertIs(self.parent.children[0], self.state.frame.node)
        self.assertIs(self.parent.children[-1], self.root)
        self.assertIs(self.state.frame.prepass, self.prepass)

    def test_live_view_gets_its_group_back(self) -> None:
        self.state.release(view_alive=True)
        self.assertEqual(self.parent.children, [])
        self.assertEqual(self.root.refs, 0)
        self.assertIsNone(self.state.frame.prepass)

    def test_closed_view_is_not_touched(self) -> None:
        self.parent.freed = True
        self.effect.views[1] = self.state
        ao._views = lambda: []  # type: ignore[assignment]
        self.effect.sync()
        self.assertEqual(self.effect.views, {})
        self.assertEqual(self.root.refs, 0)
        self.assertFalse(self.state.sensor.attached)


class CullingTests(unittest.TestCase):

    def test_pass_separators_never_cull(self) -> None:
        class Separator:
            OFF = "off"

            def __init__(self) -> None:
                self.renderCulling = "auto"

        coin = types.SimpleNamespace(SoSeparator=Separator)
        with mock.patch.dict(sys.modules, {
                "pivy": types.SimpleNamespace(coin=coin)}):
            separator = ao_pipeline.Builder().separator()
        self.assertEqual(separator.renderCulling, Separator.OFF)

    def test_pass_quads_reach_around_any_view(self) -> None:
        points: list[Any] = []

        class Field:
            def setValues(self, _start: int, _count: int,  # noqa: N802
                          values: list[Any]) -> None:
                points.extend(values)

            def setValue(self, _value: Any) -> None:  # noqa: N802
                pass

        class Node:
            def __init__(self) -> None:
                self.point = self.numVertices = Field()

            def addChild(self, _child: Any) -> None:  # noqa: N802
                pass

        coin = types.SimpleNamespace(SoCoordinate3=Node, SoFaceSet=Node,
                                     SoGroup=Node)
        with mock.patch.dict(sys.modules, {
                "pivy": types.SimpleNamespace(coin=coin)}):
            ao_pipeline.Builder().quad()
        reach = ao_pipeline.QUAD_REACH
        for axis in range(3):
            self.assertEqual({p[axis] for p in points}, {-reach, reach})


class ShaderTests(unittest.TestCase):

    def test_occlusion_shader_is_filled_in(self) -> None:
        shader = ao_pipeline.GTAO_FRAGMENT % {
            "dirs": 2, "steps": 3, "max_radius": "0.2",
            "edge_on": "%r, %r" % ao_pipeline.EDGE_ON_FADE,
            "precision": "%r, %r" % ao_pipeline.PRECISION_FADE}
        self.assertIn("smoothstep(0.05, 0.25, dot(n, V))", shader)
        self.assertIn("smoothstep(0.75, 1.5, pixel / rounding)", shader)
        self.assertNotIn("%(", shader)
        self.assertIn("(vis == vis) ? clamp(vis, 0.0, DT_HALF_PI) : 1.0",
                      shader)

    def test_depth_pass_never_writes_a_nan_normal(self) -> None:
        shader = ao_pipeline.DEPTH_FRAGMENT % {"opaque": "0.99",
                                               "huge": "1e+30"}
        self.assertNotIn("normalize(cross", shader)
        self.assertIn("vec3(0.0, 0.0, 1.0)", shader)

    def test_history_drops_what_is_not_a_number(self) -> None:
        self.assertIn("h.r == h.r", ao_temporal.FRAGMENT)

    def test_composite_applies_the_intensity_curve(self) -> None:
        shader = ao_pipeline.COMPOSITE_FRAGMENT % {
            "power": "1.5", "raster": "1.0", "epsilon": "0.0001",
            "blur_shift": "0.5"}
        self.assertIn("pow(vis, max(dt_intensity, 0.0) * 1.5)", shader)
        self.assertNotIn("%(", shader)

    def test_line_mask_tolerance_follows_the_face_not_the_model(self) -> None:
        shader = ao_pipeline.COMPOSITE_FRAGMENT % {
            "power": "1.5", "raster": "1.0", "epsilon": "0.0001",
            "blur_shift": "0.5"}
        self.assertNotIn("dt_maskTolerance", shader)
        self.assertIn("slope(duv, z) * reach + abs(z) * 0.0001", shader)
        self.assertIn("m.r / max(m.a, 1e-6)", shader)
        self.assertIn("dt_aoSize - 0.5 + 0.5", shader)


class ReprojectionTests(unittest.TestCase):
    def test_a_still_camera_far_from_the_origin_stays_put(self) -> None:
        import numpy
        turn = numpy.linalg.qr(numpy.array(
            [[1.0, 2.0, 3.0], [0.0, 1.0, 4.0], [5.0, 6.0, 0.0]]))[0]
        view = numpy.eye(4, dtype=numpy.float32)
        view[:3, :3] = turn
        view[3, :3] = (-987.0, 703.0, -448.0)
        numpy.testing.assert_allclose(
            ao_temporal.reprojection(view, view), numpy.eye(4), atol=1e-9)

    def test_a_moved_camera_moves_the_point(self) -> None:
        import numpy
        view = numpy.eye(4, dtype=numpy.float32)
        previous = view.copy()
        previous[3, :3] = (1.0, 2.0, 3.0)
        point = numpy.array([5.0, 6.0, 7.0, 1.0])
        numpy.testing.assert_allclose(
            point @ ao_temporal.reprojection(view, previous),
            [6.0, 8.0, 10.0, 1.0])


class PyOpenGLTests(unittest.TestCase):

    def test_error_checking_is_off_before_gl_loads(self) -> None:
        fake = types.ModuleType("OpenGL")
        fake.ERROR_CHECKING = True  # type: ignore[attr-defined]
        fake.ERROR_LOGGING = True  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"OpenGL": fake}):
            pyopengl._configure()
        self.assertFalse(fake.ERROR_CHECKING)  # type: ignore[attr-defined]
        self.assertFalse(fake.ERROR_LOGGING)  # type: ignore[attr-defined]


class LineTests(unittest.TestCase):

    def test_widths_follow_freecad(self) -> None:
        STORE.update(DefaultShapeLineWidth=4, DefaultShapePointSize=6)
        try:
            line, point = ao_lines.widths()
        finally:
            STORE.clear()
        self.assertEqual((line, point),
                         (4.0 + ao_lines.MARGIN_PX,
                          6.0 + ao_lines.MARGIN_PX))


if __name__ == "__main__":
    unittest.main()
