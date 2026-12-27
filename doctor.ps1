param([string]$ConfigDir)
$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot

function Write-Check {
    param([string]$Status, [string]$Label, [string]$Detail)
    $color = switch ($Status) {
        'OK'   { 'Green' }
        'WARN' { 'Yellow' }
        'FAIL' { 'Red' }
        default { 'White' }
    }
    Write-Host ("[{0,-4}] {1}: {2}" -f $Status, $Label, $Detail) -ForegroundColor $color
}

Write-Host '=== NX-Agent-Kit Environment Self-Check ===' -ForegroundColor Cyan

# 1. Locate generated .local/nx-* directory
if (!$ConfigDir) {
    $candidates = @(Get-ChildItem "$PSScriptRoot\.local" -Directory -Filter 'nx-*' -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending)
    if ($candidates.Count -eq 0) {
        Write-Check 'FAIL' 'Generated Config' 'No .local\nx-* directory found. Run .\setup.ps1 first.'
        exit 1
    }
    $ConfigDir = $candidates[0].FullName
} else {
    $ConfigDir = (Get-Item -LiteralPath $ConfigDir).FullName
}
Write-Check 'OK' 'Config Directory' $ConfigDir

# 2. Parse cursor.json (shared schema with claude.json)
$jsonPath = Join-Path $ConfigDir 'cursor.json'
if (!(Test-Path -LiteralPath $jsonPath)) {
    Write-Check 'FAIL' 'MCP Config' "Missing $jsonPath. Re-run .\setup.ps1."
    exit 1
}
$cfg = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
$python = $cfg.mcpServers.nx_runtime.command
$envObj = $cfg.mcpServers.nx_runtime.env

# 3. Check Python & dependencies
if ($python -and (Test-Path -LiteralPath $python)) {
    $pyVer = & $python -I -c "import sys; print('.'.join(map(str, sys.version_info[:3])))" 2>$null
    Write-Check 'OK' 'Python Runtime' "$python (v$pyVer)"
    & $python -B -c "import mcp.server.mcpserver, pydantic" 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-Check 'OK' 'MCP Dependencies' 'mcp + pydantic import succeeded'
    } else {
        Write-Check 'FAIL' 'MCP Dependencies' 'Failed to import mcp or pydantic. Re-run .\setup.ps1.'
    }
} else {
    Write-Check 'FAIL' 'Python Runtime' "Not found: $python"
    exit 1
}

# 4. Inject generated env vars into current session & check NX paths
$envObj.psobject.Properties | ForEach-Object { Set-Item "Env:$($_.Name)" $_.Value }
$nxRoot = $env:UGII_BASE_DIR
if ($nxRoot -and (Test-Path -LiteralPath "$nxRoot\NXBIN\ugraf.exe")) {
    Write-Check 'OK' 'Siemens NX' $nxRoot
} else {
    Write-Check 'FAIL' 'Siemens NX' "ugraf.exe not found under $nxRoot"
}

$runner = Join-Path $nxRoot 'NXBIN\run_journal.exe'
if (Test-Path -LiteralPath $runner) {
    Write-Check 'OK' 'Background Runner' $runner
} else {
    Write-Check 'WARN' 'Background Runner' 'NXBIN\run_journal.exe not found (background journal tasks unavailable)'
}

$xmlFiles = @(Get-ChildItem "$nxRoot\NXBIN\Managed\NXOpen*.xml" -ErrorAction SilentlyContinue)
if ($xmlFiles.Count -gt 0) {
    Write-Check 'OK' 'NXOpen XML Docs' ("Found {0} XML file(s) for local API search" -f $xmlFiles.Count)
} else {
    Write-Check 'WARN' 'NXOpen XML Docs' 'No NXBIN\Managed\NXOpen*.xml found (API search coverage will be limited)'
}

# 5. Run agent.py doctor & status
Write-Host ''
Write-Host '--- agent.py status ---' -ForegroundColor Cyan
& $python -B agent.py status
Write-Host ''
Write-Host '--- agent.py doctor ---' -ForegroundColor Cyan
& $python -B agent.py doctor
