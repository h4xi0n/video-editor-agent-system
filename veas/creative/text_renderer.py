"""Cross-platform complex-script RGBA PNG text renderer with deterministic caching."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from veas.creative.font_manager import detect_scripts, has_indic_script
from veas.models.creative import ScriptCode, TextStyleProfile

# Optional [fonts] dependencies — kept at module level for clean mocking
try:
    import skia  # type: ignore[import-not-found]
except ImportError:
    skia = None  # type: ignore[assignment]

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont  # type: ignore[import-not-found]
    from PIL import features as pil_features  # type: ignore[import-not-found]
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]
    pil_features = None  # type: ignore[assignment]


DEFAULT_TEXT_CACHE_DIR = Path(".veas/cache/text_overlays")
ShaperKind = Literal["skia", "pillow_raqm", "pillow_basic"]


class TextShapingError(RuntimeError):
    """Raised when complex-script Indic shaping cannot be guaranteed."""


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    """Convert #RRGGBB to an (R, G, B, A) 0–255 tuple."""
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha


class TextRenderer:
    """Renders styled single/two-line text into content-hashed RGBA PNGs."""

    def __init__(self, cache_dir: Optional[Path] = None) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else DEFAULT_TEXT_CACHE_DIR

    @staticmethod
    def compute_cache_key(
        text: str,
        font_path: Path,
        style: TextStyleProfile,
        subtitle_text: Optional[str] = None,
    ) -> str:
        """Compute deterministic SHA-256 key for text + font + style."""
        payload = "|".join(
            [
                text,
                subtitle_text or "",
                font_path.name,
                style.model_dump_json(),
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    @staticmethod
    def select_shaper(script: ScriptCode, *, force_indic_check: bool = False) -> ShaperKind:
        """Select the best available text shaper, failing fast for unshaped Indic scripts."""
        if skia is not None and hasattr(skia, "textlayout"):
            return "skia"
        if ImageFont is not None and pil_features is not None and pil_features.check("raqm"):
            return "pillow_raqm"

        is_indic = force_indic_check or script in ("ml", "hi", "multi")
        if is_indic:
            raise TextShapingError(
                "Complex-script Indic text rendering requires 'skia-python' or 'Pillow' with "
                "libraqm/HarfBuzz. Install optional extras via: pip install 'veas[fonts]'"
            )

        if ImageFont is not None and Image is not None and ImageDraw is not None:
            return "pillow_basic"

        raise TextShapingError(
            "No PNG text rendering backend available. Install via: pip install 'veas[fonts]'"
        )

    def render_text_png(
        self,
        text: str,
        font_path: Path,
        style: Optional[TextStyleProfile] = None,
        *,
        subtitle_text: Optional[str] = None,
        script: Optional[ScriptCode] = None,
    ) -> Path:
        """Render `text` (and optional `subtitle_text`) to a cached RGBA PNG."""
        resolved_style = style or TextStyleProfile()
        combined = f"{text} {subtitle_text or ''}".strip()
        resolved_script = script or detect_scripts(combined)
        indic_present = has_indic_script(combined)

        cache_key = self.compute_cache_key(text, font_path, resolved_style, subtitle_text)
        out_path = self.cache_dir / f"{cache_key}.png"
        if out_path.exists():
            return out_path

        shaper = self.select_shaper(resolved_script, force_indic_check=indic_present)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        if shaper == "skia":
            self._render_with_skia(text, subtitle_text, font_path, resolved_style, out_path)
        else:
            self._render_with_pillow(
                text,
                subtitle_text,
                font_path,
                resolved_style,
                out_path,
                use_raqm=(shaper == "pillow_raqm"),
            )

        return out_path

    def _render_with_skia(
        self,
        text: str,
        subtitle_text: Optional[str],
        font_path: Path,
        style: TextStyleProfile,
        out_path: Path,
    ) -> None:
        """Render shaped text using skia-python's HarfBuzz-backed textlayout."""
        pad_x, pad_y = style.pill_padding_px
        typeface = skia.Typeface.MakeFromFile(str(font_path))
        font_collection = skia.textlayout.FontCollection()
        font_provider = skia.textlayout.TypefaceFontProvider()
        family_name = typeface.getFamilyName() if typeface else "sans-serif"
        if typeface is not None:
            font_provider.registerTypeface(typeface)
        font_collection.setAssetFontManager(font_provider)

        para_style = skia.textlayout.ParagraphStyle()
        builder = skia.textlayout.ParagraphBuilder.make(para_style, font_collection)

        title_style = skia.textlayout.TextStyle()
        title_style.setFontSize(float(style.font_size_px))
        title_style.setFontFamilies([family_name])
        r, g, b, a = _hex_to_rgba(style.fill_hex)
        title_style.setColor(skia.ColorSetARGB(a, r, g, b))
        builder.pushStyle(title_style)
        builder.addText(text)
        builder.pop()

        if subtitle_text:
            sub_style = skia.textlayout.TextStyle()
            sub_style.setFontSize(float(max(14, int(style.font_size_px * 0.65))))
            sub_style.setFontFamilies([family_name])
            sub_style.setColor(skia.ColorSetARGB(230, r, g, b))
            builder.pushStyle(sub_style)
            builder.addText(f"\n{subtitle_text}")
            builder.pop()

        paragraph = builder.Build()
        paragraph.layout(1600.0)

        text_w = max(1, int(round(paragraph.MaxIntrinsicWidth)))
        text_h = max(1, int(round(paragraph.Height)))
        width = text_w + pad_x * 2 + style.stroke_width_px * 2 + abs(style.shadow_offset[0])
        height = text_h + pad_y * 2 + style.stroke_width_px * 2 + abs(style.shadow_offset[1])

        surface = skia.Surface(width, height)
        canvas = surface.getCanvas()
        canvas.clear(skia.ColorTRANSPARENT)

        if style.pill_hex:
            pr, pg, pb, _ = _hex_to_rgba(style.pill_hex)
            pa = int(round(255 * style.pill_opacity))
            pill_paint = skia.Paint(Color=skia.ColorSetARGB(pa, pr, pg, pb), AntiAlias=True)
            rect = skia.Rect.MakeWH(float(width), float(height))
            canvas.drawRoundRect(
                rect, float(style.pill_radius_px), float(style.pill_radius_px), pill_paint
            )

        paragraph.paint(canvas, float(pad_x), float(pad_y))
        image = surface.makeImageSnapshot()
        image.save(str(out_path), skia.kPNG)

    def _render_with_pillow(
        self,
        text: str,
        subtitle_text: Optional[str],
        font_path: Path,
        style: TextStyleProfile,
        out_path: Path,
        *,
        use_raqm: bool,
    ) -> None:
        """Render multi-pass RGBA PNG using Pillow (with RAQM layout for Indic scripts)."""
        layout_engine = (
            ImageFont.Layout.RAQM
            if use_raqm and hasattr(ImageFont, "Layout")
            else getattr(ImageFont, "Layout", None) and ImageFont.Layout.BASIC
        )
        font_kwargs = {"layout_engine": layout_engine} if layout_engine is not None else {}
        main_font = ImageFont.truetype(str(font_path), style.font_size_px, **font_kwargs)
        sub_size = max(14, int(round(style.font_size_px * 0.65)))
        sub_font = (
            ImageFont.truetype(str(font_path), sub_size, **font_kwargs) if subtitle_text else None
        )

        # Measure bounding boxes on a scratch canvas
        scratch = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
        scratch_draw = ImageDraw.Draw(scratch)
        stroke_w = style.stroke_width_px
        main_bbox = scratch_draw.textbbox((0, 0), text, font=main_font, stroke_width=stroke_w)
        main_w = max(1, main_bbox[2] - main_bbox[0])
        main_h = max(1, main_bbox[3] - main_bbox[1])

        sub_w, sub_h, line_gap = 0, 0, 0
        if subtitle_text and sub_font is not None:
            sub_bbox = scratch_draw.textbbox(
                (0, 0), subtitle_text, font=sub_font, stroke_width=stroke_w
            )
            sub_w = max(1, sub_bbox[2] - sub_bbox[0])
            sub_h = max(1, sub_bbox[3] - sub_bbox[1])
            line_gap = max(6, int(round(style.font_size_px * 0.18)))

        pad_x, pad_y = style.pill_padding_px
        sx_off, sy_off = style.shadow_offset
        shadow_pad = style.shadow_blur_px + max(abs(sx_off), abs(sy_off))
        content_w = max(main_w, sub_w)
        content_h = main_h + (line_gap + sub_h if subtitle_text else 0)

        width = max(4, content_w + pad_x * 2 + shadow_pad * 2)
        height = max(4, content_h + pad_y * 2 + shadow_pad * 2)

        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

        # Pass 1: Optional rounded pill background
        if style.pill_hex:
            pill_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            pill_draw = ImageDraw.Draw(pill_layer)
            pa = int(round(255 * style.pill_opacity))
            pill_rgba = _hex_to_rgba(style.pill_hex, alpha=pa)
            pill_draw.rounded_rectangle(
                [0, 0, width - 1, height - 1],
                radius=style.pill_radius_px,
                fill=pill_rgba,
            )
            canvas = Image.alpha_composite(canvas, pill_layer)

        text_x = pad_x + shadow_pad
        text_y = pad_y + shadow_pad

        # Pass 2: Drop shadow
        if style.shadow_hex and (sx_off != 0 or sy_off != 0 or style.shadow_blur_px > 0):
            shadow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            shadow_draw = ImageDraw.Draw(shadow_layer)
            shadow_rgba = _hex_to_rgba(style.shadow_hex, alpha=200)
            shadow_draw.text(
                (text_x + sx_off, text_y + sy_off),
                text,
                font=main_font,
                fill=shadow_rgba,
                stroke_width=stroke_w,
                stroke_fill=shadow_rgba,
            )
            if subtitle_text and sub_font is not None:
                shadow_draw.text(
                    (text_x + sx_off, text_y + main_h + line_gap + sy_off),
                    subtitle_text,
                    font=sub_font,
                    fill=shadow_rgba,
                )
            if style.shadow_blur_px > 0:
                shadow_layer = shadow_layer.filter(
                    ImageFilter.GaussianBlur(radius=style.shadow_blur_px)
                )
            canvas = Image.alpha_composite(canvas, shadow_layer)

        # Pass 3 & 4: Stroke/outline + solid/gradient fill
        fg_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        fg_draw = ImageDraw.Draw(fg_layer)
        fill_rgba = _hex_to_rgba(style.fill_hex, alpha=255)
        stroke_rgba = (
            _hex_to_rgba(style.stroke_hex, alpha=255) if style.stroke_hex and stroke_w > 0 else None
        )
        fg_draw.text(
            (text_x, text_y),
            text,
            font=main_font,
            fill=fill_rgba,
            stroke_width=stroke_w if stroke_rgba else 0,
            stroke_fill=stroke_rgba,
        )
        if subtitle_text and sub_font is not None:
            fg_draw.text(
                (text_x, text_y + main_h + line_gap),
                subtitle_text,
                font=sub_font,
                fill=_hex_to_rgba(style.fill_hex, alpha=230),
                stroke_width=max(0, stroke_w - 1) if stroke_rgba else 0,
                stroke_fill=stroke_rgba,
            )

        if style.gradient_end_hex:
            r1, g1, b1, _ = _hex_to_rgba(style.fill_hex)
            r2, g2, b2, _ = _hex_to_rgba(style.gradient_end_hex)
            grad = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            grad_draw = ImageDraw.Draw(grad)
            for y_row in range(height):
                t = y_row / max(1, height - 1)
                rc = int(round(r1 + (r2 - r1) * t))
                gc = int(round(g1 + (g2 - g1) * t))
                bc = int(round(b1 + (b2 - b1) * t))
                grad_draw.line([(0, y_row), (width, y_row)], fill=(rc, gc, bc, 255))
            alpha_mask = fg_layer.getchannel("A")
            grad.putalpha(alpha_mask)
            fg_layer = grad

        canvas = Image.alpha_composite(canvas, fg_layer)
        canvas.save(out_path, format="PNG")


class WordTimestamp(BaseModel):
    """Single word with start/end timestamps in seconds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    word: str = Field(min_length=1)
    start_s: float = Field(ge=0.0)
    end_s: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _validate_range(self) -> "WordTimestamp":
        if self.end_s < self.start_s:
            raise ValueError(f"end_s ({self.end_s}) must be >= start_s ({self.start_s})")
        return self


class AssKaraokeStyle(BaseModel):
    """ASS V4+ style configuration for word-level kinetic karaoke subtitles."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    font_name: str = "Montserrat"
    font_size: int = Field(default=64, gt=0)
    primary_color: str = "&H0000FFFF"
    secondary_color: str = "&H00FFFFFF"
    outline_color: str = "&H00000000"
    back_color: str = "&H80000000"
    bold: int = Field(default=-1)
    outline: float = Field(default=3.0, ge=0.0)
    shadow: float = Field(default=1.5, ge=0.0)
    alignment: int = Field(default=2, ge=1, le=9)
    margin_v: int = Field(default=120, ge=0)
    max_words_per_line: int = Field(default=5, ge=1)
    play_res_x: int = Field(default=1080, gt=0)
    play_res_y: int = Field(default=1920, gt=0)


def format_ass_timestamp(sec: float) -> str:
    """Format seconds as an ASS timestamp ``H:MM:SS.cc`` (centiseconds)."""
    clamped = max(0.0, float(sec))
    total_cs = int(round(clamped * 100.0))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def generate_karaoke_ass(
    words: List[WordTimestamp],
    style: Optional[AssKaraokeStyle] = None,
    output_path: Optional[Path] = None,
) -> str:
    """Generate a word-level ``\\kf`` karaoke ASS subtitle document."""
    cfg = style or AssKaraokeStyle()
    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {cfg.play_res_x}",
            f"PlayResY: {cfg.play_res_y}",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            (
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding"
            ),
            (
                f"Style: Default,{cfg.font_name},{cfg.font_size},{cfg.primary_color},"
                f"{cfg.secondary_color},{cfg.outline_color},{cfg.back_color},"
                f"{cfg.bold},0,0,0,100,100,0,0,1,{cfg.outline},{cfg.shadow},"
                f"{cfg.alignment},40,40,{cfg.margin_v},1"
            ),
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    events: List[str] = []
    chunk_size = cfg.max_words_per_line
    for idx in range(0, len(words), chunk_size):
        chunk = words[idx : idx + chunk_size]
        if not chunk:
            continue
        line_start = chunk[0].start_s
        line_end = chunk[-1].end_s
        parts: List[str] = []
        for w in chunk:
            dur_cs = max(1, int(round((w.end_s - w.start_s) * 100.0)))
            parts.append(f"{{\\kf{dur_cs}}}{w.word}")
        text = " ".join(parts)
        events.append(
            f"Dialogue: 0,{format_ass_timestamp(line_start)},{format_ass_timestamp(line_end)},"
            f"Default,,0,0,0,,{text}"
        )

    ass_content = header + ("\n" + "\n".join(events) if events else "") + "\n"
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(ass_content, encoding="utf-8")
    return ass_content
