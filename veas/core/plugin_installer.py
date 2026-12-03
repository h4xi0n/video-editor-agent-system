"""Zero-clone plugin installer and uninstaller for supported AI IDEs."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from veas import __version__
from veas.core.plugin_assets import copy_bundled_asset, list_bundled_assets
from veas.models.distribution import IdeTargetName, PluginInstallResult
from veas.utils.atomic import atomic_replace

IDE_TARGETS: tuple[IdeTargetName, ...] = (
    "antigravity",
    "cursor",
    "claude",
    "codex",
    "windsurf",
    "copilot",
)

PLUGIN_VERSION_FILE = ".veas-plugin-version"
PLUGIN_MANIFEST_FILE = ".veas-manifest.json"


class PluginInstallError(RuntimeError):
    """Raised when plugin installation encounters an unsafe or blocked target."""


def is_link_or_junction(path: Path) -> bool:
    """Return True if ``path`` is a symlink or Windows NTFS junction."""
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            return bool(is_junction())
        except OSError:
            return False
    return False


def _remove_link_or_junction(path: Path) -> None:
    if path.is_symlink():
        path.unlink()
        return
    try:
        os.rmdir(path)
    except OSError:
        shutil.rmtree(path)


def resolve_target_dir(
    target: IdeTargetName,
    *,
    home: Path | None = None,
) -> Path:
    """Return the canonical global installation directory for ``target``."""
    base = home if home is not None else Path.home()
    mapping: dict[IdeTargetName, Path] = {
        "antigravity": base / ".gemini" / "config" / "plugins" / "video-editor-agent-system",
        "cursor": base / ".cursor" / "skills",
        "claude": base / ".claude" / "skills",
        "codex": base / ".codex" / "skills",
        "windsurf": base / ".codeium" / "windsurf" / "skills",
        "copilot": base / ".copilot" / "skills",
    }
    return mapping[target]


def _write_text_atomic(dst: Path, content: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent / f".{dst.name}.veas_tmp"
    tmp.write_text(content, encoding="utf-8")
    try:
        atomic_replace(tmp, dst)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise


def _guard_existing_path(path: Path, *, managed: bool, force: bool) -> None:
    if is_link_or_junction(path):
        if not force:
            raise PluginInstallError(
                f"Refusing to overwrite symlink/junction at '{path}'. Re-run with --force to replace."
            )
        _remove_link_or_junction(path)
        return

    if path.exists() and not managed:
        if not force:
            raise PluginInstallError(
                f"Refusing to overwrite existing unmanaged directory '{path}'. Re-run with --force to replace."
            )


def _veas_skill_names() -> list[str]:
    names: set[str] = set()
    for rel in list_bundled_assets("skills"):
        parts = Path(rel).parts
        if len(parts) >= 2:
            names.add(parts[1])
    return sorted(names)


def _install_workspace_adapter(
    target: IdeTargetName,
    workspace: Path,
    *,
    force: bool,
) -> list[str]:
    adapter_map: dict[IdeTargetName, list[tuple[str, Path]]] = {
        "antigravity": [("AGENTS.md", workspace / "AGENTS.md")],
        "cursor": [(".cursor/rules/veas.mdc", workspace / ".cursor" / "rules" / "veas.mdc")],
        "claude": [("CLAUDE.md", workspace / "CLAUDE.md")],
        "codex": [("AGENTS.md", workspace / "AGENTS.md")],
        "windsurf": [(".windsurfrules", workspace / ".windsurfrules")],
        "copilot": [
            (".github/copilot-instructions.md", workspace / ".github" / "copilot-instructions.md")
        ],
    }
    written: list[str] = []
    for src_rel, dst in adapter_map.get(target, []):
        if is_link_or_junction(dst):
            if not force:
                raise PluginInstallError(
                    f"Refusing to overwrite symlink/junction at '{dst}'. Re-run with --force."
                )
            _remove_link_or_junction(dst)
        elif dst.exists() and not force:
            # Workspace adapters are only overwritten when --force is passed if already present.
            continue
        copy_bundled_asset(src_rel, dst)
        written.append(str(dst))
    return written


def install_plugin(
    target: IdeTargetName,
    *,
    home: Path | None = None,
    workspace: Path | None = None,
    force: bool = False,
) -> PluginInstallResult:
    """Install VEAS plugin/skill assets into ``target`` without symlinks or config.json edits."""
    base_home = home if home is not None else Path.home()
    target_dir = resolve_target_dir(target, home=base_home)
    is_managed_root = (target_dir / PLUGIN_VERSION_FILE).is_file()
    written_files: list[str] = []
    manifest_rel_paths: list[str] = []

    if target == "antigravity":
        _guard_existing_path(target_dir, managed=is_managed_root, force=force)
        target_dir.mkdir(parents=True, exist_ok=True)
        asset_prefixes = ("plugin.json", "assets/logo.svg", "rules/AGENTS.md", "skills")
        for prefix in asset_prefixes:
            for rel in list_bundled_assets(prefix):
                dst = target_dir / rel
                copy_bundled_asset(rel, dst)
                written_files.append(str(dst))
                manifest_rel_paths.append(rel)
    else:
        if is_link_or_junction(target_dir):
            if not force:
                raise PluginInstallError(
                    f"Refusing to overwrite symlink/junction at '{target_dir}'. Re-run with --force."
                )
            _remove_link_or_junction(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        for skill_name in _veas_skill_names():
            skill_dest = target_dir / skill_name
            _guard_existing_path(skill_dest, managed=is_managed_root, force=force)

        for rel in list_bundled_assets("skills"):
            rel_sub = Path(rel).relative_to("skills").as_posix()
            dst = target_dir / rel_sub
            copy_bundled_asset(rel, dst)
            written_files.append(str(dst))
            manifest_rel_paths.append(rel_sub)

        if target == "cursor":
            commands_dir = base_home / ".cursor" / "commands"
            commands_dir.mkdir(parents=True, exist_ok=True)
            for rel in list_bundled_assets(".cursor/commands"):
                cmd_name = Path(rel).name
                dst = commands_dir / cmd_name
                copy_bundled_asset(rel, dst)
                written_files.append(str(dst))

    _write_text_atomic(target_dir / PLUGIN_VERSION_FILE, f"{__version__}\n")
    _write_text_atomic(
        target_dir / PLUGIN_MANIFEST_FILE,
        json.dumps(sorted(set(manifest_rel_paths)), indent=2) + "\n",
    )

    if workspace is not None:
        written_files.extend(_install_workspace_adapter(target, workspace, force=force))

    return PluginInstallResult(
        target=target,
        path=str(target_dir),
        installed_files=written_files,
        plugin_version=__version__,
        forced=force,
    )


def uninstall_plugin(
    target: IdeTargetName,
    *,
    home: Path | None = None,
    workspace: Path | None = None,
) -> list[str]:
    """Remove VEAS-managed files and version stamp from ``target`` cleanly."""
    base_home = home if home is not None else Path.home()
    target_dir = resolve_target_dir(target, home=base_home)
    removed: list[str] = []

    if target_dir.exists():
        manifest_path = target_dir / PLUGIN_MANIFEST_FILE
        if manifest_path.is_file():
            try:
                rel_paths = json.loads(manifest_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                rel_paths = []
            for rel in rel_paths:
                file_path = target_dir / rel
                if file_path.is_file() or is_link_or_junction(file_path):
                    file_path.unlink()
                    removed.append(str(file_path))
                # Prune empty parent dirs inside target_dir
                parent = file_path.parent
                while parent != target_dir and parent.exists():
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent
        elif target == "antigravity" and (target_dir / PLUGIN_VERSION_FILE).is_file():
            for rel in list_bundled_assets("skills") + [
                "plugin.json",
                "assets/logo.svg",
                "rules/AGENTS.md",
            ]:
                file_path = target_dir / rel
                if file_path.is_file():
                    file_path.unlink()
                    removed.append(str(file_path))

        for meta_name in (PLUGIN_VERSION_FILE, PLUGIN_MANIFEST_FILE):
            meta_path = target_dir / meta_name
            if meta_path.is_file():
                meta_path.unlink()
                removed.append(str(meta_path))

        if target == "antigravity" and target_dir.is_dir():
            # Remove antigravity plugin dir if empty after cleaning VEAS files
            try:
                for sub in sorted(target_dir.rglob("*"), reverse=True):
                    if sub.is_dir():
                        sub.rmdir()
                target_dir.rmdir()
            except OSError:
                pass

    if target == "cursor":
        commands_dir = base_home / ".cursor" / "commands"
        for rel in list_bundled_assets(".cursor/commands"):
            cmd_path = commands_dir / Path(rel).name
            if cmd_path.is_file():
                cmd_path.unlink()
                removed.append(str(cmd_path))

    if workspace is not None:
        ws_paths: dict[IdeTargetName, list[Path]] = {
            "antigravity": [],
            "cursor": [workspace / ".cursor" / "rules" / "veas.mdc"],
            "claude": [workspace / "CLAUDE.md"],
            "codex": [],
            "windsurf": [workspace / ".windsurfrules"],
            "copilot": [workspace / ".github" / "copilot-instructions.md"],
        }
        for p in ws_paths.get(target, []):
            if p.is_file():
                p.unlink()
                removed.append(str(p))

    return removed
