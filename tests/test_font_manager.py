"""Unit tests for FontManager, detect_scripts, and repository font hygiene (VEAS-05)."""

from __future__ import annotations

import hashlib
import io
import urllib.error
from pathlib import Path

import pytest

from veas.creative.font_manager import (
    FontError,
    FontManager,
    detect_scripts,
)
from veas.models.creative import FontLicenseTier

DUMMY_TTF_BYTES = b"\x00\x01\x00\x00" + b"\x00" * 64


class _DummyResponse:
    def __init__(self, payload: bytes) -> None:
        self._buf = io.BytesIO(payload)

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self) -> _DummyResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


@pytest.mark.unit
class TestDetectScripts:
    """Test #1: Unicode script detection for ml, hi, en, multi."""

    def test_detect_scripts_malayalam(self) -> None:
        assert detect_scripts("മലയാളം") == "ml"

    def test_detect_scripts_hindi(self) -> None:
        assert detect_scripts("नमस्ते भारत") == "hi"

    def test_detect_scripts_latin(self) -> None:
        assert detect_scripts("Hello World") == "en"

    def test_detect_scripts_mixed_multi(self) -> None:
        assert detect_scripts("Hello മലയാളം") == "multi"
        assert detect_scripts("नमस्ते മലയാളം") == "multi"

    def test_detect_scripts_empty_and_punctuation_fallback(self) -> None:
        assert detect_scripts("") == "en"
        assert detect_scripts("   ") == "en"
        assert detect_scripts("1234 !@#") == "en"


@pytest.mark.unit
class TestFontManagerCatalogAndPrecedence:
    """Tests #2, #3, #4, #15: Catalog loading, precedence, fetch security, and repo hygiene."""

    def test_catalog_contains_vetted_ml_and_hi_fonts(self, tmp_path: Path) -> None:
        fm = FontManager(fonts_root=tmp_path / "fonts")
        entries = fm.load_catalog()
        ml_families = {e.family for e in entries if "ml" in e.scripts}
        hi_families = {e.family for e in entries if "hi" in e.scripts}
        assert "Noto Sans Malayalam" in ml_families
        assert "Manjari" in ml_families
        assert "Noto Sans Devanagari" in hi_families
        assert "Mukta" in hi_families
        for e in entries:
            assert e.license in {"OFL-1.1", "Apache-2.0"}
            assert e.license_tier == FontLicenseTier.OSS

    def test_resolve_oss_from_cache(self, tmp_path: Path) -> None:
        fonts_root = tmp_path / "fonts"
        oss_dir = fonts_root / "oss"
        oss_dir.mkdir(parents=True)
        cached_ttf = oss_dir / "NotoSansMalayalam-Regular.ttf"
        cached_ttf.write_bytes(DUMMY_TTF_BYTES)

        fm = FontManager(fonts_root=fonts_root)
        entry, warning = fm.resolve_font(
            font_family="Noto Sans Malayalam",
            script="ml",
            allow_fetch=False,
        )
        assert entry.local_path == cached_ttf
        assert entry.license_tier == FontLicenseTier.OSS
        assert warning is None

    def test_personal_use_precedence_and_license_warning(self, tmp_path: Path) -> None:
        fonts_root = tmp_path / "fonts"
        personal_dir = fonts_root / "personal"
        personal_dir.mkdir(parents=True)
        personal_ttf = personal_dir / "CustomMalayalam.ttf"
        personal_ttf.write_bytes(DUMMY_TTF_BYTES)

        fm = FontManager(fonts_root=fonts_root)
        entry, warning = fm.resolve_font(font_family="CustomMalayalam", script="ml")
        assert entry.local_path == personal_ttf
        assert entry.license_tier == FontLicenseTier.PERSONAL_USE_ONLY
        assert warning is not None
        assert "PERSONAL_USE_ONLY" in warning

    def test_explicit_font_path_precedence(self, tmp_path: Path) -> None:
        explicit = tmp_path / "MyFont.ttf"
        explicit.write_bytes(DUMMY_TTF_BYTES)
        fm = FontManager(fonts_root=tmp_path / "fonts")
        entry, warning = fm.resolve_font(font_path=explicit, script="en")
        assert entry.local_path == explicit
        assert warning is None

    def test_fetch_font_success_and_sha256(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sha = hashlib.sha256(DUMMY_TTF_BYTES).hexdigest()
        catalog_path = tmp_path / "catalog.yaml"
        catalog_path.write_text(
            f"""fonts:
  - family: "TestFont"
    scripts: ["ml"]
    license: "OFL-1.1"
    license_tier: "OSS"
    font_class: "sans"
    filename: "TestFont.ttf"
    download_url: "https://example.com/TestFont.ttf"
    sha256: "{sha}"
""",
            encoding="utf-8",
        )
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=15.0: _DummyResponse(DUMMY_TTF_BYTES),
        )
        fm = FontManager(fonts_root=tmp_path / "fonts", catalog_path=catalog_path)
        entry = fm.fetch_font("TestFont")
        assert entry.local_path is not None
        assert entry.local_path.exists()
        assert entry.local_path.read_bytes() == DUMMY_TTF_BYTES

    def test_fetch_rejects_path_traversal(self, tmp_path: Path) -> None:
        fm = FontManager(fonts_root=tmp_path / "fonts")
        with pytest.raises(FontError, match="traversal"):
            fm.fetch_font("../../evil")

    def test_fetch_rejects_invalid_magic_bytes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=15.0: _DummyResponse(b"<html>404 Not Found</html>"),
        )
        fm = FontManager(fonts_root=tmp_path / "fonts")
        with pytest.raises(FontError, match="magic bytes"):
            fm.fetch_font("Noto Sans Malayalam")
        assert not (tmp_path / "fonts" / "oss" / "NotoSansMalayalam-Regular.ttf").exists()

    def test_fetch_rejects_sha256_mismatch(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        catalog_path = tmp_path / "catalog.yaml"
        catalog_path.write_text(
            """fonts:
  - family: "BadHashFont"
    scripts: ["hi"]
    license: "OFL-1.1"
    license_tier: "OSS"
    font_class: "sans"
    filename: "BadHashFont.ttf"
    download_url: "https://example.com/BadHashFont.ttf"
    sha256: "0000000000000000000000000000000000000000000000000000000000000000"
""",
            encoding="utf-8",
        )
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=15.0: _DummyResponse(DUMMY_TTF_BYTES),
        )
        fm = FontManager(fonts_root=tmp_path / "fonts", catalog_path=catalog_path)
        with pytest.raises(FontError, match="SHA-256"):
            fm.fetch_font("BadHashFont")

    def test_fetch_network_timeout_raises_font_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _timeout(*args: object, **kwargs: object) -> None:
            raise urllib.error.URLError("timed out")

        monkeypatch.setattr("urllib.request.urlopen", _timeout)
        fm = FontManager(fonts_root=tmp_path / "fonts")
        with pytest.raises(FontError, match="Network error"):
            fm.fetch_font("Noto Sans Malayalam")

    def test_no_bundled_font_binaries_in_repo(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        found = [
            p
            for p in list((repo_root / "veas").rglob("*")) + list((repo_root / "tests").rglob("*"))
            if p.is_file() and p.suffix.lower() in {".ttf", ".otf", ".ttc"}
        ]
        assert found == [], f"Bundled font binaries are forbidden: {found}"
