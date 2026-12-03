"""Offline loader for VEAS IDE and skill assets bundled inside the wheel."""

from __future__ import annotations

import importlib.resources as importlib_resources
from importlib.resources.abc import Traversable
from pathlib import Path

from veas.utils.atomic import atomic_replace

BUNDLED_ROOTS: tuple[str, ...] = (
    "skills",
    "rules/AGENTS.md",
    "plugin.json",
    "assets/logo.svg",
    ".claude-plugin",
    ".cursor",
    ".agents",
    "AGENTS.md",
    "CLAUDE.md",
    ".windsurfrules",
    ".clinerules",
    ".github/copilot-instructions.md",
)

_IGNORED_PARTS = {".veas", ".venv", "__pycache__", ".git", ".pytest_cache", ".ruff_cache"}


def get_assets_root() -> Traversable | Path:
    """Return the root directory containing bundled IDE/skill assets.

    Prefers ``veas/ide_assets`` inside the installed package (wheel/zipapp) and
    falls back to the repository root for editable/development installs.
    """
    pkg_assets = importlib_resources.files("veas").joinpath("ide_assets")
    if pkg_assets.is_dir():
        return pkg_assets

    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "plugin.json").is_file() and (repo_root / "skills").is_dir():
        return repo_root

    raise FileNotFoundError("VEAS bundled IDE assets not found in package or repository root.")


def _resolve_traversable(root: Traversable | Path, rel_path: str) -> Traversable | Path:
    node = root
    for part in Path(rel_path).parts:
        if part in ("", "."):
            continue
        node = node.joinpath(part)
    return node


def _walk_traversable(node: Traversable | Path, rel_prefix: str) -> list[str]:
    if any(part in _IGNORED_PARTS for part in Path(rel_prefix).parts):
        return []
    if node.is_file():
        return [rel_prefix]
    if not node.is_dir():
        return []

    results: list[str] = []
    for child in sorted(node.iterdir(), key=lambda item: item.name):
        if child.name in _IGNORED_PARTS:
            continue
        child_rel = f"{rel_prefix}/{child.name}" if rel_prefix else child.name
        results.extend(_walk_traversable(child, child_rel))
    return results


def list_bundled_assets(prefix: str = "") -> list[str]:
    """Enumerate relative POSIX paths of all bundled IDE and skill assets."""
    root = get_assets_root()
    normalized_prefix = prefix.strip("/")
    all_files: list[str] = []
    for entry in BUNDLED_ROOTS:
        node = _resolve_traversable(root, entry)
        if node.is_file() or node.is_dir():
            all_files.extend(_walk_traversable(node, entry))

    if not normalized_prefix:
        return sorted(set(all_files))
    return sorted(
        {p for p in all_files if p == normalized_prefix or p.startswith(f"{normalized_prefix}/")}
    )


def read_bundled_asset_bytes(rel_path: str) -> bytes:
    """Read raw bytes of a bundled asset by relative POSIX path."""
    root = get_assets_root()
    node = _resolve_traversable(root, rel_path)
    if not node.is_file():
        raise FileNotFoundError(f"Bundled asset not found: {rel_path}")
    return node.read_bytes()


def read_bundled_asset_text(rel_path: str, encoding: str = "utf-8") -> str:
    """Read UTF-8 text of a bundled asset by relative POSIX path."""
    return read_bundled_asset_bytes(rel_path).decode(encoding)


def copy_bundled_asset(rel_path: str, dst: Path) -> Path:
    """Atomically write a bundled asset to ``dst`` without symlinks."""
    data = read_bundled_asset_bytes(rel_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.parent / f".{dst.name}.veas_tmp"
    tmp_path.write_bytes(data)
    try:
        atomic_replace(tmp_path, dst)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return dst
