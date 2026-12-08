"""Raw OpenGL for callbacks drawing inside Coin's frame, two ways.

PySide6's QtOpenGL first: FreeCAD's official builds (AppImage, Windows,
macOS, Flatpak) ship it, so nothing needs installing. Debian and Ubuntu
split it into python3-pyside6.qtopengl, which FreeCAD does not depend
on: PyOpenGL (an optional dependency, package.xml) stands in there.

Both give the same small set of steps (`Backend`), so a feature is
written once. Coin keeps its own idea of the GL state, so a callback
that draws must leave the state as it found it: `preserved_state`.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any, Protocol

from . import pyopengl

GL_TEXTURE_2D = 0x0DE1
GL_TEXTURE0 = 0x84C0
GL_ACTIVE_TEXTURE = 0x84E0
GL_TEXTURE_BINDING_2D = 0x8069
GL_DRAW_FRAMEBUFFER_BINDING = 0x8CA6
GL_READ_FRAMEBUFFER_BINDING = 0x8CAA
GL_DRAW_FRAMEBUFFER = 0x8CA9
GL_READ_FRAMEBUFFER = 0x8CA8
GL_FRAMEBUFFER = 0x8D40
GL_CURRENT_PROGRAM = 0x8B8D
GL_ALL_ATTRIB_BITS = 0x000FFFFF
GL_COLOR_BUFFER_BIT = 0x00004000
GL_NO_ERROR = 0
GL_RGBA32F = 0x8814
GL_TEXTURE_MIN_FILTER = 0x2801
GL_TEXTURE_MAG_FILTER = 0x2800
GL_TEXTURE_WRAP_S = 0x2802
GL_TEXTURE_WRAP_T = 0x2803
GL_NEAREST = 0x2600
GL_CLAMP_TO_EDGE = 0x812F
GL_QUADS = 0x0007
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_CULL_FACE = 0x0B44
GL_SCISSOR_TEST = 0x0C11
GL_STENCIL_TEST = 0x0B90
NO_STATE = (GL_DEPTH_TEST, GL_BLEND, GL_CULL_FACE, GL_SCISSOR_TEST,
            GL_STENCIL_TEST)
#: Errors other code left behind are cleared, or our checks would trip.
STALE_ERRORS = 16


class Program(Protocol):
    def use(self) -> None: ...
    def sampler(self, name: str, unit: int) -> None: ...
    def scalar(self, name: str, value: float) -> None: ...
    def matrix(self, name: str, value: Any) -> None: ...


class Target(Protocol):
    texture: int

    def bind(self) -> None: ...
    def free(self) -> None: ...


class Backend(Protocol):
    def program(self, vertex: str, fragment: str) -> Program: ...
    def target(self, width: int, height: int) -> Target: ...
    def clear(self) -> None: ...
    def bound(self, unit: int) -> int: ...
    def bind(self, unit: int, texture: int) -> None: ...
    def preserved_state(self) -> contextlib.AbstractContextManager[None]: ...
    def clear_errors(self) -> None: ...
    def check(self, step: str) -> None: ...
    def plain_drawing(self, width: int, height: int) -> None: ...
    def draw_quad(self) -> None: ...


def qt_opengl() -> Any:
    """PySide6.QtOpenGL, or None where the build leaves it out."""
    try:
        from PySide6 import QtOpenGL
    except ImportError:
        return None
    return QtOpenGL


def missing() -> str | None:
    """Why raw GL cannot run here, or None if it can."""
    try:
        import numpy  # noqa: F401
    except ImportError as exc:
        return "numpy: %s" % exc
    if qt_opengl() is not None:
        return None
    reason = pyopengl.missing()
    return None if reason is None else (
        "neither PySide6.QtOpenGL nor %s" % reason)


def backend() -> Backend:
    """The current GL context's backend; RuntimeError if there is none."""
    module = qt_opengl()
    if module is not None:
        return _qt_backend(module)
    return PyOpenGLBackend(pyopengl.load())


class _Common:
    """What both backends do through a GL 2.0 functions object."""

    gl: Any

    def _bind_framebuffer(self, target: int, framebuffer: int) -> None:
        raise NotImplementedError

    def _use_program(self, program: int) -> None:
        raise NotImplementedError

    def _integer(self, name: int) -> int:
        return int(self.gl.glGetIntegerv(name))

    def bound(self, unit: int) -> int:
        """The texture bound on `unit`, leaving the active unit as it was."""
        active = self._integer(GL_ACTIVE_TEXTURE)
        self.gl.glActiveTexture(GL_TEXTURE0 + unit)
        texture = self._integer(GL_TEXTURE_BINDING_2D)
        self.gl.glActiveTexture(active)
        return texture

    def bind(self, unit: int, texture: int) -> None:
        """Bind `texture` on `unit`, leaving the active unit as it was."""
        active = self._integer(GL_ACTIVE_TEXTURE)
        self.gl.glActiveTexture(GL_TEXTURE0 + unit)
        self.gl.glBindTexture(GL_TEXTURE_2D, texture)
        self.gl.glActiveTexture(active)

    @contextlib.contextmanager
    def preserved_state(self) -> Iterator[None]:
        """Everything drawn inside is undone from Coin's point of view."""
        draw = self._integer(GL_DRAW_FRAMEBUFFER_BINDING)
        read = self._integer(GL_READ_FRAMEBUFFER_BINDING)
        current = self._integer(GL_CURRENT_PROGRAM)
        active = self._integer(GL_ACTIVE_TEXTURE)
        self.gl.glPushAttrib(GL_ALL_ATTRIB_BITS)
        try:
            yield
        finally:
            self._bind_framebuffer(GL_DRAW_FRAMEBUFFER, draw)
            self._bind_framebuffer(GL_READ_FRAMEBUFFER, read)
            self._use_program(current)
            self.gl.glPopAttrib()
            self.gl.glActiveTexture(active)

    def clear_errors(self) -> None:
        for _ in range(STALE_ERRORS):
            if self.gl.glGetError() == GL_NO_ERROR:
                return

    def check(self, step: str) -> None:
        """RuntimeError if the GL calls of `step` left an error."""
        error = self.gl.glGetError()
        if error != GL_NO_ERROR:
            raise RuntimeError("%s failed, GL error 0x%x" % (step, error))

    def plain_drawing(self, width: int, height: int) -> None:
        """Viewport and state for a full-screen pass of `width` x `height`."""
        self.gl.glViewport(0, 0, width, height)
        for capability in NO_STATE:
            self.gl.glDisable(capability)
        self.gl.glDepthMask(False)
        self.gl.glColorMask(True, True, True, True)

    def clear(self) -> None:
        """Clear the bound framebuffer to zero."""
        self.gl.glClearColor(0.0, 0.0, 0.0, 0.0)
        self.gl.glClear(GL_COLOR_BUFFER_BIT)

    def draw_quad(self) -> None:
        """The full-screen quad, with the current program."""
        self.gl.glBegin(GL_QUADS)
        for x, y in pyopengl.QUAD:
            self.gl.glVertex2f(x, y)
        self.gl.glEnd()

    def _nearest(self, texture: int) -> None:
        self.gl.glBindTexture(GL_TEXTURE_2D, texture)
        for name, value in ((GL_TEXTURE_MIN_FILTER, GL_NEAREST),
                            (GL_TEXTURE_MAG_FILTER, GL_NEAREST),
                            (GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE),
                            (GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)):
            self.gl.glTexParameteri(GL_TEXTURE_2D, name, value)


# -- PySide6.QtOpenGL -- #

#: Per context (its C++ address): the backend, made on first use.
_qt_backends: dict[int, QtBackend] = {}


def _qt_backend(module: Any) -> QtBackend:
    import shiboken6
    from PySide6 import QtGui
    context = QtGui.QOpenGLContext.currentContext()
    if context is None:
        raise RuntimeError("no current OpenGL context")
    key = int(shiboken6.getCppPointer(context)[0])
    made = _qt_backends.get(key)
    if made is None:
        made = _qt_backends[key] = QtBackend(module, context)
        context.aboutToBeDestroyed.connect(
            lambda: _qt_backends.pop(key, None))
    return made


class QtProgram:
    def __init__(self, program: Any) -> None:
        self.program = program

    def use(self) -> None:
        self.program.bind()

    def sampler(self, name: str, unit: int) -> None:
        self.program.setUniformValue1i(name, unit)

    def scalar(self, name: str, value: float) -> None:
        self.program.setUniformValue1f(name, float(value))

    def matrix(self, name: str, value: Any) -> None:
        """`value`: a 4x4 array laid out as GL keeps it (column-major)."""
        from PySide6 import QtGui
        rows = [float(x) for x in value.T.reshape(16)]
        self.program.setUniformValue(name, QtGui.QMatrix4x4(*rows))


class QtTarget:
    def __init__(self, backend: QtBackend, fbo: Any) -> None:
        self._backend = backend
        self.fbo = fbo
        self.texture = int(fbo.texture())

    def bind(self) -> None:
        # raw: QOpenGLFramebufferObject.bind() would also change what Qt
        # believes is the view's current framebuffer
        self._backend._bind_framebuffer(GL_FRAMEBUFFER, self.fbo.handle())

    def free(self) -> None:
        """Delete it now, with its context current."""
        import shiboken6
        if self.fbo is not None:
            shiboken6.delete(self.fbo)
            self.fbo = None


class QtBackend(_Common):
    def __init__(self, module: Any, context: Any) -> None:
        profile = module.QOpenGLVersionProfile()
        profile.setVersion(2, 0)
        self.gl = module.QOpenGLVersionFunctionsFactory.get(profile, context)
        if self.gl is None:
            raise RuntimeError("no OpenGL 2.0 functions in this context")
        self.extra = context.extraFunctions()
        self.module = module

    def _bind_framebuffer(self, target: int, framebuffer: int) -> None:
        self.extra.glBindFramebuffer(target, framebuffer)

    def _use_program(self, program: int) -> None:
        self.extra.glUseProgram(program)

    def program(self, vertex: str, fragment: str) -> Program:
        shader = self.module.QOpenGLShader.ShaderTypeBit
        program = self.module.QOpenGLShaderProgram()
        if not (program.addShaderFromSourceCode(shader.Vertex, vertex)
                and program.addShaderFromSourceCode(shader.Fragment,
                                                    fragment)
                and program.link()):
            raise RuntimeError("shader: %s" % program.log().strip())
        return QtProgram(program)

    def target(self, width: int, height: int) -> Target:
        """A float colour target, cleared; it leaves the framebuffer bound."""
        fbo_type = self.module.QOpenGLFramebufferObject
        form = self.module.QOpenGLFramebufferObjectFormat()
        form.setAttachment(fbo_type.Attachment.NoAttachment)
        form.setInternalTextureFormat(GL_RGBA32F)
        fbo = fbo_type(width, height, form)
        if not fbo.isValid():
            raise RuntimeError("no float framebuffer %dx%d"
                               % (width, height))
        made = QtTarget(self, fbo)
        self._nearest(made.texture)
        made.bind()
        self.clear()
        return made


# -- PyOpenGL -- #

class PyGLProgram:
    def __init__(self, gl: Any, handle: int) -> None:
        self.gl = gl
        self.handle = handle
        self._at: dict[str, int] = {}

    def _location(self, name: str) -> int:
        if name not in self._at:
            self._at[name] = int(self.gl.glGetUniformLocation(self.handle,
                                                              name))
        return self._at[name]

    def use(self) -> None:
        self.gl.glUseProgram(self.handle)

    def sampler(self, name: str, unit: int) -> None:
        self.gl.glUniform1i(self._location(name), unit)

    def scalar(self, name: str, value: float) -> None:
        self.gl.glUniform1f(self._location(name), float(value))

    def matrix(self, name: str, value: Any) -> None:
        """`value`: a 4x4 array laid out as GL keeps it (column-major)."""
        import numpy
        self.gl.glUniformMatrix4fv(self._location(name), 1,
                                   self.gl.GL_FALSE,
                                   numpy.asarray(value, numpy.float32))


class PyGLTarget:
    def __init__(self, gl: Any, framebuffer: int, texture: int) -> None:
        self.gl = gl
        self.framebuffer = framebuffer
        self.texture = texture

    def bind(self) -> None:
        self.gl.glBindFramebuffer(GL_FRAMEBUFFER, self.framebuffer)

    def free(self) -> None:
        """Delete it now, with its context current."""
        if self.framebuffer:
            self.gl.glDeleteFramebuffers(1, [self.framebuffer])
            self.gl.glDeleteTextures([self.texture])
            self.framebuffer = 0


class PyOpenGLBackend(_Common):
    def __init__(self, gl: Any) -> None:
        self.gl = gl

    def _bind_framebuffer(self, target: int, framebuffer: int) -> None:
        self.gl.glBindFramebuffer(target, framebuffer)

    def _use_program(self, program: int) -> None:
        self.gl.glUseProgram(program)

    def program(self, vertex: str, fragment: str) -> Program:
        return PyGLProgram(self.gl, pyopengl.program(self.gl, vertex,
                                                     fragment))

    def target(self, width: int, height: int) -> Target:
        """A float colour target, cleared; it leaves the framebuffer bound."""
        gl = self.gl
        texture = pyopengl.nearest_texture(gl)
        gl.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA32F, width, height, 0,
                        gl.GL_RGBA, gl.GL_FLOAT, None)
        framebuffer = pyopengl.color_target(gl, texture)
        self.clear()
        return PyGLTarget(gl, framebuffer, texture)
