param([switch]$CheckOnly,[switch]$Quiet,[string]$NX,[string]$PythonExe)
$ErrorActionPreference='Stop'
try {
    $params=@{}
    if($NX){$params.NX=$NX}
    if($PythonExe){$params.PythonExe=$PythonExe}
    Write-Host '[1/3] 检查本机 Python 和 UG，暂不联网。'
    $setup=Join-Path $PSScriptRoot 'setup.ps1'
    try { & $setup @params -CheckOnly }
    catch {
        if($Quiet -or $_.Exception.Message -notlike 'Choose installation*'){throw}
        $params.NX=(Read-Host '请粘贴 UG 安装目录，目录内应包含 NXBIN').Trim('"')
        & $setup @params -CheckOnly
    }
    if($CheckOnly){exit 0}
    Write-Host '[2/3] 复用本机 Python，缺失时通过 WinGet 安装。仅下载预编译依赖。'
    $env:PIP_ONLY_BINARY=':all:'
    $configDir=$null
    & $setup @params -InstallPython | ForEach-Object {
        $configDir=$_
        Write-Host $_
    }
    $file=Join-Path $configDir 'workbuddy.json'
    $config=Get-Content -Raw -Encoding UTF8 -LiteralPath $file | ConvertFrom-Json
    Write-Host '[3/3] 启动并检查两个 MCP 服务。'
    & $config.mcpServers.nx_runtime.command "$PSScriptRoot\tests\check_services.py" $file
    if($LASTEXITCODE){throw '服务自检失败，请查看上方的错误信息。'}
    Write-Host "环境已就绪。请将 $file 中的两个服务添加到 WorkBuddy。" -ForegroundColor Green
    Write-Host '尚未连接当前 UG 窗口。请按使用说明加载实时桥。'
    if(!$Quiet){Start-Process explorer.exe -ArgumentList ('/select,"'+$file+'"')}
} catch {
    Write-Host "未完成安装。$($_.Exception.Message)" -ForegroundColor Red
    Write-Host '请参阅 00-使用说明.txt。'
    exit 1
}
