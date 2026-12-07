<#
.SYNOPSIS
    One-step setup of the CATIA/DELMIA V5 MCP server for Claude Code (Windows).

.DESCRIPTION
    1. Installs this package (and pywin32, mcp) into the chosen Python.
    2. Detects DELMIA V5 (falls back to CATIA V5) from the COM registry.
    3. Registers the "catia-v5" MCP server in Claude Code (user scope, all projects).
    4. Creates a DELMIA workspace folder with a CLAUDE.md that tells Claude
       how to model equipment and build layouts.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install_delmia.ps1

.EXAMPLE
    .\install_delmia.ps1 -Workspace "D:\Proiecte\DELMIA" -Python "C:\Python311\python.exe"
#>
param(
    [string]$Workspace = (Join-Path ([Environment]::GetFolderPath("Desktop")) "DELMIA_Automatizare"),
    [string]$Python = "python",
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
$ClaudeMd = Join-Path $Workspace "CLAUDE.md"
if ((Test-Path $ClaudeMd) -and -not $OverwriteClaudeMd) {
    Write-Host "CLAUDE.md already exists, kept as is (use -OverwriteClaudeMd to replace it)."
} else {
    $template = [IO.File]::ReadAllText((Join-Path $ServerDir "templates\delmia-workspace\CLAUDE.md"), [Text.Encoding]::UTF8)
    $content = $template.Replace("{{SERVER_DIR}}", $ServerDir).Replace("{{STARTUP_DIR}}", $StartupDir.Replace("\", "\\")).Replace("{{WORKSPACE}}", $Workspace.Replace("\", "\\"))
    [IO.File]::WriteAllText($ClaudeMd, $content, (New-Object Text.UTF8Encoding $false))
    Write-Host "Wrote $ClaudeMd"
}

# --- 4. Register in Claude Code ----------------------------------------------
Write-Step "Registering the 'catia-v5' MCP server in Claude Code"
$Library = Join-Path $Workspace "biblioteca"
$claude = Get-Command claude -ErrorAction SilentlyContinue
if ($claude) {
    & claude mcp remove catia-v5 -s user 2>$null | Out-Null
    & claude mcp add --scope user catia-v5 -e "CATIA_MCP_PROGID=$ProgId" -e "DELMIA_USER_LIBRARY=$Library" '--' "$PyExe" -m catia_mcp
    if ($LASTEXITCODE -ne 0) { throw "claude mcp add failed." }
} else {
    # No CLI (e.g. only the Claude desktop app): write the user config directly.
    $cfg = Join-Path $env:USERPROFILE ".claude.json"
    $py = @"
import json, os, sys
path, exe, progid, lib = sys.argv[1:5]
data = {}
if os.path.exists(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
data.setdefault("mcpServers", {})["catia-v5"] = {
    "type": "stdio", "command": exe, "args": ["-m", "catia_mcp"],
    "env": {"CATIA_MCP_PROGID": progid, "DELMIA_USER_LIBRARY": lib},
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=2)
print("Updated", path)
"@
    & $PyExe -c $py $cfg $PyExe $ProgId $Library
    if ($LASTEXITCODE -ne 0) { throw "Could not update $cfg." }
}

# --- Done ----------------------------------------------------------------------
Write-Step "Done"
Write-Host @"
Next steps:
  1. Open DELMIA V5 (optional: the first tool call can start it, ~30 s).
  2. Start a NEW Claude Code session in: $Workspace
  3. Ask, for example:
       Foloseste MCP-ul catia-v5 si CLAUDE.md. Fa layout-ul unei celule cu un
       robot KUKA KR10, o masa de lucru si un conveior de intrare.
"@
