param(
    [string]$NX,
    [string]$PythonExe,
    [string]$PipIndexUrl,
    [switch]$Lite,
    [switch]$SkipIndex,
    [switch]$Refresh
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# Only use trusted local CPython installations, never the embedded NX interpreter.
$paths = @()
if ($PythonExe) {
    $paths += (Get-Item -LiteralPath $PythonExe).FullName
} else {
    $paths += "$PSScriptRoot\.venv\Scripts\python.exe"
    $paths += Get-Command python.exe, python3.exe -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        foreach ($row in (py.exe -0p 2>$null)) {
            if ($row -match '([A-Za-z]:\\.*?python.exe)\s*$') { $paths += $Matches[1] }
        }
    }
    $paths += Get-Item "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe", "$env:ProgramFiles\Python*\python.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
}

$choices = @(foreach ($exe in ($paths | Select-Object -Unique)) {
    if (!$exe -or $exe -match '\\(WindowsApps|NXBIN)\\' -or !(Test-Path -LiteralPath $exe -PathType Leaf)) { continue }
    try {
        $v = & $exe -I -B -c "import sys,venv,struct;print(sys.version_info.minor if sys.implementation.name=='cpython' and sys.version_info.major==3 and struct.calcsize('P')==8 else 0)" 2>$null
        if ($LASTEXITCODE -eq 0 -and [int]$v -ge 10) {
            [pscustomobject]@{
                Path  = $exe
                Minor = [int]$v
                Rank  = $(if ([int]$v -eq 12) { 0 } else { [math]::Abs([int]$v - 12) })
            }
        }
    } catch { continue }
})

if ($choices.Count -eq 0) {
    throw 'No external 64-bit CPython 3.10+ found. Install Python 3.12 (x64) or pass -PythonExe "C:\Path\to\python.exe".'
}

$python = $null
$pipFailed = $false
$fallbackMirror = 'https://pypi.tuna.tsinghua.edu.cn/simple'

foreach ($choice in ($choices | Sort-Object Rank)) {
    $dir = "$PSScriptRoot\.local\venvs\py3$($choice.Minor)"
    $candidate = "$dir\Scripts\python.exe"
    if (!(Test-Path $candidate)) {
        Write-Host "Creating virtual environment: $dir"
        & $choice.Path -I -m venv $dir
        if ($LASTEXITCODE) { continue }
    }
    & $candidate -I -c "import sys;sys.exit(sys.version_info[:2]!=(3,$($choice.Minor)))"
    if ($LASTEXITCODE) { continue }

    $pipArgs = @('-m', 'pip', 'install', '-r', 'requirements.txt')
    if ($PipIndexUrl) {
        $pipArgs += @('-i', $PipIndexUrl)
    }
    & $candidate @pipArgs
    if ($LASTEXITCODE -ne 0 -and !$PipIndexUrl) {
        Write-Warning "Default PyPI install failed. Retrying with China mirror ($fallbackMirror)..."
        & $candidate -m pip install -r requirements.txt -i $fallbackMirror
    }
    if ($LASTEXITCODE -ne 0) {
        $pipFailed = $true
        continue
    }

    & $candidate -B -c "import mcp.server.mcpserver,pydantic"
    if ($LASTEXITCODE) { continue }

    $python = $candidate
    if ($choice.Minor -ne 12) {
        $Lite = $true
        Write-Warning 'Using Lite API lookup. Full knowledge contract needs Python 3.12.'
    }
    break
}

if (!$python) {
    if ($pipFailed) {
        throw 'Found Python 3.10+, but pip failed to install requirements.txt. Check network/proxy or pass -PipIndexUrl "https://pypi.tuna.tsinghua.edu.cn/simple".'
    }
    throw 'No usable external x64 Python 3.10+ environment. Check venv/dependencies, or pass -PythonExe.'
}
Write-Host "Selected $python"

$full = (Test-Path 'knowledge/integration.py') -and !$Lite
if (!$NX -and !$full) {
    $nxPaths = @($env:UGII_BASE_DIR)
    $nxPaths += Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -match 'NX' -and $_.Publisher -match 'Siemens' } |
        Select-Object -ExpandProperty InstallLocation -ErrorAction SilentlyContinue

    $drives = Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Root
    foreach ($drive in $drives) {
        foreach ($pattern in @("${drive}Program Files\Siemens\NX*", "${drive}Siemens\NX*")) {
            $nxPaths += Get-ChildItem $pattern -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
        }
    }

    $found = @($nxPaths | Where-Object { $_ -and (Test-Path -LiteralPath "$_\NXBIN\ugraf.exe") } |
        ForEach-Object { (Get-Item -LiteralPath $_).FullName.TrimEnd('\') } |
        Select-Object -Unique)

    if ($found.Count -eq 0) {
        throw 'No Siemens NX installation found automatically. Pass your NX folder explicitly: .\setup.ps1 -NX "D:\Program Files\Siemens\NX1872"'
    }
    if ($found.Count -gt 1) {
        Write-Host 'Detected multiple Siemens NX installations:' -ForegroundColor Yellow
        for ($i = 0; $i -lt $found.Count; $i++) {
            Write-Host ("  [{0}] {1}" -f ($i + 1), $found[$i])
        }
        Write-Host 'Re-run with one installation path, for example:' -ForegroundColor Cyan
        Write-Host ("  .\setup.ps1 -NX `"{0}`"" -f $found[0])
        throw 'Multiple NX installations detected. Choose one with -NX "<directory>".'
    }
    $NX = $found[0]
}

if (!$full) {
    $NX = (Get-Item -LiteralPath $NX).FullName
    $version = (Get-Item -LiteralPath "$NX\NXBIN\ugraf.exe").VersionInfo
    $build = "$($version.FileMajorPart).$($version.FileMinorPart).$($version.FileBuildPart).$($version.FilePrivatePart)"
}

$options = @()
if ($Lite) { $options += '--lite' }
if ($SkipIndex) { $options += '--skip-index' }
if ($Refresh) { $options += '--refresh' }
if ($full) {
    if (!$NX) { $NX = '__discover__' }
    $build = 'auto'
}

& $python -B configure.py $NX $build @options
if ($LASTEXITCODE) { throw 'Configuration failed' }
Write-Host 'Setup complete. Run .\doctor.ps1 to verify your environment and generated MCP config.' -ForegroundColor Green
