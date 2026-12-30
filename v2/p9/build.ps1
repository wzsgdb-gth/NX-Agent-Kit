param([string]$Root=$env:UGII_BASE_DIR,[Parameter(Mandatory=$true)][string]$OutDir,[switch]$PreviewOnly,[switch]$ShaftPreview)
$ErrorActionPreference="Stop"
if($ShaftPreview -and -not $PreviewOnly){throw "ShaftPreview requires PreviewOnly"}
$managed=Join-Path $Root 'NXBIN\managed'
$compiler="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$null=New-Item -ItemType Directory -Path $OutDir -Force
$flags=@()
$out=Join-Path $OutDir 'NxakTestWriter.dll'
if($ShaftPreview){
    $flags=@('/define:NXAK_PREVIEW,NXAK_SHAFT_PREVIEW')
    $out=Join-Path $OutDir 'NxakPreview079.dll'
} elseif($PreviewOnly){
    $flags=@('/define:NXAK_PREVIEW')
    $out=Join-Path $OutDir 'NxakPreview037.dll'
}
if(Test-Path -LiteralPath $out){throw "Choose a fresh build folder"}
& $compiler @flags /nologo /platform:x64 /target:library "/out:$out" /reference:System.Windows.Forms.dll "/reference:$managed\NXOpen.dll" "/reference:$managed\NXOpen.Utilities.dll" "/reference:$managed\NXOpen.UF.dll" "$PSScriptRoot\..\resident\Bridge.cs" "$PSScriptRoot\Writer.cs" "$PSScriptRoot\NxModel.cs" "$PSScriptRoot\Plugin.cs"
if($LASTEXITCODE){throw 'P9 compilation failed'}
Get-Item $out | Select-Object FullName,Length
