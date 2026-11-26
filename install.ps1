# Video Editor Agent System (VEAS) - Windows Installer
$ErrorActionPreference = "Stop"

Write-Host "=== Installing Video Editor Agent System (VEAS) ===" -ForegroundColor Cyan

# 1. Check FFmpeg
Write-Host "Checking for FFmpeg and FFprobe..." -ForegroundColor Yellow
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Warning "FFmpeg was not found in PATH! Please install FFmpeg (e.g. winget install Gyan.FFmpeg or choco install ffmpeg-full)."
} else {
    $ffmpegVer = (ffmpeg -version | Select-Object -First 1)
    Write-Host "Found: $ffmpegVer" -ForegroundColor Green
}

# 2. Check Python / uv
Write-Host "Checking Python and uv..." -ForegroundColor Yellow
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv not found, installing uv..." -ForegroundColor Yellow
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}

# 3. Create virtual environment
Write-Host "Setting up Python virtual environment..." -ForegroundColor Yellow
uv venv
$venvPython = ".venv\Scripts\python.exe"

# 4. Install VEAS package in editable mode with dev dependencies
Write-Host "Installing VEAS in editable mode..." -ForegroundColor Yellow
uv pip install -e ".[dev]"

# 5. Verify installation
Write-Host "Verifying VEAS CLI..." -ForegroundColor Yellow
& $venvPython -m veas.cli.main --help
Write-Host "=== VEAS successfully installed! ===" -ForegroundColor Green
