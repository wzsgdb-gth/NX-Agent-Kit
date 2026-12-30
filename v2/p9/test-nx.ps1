param([Parameter(Mandatory=$true)][string]$OutDir)
$ErrorActionPreference='Stop'
$null=New-Item -ItemType Directory -Path $OutDir -ErrorAction Stop
$python=(Resolve-Path "$PSScriptRoot\..\.venv\Scripts\python.exe").Path
& "$PSScriptRoot\build.ps1" -OutDir $OutDir
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 "/out:$OutDir\TestHost.exe" "/r:$OutDir\NxakTestWriter.dll" "$PSScriptRoot\TestHost.cs"
if($LASTEXITCODE){throw 'Test host compile failed'}
$savedPath=$env:Path
$savedHome=$env:USERPROFILE
Push-Location
try {
$env:Path="$env:UGII_BASE_DIR\NXBIN;$env:UGII_BASE_DIR\NXBIN\managed;$env:Path"
$hostProcess=Start-Process -FilePath "$OutDir\TestHost.exe" -WorkingDirectory $OutDir -WindowStyle Hidden -RedirectStandardError "$OutDir\nx.err" -RedirectStandardOutput "$OutDir\nx.log" -PassThru
for($i=0;$i -lt 150 -and !(Test-Path "$OutDir\profile.txt");$i++){
    if($hostProcess.HasExited){throw 'NX host failed'}
    Start-Sleep -Milliseconds 200
}
$profile=Get-Content "$OutDir\profile.txt" -Raw
$env:USERPROFILE=$OutDir
Set-Location "$PSScriptRoot\.."
& $python -m p9.acceptance $profile
if($LASTEXITCODE){throw 'Acceptance interrupted; review logs before any new run'}
if(!$hostProcess.WaitForExit(10000) -or $hostProcess.ExitCode){throw 'Host exit failed'}
Get-Content "$OutDir\nx.log"
} finally {
    $env:Path=$savedPath
    $env:USERPROFILE=$savedHome
    Pop-Location
}
