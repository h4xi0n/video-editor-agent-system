"""Pydantic v2 models for VEAS distribution, diagnostics, and plugin installation."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

IdeTargetName = Literal[
    "antigravity",
    "cursor",
    "claude",
    "codex",
    "windsurf",
    "copilot",
]


class IdeTargetStatus(BaseModel):
    """Installation and version-skew status for a single IDE target."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target: IdeTargetName
    path: str
    installed: bool
    plugin_version: Optional[str] = None
    version_skew: bool = False
    is_symlink: bool = False
    notes: Optional[str] = None


class DoctorReport(BaseModel):
    """Diagnostic report produced by ``veas doctor``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    python_version: str
    veas_version: str
    platform: str
    ffmpeg_ok: bool
    ffprobe_ok: bool
    ffmpeg_path: Optional[str] = None
    ffprobe_path: Optional[str] = None
    install_hints: list[str] = Field(default_factory=list)
    installed_extras: dict[str, bool] = Field(default_factory=dict)
    ide_targets: list[IdeTargetStatus] = Field(default_factory=list)
    healthy: bool = True


class PluginInstallResult(BaseModel):
    """Result summary for a single ``veas plugin install`` target."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target: IdeTargetName
    path: str
    installed_files: list[str] = Field(default_factory=list)
    plugin_version: str
    forced: bool = False
