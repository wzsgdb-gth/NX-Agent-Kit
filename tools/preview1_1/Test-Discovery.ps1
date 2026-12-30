#requires -Version 5.1
$ErrorActionPreference = 'Stop'
$testDir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N'))
$a = Join-Path $testDir 'NX 旧版'
$b = Join-Path $testDir 'NX 新版'
$ea = Join-Path $a 'UGII\ugraf.exe'
$eb = Join-Path $b 'NXBIN\ugraf.exe'
$fixtureProcesses = @()
function Get-Process { param($Name,$ErrorAction) $fixtureProcesses }
function Assert-Choice($Dirs, $Expected, $Pick, $Count) {
    $r = & "$PSScriptRoot\Discover-NX.ps1" -Root $Dirs -Json | ConvertFrom-Json
    if ($r.next_action -ne $Expected -or $r.suggested_root -ne $Pick -or
        $r.installations.Count -ne $Count -or $r.write_allowed -or $r.bridge_verified) {
        throw ($r | ConvertTo-Json -Depth 6)
    }
    Write-Output "PASS $Expected"
}
try {
    foreach ($file in $ea,$eb) {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file))
        [IO.File]::WriteAllBytes($file,[byte[]]@())
    }
    Assert-Choice @($testDir) 'provide_install_root' $null 0
    Assert-Choice @($a,"$a\UGII") 'await_matching_session' $a 1
    Assert-Choice @($a,$b) 'select_installation' $null 2
    $fixtureProcesses = @([pscustomobject]@{Path=$ea})
    Assert-Choice @($a,$b) 'verify_bridge_read_only' $a 2
    Assert-Choice @($b) 'resolve_session_mismatch' $null 1
    $fixtureProcesses += [pscustomobject]@{Path=$eb}
    Assert-Choice @($a,$b) 'select_session' $null 2
    $fixtureProcesses = @([pscustomobject]@{Path=$ea},[pscustomobject]@{Path=$ea})
    Assert-Choice @($a) 'select_session' $null 1
} finally {
    foreach ($file in $ea,$eb) { [IO.File]::Delete($file) }
    foreach ($folder in "$a\UGII","$b\NXBIN",$a,$b,$testDir) {
        if ([IO.Directory]::Exists($folder)) { [IO.Directory]::Delete($folder) }
    }
}
