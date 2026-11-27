# Video Editor Agent System (VEAS) - Windows Installer
param(
    [ValidateSet("all", "antigravity", "claude", "cursor", "codex", "windsurf", "copilot")]
    [string]$Target = "all",
    [string]$Workspace = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"

Write-Host "=== Installing Video Editor Agent System (VEAS) [Target: $Target] ===" -ForegroundColor Cyan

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

$currentDir = (Get-Item .).FullName

function Link-SkillsDirectory {
    param([string]$DestSkillsDir, [string]$Label)
    if (-not (Test-Path $DestSkillsDir)) {
        New-Item -ItemType Directory -Path $DestSkillsDir -Force | Out-Null
    }
    Write-Host "Linking VEAS skills into $Label ($DestSkillsDir)..." -ForegroundColor Yellow
    foreach ($skillDir in (Get-ChildItem -Path "skills" -Directory)) {
        $targetLink = Join-Path $DestSkillsDir $skillDir.Name
        if (-not (Test-Path $targetLink)) {
            cmd /c mklink /J "$targetLink" "$($skillDir.FullName)" | Out-Null
        }
    }
    Write-Host "Linked into $Label successfully!" -ForegroundColor Green
}

# 5. Antigravity
if ($Target -eq "all" -or $Target -eq "antigravity") {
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
}

# 6. Claude Code
if ($Target -eq "all" -or $Target -eq "claude") {
    $claudeSkillsDir = Join-Path $env:USERPROFILE ".claude\skills"
    Link-SkillsDirectory -DestSkillsDir $claudeSkillsDir -Label "Claude Code skills"
}

# 7. Cursor
if ($Target -eq "all" -or $Target -eq "cursor") {
    $cursorSkillsDir = Join-Path $env:USERPROFILE ".cursor\skills"
    Link-SkillsDirectory -DestSkillsDir $cursorSkillsDir -Label "Cursor skills"
    $cursorCmdsDir = Join-Path $env:USERPROFILE ".cursor\commands"
    if (-not (Test-Path $cursorCmdsDir)) {
        New-Item -ItemType Directory -Path $cursorCmdsDir -Force | Out-Null
    }
    foreach ($cmdFile in (Get-ChildItem -Path ".cursor\commands" -Filter "*.md" -ErrorAction SilentlyContinue)) {
        $destCmd = Join-Path $cursorCmdsDir $cmdFile.Name
        if ($Force -or -not (Test-Path $destCmd)) {
            Copy-Item -Path $cmdFile.FullName -Destination $destCmd -Force
        }
    }
}

# 8. Codex CLI
if ($Target -eq "all" -or $Target -eq "codex") {
    $codexSkillsDir = Join-Path $env:USERPROFILE ".codex\skills"
    Link-SkillsDirectory -DestSkillsDir $codexSkillsDir -Label "Codex skills"
}

# 9. Optional external workspace adapter installation
if ($Workspace -ne "") {
    if (-not (Test-Path $Workspace)) {
        New-Item -ItemType Directory -Path $Workspace -Force | Out-Null
    }
    $adapters = @("AGENTS.md", "CLAUDE.md", ".windsurfrules", ".clinerules")
    foreach ($adapter in $adapters) {
        $src = Join-Path $currentDir $adapter
        $dst = Join-Path $Workspace $adapter
        if ((Test-Path $src) -and ($Force -or -not (Test-Path $dst))) {
            Copy-Item -Path $src -Destination $dst -Force
        }
    }
    if ($Target -eq "all" -or $Target -eq "copilot") {
        $ghDir = Join-Path $Workspace ".github"
        if (-not (Test-Path $ghDir)) { New-Item -ItemType Directory -Path $ghDir -Force | Out-Null }
        $dstCopilot = Join-Path $ghDir "copilot-instructions.md"
        if ($Force -or -not (Test-Path $dstCopilot)) {
            Copy-Item -Path (Join-Path $currentDir ".github\copilot-instructions.md") -Destination $dstCopilot -Force
        }
    }
    if ($Target -eq "all" -or $Target -eq "cursor") {
        $curRulesDir = Join-Path $Workspace ".cursor\rules"
        if (-not (Test-Path $curRulesDir)) { New-Item -ItemType Directory -Path $curRulesDir -Force | Out-Null }
        $dstMdc = Join-Path $curRulesDir "veas.mdc"
        if ($Force -or -not (Test-Path $dstMdc)) {
            Copy-Item -Path (Join-Path $currentDir ".cursor\rules\veas.mdc") -Destination $dstMdc -Force
        }
    }
    Write-Host "Installed workspace adapters into $Workspace" -ForegroundColor Green
}

# 10. Verify installation
Write-Host "Verifying VEAS CLI..." -ForegroundColor Yellow
& $venvPython -m veas.cli.main --help
Write-Host "=== VEAS successfully installed! ===" -ForegroundColor Green
