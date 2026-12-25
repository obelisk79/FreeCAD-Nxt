"""How the ambient occlusion is refined once the picture rests.

Coin and GL are stand-ins: what counts here is how many shadings a frame
adds, with which noise, and when another frame is asked for.
Run with: python3 tests/test_ao_temporal.py
"""

from __future__ import annotations

import contextlib
import sys
import types
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402

fakes.install()

from freecad.nxt.core import rawgl  # noqa: E402
from freecad.nxt.tools import ao_pipeline, ao_temporal  # noqa: E402


class Sensor:
    """A Coin sensor that fires only when the test says so."""

    def __init__(self, call: Callable[[Any, Any], None], data: Any) -> None:
        self.call, self.data = call, data
        self.scheduled = False
        self.wait = 0.0

    def setTimeFromNow(self, wait: float) -> None:  # noqa: N802
        self.wait = wait

    def schedule(self) -> None:
        self.scheduled = True

    def unschedule(self) -> None:
        self.scheduled = False

    def fire(self) -> None:
        self.scheduled = False
        self.call(self.data, self)


class Value:
    """The number a shader parameter holds."""

    def __init__(self) -> None:
        self.number = 0.0

    def getValue(self) -> float:  # noqa: N802
        return self.number

    def ref(self) -> None:
        return None

    unref = ref


class Frame:
    def __init__(self) -> None:
        self.held = Value()

    @property
    def value(self) -> Value:
        return self.held

    @value.setter
    def value(self, number: float) -> None:
        self.held.number = number

    def ref(self) -> None:
        return None

    unref = ref


class Callback:
    def setCallback(self, *_args: Any) -> None:  # noqa: N802
        return None


class Action:
    def isOfType(self, _kind: Any) -> bool:  # noqa: N802
        return True


COIN = types.SimpleNamespace(
    SoOneShotSensor=Sensor, SoAlarmSensor=Sensor, SoCallback=Callback,
    SbTime=lambda seconds: seconds,
    SoGLRenderAction=types.SimpleNamespace(getClassTypeId=lambda: 0))


class RefineTests(unittest.TestCase):

    def setUp(self) -> None:
        gl = types.SimpleNamespace(
            clear_errors=lambda: None, bound=lambda _unit: 7,
            bind=lambda *_args: None,
            preserved_state=contextlib.nullcontext)
        self.camera = (1, 1)
        for patcher in (
                mock.patch.dict(sys.modules, {
                    "pivy": types.SimpleNamespace(coin=COIN)}),
                mock.patch.object(rawgl, "backend", lambda: gl),
                mock.patch.object(ao_temporal, "matrices",
                                  lambda _action: self.camera)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.refiner = ao_temporal.Accumulator()
        self.frame = Frame()
        self.refiner.attach(8, 8, self.frame, 1.0)
        self.refiner.targets = [types.SimpleNamespace(texture=n)
                                for n in (1, 2)]
        self.refiner._moved = lambda view, projection: (  # type: ignore
            self.refiner.previous != (view, projection))
        self.shaded: list[float] = []
        self.refiner._accumulate = (  # type: ignore[method-assign]
            lambda *_args: self.shaded.append(self.frame.held.number) or 0)
        self.repeats = 0

        def repeat(change: Callable[[], None]) -> None:
            self.repeats += 1
            change()

        self.refiner.repeat = repeat

    def draw(self) -> int:
        """One frame of the view; how many shadings it added."""
        before = len(self.shaded)
        self.refiner._render(None, Action())
        return len(self.shaded) - before

    def settle(self) -> int:
        """Frames drawn until none is asked for any more."""
        frames = 0
        for _ in range(100):
            waiting = [s for s in (self.refiner.sensor, self.refiner.rest)
                       if s.scheduled]
            if not waiting:
                return frames
            waiting[0].fire()
            self.draw()
            frames += 1
        self.fail("the view never comes to rest")

    def test_a_still_view_is_refined_in_few_frames(self) -> None:
        self.assertEqual(self.draw(), 1)
        self.assertEqual(self.settle(), 9)
        self.assertEqual(len(self.shaded), 1 + ao_temporal.STILL_FRAMES)

    def test_every_shading_has_noise_of_its_own(self) -> None:
        self.draw()
        self.settle()
        self.assertEqual(self.shaded, [float(n) for n in range(26)])

    def test_a_moving_picture_waits_for_its_rest(self) -> None:
        for step in range(5):
            self.camera = (step, step)
            self.assertEqual(self.draw(), 1)
            self.assertFalse(self.refiner.sensor.scheduled)
            self.assertTrue(self.refiner.rest.scheduled)
        self.assertEqual(self.refiner.rest.wait, ao_temporal.REST_MS / 1000)
        self.assertEqual(self.repeats, 0)

    def test_a_redraw_before_the_rest_refines_nothing(self) -> None:
        self.draw()
        self.assertEqual(self.draw(), 0)
        self.assertFalse(self.refiner.sensor.scheduled)
        self.assertTrue(self.refiner.rest.scheduled)

    def test_a_late_rest_starts_over(self) -> None:
        # A recompute held the timer up: its new picture comes next.
        self.draw()
        self.refiner.due -= 1.0
        self.refiner.rest.fire()
        self.assertTrue(self.refiner.rest.scheduled)
        self.assertEqual(self.draw(), 0)
        self.refiner.rest.fire()
        self.assertEqual(self.draw(), ao_temporal.STILL_PASSES)

    def test_a_model_change_ends_the_rest(self) -> None:
        self.draw()
        self.refiner.reset()
        self.assertFalse(self.refiner.rest.scheduled)

    def test_a_settled_view_drawn_again_stays_as_it_is(self) -> None:
        self.draw()
        self.settle()
        self.assertEqual(self.draw(), 0)
        self.assertEqual(self.settle(), 0)

    def test_a_model_change_is_shaded_in_a_settled_view(self) -> None:
        self.draw()
        self.settle()
        self.refiner.fresh = True
        self.assertEqual(self.draw(), 1)

    def test_a_new_model_starts_over(self) -> None:
        self.draw()
        self.settle()
        self.refiner.reset()
        self.assertTrue(self.refiner.sensor.scheduled)
        self.shaded.clear()
        self.settle()
        self.assertEqual(len(self.shaded), 1 + ao_temporal.STILL_FRAMES)

    def test_a_closed_view_asks_for_nothing(self) -> None:
        self.draw()
        self.refiner.release()
        self.assertFalse(self.refiner.sensor.scheduled)
        self.assertFalse(self.refiner.rest.scheduled)
        self.assertEqual(self.draw(), 0)


class RepeatTests(unittest.TestCase):
    """The passes drawn again in a frame ask for no further one."""

    def setUp(self) -> None:
        self.done: list[Any] = []
        self.passes = object.__new__(ao_pipeline.FramePass)
        self.passes._draw = (  # type: ignore[method-assign]
            lambda: self.done.append("drawn"))
        self.reader = types.SimpleNamespace(
            enableNotify=lambda on: self.done.append(on))

    def test_the_view_does_not_hear_of_the_change(self) -> None:
        self.passes.repeat(lambda: self.done.append("changed"), self.reader)
        self.assertEqual(self.done, [False, "changed", "drawn", True])

    def test_the_view_listens_again_after_a_failure(self) -> None:
        def fail() -> None:
            raise RuntimeError("no context")

        with self.assertRaises(RuntimeError):
            self.passes.repeat(fail, self.reader)
        self.assertEqual(self.done, [False, True])


if __name__ == "__main__":
    unittest.main()
