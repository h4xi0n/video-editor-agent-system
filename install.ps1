# Video Editor Agent System (VEAS) - Windows Transition Installer
param(
    [ValidateSet("all", "antigravity", "claude", "cursor", "codex", "windsurf", "copilot")]
    [string]$Target = "all",
    [string]$Workspace = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"

Write-Host "=== Installing Video Editor Agent System (VEAS) [Target: $Target] ===" -ForegroundColor Cyan

# 1. Ensure uv is available
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv not found, installing uv..." -ForegroundColor Yellow
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}

# 2. Install VEAS CLI (editable when run inside repo, otherwise uv tool install)
$veasCmd = "veas"
if (Test-Path "pyproject.toml") {
    Write-Host "Installing VEAS from local repository..." -ForegroundColor Yellow
    uv venv
    uv pip install -e ".[dev]"
    $veasCmd = ".venv\Scripts\veas.exe"
} else {
    Write-Host "Installing VEAS via uv tool install..." -ForegroundColor Yellow
    uv tool install --upgrade veas
}

# 3. Delegate IDE & skill asset installation to `veas plugin install`
$pluginArgs = @("plugin", "install", "--target", $Target)
if ($Workspace -ne "") {
    $pluginArgs += @("--workspace", $Workspace)
}
if ($Force) {
    $pluginArgs += "--force"
}

& $veasCmd @pluginArgs

# 4. Run diagnostics
& $veasCmd doctor
Write-Host "=== VEAS installation complete! ===" -ForegroundColor Green
