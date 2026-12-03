"""Unit tests for complex-script TextRenderer (VEAS-05)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from veas.creative import text_renderer as tr_mod
from veas.creative.text_renderer import TextRenderer, TextShapingError
from veas.models.creative import TextStyleProfile


@pytest.mark.unit
class TestTextRendererShaperAndCache:
    """Tests #5, #6, #7: Shaper selection, Indic fail-safe, caching, and RGBA passes."""

    def test_shaper_selection_skia_primary(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(tr_mod, "skia", SimpleNamespace(textlayout=object()))
        assert TextRenderer.select_shaper("ml") == "skia"
        assert TextRenderer.select_shaper("hi") == "skia"

    def test_shaper_selection_pillow_raqm_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(tr_mod, "skia", None)
        monkeypatch.setattr(tr_mod, "ImageFont", object())
        monkeypatch.setattr(
            tr_mod,
            "pil_features",
            SimpleNamespace(check=lambda feat: feat == "raqm"),
        )
        assert TextRenderer.select_shaper("ml") == "pillow_raqm"

    def test_indic_without_shaper_raises_text_shaping_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(tr_mod, "skia", None)
        monkeypatch.setattr(tr_mod, "ImageFont", object())
        monkeypatch.setattr(
            tr_mod,
            "pil_features",
            SimpleNamespace(check=lambda feat: False),
        )
        font_file = tmp_path / "dummy.ttf"
        font_file.write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)

        renderer = TextRenderer(cache_dir=tmp_path / "cache")
        with pytest.raises(TextShapingError, match=r"veas\[fonts\]"):
            renderer.render_text_png("മലയാളം", font_file)

        with pytest.raises(TextShapingError, match=r"veas\[fonts\]"):
            renderer.render_text_png("Hello नमस्ते", font_file)

    def test_deterministic_cache_hit_and_miss(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        font_file = tmp_path / "NotoSansMalayalam-Regular.ttf"
        font_file.write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)

        renderer = TextRenderer(cache_dir=tmp_path / "cache")
        monkeypatch.setattr(tr_mod, "skia", SimpleNamespace(textlayout=object()))

        def _fake_skia(
            self: TextRenderer,
            text: str,
            subtitle_text: str | None,
            font_path: Path,
            style: TextStyleProfile,
            out_path: Path,
        ) -> None:
            calls.append(text)
            out_path.write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNG")

        monkeypatch.setattr(TextRenderer, "_render_with_skia", _fake_skia)

        style_a = TextStyleProfile(fill_hex="#FFFFFF")
        p1 = renderer.render_text_png("മലയാളം", font_file, style_a)
        p2 = renderer.render_text_png("മലയാളം", font_file, style_a)
        assert p1 == p2
        assert len(calls) == 1  # cache hit skipped second render

        style_b = TextStyleProfile(fill_hex="#FFCC00")
        p3 = renderer.render_text_png("മലയാളം", font_file, style_b)
        assert p3 != p1
        assert len(calls) == 2

    def test_pillow_render_passes_writes_valid_rgba_png(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pytest.importorskip("PIL")
        from PIL import Image

        class _MockFont:
            pass

        class _MockDraw:
            def __init__(self, img: Image.Image) -> None:
                self._img = img

            def textbbox(
                self, xy: tuple[int, int], text: str, **kwargs: object
            ) -> tuple[int, int, int, int]:
                return (0, 0, 120, 32)

            def rounded_rectangle(self, *args: object, **kwargs: object) -> None:
                return None

            def text(self, xy: tuple[int, int], text: str, **kwargs: object) -> None:
                # Paint a non-transparent pixel so alpha mask is non-empty
                self._img.putpixel(
                    (min(xy[0], self._img.width - 1), min(xy[1], self._img.height - 1)),
                    (255, 255, 255, 255),
                )

            def line(self, *args: object, **kwargs: object) -> None:
                return None

        monkeypatch.setattr(tr_mod, "skia", None)
        monkeypatch.setattr(
            tr_mod,
            "pil_features",
            SimpleNamespace(check=lambda feat: feat == "raqm"),
        )
        monkeypatch.setattr(
            tr_mod.ImageFont,
            "truetype",
            staticmethod(lambda *args, **kwargs: _MockFont()),
        )
        monkeypatch.setattr(tr_mod.ImageDraw, "Draw", staticmethod(lambda img: _MockDraw(img)))

        font_file = tmp_path / "Mukta.ttf"
        font_file.write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)
        renderer = TextRenderer(cache_dir=tmp_path / "cache")
        style = TextStyleProfile(
            fill_hex="#FFFFFF",
            gradient_end_hex="#FFDD55",
            pill_hex="#111111",
            stroke_hex="#000000",
            stroke_width_px=2,
            shadow_hex="#000000",
            shadow_offset=(2, 2),
            shadow_blur_px=2,
        )
        out = renderer.render_text_png(
            "नमस्ते", font_file, style, subtitle_text="Welcome", script="hi"
        )
        assert out.exists()
        with Image.open(out) as img:
            assert img.mode == "RGBA"
            assert img.width > 0 and img.height > 0
