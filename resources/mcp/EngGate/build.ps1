param(
    [Parameter(Mandatory=$true)][string]$BoostInclude
)
$ErrorActionPreference = "Stop"
$boost = (Resolve-Path -LiteralPath $BoostInclude).Path.Replace('\','/')
if (-not (Test-Path -LiteralPath "$boost/boost/json/src.hpp")) {
    throw "Expected boost/json/src.hpp inside BoostInclude"
}
Push-Location $PSScriptRoot
try {
    New-Item -ItemType Directory -Force -Path .build | Out-Null
    $common = @("-std=c++17", "-O2", "-DNDEBUG", "-DBOOST_ALL_NO_LIB",
        "-DBOOST_JSON_NO_LIB", "-I$boost", "-ffile-prefix-map=$boost=boost-headers")
    & g++.exe @common -c src/json.cpp -o .build/json.o
    if ($LASTEXITCODE -ne 0) { throw "Boost.JSON build failed" }
    # Recent MSYS2 Boost.JSON uses the compiled Boost.Charconv library.
    # Boost 1.82 also works from a headers-only tree, with no extra archive.
    $extra = @()
    $libDir = Join-Path (Split-Path $boost -Parent) "lib"
    if (Test-Path -LiteralPath $libDir) {
        $archive = Get-ChildItem -LiteralPath $libDir -Filter "libboost_charconv*.a" -File |
            Where-Object { $_.Name -notmatch '\.dll\.a$|-gd-' } |
            Sort-Object { $_.Name.Length } | Select-Object -First 1
        if ($archive) {
            # MSYS2 enables float128 conversions in the static archive.
            $extra += @($archive.FullName, "-lquadmath")
        }
    }
    & windres.exe -I src -i src/version.rc -o .build/version.o -O coff
    if ($LASTEXITCODE -ne 0) { throw "Version resource build failed" }
    & g++.exe @common -Wall -Wextra -static -s -municode -mconsole src/gate.cpp .build/json.o .build/version.o @extra -lbcrypt "-Wl,--no-insert-timestamp" -o .build/EngGate.exe
    if ($LASTEXITCODE -ne 0) { throw "EngGate build failed" }
    Get-Item .build/EngGate.exe | Select-Object FullName, Length
} finally {
    Pop-Location
}
