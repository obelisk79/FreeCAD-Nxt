"""Raw GL through QtOpenGL or PyOpenGL, and the AO's temporal filter on it.

Run with: python3 tests/test_rawgl.py   (needs PySide6)

The GL tests need a real OpenGL context (a display, or xvfb-run with
QT_QPA_PLATFORM=xcb) and are skipped without one, as on CI. PyOpenGL's
are skipped where it is not installed.
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
from PySide6 import QtGui  # noqa: E402

APP = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
fakes.install()

from freecad.nxt.core import pyopengl, rawgl  # noqa: E402
from freecad.nxt.tools import ao_temporal  # noqa: E402

#: Writes (v, depth, model) as the blurred AO would.
FILL = """#version 120
uniform float v;
void main() { gl_FragColor = vec4(v, 5.0, 1.0, 1.0); }
"""
#: Writes three elements of a matrix uniform, to check its layout.
ELEMENTS = """#version 120
uniform mat4 m;
void main() { gl_FragColor = vec4(m[2][0], m[0][2], m[3][1], 1.0); }
"""
SIZE = 8
#: A matrix laid out as GL keeps it; no two elements alike.
LAYOUT = [[float(4 * r + c) for c in range(4)] for r in range(4)]


class MissingTest(unittest.TestCase):
    def setUp(self) -> None:
        numpy = mock.patch.dict(sys.modules,
                                {"numpy": types.ModuleType("numpy")})
        numpy.start()
        self.addCleanup(numpy.stop)

    def test_qt_opengl_is_enough(self) -> None:
        with mock.patch.object(rawgl, "qt_opengl", lambda: object()), \
                mock.patch.object(pyopengl, "missing", lambda: "no"):
            self.assertIsNone(rawgl.missing())

    def test_pyopengl_stands_in(self) -> None:
        with mock.patch.object(rawgl, "qt_opengl", lambda: None), \
                mock.patch.object(pyopengl, "missing", lambda: None):
            self.assertIsNone(rawgl.missing())

    def test_says_why_without_either(self) -> None:
        with mock.patch.object(rawgl, "qt_opengl", lambda: None), \
                mock.patch.object(pyopengl, "missing",
                                  lambda: "OpenGL.GL: none"):
            reason = rawgl.missing()
        self.assertIsNotNone(reason)
        self.assertIn("QtOpenGL", str(reason))


def _context() -> tuple[Any, Any] | None:
    surface = QtGui.QOffscreenSurface()
    surface.create()
    context = QtGui.QOpenGLContext()
    if not (context.create() and context.makeCurrent(surface)):
        return None
    return surface, context


def _pixel(gl: Any, target: rawgl.Target) -> list[float]:
    """The first three channels of a texel: PyOpenGL reads the float."""
    if isinstance(target, rawgl.QtTarget):
        colour = target.fbo.toImage().pixelColor(1, 1)
        return [colour.redF(), colour.greenF(), colour.blueF()]
    import numpy
    target.bind()
    raw = gl.gl.glReadPixels(1, 1, 1, 1, gl.gl.GL_RGBA, gl.gl.GL_FLOAT)
    return [float(x) for x in numpy.array(raw).reshape(-1)[:3]]


class BackendCase(unittest.TestCase):
    """The same checks for each backend; skipped without a GL context."""

    held: tuple[Any, Any] | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.held = _context()
        if cls.held is None:
            raise unittest.SkipTest("no OpenGL context here")

    def backend(self) -> rawgl.Backend:
        raise NotImplementedError

    def test_matrix_layout(self) -> None:
        import numpy
        gl = self.backend()
        program = gl.program(ao_temporal.VERTEX, ELEMENTS)
        target = gl.target(SIZE, SIZE)
        target.bind()
        gl.plain_drawing(SIZE, SIZE)
        program.use()
        # values over 1 would clamp in Qt's 8-bit read: scaled down
        program.matrix("m", numpy.array(LAYOUT, numpy.float32) / 16.0)
        gl.draw_quad()
        gl.check("matrix")
        got = [round(x * 16.0) for x in _pixel(gl, target)]
        self.assertEqual(got, [LAYOUT[2][0], LAYOUT[0][2], LAYOUT[3][1]])

    def test_accumulates_with_the_history(self) -> None:
        import numpy
        gl = self.backend()
        fill = gl.program(ao_temporal.VERTEX, FILL)
        current = gl.target(SIZE, SIZE)
        accumulator = object.__new__(ao_temporal.Accumulator)
        accumulator.width = accumulator.height = SIZE
        accumulator.tolerance = 0.5
        accumulator.targets = []
        accumulator.program = None
        accumulator.index = 0
        accumulator.previous = None
        accumulator.allocated = None
        eye = numpy.eye(4, dtype=numpy.float32)
        result = 0
        for value in (0.2, 0.8):
            current.bind()
            gl.plain_drawing(SIZE, SIZE)
            fill.use()
            fill.scalar("v", value)
            gl.draw_quad()
            with gl.preserved_state():
                result = accumulator._accumulate(gl, current.texture, eye,
                                                 eye, False)
            accumulator.index = 1 - accumulator.index
            accumulator.previous = (eye, eye)
        target = next(t for t in accumulator.targets if t.texture == result)
        visibility = _pixel(gl, target)[0]
        self.assertAlmostEqual(visibility, 0.5, delta=0.01)


class QtBackendTest(BackendCase):
    def backend(self) -> rawgl.Backend:
        module = rawgl.qt_opengl()
        if module is None:
            self.skipTest("PySide6.QtOpenGL missing")
        return rawgl._qt_backend(module)


class PyOpenGLBackendTest(BackendCase):
    def backend(self) -> rawgl.Backend:
        if pyopengl.missing() is not None:
            self.skipTest("PyOpenGL missing")
        return rawgl.PyOpenGLBackend(pyopengl.load())


del BackendCase

if __name__ == "__main__":
    unittest.main()
