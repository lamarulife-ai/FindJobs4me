# Build standalone FindJobs4me Windows executable with PyInstaller:
#   pip install pyinstaller
#   .\build_exe.ps1              # Fast-starting folder build (dist\FindJobs4me\FindJobs4me.exe)
#   .\build_exe.ps1 -Zip         # Also create a ready-to-share ZIP archive in dist\
#   .\build_exe.ps1 -OneFile     # Build single-file executable (slower startup, 1 file)

param(
    [switch]$OneFile,
    [switch]$Zip,
    [switch]$SkipSmokeTest
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Prefer local .venv Python if present
$pyExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
Write-Host "Using Python: $pyExe"

& $pyExe -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not installed in '$pyExe'. Install it first: $pyExe -m pip install pyinstaller"
}

$appVersion = (& $pyExe -c "import job_pilot; print(job_pilot.__version__)").Trim()
Write-Host "Building FindJobs4me v$appVersion..."

Write-Host "Checking Visual C++ Redistributable (vcruntime140.dll)..."
$vcPath = Join-Path $env:SystemRoot "System32\vcruntime140.dll"
if (-not (Test-Path $vcPath)) {
    Write-Warning "vcruntime140.dll was not found in System32. End users need Microsoft Visual C++ Redistributable (x64) for libneedle.dll."
}

$needleDll = Get-ChildItem -Path (Join-Path $env:USERPROFILE ".cache\cactus-needle") -Filter "libneedle.dll" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $needleDll) {
    $needleDll = Get-ChildItem -Path (Join-Path $env:USERPROFILE ".cache") -Filter "libneedle.dll" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
}

$pyiArgs = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    "--name", "FindJobs4me"
)

if ($OneFile) {
    $pyiArgs += "--onefile"
} else {
    $pyiArgs += "--onedir"
}

if (Test-Path "assets\findjobs4me.ico") {
    $pyiArgs += @("--icon", "assets\findjobs4me.ico")
    $pyiArgs += @("--add-data", "assets;assets")
}

$pyiArgs += @(
    "--add-data", "config.toml;.",
    "--add-data", "HOW_TO_USE.html;."
)

if (Test-Path "sample_data\sample_resume_alex_rivera.pdf") {
    $pyiArgs += @("--add-data", "sample_data\sample_resume_alex_rivera.pdf;sample_data")
}

$pyiArgs += @(
    "--collect-all", "customtkinter",
    "--collect-all", "needle",
    "--collect-data", "reportlab",
    "--hidden-import", "PIL._tkinter_finder",
    "--hidden-import", "lxml.etree",
    "--hidden-import", "lxml.html",
    "--hidden-import", "pymupdf",
    "--hidden-import", "pypdf",
    "--hidden-import", "docx",
    "--hidden-import", "rapidfuzz",
    "--hidden-import", "pydantic",
    "--hidden-import", "httpx"
)

if ($needleDll) {
    Write-Host "Bundling cached Needle 2 runtime (offline ready): $($needleDll.FullName)"
    $pyiArgs += @("--add-binary", "$($needleDll.FullName);needle")
} else {
    Write-Warning "libneedle.dll not cached yet. Run main.py once before packaging to bundle offline AI weights (fallback parser still works without it)."
}

$pyiArgs += "main.py"

& $pyExe @pyiArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$builtExe = if ($OneFile) { "dist\FindJobs4me.exe" } else { "dist\FindJobs4me\FindJobs4me.exe" }
if (-not (Test-Path $builtExe)) {
    throw "Expected executable not found at $builtExe"
}

if (-not $SkipSmokeTest) {
    Write-Host "Running standalone smoke test ($builtExe --check)..."
    $env:FINDJOBS4ME_DATA_DIR = Join-Path $env:TEMP "findjobs4me_build_smoke"
    try {
        & $builtExe --check
        if ($LASTEXITCODE -ne 0) {
            throw "Standalone smoke test failed with exit code $LASTEXITCODE"
        }
    } finally {
        Remove-Item -Path $env:FINDJOBS4ME_DATA_DIR -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item Env:FINDJOBS4ME_DATA_DIR -ErrorAction SilentlyContinue
    }
}

Write-Host "Build complete: $builtExe"

if ($Zip -and (-not $OneFile)) {
    $zipPath = "dist\FindJobs4me-v$appVersion-win64.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
    Compress-Archive -Path "dist\FindJobs4me\*" -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "Created portable release archive: $zipPath"
}
