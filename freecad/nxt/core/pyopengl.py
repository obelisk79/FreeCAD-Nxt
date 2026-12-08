"""PyOpenGL, the fallback of rawgl.py where PySide6 lacks QtOpenGL.

PyOpenGL is optional (package.xml): rawgl.missing() says when neither
it nor QtOpenGL is there. OpenGL 1.1 needs no PyOpenGL; see opengl.py.
"""

from __future__ import annotations

import contextlib
from typing import Any

import FreeCAD as App

#: A full-screen quad in clip space.
QUAD = ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
REQUIRED = ("OpenGL.GL", "numpy")

_reported: set[str] = set()


def _configure() -> None:
    """Turn off PyOpenGL's checks, before its GL module is first loaded.

    By default PyOpenGL calls glGetError after every GL call: a driver
    round trip that can stall the GPU, on every call of every frame.
    rawgl tests for errors where it matters. Loaded first by other
    code, PyOpenGL keeps that code's choice.
    """
    import OpenGL
    OpenGL.ERROR_CHECKING = False
    OpenGL.ERROR_LOGGING = False


def load() -> Any:
    """PyOpenGL's GL module; ImportError where it is missing."""
    _configure()
    from OpenGL import GL
    return GL


def missing() -> str | None:
    """Why raw GL cannot run here, or None if it can."""
    with contextlib.suppress(ImportError):
        _configure()
    for package in REQUIRED:
        try:
            __import__(package)
        except ImportError as exc:
            return "%s: %s" % (package, exc)
    return None


def warn_once(key: str, message: str) -> None:
    """One line in the Report view per key and session."""
    if key not in _reported:
        _reported.add(key)
        App.Console.PrintWarning("Nxt: %s\n" % message)


def program(gl: Any, vertex: str, fragment: str) -> int:
    """A linked GLSL program; RuntimeError with the log if it fails."""
    def shader(kind: int, source: str) -> int:
        handle = gl.glCreateShader(kind)
        gl.glShaderSource(handle, source)
        gl.glCompileShader(handle)
        if not gl.glGetShaderiv(handle, gl.GL_COMPILE_STATUS):
            raise RuntimeError(gl.glGetShaderInfoLog(handle))
        return int(handle)

    handle = gl.glCreateProgram()
    gl.glAttachShader(handle, shader(gl.GL_VERTEX_SHADER, vertex))
    gl.glAttachShader(handle, shader(gl.GL_FRAGMENT_SHADER, fragment))
    gl.glLinkProgram(handle)
    if not gl.glGetProgramiv(handle, gl.GL_LINK_STATUS):
        raise RuntimeError(gl.glGetProgramInfoLog(handle))
    return int(handle)


def nearest_texture(gl: Any) -> int:
    """A new clamped texture with nearest filtering, left bound."""
    texture = int(gl.glGenTextures(1))
    gl.glBindTexture(gl.GL_TEXTURE_2D, texture)
    for name, value in ((gl.GL_TEXTURE_MIN_FILTER, gl.GL_NEAREST),
                        (gl.GL_TEXTURE_MAG_FILTER, gl.GL_NEAREST),
                        (gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE),
                        (gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)):
        gl.glTexParameteri(gl.GL_TEXTURE_2D, name, value)
    return texture


def color_target(gl: Any, texture: int) -> int:
    """A framebuffer drawing into `texture`; RuntimeError if unusable."""
    framebuffer = int(gl.glGenFramebuffers(1))
    attach(gl, framebuffer, texture)
    return framebuffer


def attach(gl: Any, framebuffer: int, texture: int) -> None:
    """Make `texture` the colour target of `framebuffer`, left bound."""
    gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, framebuffer)
    gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0,
                              gl.GL_TEXTURE_2D, texture, 0)
    if (gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER)
            != gl.GL_FRAMEBUFFER_COMPLETE):
        raise RuntimeError("framebuffer incomplete")
