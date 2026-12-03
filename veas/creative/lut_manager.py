"""License-aware 3D LUT registry, on-demand OSS cache, and offline .cube synthesizer."""

from __future__ import annotations

import hashlib
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import yaml

from veas.models.creative import (
    ColorGradeProfile,
    LutCatalogEntry,
    LutCategory,
    LutLicenseTier,
)

DEFAULT_LUTS_ROOT = Path(".veas/luts")
DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent / "data" / "lut_catalog.yaml"

_SUPPORTED_LUT_EXTENSIONS = frozenset({".cube", ".3dl", ".png"})
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class LutError(RuntimeError):
    """Raised when LUT resolution, validation, synthesis, or on-demand download fails."""


def _validate_safe_name(name: str, *, kind: str = "lut") -> str:
    """Reject path traversal tokens in LUT name or filename strings."""
    if not name or not name.strip():
        raise LutError(f"Empty {kind} name is not allowed")
    if ".." in name or "/" in name or "\\" in name:
        raise LutError(f"Unsafe {kind} name rejected (path traversal): '{name}'")
    return name.strip()


def _validate_lut_bytes(
    data: bytes,
    expected_sha256: Optional[str] = None,
    *,
    suffix: str = ".cube",
) -> None:
    """Validate LUT payload structure (.cube/.3dl/.png) and optional SHA-256 digest."""
    if not data:
        raise LutError("Invalid LUT payload: empty file")

    ext = suffix.lower()
    if ext == ".png":
        if len(data) < 8 or data[:8] != _PNG_MAGIC:
            raise LutError("Invalid HaldCLUT PNG: unrecognized PNG magic bytes")
    else:
        try:
            text = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise LutError(f"Invalid {ext} LUT payload: non-UTF-8 binary data") from exc

        stripped = text.lstrip()
        if stripped.startswith("<") or "<!DOCTYPE" in text[:256].upper():
            raise LutError("Invalid LUT payload: received HTML instead of LUT data")

        if ext == ".cube":
            if "LUT_3D_SIZE" not in text and "LUT_1D_SIZE" not in text:
                raise LutError("Invalid .cube LUT: missing LUT_3D_SIZE or LUT_1D_SIZE header")
        elif ext == ".3dl":
            has_data = any(
                line.strip() and not line.strip().startswith("#") for line in text.splitlines()
            )
            if not has_data:
                raise LutError("Invalid .3dl LUT: no table entries found")

    if expected_sha256:
        actual = hashlib.sha256(data).hexdigest().lower()
        if actual != expected_sha256.strip().lower():
            raise LutError(
                f"LUT SHA-256 mismatch: expected {expected_sha256.lower()}, got {actual}"
            )


def write_cube_3d(
    lut_data: np.ndarray,
    dest_path: Path,
    *,
    title: str = "VEAS Generated LUT",
) -> Path:
    """Write a `(N, N, N, 3)` float32/float64 array in `[0.0, 1.0]` to an Adobe `.cube` file.

    Uses `colour-science` (`colour.LUT3D`, `colour.write_LUT`) when the optional `[color]`
    extra is installed, falling back transparently to a pure-NumPy Adobe `.cube` writer.
    `lut_data` is indexed `[b, g, r, c]` so flattening emits R-fastest, B-slowest rows.
    """
    arr = np.asarray(lut_data, dtype=np.float32)
    if arr.ndim != 4 or arr.shape[3] != 3 or not (arr.shape[0] == arr.shape[1] == arr.shape[2]):
        raise LutError(f"Expected 3D LUT array of shape (N, N, N, 3), got {arr.shape}")
    size = int(arr.shape[0])
    if size < 2:
        raise LutError(f"LUT_3D_SIZE must be >= 2, got {size}")

    clamped = np.clip(arr, 0.0, 1.0)
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        import colour  # type: ignore[import-not-found]

        # colour.LUT3D expects [R, G, B, 3] ordering; transpose from [B, G, R, 3]
        lut_obj = colour.LUT3D(table=np.transpose(clamped, (2, 1, 0, 3)), name=title)
        colour.write_LUT(lut_obj, str(dest_path))
        return dest_path
    except ImportError:
        pass

    rows = clamped.reshape(-1, 3)
    header = [
        f'TITLE "{title}"',
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
        "",
    ]
    body = [f"{r:.6f} {g:.6f} {b:.6f}" for r, g, b in rows]
    content = "\n".join(header + body) + "\n"

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=dest_path.parent,
            prefix=".tmp_lut_",
            suffix=".cube.part",
            delete=False,
        ) as tmp:
            tmp.write(content)
            tmp_path = Path(tmp.name)
        tmp_path.replace(dest_path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return dest_path


def _synthesize_mood_lut_array(profile: ColorGradeProfile, size: int = 33) -> np.ndarray:
    """Compute a `(size, size, size, 3)` 3D LUT grid from a `ColorGradeProfile`."""
    axis = np.linspace(0.0, 1.0, size, dtype=np.float32)
    # Meshgrid with indexing='ij' over (b, g, r) gives R-fastest when reshaped to (-1, 3)
    b_grid, g_grid, r_grid = np.meshgrid(axis, axis, axis, indexing="ij")
    rgb = np.stack([r_grid, g_grid, b_grid], axis=-1)

    shadows = np.asarray(profile.shadows_rgb, dtype=np.float32)
    midtones = np.maximum(np.asarray(profile.midtones_rgb, dtype=np.float32), 1e-4)
    highlights = np.asarray(profile.highlights_rgb, dtype=np.float32)

    # Lift (shadows), Gain (highlights), Gamma (midtones)
    rgb = rgb + shadows * (1.0 - rgb)
    rgb = rgb * highlights
    rgb = np.power(np.clip(rgb, 0.0, 1.0), 1.0 / midtones)

    # Contrast around 0.5 pivot
    if profile.contrast_scale != 1.0:
        rgb = (rgb - 0.5) * float(profile.contrast_scale) + 0.5

    # Saturation via Rec.709 luma
    if profile.saturation_scale != 1.0:
        luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
        rgb = luma[..., None] + (rgb - luma[..., None]) * float(profile.saturation_scale)

    return np.clip(rgb, 0.0, 1.0).astype(np.float32)


class LutManager:
    """Resolves, caches, synthesizes, and license-tags OSS and personal-use 3D LUTs."""

    def __init__(
        self,
        luts_root: Optional[Path] = None,
        catalog_path: Optional[Path] = None,
    ) -> None:
        self.luts_root = Path(luts_root) if luts_root else DEFAULT_LUTS_ROOT
        self.oss_dir = self.luts_root / "oss"
        self.personal_dir = self.luts_root / "personal"
        self.generated_dir = self.luts_root / "generated"
        self.catalog_path = Path(catalog_path) if catalog_path else DEFAULT_CATALOG_PATH

    def load_catalog(self) -> List[LutCatalogEntry]:
        """Load curated OSS LUT entries from `lut_catalog.yaml`."""
        if not self.catalog_path.exists():
            raise LutError(f"LUT catalog not found: {self.catalog_path}")
        raw = yaml.safe_load(self.catalog_path.read_text(encoding="utf-8")) or {}
        entries: List[LutCatalogEntry] = []
        for item in raw.get("luts", []):
            entries.append(LutCatalogEntry(**item))
        return entries

    def scan_personal_luts(self) -> List[LutCatalogEntry]:
        """Index user-supplied LUTs under `.veas/luts/personal/` as PERSONAL_USE_ONLY."""
        if not self.personal_dir.exists():
            return []
        entries: List[LutCatalogEntry] = []
        for path in sorted(self.personal_dir.iterdir()):
            if not path.is_file() or path.suffix.lower() not in _SUPPORTED_LUT_EXTENSIONS:
                continue
            entries.append(
                LutCatalogEntry(
                    name=path.stem,
                    category="personal",
                    license="PERSONAL_USE_ONLY",
                    license_tier=LutLicenseTier.PERSONAL_USE_ONLY,
                    filename=path.name,
                    local_path=path,
                )
            )
        return entries

    def list_luts(
        self,
        category: Optional[LutCategory] = None,
        *,
        include_personal: bool = True,
    ) -> List[LutCatalogEntry]:
        """List available catalog (and optionally personal-use) LUTs, filtered by category."""
        catalog = self.load_catalog()
        enriched: List[LutCatalogEntry] = []
        for entry in catalog:
            cached = self.oss_dir / entry.filename
            if cached.exists():
                enriched.append(entry.model_copy(update={"local_path": cached}))
            else:
                enriched.append(entry)

        if include_personal:
            enriched.extend(self.scan_personal_luts())

        if category is not None:
            return [e for e in enriched if e.category == category]
        return enriched

    def fetch_lut(
        self,
        name: str,
        *,
        timeout_sec: float = 15.0,
    ) -> LutCatalogEntry:
        """Download a curated OSS LUT on-demand into `.veas/luts/oss/` with integrity checks."""
        safe_name = _validate_safe_name(name, kind="lut")
        catalog = self.load_catalog()
        match = next(
            (
                e
                for e in catalog
                if e.name.lower() == safe_name.lower() or e.filename.lower() == safe_name.lower()
            ),
            None,
        )
        if match is None:
            raise LutError(f"LUT '{safe_name}' not found in curated OSS catalog")
        if not match.download_url:
            raise LutError(f"LUT '{match.name}' has no download_url configured")

        safe_filename = _validate_safe_name(match.filename, kind="filename")
        target_dir = self.oss_dir.resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        dest_path = (target_dir / safe_filename).resolve()
        if dest_path.parent != target_dir:
            raise LutError(f"Unsafe cache destination rejected: {dest_path}")

        suffix = dest_path.suffix.lower() or ".cube"
        if dest_path.exists():
            data = dest_path.read_bytes()
            _validate_lut_bytes(data, match.sha256, suffix=suffix)
            return match.model_copy(update={"local_path": dest_path})

        req = urllib.request.Request(
            match.download_url,
            headers={"User-Agent": "VEAS-LUT-Fetcher/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                lut_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            raise LutError(
                f"HTTP {exc.code} fetching LUT '{match.name}' from {match.download_url}: {exc.reason}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LutError(
                f"Network error fetching LUT '{match.name}' from {match.download_url}: {exc}"
            ) from exc

        tmp_path: Optional[Path] = None
        try:
            _validate_lut_bytes(lut_bytes, match.sha256, suffix=suffix)
            with tempfile.NamedTemporaryFile(
                dir=target_dir, prefix=".tmp_lut_", suffix=".part", delete=False
            ) as tmp:
                tmp.write(lut_bytes)
                tmp_path = Path(tmp.name)
            tmp_path.replace(dest_path)
            tmp_path = None
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        return match.model_copy(update={"local_path": dest_path})

    def _select_catalog_entry(
        self,
        *,
        lut_name: Optional[str],
        category: Optional[LutCategory],
    ) -> Optional[LutCatalogEntry]:
        catalog = self.load_catalog()
        if lut_name:
            safe_name = _validate_safe_name(lut_name, kind="lut")
            return next(
                (
                    e
                    for e in catalog
                    if e.name.lower() == safe_name.lower()
                    or e.filename.lower() == safe_name.lower()
                ),
                None,
            )

        candidates = [e for e in catalog if category is None or e.category == category]
        return candidates[0] if candidates else None

    def resolve_lut(
        self,
        *,
        lut_path: Optional[str | Path] = None,
        lut_name: Optional[str] = None,
        category: Optional[LutCategory] = None,
        allow_fetch: bool = True,
        timeout_sec: float = 15.0,
    ) -> Tuple[LutCatalogEntry, Optional[str]]:
        """Resolve a 3D LUT following strict precedence and license tagging.

        Precedence:
            1. Explicit `lut_path`
            2. `.veas/luts/personal/` (tagged PERSONAL_USE_ONLY with warning)
            3. `.veas/luts/oss/` (cached OSS LUT)
            4. Curated catalog on-demand fetch (if `allow_fetch=True`)
        """
        # 1. Explicit lut_path
        if lut_path is not None:
            p = Path(lut_path)
            if not p.exists():
                raise LutError(f"Explicit lut_path does not exist: {p}")
            is_personal = False
            try:
                is_personal = p.resolve().parent == self.personal_dir.resolve()
            except OSError:
                is_personal = False
            if is_personal:
                warning = (
                    f"PERSONAL_USE_ONLY LUT '{p.name}' selected from {self.personal_dir}; "
                    "verify commercial distribution rights."
                )
                return (
                    LutCatalogEntry(
                        name=p.stem,
                        category="personal",
                        license="PERSONAL_USE_ONLY",
                        license_tier=LutLicenseTier.PERSONAL_USE_ONLY,
                        filename=p.name,
                        local_path=p,
                    ),
                    warning,
                )
            return (
                LutCatalogEntry(
                    name=p.stem,
                    category=category or "film_stock",
                    license="USER_SUPPLIED",
                    license_tier=LutLicenseTier.OSS,
                    filename=p.name,
                    local_path=p,
                ),
                None,
            )

        if lut_name:
            _validate_safe_name(lut_name, kind="lut")

        # 2. Personal LUTs directory
        personal_luts = self.scan_personal_luts()
        if lut_name:
            for p_entry in personal_luts:
                if (
                    p_entry.name.lower() == lut_name.lower()
                    or p_entry.filename.lower() == lut_name.lower()
                ):
                    warning = (
                        f"PERSONAL_USE_ONLY LUT '{p_entry.filename}' selected; "
                        "verify commercial distribution rights."
                    )
                    return p_entry, warning
        elif not self._select_catalog_entry(lut_name=None, category=category) and personal_luts:
            p_entry = personal_luts[0]
            warning = (
                f"PERSONAL_USE_ONLY LUT '{p_entry.filename}' selected; "
                "verify commercial distribution rights."
            )
            return p_entry, warning

        # 3. Cached OSS LUTs
        entry = self._select_catalog_entry(lut_name=lut_name, category=category)
        if entry is None:
            raise LutError(
                f"No matching LUT found for lut_name={lut_name!r}, category={category!r}"
            )

        cached_path = self.oss_dir / entry.filename
        if cached_path.exists():
            _validate_lut_bytes(
                cached_path.read_bytes(),
                entry.sha256,
                suffix=cached_path.suffix or ".cube",
            )
            return entry.model_copy(update={"local_path": cached_path}), None

        # 4. On-demand fetch from curated catalog
        if not allow_fetch:
            raise LutError(
                f"LUT '{entry.name}' is not cached in {self.oss_dir} and allow_fetch=False"
            )
        fetched = self.fetch_lut(entry.name, timeout_sec=timeout_sec)
        return fetched, None

    def generate_mood_cube(
        self,
        profile: ColorGradeProfile,
        *,
        size: int = 33,
        overwrite: bool = False,
    ) -> Path:
        """Synthesize a 33³ `.cube` LUT file offline for a `ColorGradeProfile`."""
        filename = profile.lut_name or f"{profile.mood.replace('-', '_')}.cube"
        safe_filename = _validate_safe_name(filename, kind="filename")
        self.generated_dir.mkdir(parents=True, exist_ok=True)
        dest_path = (self.generated_dir / safe_filename).resolve()
        if dest_path.parent != self.generated_dir.resolve():
            raise LutError(f"Unsafe generated LUT destination rejected: {dest_path}")

        if dest_path.exists() and not overwrite:
            return dest_path

        lut_array = _synthesize_mood_lut_array(profile, size=size)
        return write_cube_3d(
            lut_array,
            dest_path,
            title=f"VEAS Mood: {profile.mood}",
        )

    def generate_all_mood_cubes(
        self,
        profiles: Dict[str, ColorGradeProfile],
        *,
        size: int = 33,
        overwrite: bool = False,
    ) -> Dict[str, Path]:
        """Synthesize `.cube` files for all given mood profiles under `.veas/luts/generated/`."""
        return {
            mood: self.generate_mood_cube(profile, size=size, overwrite=overwrite)
            for mood, profile in profiles.items()
        }
