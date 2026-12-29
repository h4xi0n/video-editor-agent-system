"""Unit tests for Tier B OSS transition backends and MIT/BSD shader assets (VEAS-04)."""

import builtins
import sys
import types

import numpy as np
import pytest

from veas.creative.transition_backends import (
    SHADERS_DIR,
    ModernGLTransitionRenderer,
    OpenCVFlowTransitionRenderer,
    list_available_shaders,
    load_glsl_shader,
    synthesize_transition_window,
)


def test_bundled_mit_shaders_and_notice_exist() -> None:
    notice = SHADERS_DIR / "NOTICE"
    assert notice.is_file()
    notice_text = notice.read_text(encoding="utf-8")
    assert "MIT License" in notice_text

    shaders = list_available_shaders()
    for expected in (
        "cross_zoom",
        "directional_warp",
        "glitch_displace",
        "linear_blur",
        "pixelize",
    ):
        assert expected in shaders
        src = load_glsl_shader(expected)
        assert "License: MIT" in src
        assert "transition(" in src


def test_moderngl_fallback_on_import_error_and_context_failure(monkeypatch) -> None:
    frames_a = [np.zeros((8, 8, 3), dtype=np.uint8) for _ in range(3)]
    frames_b = [np.full((8, 8, 3), 255, dtype=np.uint8) for _ in range(3)]

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "moderngl":
            raise ImportError("No module named 'moderngl'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.warns(RuntimeWarning, match="ModernGL Tier B unavailable"):
        res = ModernGLTransitionRenderer().render_transition_window(
            frames_a, frames_b, "cross_zoom", 8, 8
        )
    assert res.fallback_triggered is True
    assert res.backend_used == "ffmpeg_xfade"
    assert res.warning is not None

    # Now simulate moderngl installed, but create_standalone_context() fails on headless CI
    monkeypatch.setattr(builtins, "__import__", real_import)
    fake_mgl = types.SimpleNamespace(
        create_standalone_context=lambda: (_ for _ in ()).throw(RuntimeError("No OpenGL context"))
    )
    monkeypatch.setitem(sys.modules, "moderngl", fake_mgl)
    with pytest.warns(RuntimeWarning, match="No OpenGL context"):
        res_ctx = synthesize_transition_window(
            "moderngl_glsl", "cross_zoom", frames_a, frames_b, 8, 8
        )
    assert res_ctx.fallback_triggered is True
    assert res_ctx.backend_used == "ffmpeg_xfade"


def test_moderngl_mocked_happy_path(monkeypatch) -> None:
    frames_a = [np.zeros((4, 4, 3), dtype=np.uint8) for _ in range(2)]
    frames_b = [np.full((4, 4, 3), 200, dtype=np.uint8) for _ in range(2)]

    class _DummyUniform:
        def __init__(self):
            self.value = None

    class _DummyProg(dict):
        def __init__(self):
            super().__init__(
                {
                    "from_tex": _DummyUniform(),
                    "to_tex": _DummyUniform(),
                    "progress": _DummyUniform(),
                }
            )

    class _DummyTex:
        def use(self, _slot):
            pass

        def release(self):
            pass

    class _DummyFbo:
        def use(self):
            pass

        def read(self, components=3):
            return np.full((4, 4, components), 128, dtype=np.uint8).tobytes()

    class _DummyVao:
        def render(self, _mode):
            pass

    class _DummyCtx:
        def program(self, **_kw):
            return _DummyProg()

        def buffer(self, _data):
            return object()

        def simple_vertex_array(self, *_args):
            return _DummyVao()

        def simple_framebuffer(self, *_args, **_kw):
            return _DummyFbo()

        def texture(self, *_args):
            return _DummyTex()

        def release(self):
            pass

    fake_mgl = types.SimpleNamespace(
        TRIANGLE_STRIP=5,
        create_standalone_context=lambda: _DummyCtx(),
    )
    monkeypatch.setitem(sys.modules, "moderngl", fake_mgl)

    res = synthesize_transition_window("moderngl_glsl", "cross_zoom", frames_a, frames_b, 4, 4)
    assert res.fallback_triggered is False
    assert res.backend_used == "moderngl_glsl"
    assert res.rendered_frames is not None
    assert len(res.rendered_frames) == 2
    assert res.rendered_frames[0].shape == (4, 4, 3)


def test_opencv_flow_mocked_happy_path_and_fallback(monkeypatch) -> None:
    frames_a = [np.zeros((8, 8, 3), dtype=np.uint8) for _ in range(2)]
    frames_b = [np.full((8, 8, 3), 255, dtype=np.uint8) for _ in range(2)]

    fake_cv2 = types.SimpleNamespace(
        COLOR_RGB2GRAY=7,
        cvtColor=lambda img, _code: img[..., 0],
        calcOpticalFlowFarneback=lambda *_a, **_kw: np.ones((8, 8, 2), dtype=np.float32),
    )
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)

    res = synthesize_transition_window("opencv_flow", "whip_pan", frames_a, frames_b, 8, 8)
    assert res.fallback_triggered is False
    assert res.backend_used == "opencv_flow"
    assert res.rendered_frames is not None
    assert len(res.rendered_frames) == 2

    # Fallback when cv2 import fails
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "cv2":
            raise ImportError("No module named 'cv2'")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "cv2", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.warns(RuntimeWarning, match="OpenCV Farneback Tier B unavailable"):
        res_fb = OpenCVFlowTransitionRenderer().render_whip_pan_window(frames_a, frames_b)
    assert res_fb.fallback_triggered is True
    assert res_fb.backend_used == "ffmpeg_custom"


def test_linear_blur_glsl_forward_mix() -> None:
    src = load_glsl_shader("linear_blur")
    assert "return mix(c1, c2, progress);" in src
    assert "mix(c2, c1, progress)" not in src


def test_moderngl_flipud_orientation_and_explicit_uniforms(monkeypatch) -> None:
    from veas.creative.transition_backends import DIRECTIONAL_WARP_CYCLE

    assert len(DIRECTIONAL_WARP_CYCLE) == 4

    # Top row = 255, bottom row = 0 (asymmetric upright gradient)
    frame_a = np.zeros((4, 4, 3), dtype=np.uint8)
    frame_a[0, :, :] = 255
    frame_b = np.full((4, 4, 3), 10, dtype=np.uint8)

    uploaded_buffers = []
    created_textures = []

    class _DummyUniform:
        def __init__(self):
            self.value = None

    class _DummyProg(dict):
        def __init__(self):
            super().__init__(
                {
                    "from_tex": _DummyUniform(),
                    "to_tex": _DummyUniform(),
                    "progress": _DummyUniform(),
                    "strength": _DummyUniform(),
                    "direction": _DummyUniform(),
                    "intensity": _DummyUniform(),
                    "squaresMin": _DummyUniform(),
                    "steps": _DummyUniform(),
                }
            )

    prog_instance = _DummyProg()

    class _DummyTex:
        def __init__(self, data_bytes: bytes):
            self.data = np.frombuffer(data_bytes, dtype=np.uint8).reshape((4, 4, 3))
            self.filter = None
            self.repeat_x = True
            self.repeat_y = True
            created_textures.append(self)

        def use(self, _slot):
            pass

        def release(self):
            pass

    class _DummyFbo:
        def use(self):
            pass

        def read(self, components=3):
            del components
            # Echo uploaded GL texture (still flipped) so readback flipud restores upright frame_a
            return uploaded_buffers[-2].tobytes()

    class _DummyVao:
        def render(self, _mode):
            pass

    class _DummyCtx:
        def program(self, **_kw):
            return prog_instance

        def buffer(self, _data):
            return object()

        def simple_vertex_array(self, *_args):
            return _DummyVao()

        def simple_framebuffer(self, *_args, **_kw):
            return _DummyFbo()

        def texture(self, _size, _comp, data_bytes):
            tex = _DummyTex(data_bytes)
            uploaded_buffers.append(tex.data)
            return tex

        def release(self):
            pass

    fake_mgl = types.SimpleNamespace(
        TRIANGLE_STRIP=5,
        LINEAR=9729,
        create_standalone_context=lambda: _DummyCtx(),
    )
    monkeypatch.setitem(sys.modules, "moderngl", fake_mgl)

    res = synthesize_transition_window(
        "moderngl_glsl",
        "directional_warp",
        [frame_a],
        [frame_b],
        4,
        4,
        strength=0.45,
        direction=(0.0, 0.0),  # should fallback to (-1.0, 0.0) to avoid normalize(0,0) NaN
        intensity=0.25,
        squares_min=(16, 16),
        steps=40,
    )
    assert res.fallback_triggered is False
    assert res.rendered_frames is not None
    # Uploaded GL buffer has top row == 0 and bottom row == 255 (flipped relative to frame_a)
    assert int(uploaded_buffers[0][0, 0, 0]) == 0
    assert int(uploaded_buffers[0][3, 0, 0]) == 255
    # Readback frame matches upright frame_a
    assert np.array_equal(res.rendered_frames[0], frame_a)
    # Texture sampling configured
    assert created_textures[0].filter == (9729, 9729)
    assert created_textures[0].repeat_x is False
    assert created_textures[0].repeat_y is False
    # Explicit uniforms bound cleanly + interior progress
    assert prog_instance["progress"].value == pytest.approx(0.5)
    assert prog_instance["strength"].value == pytest.approx(0.45)
    assert prog_instance["direction"].value == (-1.0, 0.0)
    assert prog_instance["intensity"].value == pytest.approx(0.25)
    assert prog_instance["squaresMin"].value == (16, 16)
    assert prog_instance["steps"].value == 40
