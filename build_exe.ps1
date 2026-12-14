# Build standalone FindJobs4me Windows executable with PyInstaller:
#   pip install pyinstaller
#   .\build_exe.ps1

$ErrorActionPreference = "Stop"

Write-Host "Checking Visual C++ Redistributable (vcruntime140.dll)..."
$vcPath = Join-Path $env:SystemRoot "System32\vcruntime140.dll"
if (-not (Test-Path $vcPath)) {
    Write-Warning "vcruntime140.dll was not found in System32. End users need Microsoft Visual C++ Redistributable (x64) for libneedle.dll."
}

$needleDll = Get-ChildItem -Path (Join-Path $env:USERPROFILE ".cache") -Filter "libneedle.dll" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
$addBin = @()
if ($needleDll) {
    Write-Host "Bundling cached Needle 2 runtime: $($needleDll.FullName)"
    $addBin = @("--add-binary", "$($needleDll.FullName);needle")
} else {
    Write-Warning "libneedle.dll not cached yet. Run main.py once before packaging to bundle offline weights."
}

pyinstaller `
    --noconfirm `
    --onedir `
    --windowed `
    --name "FindJobs4me" `
    --add-data "config.toml;." `
    --collect-all customtkinter `
    --collect-all needle `
    @addBin `
    main.py

Write-Host "Build complete: dist\FindJobs4me\FindJobs4me.exe"
