#!/usr/bin/env bash
set -euo pipefail

TARGET="all"
WORKSPACE=""
FORCE="false"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --target)
            TARGET="$2"
            shift 2
            ;;
        --workspace)
            WORKSPACE="$2"
            shift 2
            ;;
        --force)
            FORCE="true"
            shift
            ;;
        *)
            echo "Unknown argument: $1"
            echo "Usage: $0 [--target all|antigravity|claude|cursor|codex|windsurf|copilot] [--workspace <path>] [--force]"
            exit 1
            ;;
    esac
done

case "$TARGET" in
    all|antigravity|claude|cursor|codex|windsurf|copilot) ;;
    *)
        echo "Invalid --target '$TARGET'. Allowed: all, antigravity, claude, cursor, codex, windsurf, copilot"
        exit 1
        ;;
esac

echo "=== Installing Video Editor Agent System (VEAS) [Target: $TARGET] ==="

# 1. Check FFmpeg
echo "Checking for FFmpeg and FFprobe..."
if ! command -v ffmpeg &> /dev/null; then
    echo "Warning: FFmpeg not found in PATH! Install with 'brew install ffmpeg' (macOS) or 'sudo apt install ffmpeg' (Linux)."
else
    ffmpeg -version | head -n 1
fi

# 2. Check Python / uv
if ! command -v uv &> /dev/null; then
    echo "Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi

# 3. Create virtualenv
echo "Setting up virtual environment..."
uv venv
source .venv/bin/activate

# 4. Install editable
echo "Installing VEAS in editable mode..."
uv pip install -e ".[dev]"

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

link_skills_dir() {
    local dest_dir="$1"
    local label="$2"
    mkdir -p "$dest_dir"
    echo "Linking skills into $label ($dest_dir)..."
    for skill_path in "$REPO_DIR"/skills/*; do
        if [ -d "$skill_path" ]; then
            skill_name="$(basename "$skill_path")"
            target_link="$dest_dir/$skill_name"
            if [ ! -e "$target_link" ]; then
                ln -s "$skill_path" "$target_link"
            fi
        fi
    done
    echo "Linked into $label successfully!"
}

# 5. Antigravity
if [ "$TARGET" = "all" ] || [ "$TARGET" = "antigravity" ]; then
    ANTIGRAVITY_CONFIG_DIR="$HOME/.gemini/config"
    ANTIGRAVITY_DIR="$ANTIGRAVITY_CONFIG_DIR/plugins/video-editor-agent-system"
    echo "Linking VEAS into Antigravity ($ANTIGRAVITY_DIR)..."
    mkdir -p "$ANTIGRAVITY_CONFIG_DIR/plugins"
    NEEDS_LINK="true"
    if [ -L "$ANTIGRAVITY_DIR" ]; then
        EXISTING_TARGET="$(cd "$ANTIGRAVITY_DIR" 2>/dev/null && pwd -P || true)"
        REPO_REAL="$(cd "$REPO_DIR" && pwd -P)"
        if [ "$FORCE" != "true" ] && [ "$EXISTING_TARGET" = "$REPO_REAL" ]; then
            NEEDS_LINK="false"
            echo "Antigravity plugin already linked to $REPO_REAL."
        else
            echo "Removing stale Antigravity plugin symlink..."
            rm -f "$ANTIGRAVITY_DIR"
        fi
    elif [ -e "$ANTIGRAVITY_DIR" ]; then
        echo "Error: $ANTIGRAVITY_DIR exists and is not a symlink. Please remove it manually." >&2
        exit 1
    fi
    if [ "$NEEDS_LINK" = "true" ]; then
        ln -s "$REPO_DIR" "$ANTIGRAVITY_DIR"
        echo "Linked into Antigravity successfully!"
    fi

    ANTIGRAVITY_CONFIG_PATH="$ANTIGRAVITY_CONFIG_DIR/config.json"
    python - <<PY
import json, pathlib
p = pathlib.Path("$ANTIGRAVITY_CONFIG_PATH")
data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
if not isinstance(data, dict):
    data = {}
plugins = data.setdefault("plugins", {})
if not isinstance(plugins, dict):
    plugins = {}
    data["plugins"] = plugins
entry = plugins.get("video-editor-agent-system")
if not isinstance(entry, dict):
    entry = {}
entry["enabled"] = True
plugins["video-editor-agent-system"] = entry
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY
    echo "Enabled video-editor-agent-system in $ANTIGRAVITY_CONFIG_PATH"
fi

# 6. Claude Code
if [ "$TARGET" = "all" ] || [ "$TARGET" = "claude" ]; then
    link_skills_dir "$HOME/.claude/skills" "Claude Code"
fi

# 7. Cursor
if [ "$TARGET" = "all" ] || [ "$TARGET" = "cursor" ]; then
    link_skills_dir "$HOME/.cursor/skills" "Cursor"
    mkdir -p "$HOME/.cursor/commands"
    for cmd_file in "$REPO_DIR"/.cursor/commands/*.md; do
        if [ -f "$cmd_file" ]; then
            dest_cmd="$HOME/.cursor/commands/$(basename "$cmd_file")"
            if [ "$FORCE" = "true" ] || [ ! -e "$dest_cmd" ]; then
                cp "$cmd_file" "$dest_cmd"
            fi
        fi
    done
fi

# 8. Codex CLI
if [ "$TARGET" = "all" ] || [ "$TARGET" = "codex" ]; then
    link_skills_dir "$HOME/.codex/skills" "Codex"
fi

# 9. Optional external workspace adapter installation
if [ -n "$WORKSPACE" ]; then
    mkdir -p "$WORKSPACE"
    for adapter in AGENTS.md CLAUDE.md .windsurfrules .clinerules; do
        if [ -f "$REPO_DIR/$adapter" ] && { [ "$FORCE" = "true" ] || [ ! -e "$WORKSPACE/$adapter" ]; }; then
            cp "$REPO_DIR/$adapter" "$WORKSPACE/$adapter"
        fi
    done
    if [ "$TARGET" = "all" ] || [ "$TARGET" = "copilot" ]; then
        mkdir -p "$WORKSPACE/.github"
        if [ "$FORCE" = "true" ] || [ ! -e "$WORKSPACE/.github/copilot-instructions.md" ]; then
            cp "$REPO_DIR/.github/copilot-instructions.md" "$WORKSPACE/.github/copilot-instructions.md"
        fi
    fi
    if [ "$TARGET" = "all" ] || [ "$TARGET" = "cursor" ]; then
        mkdir -p "$WORKSPACE/.cursor/rules"
        if [ "$FORCE" = "true" ] || [ ! -e "$WORKSPACE/.cursor/rules/veas.mdc" ]; then
            cp "$REPO_DIR/.cursor/rules/veas.mdc" "$WORKSPACE/.cursor/rules/veas.mdc"
        fi
    fi
    echo "Installed workspace adapters into $WORKSPACE"
fi

# 10. Verify CLI
veas --help
echo "=== VEAS successfully installed! ==="
