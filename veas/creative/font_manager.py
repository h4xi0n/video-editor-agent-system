"""License-aware multilingual font registry and on-demand OSS font cache."""

from __future__ import annotations

import hashlib
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

import yaml

from veas.models.creative import (
    FontCatalogEntry,
    FontClass,
    FontLicenseTier,
    ScriptCode,
)

DEFAULT_FONTS_ROOT = Path(".veas/fonts")
DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent / "data" / "font_catalog.yaml"

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")
_VALID_FONT_MAGIC = (
    b"\x00\x01\x00\x00",  # TrueType
    b"OTTO",  # OpenType CFF
    b"true",  # Apple TrueType
    b"ttcf",  # TrueType Collection
)
_SUPPORTED_FONT_EXTENSIONS = frozenset({".ttf", ".otf", ".ttc"})


class FontError(RuntimeError):
    """Raised when font resolution, validation, or on-demand download fails."""


def detect_scripts(text: str) -> ScriptCode:
    """Classify Unicode scripts in `text` into 'ml', 'hi', 'en', or 'multi'.

    - Malayalam: U+0D00–U+0D7F -> 'ml'
    - Devanagari (Hindi): U+0900–U+097F -> 'hi'
    - Mixed Indic+Indic or Indic+Latin -> 'multi'
    - Latin, empty, whitespace, or punctuation-only -> 'en'
    """
    if not text:
        return "en"

    has_ml = False
    has_hi = False
    has_latin = False

    for ch in text:
        cp = ord(ch)
        if 0x0D00 <= cp <= 0x0D7F:
            has_ml = True
        elif 0x0900 <= cp <= 0x097F:
            has_hi = True
        elif (0x0041 <= cp <= 0x005A) or (0x0061 <= cp <= 0x007A) or (0x00C0 <= cp <= 0x024F):
            has_latin = True

    if has_ml and has_hi:
        return "multi"
    if (has_ml or has_hi) and has_latin:
        return "multi"
    if has_ml:
        return "ml"
    if has_hi:
        return "hi"
    return "en"


def has_indic_script(text: str) -> bool:
    """Return True if `text` contains any Malayalam or Devanagari characters."""
    for ch in text:
        cp = ord(ch)
        if (0x0D00 <= cp <= 0x0D7F) or (0x0900 <= cp <= 0x097F):
            return True
    return False


def _validate_safe_name(name: str, *, kind: str = "font") -> str:
    """Reject path traversal tokens in font family or filename strings."""
    if not name or not name.strip():
        raise FontError(f"Empty {kind} name is not allowed")
    if ".." in name or "/" in name or "\\" in name:
        raise FontError(f"Unsafe {kind} name rejected (path traversal): '{name}'")
    return name.strip()


def _validate_font_bytes(data: bytes, expected_sha256: Optional[str] = None) -> None:
    """Validate TTF/OTF/TTC magic header and optional SHA-256 digest."""
    if len(data) < 4 or data[:4] not in _VALID_FONT_MAGIC:
        raise FontError("Invalid font binary: unrecognized TTF/OTF magic bytes")
    if expected_sha256:
        actual = hashlib.sha256(data).hexdigest().lower()
        if actual != expected_sha256.strip().lower():
            raise FontError(
                f"Font SHA-256 mismatch: expected {expected_sha256.lower()}, got {actual}"
            )


class FontManager:
    """Resolves, caches, and license-tags OSS and personal-use fonts."""

    def __init__(
        self,
        fonts_root: Optional[Path] = None,
        catalog_path: Optional[Path] = None,
    ) -> None:
        self.fonts_root = Path(fonts_root) if fonts_root else DEFAULT_FONTS_ROOT
        self.oss_dir = self.fonts_root / "oss"
        self.personal_dir = self.fonts_root / "personal"
        self.catalog_path = Path(catalog_path) if catalog_path else DEFAULT_CATALOG_PATH

    def load_catalog(self) -> List[FontCatalogEntry]:
        """Load curated OSS font entries from `font_catalog.yaml`."""
        if not self.catalog_path.exists():
            raise FontError(f"Font catalog not found: {self.catalog_path}")
        raw = yaml.safe_load(self.catalog_path.read_text(encoding="utf-8")) or {}
        entries: List[FontCatalogEntry] = []
        for item in raw.get("fonts", []):
            entries.append(FontCatalogEntry(**item))
        return entries

    def scan_personal_fonts(self) -> List[FontCatalogEntry]:
        """Index user-supplied fonts under `.veas/fonts/personal/` as PERSONAL_USE_ONLY."""
        if not self.personal_dir.exists():
            return []
        entries: List[FontCatalogEntry] = []
        for path in sorted(self.personal_dir.iterdir()):
            if not path.is_file() or path.suffix.lower() not in _SUPPORTED_FONT_EXTENSIONS:
                continue
            entries.append(
                FontCatalogEntry(
                    family=path.stem,
                    scripts=["ml", "hi", "en", "multi"],
                    license="PERSONAL_USE_ONLY",
                    license_tier=FontLicenseTier.PERSONAL_USE_ONLY,
                    font_class="sans",
                    filename=path.name,
                    local_path=path,
                )
            )
        return entries

    def list_fonts(
        self,
        script: Optional[ScriptCode] = None,
        *,
        include_personal: bool = True,
    ) -> List[FontCatalogEntry]:
        """List available catalog (and optionally personal-use) fonts, filtered by script."""
        catalog = self.load_catalog()
        enriched: List[FontCatalogEntry] = []
        for entry in catalog:
            cached = self.oss_dir / entry.filename
            if cached.exists():
                enriched.append(entry.model_copy(update={"local_path": cached}))
            else:
                enriched.append(entry)

        if include_personal:
            enriched.extend(self.scan_personal_fonts())

        if script is not None:
            return [e for e in enriched if script in e.scripts]
        return enriched

    def fetch_font(
        self,
        family: str,
        *,
        timeout_sec: float = 15.0,
    ) -> FontCatalogEntry:
        """Download a curated OSS font on-demand into `.veas/fonts/oss/` with integrity checks."""
        safe_family = _validate_safe_name(family, kind="family")
        catalog = self.load_catalog()
        match = next(
            (e for e in catalog if e.family.lower() == safe_family.lower()),
            None,
        )
        if match is None:
            raise FontError(f"Font family '{safe_family}' not found in curated OSS catalog")
        if not match.download_url:
            raise FontError(f"Font family '{match.family}' has no download_url configured")

        safe_filename = _validate_safe_name(match.filename, kind="filename")
        target_dir = self.oss_dir.resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        dest_path = (target_dir / safe_filename).resolve()
        if dest_path.parent != target_dir:
            raise FontError(f"Unsafe cache destination rejected: {dest_path}")

        if dest_path.exists():
            data = dest_path.read_bytes()
            _validate_font_bytes(data, match.sha256)
            return match.model_copy(update={"local_path": dest_path})

        req = urllib.request.Request(
            match.download_url,
            headers={"User-Agent": "VEAS-Font-Fetcher/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                font_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            raise FontError(
                f"HTTP {exc.code} fetching font '{match.family}' from {match.download_url}: {exc.reason}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise FontError(
                f"Network error fetching font '{match.family}' from {match.download_url}: {exc}"
            ) from exc

        tmp_path: Optional[Path] = None
        try:
            _validate_font_bytes(font_bytes, match.sha256)
            with tempfile.NamedTemporaryFile(
                dir=target_dir, prefix=".tmp_font_", suffix=".part", delete=False
            ) as tmp:
                tmp.write(font_bytes)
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
        font_family: Optional[str],
        script: ScriptCode,
        font_class: Optional[FontClass],
    ) -> Optional[FontCatalogEntry]:
        catalog = self.load_catalog()
        if font_family:
            safe_family = _validate_safe_name(font_family, kind="family")
            return next((e for e in catalog if e.family.lower() == safe_family.lower()), None)

        candidates = [e for e in catalog if script in e.scripts]
        if not candidates and script == "multi":
            candidates = [e for e in catalog if "ml" in e.scripts or "hi" in e.scripts]
        if not candidates:
            candidates = catalog
        if font_class:
            class_matches = [e for e in candidates if e.font_class == font_class]
            if class_matches:
                return class_matches[0]
        return candidates[0] if candidates else None

    def resolve_font(
        self,
        *,
        font_path: Optional[str | Path] = None,
        font_family: Optional[str] = None,
        script: ScriptCode = "en",
        font_class: Optional[FontClass] = None,
        allow_fetch: bool = True,
        timeout_sec: float = 15.0,
    ) -> Tuple[FontCatalogEntry, Optional[str]]:
        """Resolve a font following strict precedence and license tagging.

        Precedence:
            1. Explicit `font_path`
            2. `.veas/fonts/personal/` (tagged PERSONAL_USE_ONLY with warning)
            3. `.veas/fonts/oss/` (cached OSS font)
            4. Curated catalog on-demand fetch (if `allow_fetch=True`)
        """
        # 1. Explicit font_path
        if font_path is not None:
            p = Path(font_path)
            if not p.exists():
                raise FontError(f"Explicit font_path does not exist: {p}")
            is_personal = False
            try:
                is_personal = p.resolve().parent == self.personal_dir.resolve()
            except OSError:
                is_personal = False
            if is_personal:
                warning = (
                    f"PERSONAL_USE_ONLY font '{p.name}' selected from {self.personal_dir}; "
                    "verify commercial distribution rights."
                )
                return (
                    FontCatalogEntry(
                        family=p.stem,
                        scripts=[script],
                        license="PERSONAL_USE_ONLY",
                        license_tier=FontLicenseTier.PERSONAL_USE_ONLY,
                        font_class=font_class or "sans",
                        filename=p.name,
                        local_path=p,
                    ),
                    warning,
                )
            return (
                FontCatalogEntry(
                    family=p.stem,
                    scripts=[script],
                    license="USER_SUPPLIED",
                    license_tier=FontLicenseTier.OSS,
                    font_class=font_class or "sans",
                    filename=p.name,
                    local_path=p,
                ),
                None,
            )

        if font_family:
            _validate_safe_name(font_family, kind="family")

        # 2. Personal fonts directory
        personal_fonts = self.scan_personal_fonts()
        if font_family:
            for p_entry in personal_fonts:
                if (
                    p_entry.family.lower() == font_family.lower()
                    or p_entry.filename.lower() == font_family.lower()
                ):
                    warning = (
                        f"PERSONAL_USE_ONLY font '{p_entry.filename}' selected; "
                        "verify commercial distribution rights."
                    )
                    return p_entry, warning
        elif (
            not self._select_catalog_entry(font_family=None, script=script, font_class=font_class)
            and personal_fonts
        ):
            p_entry = personal_fonts[0]
            warning = (
                f"PERSONAL_USE_ONLY font '{p_entry.filename}' selected; "
                "verify commercial distribution rights."
            )
            return p_entry, warning

        # 3. Cached OSS fonts
        entry = self._select_catalog_entry(
            font_family=font_family,
            script=script,
            font_class=font_class,
        )
        if entry is None:
            raise FontError(f"No matching font found for family={font_family!r}, script={script!r}")

        cached_path = self.oss_dir / entry.filename
        if cached_path.exists():
            _validate_font_bytes(cached_path.read_bytes(), entry.sha256)
            return entry.model_copy(update={"local_path": cached_path}), None

        # 4. On-demand fetch from curated catalog
        if not allow_fetch:
            raise FontError(
                f"Font '{entry.family}' is not cached in {self.oss_dir} and allow_fetch=False"
            )
        fetched = self.fetch_font(entry.family, timeout_sec=timeout_sec)
        return fetched, None
