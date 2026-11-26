#!/usr/bin/env bash
set -euo pipefail

echo "=== Installing Video Editor Agent System (VEAS) ==="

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

# 5. Link Plugin into Antigravity
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANTIGRAVITY_DIR="$HOME/.gemini/config/plugins/video-editor-agent-system"
echo "Linking VEAS into Antigravity ($ANTIGRAVITY_DIR)..."
mkdir -p "$HOME/.gemini/config/plugins"
if [ ! -e "$ANTIGRAVITY_DIR" ]; then
    ln -s "$REPO_DIR" "$ANTIGRAVITY_DIR"
    echo "Linked into Antigravity successfully!"
else
    echo "Antigravity plugin already linked."
fi

# 6. Link into Cursor Skills
CURSOR_SKILLS_DIR="$HOME/.cursor/skills"
if [ -d "$CURSOR_SKILLS_DIR" ]; then
    echo "Linking skills into Cursor ($CURSOR_SKILLS_DIR)..."
    for skill_path in "$REPO_DIR"/skills/*; do
        if [ -d "$skill_path" ]; then
            skill_name="$(basename "$skill_path")"
            target_link="$CURSOR_SKILLS_DIR/$skill_name"
            if [ ! -e "$target_link" ]; then
                ln -s "$skill_path" "$target_link"
            fi
        fi
    done
    echo "Linked into Cursor skills successfully!"
fi

# 7. Verify CLI
veas --help
echo "=== VEAS successfully installed! Slash commands /veas and /veas-lite are active in Antigravity ==="
