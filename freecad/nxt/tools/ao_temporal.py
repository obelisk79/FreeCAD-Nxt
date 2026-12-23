"""Temporal accumulation of the ambient occlusion (setting: AOTemporal).

A temporal filter reads its own output of the previous frame. Two Coin
scene textures reading each other would make the scene graph a cycle,
which Coin does not support, so an SoCallback does it in raw GL right
after Coin binds the blurred AO (r = visibility, g = eye depth) to unit 0:
each texel is reprojected into the previous frame with the camera
matrices Coin used, blended with the history where the depths agree, and
the result is bound to unit 0 for the composite to read.

Each shading searches other slices, told by the occlusion shader's
`dt_frame`: while the camera moves, the history adds up one a frame (the
per-frame budget is small, see ao_pipeline.TEMPORAL_QUALITY). Once the
picture has rested for REST_MS, it is refined by STILL_FRAMES more. A
frame draws the whole model again, so each takes STILL_PASSES of them:
only the AO passes re-render in between, with new noise.

The GL goes through rawgl.py: PySide6's QtOpenGL, else PyOpenGL.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from ..core import pyopengl, rawgl

#: Frames of history while the camera moves: more is smoother but lags.
MOVING_MAX = 4.0
#: Frames of history once the camera stops.
STILL_MAX = 24.0
#: Extra shadings, for refinement, after the camera stops.
STILL_FRAMES = 25
#: How many of them one frame of the view takes.
STILL_PASSES = 3
#: How long the picture rests before it is refined, in ms: a camera on
#: its way or values stepped through bring a new one sooner.
REST_MS = 100
#: How late the end of that rest may come, in ms. Later, FreeCAD was busy,
#: as with a recompute, and a new picture is likely on its way.
LATE_MS = 20
#: Depth mismatch, as a fraction of the AO radius, that rejects the
#: history at a pixel. The radius follows the model's size; the depth
#: itself does not (an orthographic camera may sit inside the model).
TOLERANCE_OF_RADIUS = 0.1
#: How close two camera matrices must be to count as "not moving".
MATRIX_RTOL = 1e-6
MATRIX_ATOL = 1e-7

VERTEX = """#version 120
varying vec2 dt_uv;
void main() {
    dt_uv = gl_Vertex.xy * 0.5 + 0.5;
    gl_Position = vec4(gl_Vertex.xy, 0.0, 1.0);
}
"""

FRAGMENT = """#version 120
uniform sampler2D dt_cur;    // r = visibility, g = eye depth, b = model
uniform sampler2D dt_hist;   // r, g as above, b = frames (0: background)
uniform mat4 dt_invView;     // current eye -> world
uniform mat4 dt_prevView;    // world -> previous eye
uniform mat4 dt_prevProj;
uniform mat4 dt_proj;
uniform float dt_maxCount;
uniform float dt_tolerance;  // model units
varying vec2 dt_uv;

void main() {
    vec4 c = texture2D(dt_cur, dt_uv);
    if (c.b < 0.5) { gl_FragColor = vec4(1.0, 0.0, 0.0, 1.0); return; }

    float ze = -c.g;
    float wc = dt_proj[2][3] * ze + dt_proj[3][3];
    vec2 ndc = dt_uv * 2.0 - 1.0;
    vec3 eye = vec3(
        (ndc.x * wc - dt_proj[2][0] * ze - dt_proj[3][0]) / dt_proj[0][0],
        (ndc.y * wc - dt_proj[2][1] * ze - dt_proj[3][1]) / dt_proj[1][1],
        ze);

    vec4 pe = dt_prevView * (dt_invView * vec4(eye, 1.0));
    vec4 pc = dt_prevProj * pe;
    vec2 puv = pc.xy / pc.w * 0.5 + 0.5;

    float count = 1.0;
    float vis = c.r;
    if (all(greaterThan(puv, vec2(0.0))) && all(lessThan(puv, vec2(1.0)))) {
        vec4 h = texture2D(dt_hist, puv);
        // a history texel that is not a number (h.r != h.r) is dropped,
        // or it would be carried along every frame after
        if (h.b > 0.5 && h.r == h.r && abs(h.g + pe.z) < dt_tolerance) {
            count = min(h.b + 1.0, dt_maxCount);
            vis = mix(h.r, c.r, 1.0 / count);
        }
    }
    gl_FragColor = vec4(vis, c.g, count, 1.0);
}
"""


#: Set by a GL failure: the effect is rebuilt without the filter, at the
#: full per-frame budget its few slices a frame relied on.
failed = False


def available() -> bool:
    """Whether the filter can run here (says why not, once)."""
    reason = ("disabled after a GL error" if failed
              else rawgl.missing())
    if reason is not None:
        pyopengl.warn_once("ao-temporal",
                           "AO temporal accumulation unavailable (%s)"
                           % reason)
    return reason is None


def matrices(action: Any) -> tuple[Any, Any]:
    """Modelview and projection of the render, laid out as GL keeps them.

    From Coin's state, not read back from GL: the same with either
    backend, and no driver round trip. Coin's matrices multiply row
    vectors, so their rows are GL's columns, which is GL's layout.
    """
    import numpy
    from pivy import coin
    state = action.getState()

    def array(element: Any) -> Any:
        return numpy.array(element.get(state).getValue(),
                           dtype=numpy.float32)

    modelview = (array(coin.SoModelMatrixElement)
                 @ array(coin.SoViewingMatrixElement))
    return modelview, array(coin.SoProjectionMatrixElement)


class Accumulator:
    """The temporal filter of one view and quality level.

    Lives with its view, across rebuilds of the effect: its GL objects
    belong to the view's context and are reused, not leaked.
    """

    def __init__(self) -> None:
        from pivy import coin
        self.width = 0
        self.height = 0
        self.frame: Any = None        # the occlusion shader's dt_frame
        self.tolerance = 0.0
        self.disabled = False
        self.targets: list[rawgl.Target] = []
        self.program: rawgl.Program | None = None
        self.index = 0
        self.previous: tuple[Any, Any] | None = None
        #: The size the history textures hold; None: (re)clear them.
        self.allocated: tuple[int, int] | None = None
        self.still = 0
        #: The occlusion was not blended into the history yet.
        self.fresh = True
        #: Renders the passes again within a frame, after the change it is
        #: given (FramePass.repeat).
        self.repeat: Callable[[Callable[[], None]], None] | None = None
        self.sensor = coin.SoOneShotSensor(self._next_frame, None)
        self.rest = coin.SoAlarmSensor(self._rested, None)
        self.due = 0.0
        #: The picture has rested: frames may refine it.
        self.rested = False
        self.node = coin.SoCallback()
        self.node.setCallback(self._render, None)

    def attach(self, width: int, height: int, frame: Any,
               radius: float) -> Any:
        """Serve a newly built pipeline; the node to place in it."""
        self.set_radius(radius)
        if (width, height) != (self.width, self.height):
            self.width, self.height = width, height
            self.previous = None
            self.still = 0
        if self.frame is not None:
            self.frame.unref()
        self.frame = frame
        frame.ref()
        return self.node

    def set_radius(self, radius: float) -> None:
        self.tolerance = TOLERANCE_OF_RADIUS * radius

    def reset(self) -> None:
        """Forget the history: the model changed under a still camera.

        Without this, shading cast by a part that is gone, where the
        surface it fell on stayed, passes the depth test of the history
        and lingers until the camera moves. The textures are cleared at
        the next frame, in the view's GL context.
        """
        self.allocated = None
        self.previous = None
        self.still = 0
        self.fresh = True
        self.rested = False
        self.rest.unschedule()
        self.sensor.schedule()

    def release(self) -> None:
        """Let go of the scene graph; GL objects go with the context."""
        self.sensor.unschedule()
        self.rest.unschedule()
        self.repeat = None
        if self.frame is not None:
            self.frame.unref()
            self.frame = None

    def _next_frame(self, data: Any, sensor: Any) -> None:
        self._turn()

    def _rested(self, data: Any, sensor: Any) -> None:
        if time.monotonic() - self.due > LATE_MS / 1000:
            self._await_rest()
        else:
            self.rested = True
            self._turn()

    def _await_rest(self) -> None:
        from pivy import coin
        self.rest.unschedule()
        self.rest.setTimeFromNow(coin.SbTime(REST_MS / 1000))
        self.due = time.monotonic() + REST_MS / 1000
        self.rest.schedule()

    def _turn(self) -> None:
        """Have the occlusion searched along other slices."""
        if self.frame is not None:
            self.frame.value = self.frame.value.getValue() + 1.0
            self.fresh = True

    def _allocate(self, gl: rawgl.Backend) -> None:
        """History targets of the current size, empty: 0 frames."""
        if self.program is None:
            self.program = gl.program(VERTEX, FRAGMENT)
        for target in self.targets:
            target.free()
        self.targets = [gl.target(self.width, self.height)
                        for _ in range(2)]
        self.allocated = (self.width, self.height)

    def _accumulate(self, gl: rawgl.Backend, current: int, view: Any,
                    projection: Any, moving: bool) -> int:
        """Blend this frame into the history; the texture it went to."""
        import numpy
        if self.allocated != (self.width, self.height):
            self._allocate(gl)
        program = self.program
        if program is None:
            raise RuntimeError("no program")
        target = self.targets[self.index]
        previous_view, previous_projection = (self.previous
                                              or (view, projection))
        target.bind()
        gl.plain_drawing(self.width, self.height)
        program.use()
        gl.bind(0, current)
        gl.bind(1, self.targets[1 - self.index].texture)
        program.sampler("dt_cur", 0)
        program.sampler("dt_hist", 1)
        # GL keeps M column-major, as M.T: inverse(M).T is inverse(M.T)
        program.matrix("dt_invView", numpy.linalg.inv(view))
        program.matrix("dt_prevView", previous_view)
        program.matrix("dt_prevProj", previous_projection)
        program.matrix("dt_proj", projection)
        program.scalar("dt_maxCount", MOVING_MAX if moving else STILL_MAX)
        program.scalar("dt_tolerance", self.tolerance)
        gl.draw_quad()
        gl.check("AO temporal accumulation")
        return target.texture

    def _moved(self, view: Any, projection: Any) -> bool:
        import numpy
        if self.previous is None:
            return True
        return not all(
            numpy.allclose(now, before, rtol=MATRIX_RTOL, atol=MATRIX_ATOL)
            for now, before in zip((view, projection), self.previous))

    def _render(self, data: Any, action: Any) -> None:
        global failed
        from pivy import coin
        render = coin.SoGLRenderAction.getClassTypeId()
        if self.disabled or self.frame is None or not action.isOfType(
                render):
            return
        try:
            gl = rawgl.backend()
            gl.clear_errors()
            current = gl.bound(0)
            if current == 0:
                return
            view, projection = matrices(action)
            moving = self._moved(view, projection)
            if moving:
                self.still = 0
                self.rested = False
                self.fresh = True
            for _ in range(self._passes()):
                with gl.preserved_state():
                    if self.repeat is not None and not self.fresh:
                        self.repeat(self._turn)
                    self._accumulate(gl, current, view, projection, moving)
                self.fresh = False
                self.index = 1 - self.index
                self.previous = (view, projection)
                self.still += not moving
        except Exception as exc:  # noqa: BLE001 - called from Coin's render
            failed = True
            self.disabled = True
            pyopengl.warn_once("ao-temporal-gl",
                               "AO temporal accumulation disabled (%s)"
                               % exc)
            return
        gl.bind(0, self.targets[1 - self.index].texture)
        if moving:
            self._await_rest()
        elif self.rested and self.still < STILL_FRAMES:
            self.sensor.schedule()

    def _passes(self) -> int:
        """How many shadings this frame adds to the history."""
        if self.repeat is None or not self.rested \
                or self.still >= STILL_FRAMES:
            return int(self.fresh)
        return min(STILL_PASSES, STILL_FRAMES - self.still)
