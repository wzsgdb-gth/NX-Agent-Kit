#requires -Version 5.1
[CmdletBinding()]
param([string[]]$Root = @(), [switch]$Json)

# Read only. Never run executables from discovered directories.
$ErrorActionPreference = 'Stop'
$paths = @{}
$running = @{}
$warnings = [System.Collections.Generic.List[string]]::new()
function Add-NxLocation([string]$Location, [string]$Origin) {
    if ([string]::IsNullOrWhiteSpace($Location)) { return }
    $Location = $Location.Trim().Trim('"')
    if ($Location -notmatch '^[a-zA-Z]:[\\/]') { $warnings.Add("nonlocal_or_relative_$Origin"); return }
    try {
        $base = [IO.Path]::GetFullPath($Location).TrimEnd('\')
        if ([IO.Path]::GetFileName($base) -in @('NXBIN','UGII')) {
            $base = [IO.Path]::GetDirectoryName($base)
        }
        $exe = $null
        foreach ($bin in 'NXBIN','UGII') {
            $candidate = [IO.Path]::Combine($base,$bin,'ugraf.exe')
            if ([IO.File]::Exists($candidate)) { $exe = $candidate; break }
        }
        if (!$exe) { $warnings.Add("missing_ugraf_$Origin"); return }
        if (!$paths.ContainsKey($base)) {
            $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($exe)
            $paths[$base] = [ordered]@{
                root=$base; executable=$exe; product_version=$version.ProductVersion
                file_version=$version.FileVersion
                runner_present=([IO.File]::Exists([IO.Path]::Combine($base,'NXBIN','run_journal.exe')) -or
                                [IO.File]::Exists([IO.Path]::Combine($base,'UGII','run_journal.exe')))
                sources=@(); running_count=0; execution_verified=$false
            }
        }
        if ($Origin -notin $paths[$base].sources) { $paths[$base].sources += $Origin }
    } catch { $warnings.Add("unreadable_$Origin") }
}

foreach ($r in $Root) { Add-NxLocation $r 'explicit' }
if (!$Root.Count) {
    Add-NxLocation $env:UGII_BASE_DIR 'environment'
    Add-NxLocation $env:UGII_ROOT_DIR 'environment'
    foreach ($hive in 'HKLM:\SOFTWARE\Siemens','HKLM:\SOFTWARE\WOW6432Node\Siemens','HKCU:\SOFTWARE\Siemens') {
        foreach ($key in (Get-ChildItem -LiteralPath $hive -ErrorAction SilentlyContinue)) {
            if ($key.PSChildName -notmatch '^(?:NX|Designcenter)[ _-]*[0-9]') { continue }
            foreach ($name in 'UGII_BASE_DIR','INSTALLDIR') {
                try { Add-NxLocation ($key.GetValue($name)) 'registry' }
                catch { $warnings.Add('registry_unreadable') }
            }
        }
    }
    foreach ($folder in (@($env:ProgramFiles,$env:ProgramW6432) | Sort-Object -Unique)) {
        if (!$folder) { continue }
        foreach ($item in (Get-ChildItem -LiteralPath "$folder\Siemens" -Directory -ErrorAction SilentlyContinue)) {
            if ($item.Name -notmatch '^(?:NX|Designcenter[ _-]*[0-9])') { continue }
            Add-NxLocation $item.FullName 'standard'
        }
    }
}
$processes = @(Get-Process -Name ugraf -ErrorAction SilentlyContinue)
foreach ($proc in $processes) {
    try {
        $path = $proc.Path
        if (!$path) { throw 'unknown' }
        if (!$Root.Count) { Add-NxLocation ([IO.Path]::GetDirectoryName($path)) 'process' }
        $running[$path] = 1 + [int]$running[$path]
    } catch { $warnings.Add('process_path_unavailable') }
}
$rows = @($paths.Keys | Sort-Object | ForEach-Object {
    $row = $paths[$_]
    $row.running_count = [int]$running[$row.executable]
    $row
})
$matchesRunning = @($rows | Where-Object { $_.running_count -eq 1 })
$pick = $null
if (!$rows.Count) { $next = 'provide_install_root' }
elseif ($processes.Count -gt 1) { $next = 'select_session' }
elseif ($processes.Count -eq 1 -and $matchesRunning.Count -ne 1) { $next = 'resolve_session_mismatch' }
elseif ($processes.Count -eq 1) { $pick = $matchesRunning[0]; $next = 'verify_bridge_read_only' }
elseif ($rows.Count -eq 1) { $pick = $rows[0]; $next = 'await_matching_session' }
else { $next = 'select_installation' }
$result = [ordered]@{
    schema=1; preview='01.1'; next_action=$next; suggested_root=$pick.root
    running_count=$processes.Count; installations=$rows; warnings=@($warnings | Sort-Object -Unique)
    write_allowed=$false; bridge_verified=$false
}
if ($Json) { $result | ConvertTo-Json -Depth 6 -Compress }
else {
    Write-Output 'NXAK 01.1 | NX 多版本识别（只读）'
    foreach ($row in $rows) {
        Write-Output ("{0}  版本 {1}  运行实例 {2}  后台执行器 {3}" -f $row.root,$row.product_version,$row.running_count,$row.runner_present)
    }
    $messages = @{
        provide_install_root='未找到主程序，请指定安装目录'
        select_session='多个 NX 进程，请先确认目标会话'
        resolve_session_mismatch='运行中的 NX 与候选不匹配，请核对路径'
        verify_bridge_read_only='已找到运行中的 NX，下一步只读核对桥连接'
        await_matching_session='找到一套安装，等待匹配的 NX 会话'
        select_installation='发现多个版本，请选择目标安装'
    }
    Write-Output $messages[$next]
    if ($pick) { Write-Output ("建议目录  " + $pick.root) }
    Write-Output '尚未核实桥、接口或许可，未修改配置。'
}
