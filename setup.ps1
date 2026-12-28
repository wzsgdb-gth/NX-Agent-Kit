param([string]$NX,[string]$PythonExe,[switch]$Lite,[switch]$SkipIndex,[switch]$Refresh)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
# Only use trusted local CPython installations, never the embedded NX interpreter.
$paths=@()
if($PythonExe){
    $paths+= (Get-Item -LiteralPath $PythonExe).FullName
}else{
    $paths+="$PSScriptRoot\.venv\Scripts\python.exe"
    $paths+=Get-Command python.exe,python3.exe -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
    if(Get-Command py.exe -ErrorAction SilentlyContinue){
        foreach($row in (py.exe -0p 2>$null)){
            if($row -match '([A-Za-z]:\\.*?python.exe)\s*$'){$paths+=$Matches[1]}
        }
    }
    $paths+=Get-Item "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe","$env:ProgramFiles\Python*\python.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
}
$choices=foreach($exe in ($paths|Select-Object -Unique)){
    if(!$exe -or $exe -match '\\(WindowsApps|NXBIN)\\' -or !(Test-Path -LiteralPath $exe -PathType Leaf)){continue}
    try{
        $v=& $exe -I -B -c "import sys,venv,struct;print(sys.version_info.minor if sys.implementation.name=='cpython' and sys.version_info.major==3 and struct.calcsize('P')==8 else 0)" 2>$null
        if($LASTEXITCODE -eq 0 -and [int]$v -ge 10){
            [pscustomobject]@{Path=$exe;Minor=[int]$v;Rank=$(if([int]$v -eq 12){0}else{[math]::Abs([int]$v-12)})}
        }
    }catch{continue}
}
$python=$null
$dependencyFailure=$false
foreach($choice in ($choices|Sort-Object Rank)){
    $dir="$PSScriptRoot\.local\venvs\py3$($choice.Minor)"
    $candidate="$dir\Scripts\python.exe"
    if(!(Test-Path $candidate)){
        & $choice.Path -I -m venv $dir
        if($LASTEXITCODE){continue}
    }
    & $candidate -I -c "import sys;sys.exit(sys.version_info[:2]!=(3,$($choice.Minor)))"
    if($LASTEXITCODE){continue}
    & $candidate -m pip install --timeout 60 --disable-pip-version-check -r requirements.txt
    if($LASTEXITCODE){$dependencyFailure=$true;continue}
    & $candidate -B -c "import mcp.server.mcpserver,pydantic"
    if($LASTEXITCODE){continue}
    $python=$candidate
    if($choice.Minor -ne 12){$Lite=$true;Write-Warning 'Using Lite API lookup. Full knowledge contract needs 3.12.'}
    break
}
if(!$python -and $dependencyFailure){throw 'Python found. Dependency installation failed. Check the pip error above, network, package index and Python compatibility. Retry setup.ps1.'}
if(!$python){throw 'No usable external x64 Python 3.10+ environment. Check pip and venv, or pass -PythonExe.'}
Write-Host "Selected $python"

$full=(Test-Path 'knowledge/integration.py') -and !$Lite
if(!$NX -and !$full){
 $paths=@($env:UGII_BASE_DIR)
 $paths+=Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue | Where-Object {$_.DisplayName -match 'NX' -and $_.Publisher -match 'Siemens'} | Select-Object -ExpandProperty InstallLocation -ErrorAction SilentlyContinue
 $paths+=Get-ChildItem 'C:\Program Files\Siemens\NX*','D:\Program Files\Siemens\NX*' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
 $found=@($paths|Where-Object {$_ -and (Test-Path -LiteralPath "$_\NXBIN\ugraf.exe")}|ForEach-Object {(Get-Item -LiteralPath $_).FullName.TrimEnd('\')}|Select-Object -Unique)
 if($found.Count -ne 1){$found;throw 'Choose installation with -NX <directory>'}
 $NX=$found[0]
}
if(!$full){
$NX=(Get-Item -LiteralPath $NX).FullName
$version=(Get-Item -LiteralPath "$NX\NXBIN\ugraf.exe").VersionInfo
$build="$($version.FileMajorPart).$($version.FileMinorPart).$($version.FileBuildPart).$($version.FilePrivatePart)"
}
$options=@()
if($Lite){$options+='--lite'}
if($SkipIndex){$options+='--skip-index'}
if($Refresh){$options+='--refresh'}
if($full){
 if(!$NX){$NX='__discover__'}
 $build='auto'
}
$previousEncoding = $env:PYTHONIOENCODING
try {
    $env:PYTHONIOENCODING = [Console]::OutputEncoding.WebName
    & $python -B configure.py $NX $build @options
} finally {
    $env:PYTHONIOENCODING = $previousEncoding
}
if($LASTEXITCODE){throw 'Configuration failed'}
