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

# 5. Link Plugin into Antigravity
$currentDir = (Get-Item .).FullName
$antigravityPluginDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\video-editor-agent-system"
Write-Host "Linking VEAS into Antigravity plugins ($antigravityPluginDir)..." -ForegroundColor Yellow
if (-not (Test-Path (Split-Path $antigravityPluginDir))) {
    New-Item -ItemType Directory -Path (Split-Path $antigravityPluginDir) -Force | Out-Null
}
if (-not (Test-Path $antigravityPluginDir)) {
    cmd /c mklink /J "$antigravityPluginDir" "$currentDir"
    Write-Host "Linked into Antigravity successfully!" -ForegroundColor Green
} else {
    Write-Host "Antigravity plugin already linked." -ForegroundColor Green
}

# 6. Link into Cursor Skills
$cursorSkillsDir = Join-Path $env:USERPROFILE ".cursor\skills"
if (Test-Path $cursorSkillsDir) {
    Write-Host "Linking VEAS into Cursor skills ($cursorSkillsDir)..." -ForegroundColor Yellow
    foreach ($skillDir in (Get-ChildItem -Path "skills" -Directory)) {
        $targetLink = Join-Path $cursorSkillsDir $skillDir.Name
        if (-not (Test-Path $targetLink)) {
            $targetPath = $skillDir.FullName
            cmd /c mklink /J "$targetLink" "$targetPath" | Out-Null
        }
    }
    Write-Host "Linked into Cursor skills successfully!" -ForegroundColor Green
}

# 7. Verify installation
Write-Host "Verifying VEAS CLI..." -ForegroundColor Yellow
& $venvPython -m veas.cli.main --help
Write-Host "=== VEAS successfully installed! Slash commands /veas and /veas-lite are active in Antigravity ===" -ForegroundColor Green
