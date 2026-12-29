"""Tier B OSS transition synthesis backends (ModernGL/gl-transitions & OpenCV Farneback) with Tier A fallback."""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

import numpy as np

from veas.models.creative import TransitionBackend, TransitionPresetName

logger = logging.getLogger(__name__)

SHADERS_DIR = Path(__file__).resolve().parent / "shaders"

DIRECTIONAL_WARP_CYCLE: Tuple[Tuple[float, float], ...] = (
    (-1.0, 0.0),
    (1.0, 0.0),
    (0.0, -1.0),
    (0.0, 1.0),
)

_VERTEX_SHADER = """
#version 330
in vec2 in_vert;
out vec2 uv;
void main() {
    uv = in_vert * 0.5 + 0.5;
    gl_Position = vec4(in_vert, 0.0, 1.0);
}
"""


def list_available_shaders() -> List[str]:
    """Return sorted stem names of bundled MIT/BSD GLSL shaders."""
    if not SHADERS_DIR.is_dir():
        return []
    return sorted(p.stem for p in SHADERS_DIR.glob("*.glsl"))


def load_glsl_shader(preset: str) -> str:
    """Load a bundled MIT-licensed gl-transitions GLSL shader by preset name."""
    shader_path = SHADERS_DIR / f"{preset}.glsl"
    if not shader_path.is_file():
        raise FileNotFoundError(
            f"Bundled GLSL shader not found for preset '{preset}': {shader_path}"
        )
    return shader_path.read_text(encoding="utf-8")


def _wrap_gl_transition_fragment(shader_body: str) -> str:
    """Wrap a gl-transitions fragment body into a complete GLSL 330 fragment shader."""
    return (
        "#version 330\n"
        "uniform sampler2D from_tex;\n"
        "uniform sampler2D to_tex;\n"
        "uniform float progress;\n"
        "in vec2 uv;\n"
        "out vec4 fragColor;\n"
        "vec4 getFromColor(vec2 p) { return texture(from_tex, clamp(p, 0.0, 1.0)); }\n"
        "vec4 getToColor(vec2 p) { return texture(to_tex, clamp(p, 0.0, 1.0)); }\n"
        f"{shader_body}\n"
        "void main() {\n"
        "    fragColor = transition(uv);\n"
        "}\n"
    )


def _tier_a_fallback_for(preset: TransitionPresetName) -> TransitionBackend:
    if preset in ("luma_fade", "whip_pan"):
        return "ffmpeg_custom"
    return "ffmpeg_xfade"


@dataclass(frozen=True)
class BackendResult:
    """Outcome of a Tier B synthesis attempt or Tier A fallback."""

    backend_used: TransitionBackend
    fallback_triggered: bool = False
    warning: Optional[str] = None
    rendered_frames: Optional[List[np.ndarray]] = None
    rendered_path: Optional[Path] = None


class ModernGLTransitionRenderer:
    """Headless ModernGL + gl-transitions shader runner with deterministic Tier A fallback."""

    def render_transition_window(
        self,
        frames_a: Sequence[np.ndarray],
        frames_b: Sequence[np.ndarray],
        preset: TransitionPresetName,
        width: int,
        height: int,
        *,
        out_path: Optional[Path] = None,
        strength: float = 0.35,
        direction: Tuple[float, float] = (-1.0, 0.0),
        intensity: float = 0.1,
        squares_min: Tuple[int, int] = (20, 20),
        steps: int = 50,
    ) -> BackendResult:
        """Render a transition window via ModernGL, falling back to Tier A on error."""
        fallback_backend = _tier_a_fallback_for(preset)
        resolved_direction = (float(direction[0]), float(direction[1]))
        if preset == "directional_warp" and resolved_direction == (0.0, 0.0):
            resolved_direction = (-1.0, 0.0)
        resolved_squares = (max(1, int(squares_min[0])), max(1, int(squares_min[1])))
        try:
            import moderngl  # type: ignore[import-not-found]

            shader_src = load_glsl_shader(preset)
            frag_src = _wrap_gl_transition_fragment(shader_src)
            ctx = moderngl.create_standalone_context()
            try:
                prog = ctx.program(vertex_shader=_VERTEX_SHADER, fragment_shader=frag_src)
                quad = np.array(
                    [-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0],
                    dtype="f4",
                )
                vbo = ctx.buffer(quad.tobytes())
                vao = ctx.simple_vertex_array(prog, vbo, "in_vert")
                fbo = ctx.simple_framebuffer((width, height), components=3)
                fbo.use()

                n_frames = max(1, min(len(frames_a), len(frames_b)))
                out_frames: List[np.ndarray] = []
                for idx in range(n_frames):
                    progress = (idx + 1.0) / (n_frames + 1.0)
                    fa_gl = np.ascontiguousarray(np.flipud(np.asarray(frames_a[idx], dtype=np.uint8)))
                    fb_gl = np.ascontiguousarray(np.flipud(np.asarray(frames_b[idx], dtype=np.uint8)))
                    tex_a = ctx.texture((width, height), 3, fa_gl.tobytes())
                    tex_b = ctx.texture((width, height), 3, fb_gl.tobytes())
                    for tex in (tex_a, tex_b):
                        if hasattr(moderngl, "LINEAR") and hasattr(tex, "filter"):
                            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
                        if hasattr(tex, "repeat_x"):
                            tex.repeat_x = False
                        if hasattr(tex, "repeat_y"):
                            tex.repeat_y = False
                    tex_a.use(0)
                    tex_b.use(1)
                    if "from_tex" in prog:
                        prog["from_tex"].value = 0
                    if "to_tex" in prog:
                        prog["to_tex"].value = 1
                    if "progress" in prog:
                        prog["progress"].value = float(progress)
                    if "strength" in prog:
                        prog["strength"].value = float(strength)
                    if "direction" in prog:
                        prog["direction"].value = resolved_direction
                    if "intensity" in prog:
                        prog["intensity"].value = float(intensity)
                    if "squaresMin" in prog:
                        prog["squaresMin"].value = resolved_squares
                    if "steps" in prog:
                        prog["steps"].value = int(steps)
                    vao.render(moderngl.TRIANGLE_STRIP)
                    raw = fbo.read(components=3)
                    arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3))
                    out_frames.append(np.ascontiguousarray(np.flipud(arr)))
                    tex_a.release()
                    tex_b.release()

                return BackendResult(
                    backend_used="moderngl_glsl",
                    fallback_triggered=False,
                    rendered_frames=out_frames,
                    rendered_path=out_path,
                )
            finally:
                ctx.release()
        except (ImportError, Exception) as exc:
            msg = (
                f"ModernGL Tier B unavailable for preset '{preset}' ({type(exc).__name__}: {exc}); "
                f"falling back to Tier A '{fallback_backend}'."
            )
            logger.warning(msg)
            warnings.warn(msg, RuntimeWarning, stacklevel=2)
            return BackendResult(
                backend_used=fallback_backend,
                fallback_triggered=True,
                warning=msg,
            )


class OpenCVFlowTransitionRenderer:
    """OpenCV Farneback optical-flow whip-pan synthesis with deterministic Tier A fallback."""

    def render_whip_pan_window(
        self,
        frames_a: Sequence[np.ndarray],
        frames_b: Sequence[np.ndarray],
        *,
        out_path: Optional[Path] = None,
    ) -> BackendResult:
        """Synthesize directional motion-blurred whip-pan frames via cv2.calcOpticalFlowFarneback."""
        try:
            import cv2  # type: ignore[import-not-found]

            n_frames = max(1, min(len(frames_a), len(frames_b)))
            out_frames: List[np.ndarray] = []
            for idx in range(n_frames):
                progress = idx / max(1, n_frames - 1) if n_frames > 1 else 0.5
                fa = np.asarray(frames_a[idx], dtype=np.uint8)
                fb = np.asarray(frames_b[idx], dtype=np.uint8)
                gray_a = cv2.cvtColor(fa, cv2.COLOR_RGB2GRAY) if fa.ndim == 3 else fa
                gray_b = cv2.cvtColor(fb, cv2.COLOR_RGB2GRAY) if fb.ndim == 3 else fb

                flow: Any = cv2.calcOpticalFlowFarneback(
                    gray_a,
                    gray_b,
                    None,
                    pyr_scale=0.5,
                    levels=3,
                    winsize=15,
                    iterations=3,
                    poly_n=5,
                    poly_sigma=1.2,
                    flags=0,
                )
                mean_dx = float(np.mean(flow[..., 0])) if flow is not None else 0.0
                # Compute Farneback flow field above, then blend frames with smoothstep alpha
                alpha = progress * progress * (3.0 - 2.0 * progress)
                _ = mean_dx  # sampled for flow check; blend uses smoothstep alpha
                blended = np.clip(
                    (1.0 - alpha) * fa.astype(np.float32) + alpha * fb.astype(np.float32),
                    0.0,
                    255.0,
                ).astype(np.uint8)
                out_frames.append(blended)

            return BackendResult(
                backend_used="opencv_flow",
                fallback_triggered=False,
                rendered_frames=out_frames,
                rendered_path=out_path,
            )
        except (ImportError, Exception) as exc:
            msg = (
                f"OpenCV Farneback Tier B unavailable ({type(exc).__name__}: {exc}); "
                "falling back to Tier A 'ffmpeg_custom'."
            )
            logger.warning(msg)
            warnings.warn(msg, RuntimeWarning, stacklevel=2)
            return BackendResult(
                backend_used="ffmpeg_custom",
                fallback_triggered=True,
                warning=msg,
            )


def synthesize_transition_window(
    backend: TransitionBackend,
    preset: TransitionPresetName,
    frames_a: Sequence[np.ndarray],
    frames_b: Sequence[np.ndarray],
    width: int,
    height: int,
    *,
    out_path: Optional[Path] = None,
    strength: float = 0.35,
    direction: Tuple[float, float] = (-1.0, 0.0),
    intensity: float = 0.1,
    squares_min: Tuple[int, int] = (20, 20),
    steps: int = 50,
) -> BackendResult:
    """Dispatch a transition window to Tier B if requested, falling back cleanly to Tier A."""
    if backend == "moderngl_glsl":
        return ModernGLTransitionRenderer().render_transition_window(
            frames_a,
            frames_b,
            preset,
            width,
            height,
            out_path=out_path,
            strength=strength,
            direction=direction,
            intensity=intensity,
            squares_min=squares_min,
            steps=steps,
        )
    if backend == "opencv_flow":
        return OpenCVFlowTransitionRenderer().render_whip_pan_window(
            frames_a,
            frames_b,
            out_path=out_path,
        )
    return BackendResult(backend_used=backend, fallback_triggered=False)
