<#
.SYNOPSIS
    One-step setup of the CATIA/DELMIA V5 MCP server for AI agents (Windows).

.DESCRIPTION
    1. Installs this package (and pywin32, mcp) into the chosen Python.
    2. Detects DELMIA V5 (falls back to CATIA V5) from the COM registry.
    3. Creates a DELMIA workspace folder with agent instructions
       (CLAUDE.md, AGENTS.md, GEMINI.md) for modeling and layouts.
    4. Registers the "catia-v5" MCP server in every AI agent it detects:
       Claude Code, Claude Desktop, Cursor, VS Code (Copilot), Cline, Windsurf,
       Gemini CLI, Google Antigravity, OpenAI Codex. Config files are backed
       up to <file>.bak first.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install_delmia.ps1

.EXAMPLE
    .\install_delmia.ps1 -Workspace "D:\Proiecte\DELMIA" -Python "C:\Python311\python.exe"

.EXAMPLE
    .\install_delmia.ps1 -Clients cursor,codex     # only these agents
    .\install_delmia.ps1 -Clients all              # every supported agent, even if not detected
#>
param(
    [string]$Workspace = (Join-Path ([Environment]::GetFolderPath("Desktop")) "DELMIA_Automatizare"),
    [string]$Python = "python",
    [string[]]$Clients = @("auto"),
    [ValidateSet("auto", "full", "layout")][string]$Toolset = "auto",
    [switch]$OverwriteClaudeMd
)

$ErrorActionPreference = "Stop"
$ServerDir = $PSScriptRoot

function Write-Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }

# --- 1. Python ---------------------------------------------------------------
Write-Step "Checking Python"
$PyExe = & $Python -c "import sys; print(sys.executable)"
if (-not $PyExe) { throw "Python not found. Install Python 3.10+ from https://www.python.org/downloads/ and retry." }
$PyOk = & $PyExe -c "import sys; print(int(sys.version_info >= (3, 10)))"
if ($PyOk -ne "1") { throw "Python 3.10+ is required (found: $(& $PyExe --version))." }
Write-Host "Using $PyExe ($(& $PyExe --version))"

Write-Step "Installing the MCP server package"
& $PyExe -m pip install --disable-pip-version-check -q -e "$ServerDir"
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

# --- 2. Detect DELMIA / CATIA --------------------------------------------------
Write-Step "Detecting DELMIA / CATIA V5"
function Get-ComServerExe($progId) {
    try {
        $clsid = (Get-ItemProperty "Registry::HKEY_CLASSES_ROOT\$progId\CLSID" -ErrorAction Stop).'(default)'
        $cmd = (Get-ItemProperty "Registry::HKEY_CLASSES_ROOT\CLSID\$clsid\LocalServer32" -ErrorAction Stop).'(default)'
        if ($cmd -match '^"([^"]+)"') { return $Matches[1] }
        return ($cmd -split ' ')[0]
    } catch { return $null }
}
$ProgId = "DELMIA.Application"
$Exe = Get-ComServerExe $ProgId
if (-not $Exe) {
    $ProgId = "CATIA.Application"
    $Exe = Get-ComServerExe $ProgId
}
if (-not $Exe) {
    Write-Warning "Neither DELMIA nor CATIA V5 is registered for COM automation on this machine."
    Write-Warning "The server is installed, but it can only work once DELMIA/CATIA V5 is installed."
    $ProgId = "DELMIA.Application"
    $StartupDir = "<DELMIA install>\win_b64\startup"
} else {
    $StartupDir = [IO.Path]::GetFullPath((Join-Path (Split-Path $Exe) "..\..\startup"))
    Write-Host "Found $ProgId -> $Exe"
}

# --- 3. Workspace --------------------------------------------------------------
Write-Step "Creating workspace $Workspace"
foreach ($sub in "biblioteca\echipamente", "layouts", "screenshots", "specificatii") {
    New-Item -ItemType Directory -Force (Join-Path $Workspace $sub) | Out-Null
}
$template = [IO.File]::ReadAllText((Join-Path $ServerDir "templates\delmia-workspace\AGENTS.md"), [Text.Encoding]::UTF8)
$content = $template.Replace("{{SERVER_DIR}}", $ServerDir).Replace("{{STARTUP_DIR}}", $StartupDir.Replace("\", "\\")).Replace("{{WORKSPACE}}", $Workspace.Replace("\", "\\"))
foreach ($name in "CLAUDE.md", "AGENTS.md", "GEMINI.md") {
    $target = Join-Path $Workspace $name
    if ((Test-Path $target) -and -not $OverwriteClaudeMd) {
        Write-Host "$name already exists, kept as is (use -OverwriteClaudeMd to replace it)."
    } else {
        [IO.File]::WriteAllText($target, $content, (New-Object Text.UTF8Encoding $false))
        Write-Host "Wrote $target"
    }
}

# --- 4. Register in the AI agents -------------------------------------------------
$Library = Join-Path $Workspace "biblioteca"
$ClientList = ($Clients -join ",")
$Skip = ""
$claude = Get-Command claude -ErrorAction SilentlyContinue
if ($claude -and ($ClientList -match "^(auto|all)$|claude-code")) {
    Write-Step "Registering the 'catia-v5' MCP server in Claude Code (CLI)"
    & claude mcp remove catia-v5 -s user 2>$null | Out-Null
    $envArgs = @("-e", "CATIA_MCP_PROGID=$ProgId", "-e", "DELMIA_USER_LIBRARY=$Library")
    if ($Toolset -eq "layout") { $envArgs += @("-e", "CATIA_MCP_TOOLSET=layout") }
    & claude mcp add --scope user catia-v5 @envArgs '--' "$PyExe" -m catia_mcp
    if ($LASTEXITCODE -ne 0) { throw "claude mcp add failed." }
    $Skip = "claude-code"
}

Write-Step "Registering the 'catia-v5' MCP server in the AI agents ($ClientList)"
& $PyExe (Join-Path $ServerDir "scripts\register_mcp_clients.py") "--clients=$ClientList" "--skip=$Skip" "--exe=$PyExe" "--progid=$ProgId" "--library=$Library" "--toolset=$Toolset"
if ($LASTEXITCODE -ne 0) { Write-Warning "Some agents could not be configured (see [fail] lines above)." }

# --- Done ----------------------------------------------------------------------
Write-Step "Done"
Write-Host @"
Next steps:
  1. Open DELMIA V5 (optional: the first tool call can start it, ~30 s).
  2. Restart your AI agent completely (quit and reopen) so it loads 'catia-v5'.
  3. Open the workspace folder in the agent: $Workspace
     (chat apps such as Claude Desktop: paste AGENTS.md at the start of the chat)
  4. Ask, for example:
       Foloseste MCP-ul catia-v5 si instructiunile din AGENTS.md. Fa layout-ul
       unei celule cu un robot KUKA KR10, o masa de lucru si un conveior.
"@
