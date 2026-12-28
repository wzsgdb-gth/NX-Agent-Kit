function Test-NxPythonInstaller([string]$File) {
    $expected='67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb'
    if((Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ne $expected){
        throw '[E102] 安装包校验失败，已停止。请检查网络并重新下载。'
    }
    $signature=Get-AuthenticodeSignature -LiteralPath $File
    if($signature.Status -ne 'Valid' -or $signature.SignerCertificate.GetNameInfo('SimpleName',$false) -ne 'Python Software Foundation'){
        throw '[E102] Python 发布者签名无效，已停止。请检查系统时间和证书。'
    }
}

function Install-NxPythonFromWeb {
    $url='https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
    $file=Join-Path ([IO.Path]::GetTempPath()) ("nxkit-"+[guid]::NewGuid()+'.exe')
    $prevProgress=$ProgressPreference
    try {
        Write-Host '正在从 python.org 下载 64 位 Python 3.12.10。'
        try {
            $ProgressPreference='SilentlyContinue'
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file -TimeoutSec 900 -MaximumRedirection 0
        } catch { throw '[E101] 无法从 Python 官网下载。请检查网络或代理，稍后重试。' }
        finally { $ProgressPreference=$prevProgress }
        Test-NxPythonInstaller $file
        $proc=Start-Process -FilePath $file -ArgumentList '/passive InstallAllUsers=0 Include_launcher=0 Include_pip=1 Include_test=0 PrependPath=0 AssociateFiles=0 /norestart' -PassThru -Wait
        if($proc.ExitCode -ne 0){throw "[E103] Python 安装程序返回 $($proc.ExitCode)。请检查安装权限和重启提示。"}
    } finally {
        $ProgressPreference=$prevProgress
        if(Test-Path -LiteralPath $file){Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue}
    }
}
