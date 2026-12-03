"""Environment and plugin diagnostics for ``veas doctor``."""

from __future__ import annotations

import importlib.util
import platform
import shutil
import sys
from pathlib import Path

from veas import __version__
from veas.core.plugin_installer import (
    IDE_TARGETS,
    PLUGIN_VERSION_FILE,
    is_link_or_junction,
    resolve_target_dir,
)
from veas.models.distribution import DoctorReport, IdeTargetStatus

EXTRAS_PROBE_MODULES: dict[str, tuple[str, ...]] = {
    "ai": ("faster_whisper",),
    "scenes": ("scenedetect",),
    "creative": ("scenedetect", "librosa", "skimage", "sklearn"),
    "gpu": ("moderngl",),
    "fonts": ("skia", "PIL"),
    "color": ("colour", "pillow_lut"),
    "segmentation": ("rembg", "PIL"),
    "audio": ("yt_dlp", "ytmusicapi", "shazamio"),
    "social": ("instagrapi",),
}


def _ffmpeg_install_hints(plat: str) -> list[str]:
    if plat.startswith("win"):
        return [
            "Install FFmpeg on Windows: winget install Gyan.FFmpeg",
            "Or via Chocolatey: choco install ffmpeg-full",
        ]
    if plat == "darwin":
        return ["Install FFmpeg on macOS: brew install ffmpeg"]
    return ["Install FFmpeg on Linux: sudo apt install ffmpeg"]


def _probe_extras() -> dict[str, bool]:
    results: dict[str, bool] = {}
    for extra_name, modules in EXTRAS_PROBE_MODULES.items():
        results[extra_name] = all(importlib.util.find_spec(mod) is not None for mod in modules)
    return results


def _probe_ide_targets(*, home: Path) -> list[IdeTargetStatus]:
    statuses: list[IdeTargetStatus] = []
    for target in IDE_TARGETS:
        target_dir = resolve_target_dir(target, home=home)
        symlink_flag = is_link_or_junction(target_dir)
        version_file = target_dir / PLUGIN_VERSION_FILE

        if not target_dir.exists() and not symlink_flag:
            statuses.append(
                IdeTargetStatus(
                    target=target,
                    path=str(target_dir),
                    installed=False,
                )
            )
            continue

        if version_file.is_file():
            raw_ver = version_file.read_text(encoding="utf-8").strip()
            plugin_version = raw_ver if raw_ver else "unknown"
            skew = plugin_version != __version__
            notes = f"Version skew: plugin={plugin_version}, cli={__version__}" if skew else None
            statuses.append(
                IdeTargetStatus(
                    target=target,
                    path=str(target_dir),
                    installed=True,
                    plugin_version=plugin_version,
                    version_skew=skew,
                    is_symlink=symlink_flag,
                    notes=notes,
                )
            )
        else:
            statuses.append(
                IdeTargetStatus(
                    target=target,
                    path=str(target_dir),
                    installed=True,
                    plugin_version=None,
                    version_skew=True,
                    is_symlink=symlink_flag,
                    notes="Missing .veas-plugin-version (unmanaged or legacy link)",
                )
            )
    return statuses


def run_doctor(*, home: Path | None = None) -> DoctorReport:
    """Collect Python, FFmpeg, optional extras, and IDE plugin target diagnostics."""
    base_home = home if home is not None else Path.home()
    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    ffmpeg_ok = ffmpeg_path is not None
    ffprobe_ok = ffprobe_path is not None

    plat = sys.platform
    hints = _ffmpeg_install_hints(plat) if (not ffmpeg_ok or not ffprobe_ok) else []
    extras = _probe_extras()
    targets = _probe_ide_targets(home=base_home)

    return DoctorReport(
        python_version=platform.python_version(),
        veas_version=__version__,
        platform=plat,
        ffmpeg_ok=ffmpeg_ok,
        ffprobe_ok=ffprobe_ok,
        ffmpeg_path=ffmpeg_path,
        ffprobe_path=ffprobe_path,
        install_hints=hints,
        installed_extras=extras,
        ide_targets=targets,
        healthy=ffmpeg_ok and ffprobe_ok,
    )
