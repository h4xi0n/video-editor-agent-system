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

if ! command -v uv &> /dev/null; then
    echo "Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi

VEAS_CMD="veas"
if [ -f "pyproject.toml" ]; then
    echo "Installing VEAS from local repository..."
    uv venv
    # shellcheck disable=SC1091
    source .venv/bin/activate
    uv pip install -e ".[dev]"
    VEAS_CMD="veas"
else
    echo "Installing VEAS via uv tool install..."
    uv tool install --upgrade veas
fi

PLUGIN_ARGS=(plugin install --target "$TARGET")
if [ -n "$WORKSPACE" ]; then
    PLUGIN_ARGS+=(--workspace "$WORKSPACE")
fi
if [ "$FORCE" = "true" ]; then
    PLUGIN_ARGS+=(--force)
fi

"$VEAS_CMD" "${PLUGIN_ARGS[@]}"
"$VEAS_CMD" doctor
echo "=== VEAS installation complete! ==="
