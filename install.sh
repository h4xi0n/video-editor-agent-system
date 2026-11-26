#!/usr/bin/env bash
# Video Editor Agent System (VEAS) - POSIX Installer
set -euo pipefail

echo "=== Installing Video Editor Agent System (VEAS) ==="

# 1. Check FFmpeg
echo "Checking for FFmpeg and FFprobe..."
if ! command -v ffmpeg &> /dev/null; then
    echo "Warning: FFmpeg not found in PATH! Please install ffmpeg via your package manager (apt, brew, etc.)."
else
    echo "Found: $(ffmpeg -version | head -n 1)"
fi

# 2. Check uv
echo "Checking for uv..."
if ! command -v uv &> /dev/null; then
    echo "uv not found, installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.cargo/bin:$PATH"
fi

# 3. Create virtual environment
echo "Setting up Python virtual environment..."
uv venv
source .venv/bin/activate

# 4. Install VEAS package in editable mode with dev dependencies
echo "Installing VEAS in editable mode..."
uv pip install -e ".[dev]"

# 5. Verify installation
echo "Verifying VEAS CLI..."
python -m veas.cli.main --help

echo "=== VEAS successfully installed! ==="
