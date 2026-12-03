"""Unit tests for LutManager, 33^3 .cube synthesis, and repository LUT hygiene (VEAS-06)."""

from __future__ import annotations

import hashlib
import io
import sys
import urllib.error
from pathlib import Path

import pytest

from veas.creative.lut_manager import (
    LutError,
    LutManager,
    _synthesize_mood_lut_array,
    write_cube_3d,
)
from veas.creative.style_transfer import StyleTransfer
from veas.models.creative import LutLicenseTier

DUMMY_CUBE_BYTES = (
    b'TITLE "Dummy Test LUT"\n'
    b"LUT_3D_SIZE 2\n"
    b"0.0 0.0 0.0\n"
    b"1.0 0.0 0.0\n"
    b"0.0 1.0 0.0\n"
    b"1.0 1.0 0.0\n"
    b"0.0 0.0 1.0\n"
    b"1.0 0.0 1.0\n"
    b"0.0 1.0 1.0\n"
    b"1.0 1.0 1.0\n"
)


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
class TestLutManagerCatalogAndPrecedence:
    """Tests #7, #8, #9, #10: Catalog, precedence, fetch security, and repo hygiene."""

    def test_catalog_contains_only_permissive_oss_luts(self, tmp_path: Path) -> None:
        """VEAS-06 #7: All entries in lut_catalog.yaml have OSS tier and MIT/BSD-3-Clause."""
        lm = LutManager(luts_root=tmp_path / "luts")
        entries = lm.load_catalog()
        assert len(entries) >= 5
        for e in entries:
            assert e.license_tier == LutLicenseTier.OSS
            assert e.license in {"MIT", "BSD-3-Clause"}

    def test_precedence_explicit_personal_oss(self, tmp_path: Path) -> None:
        """VEAS-06 #8: Explicit lut_path > personal/ (PERSONAL_USE_ONLY) > oss/ cached."""
        luts_root = tmp_path / "luts"
        oss_dir = luts_root / "oss"
        personal_dir = luts_root / "personal"
        oss_dir.mkdir(parents=True)
        personal_dir.mkdir(parents=True)

        cached_oss = oss_dir / "kodak_portra_400.cube"
        cached_oss.write_bytes(DUMMY_CUBE_BYTES)

        lm = LutManager(luts_root=luts_root)
        entry_oss, warn_oss = lm.resolve_lut(lut_name="Kodak Portra 400", allow_fetch=False)
        assert entry_oss.local_path == cached_oss
        assert entry_oss.license_tier == LutLicenseTier.OSS
        assert warn_oss is None

        personal_cube = personal_dir / "JuanMelara2383.cube"
        personal_cube.write_bytes(DUMMY_CUBE_BYTES)
        entry_pers, warn_pers = lm.resolve_lut(lut_name="JuanMelara2383")
        assert entry_pers.local_path == personal_cube
        assert entry_pers.license_tier == LutLicenseTier.PERSONAL_USE_ONLY
        assert warn_pers is not None
        assert "PERSONAL_USE_ONLY" in warn_pers

        explicit = tmp_path / "Custom.cube"
        explicit.write_bytes(DUMMY_CUBE_BYTES)
        entry_exp, warn_exp = lm.resolve_lut(lut_path=explicit)
        assert entry_exp.local_path == explicit
        assert warn_exp is None

    def test_scan_personal_missing_dir_returns_empty(self, tmp_path: Path) -> None:
        lm = LutManager(luts_root=tmp_path / "luts")
        assert lm.scan_personal_luts() == []

    def test_resolve_offline_uncached_raises_lut_error(self, tmp_path: Path) -> None:
        lm = LutManager(luts_root=tmp_path / "luts")
        with pytest.raises(LutError, match="allow_fetch=False"):
            lm.resolve_lut(lut_name="Kodak Portra 400", allow_fetch=False)

    def test_fetch_lut_success_and_sha256(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """VEAS-06 #9a: Mocked fetch validates header + SHA-256 and writes atomically."""
        sha = hashlib.sha256(DUMMY_CUBE_BYTES).hexdigest()
        catalog_path = tmp_path / "lut_catalog.yaml"
        catalog_path.write_text(
            f"""luts:
  - name: "TestFilm"
    category: "film_stock"
    license: "MIT"
    license_tier: "OSS"
    filename: "TestFilm.cube"
    lut_size: 2
    download_url: "https://example.com/TestFilm.cube"
    sha256: "{sha}"
""",
            encoding="utf-8",
        )
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=15.0: _DummyResponse(DUMMY_CUBE_BYTES),
        )
        lm = LutManager(luts_root=tmp_path / "luts", catalog_path=catalog_path)
        entry = lm.fetch_lut("TestFilm")
        assert entry.local_path is not None
        assert entry.local_path.exists()
        assert entry.local_path.read_bytes() == DUMMY_CUBE_BYTES

    def test_fetch_rejects_path_traversal(self, tmp_path: Path) -> None:
        """VEAS-06 #9b: Path traversal tokens rejected before catalog lookup."""
        lm = LutManager(luts_root=tmp_path / "luts")
        with pytest.raises(LutError, match="traversal"):
            lm.fetch_lut("../../evil")

    def test_fetch_rejects_html_payload(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """VEAS-06 #9c: HTML 404 payload rejected without leaving partial file."""
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=15.0: _DummyResponse(b"<html>404 Not Found</html>"),
        )
        lm = LutManager(luts_root=tmp_path / "luts")
        with pytest.raises(LutError, match="HTML"):
            lm.fetch_lut("Kodak Portra 400")
        assert not (tmp_path / "luts" / "oss" / "kodak_portra_400.cube").exists()

    def test_fetch_rejects_sha256_mismatch(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """VEAS-06 #9d: SHA-256 mismatch raises LutError."""
        catalog_path = tmp_path / "lut_catalog.yaml"
        catalog_path.write_text(
            """luts:
  - name: "BadHashLut"
    category: "film_stock"
    license: "MIT"
    license_tier: "OSS"
    filename: "BadHashLut.cube"
    lut_size: 2
    download_url: "https://example.com/BadHashLut.cube"
    sha256: "0000000000000000000000000000000000000000000000000000000000000000"
""",
            encoding="utf-8",
        )
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=15.0: _DummyResponse(DUMMY_CUBE_BYTES),
        )
        lm = LutManager(luts_root=tmp_path / "luts", catalog_path=catalog_path)
        with pytest.raises(LutError, match="SHA-256"):
            lm.fetch_lut("BadHashLut")

    def test_fetch_network_timeout_raises_lut_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """VEAS-06 #9e: URLError timeout maps cleanly to LutError."""

        def _timeout(*args: object, **kwargs: object) -> None:
            raise urllib.error.URLError("timed out")

        monkeypatch.setattr("urllib.request.urlopen", _timeout)
        lm = LutManager(luts_root=tmp_path / "luts")
        with pytest.raises(LutError, match="Network error"):
            lm.fetch_lut("Kodak Portra 400")

    def test_no_bundled_lut_binaries_in_repo(self) -> None:
        """VEAS-06 #10: Zero new .cube or .3dl binaries bundled in veas/ or tests/."""
        repo_root = Path(__file__).resolve().parent.parent
        allowed_preexisting = {
            "Look01_TealOrange_Master_SLog3_33.cube",
            "Look01_TealOrange_Master_SLog3_65.cube",
        }
        found = [
            p
            for p in list((repo_root / "veas").rglob("*")) + list((repo_root / "tests").rglob("*"))
            if p.is_file()
            and p.suffix.lower() in {".cube", ".3dl"}
            and p.name not in allowed_preexisting
        ]
        assert found == [], f"Bundled LUT binaries are forbidden: {found}"


@pytest.mark.unit
class TestCubeSynthesis:
    """Tests #11, #12: Pure-NumPy 33^3 .cube synthesis and optional [color] fallback."""

    def test_generate_mood_cube_identity_and_clamping(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """VEAS-06 #11: Valid LUT_3D_SIZE 33, 35937 rows, [0,1] clamping, R-fastest, identity."""
        monkeypatch.setitem(sys.modules, "colour", None)
        lm = LutManager(luts_root=tmp_path / "luts")

        neutral_path = lm.generate_mood_cube(StyleTransfer.MOOD_PROFILES["neutral"])
        lines = neutral_path.read_text(encoding="utf-8").splitlines()
        assert "LUT_3D_SIZE 33" in lines
        data_lines = [
            ln
            for ln in lines
            if ln.strip()
            and not ln.startswith(("TITLE", "LUT_3D_SIZE", "DOMAIN_MIN", "DOMAIN_MAX"))
        ]
        assert len(data_lines) == 33**3

        # R-fastest: index 0 -> (0,0,0), index 1 -> (1/32, 0, 0), last -> (1,1,1)
        r0, g0, b0 = (float(x) for x in data_lines[0].split())
        assert (r0, g0, b0) == pytest.approx((0.0, 0.0, 0.0), abs=1e-4)
        r1, g1, b1 = (float(x) for x in data_lines[1].split())
        assert (r1, g1, b1) == pytest.approx((1.0 / 32.0, 0.0, 0.0), abs=1e-4)
        rl, gl, bl = (float(x) for x in data_lines[-1].split())
        assert (rl, gl, bl) == pytest.approx((1.0, 1.0, 1.0), abs=1e-4)

        # Clamping check on vibrant-pop
        vibrant_arr = _synthesize_mood_lut_array(StyleTransfer.MOOD_PROFILES["vibrant-pop"])
        assert float(vibrant_arr.min()) >= 0.0
        assert float(vibrant_arr.max()) <= 1.0

    def test_write_cube_3d_pure_numpy_fallback(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """VEAS-06 #12: Blocking colour-science import falls back cleanly to pure NumPy."""
        monkeypatch.setitem(sys.modules, "colour", None)
        arr = _synthesize_mood_lut_array(StyleTransfer.MOOD_PROFILES["golden-hour"], size=17)
        out = write_cube_3d(arr, tmp_path / "golden_hour.cube", title="Fallback Test")
        assert out.exists()
        text = out.read_text(encoding="utf-8")
        assert "LUT_3D_SIZE 17" in text
