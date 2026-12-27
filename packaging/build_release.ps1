# Build toàn bộ bản phát hành Windows (GonAI.exe + Bộ cài đặt GonAI_Setup_1.0.0.exe)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$PyInstaller = Join-Path $ProjectRoot ".venv\Scripts\pyinstaller.exe"

Write-Output "1. Tao bieu tuong gon_ai.ico..."
$env:PYTHONPATH = $ProjectRoot
& $Py -c "from gon_ai.ui.icons import generate_app_ico; generate_app_ico(r'$ProjectRoot\packaging\gon_ai.ico')"

Write-Output "2. Dong goi GonAI.exe bang PyInstaller..."
Push-Location $ProjectRoot
& $PyInstaller --noconfirm --clean "packaging\gon_ai.spec"
Pop-Location
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$ExePath = Join-Path $ProjectRoot "dist\GonAI\GonAI.exe"
if (-not (Test-Path $ExePath)) { throw "Khong tim thay $ExePath" }
Write-Output "Da tao thanh cong: $ExePath"

$IsccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($Iscc) {
    Write-Output "3. Bien dich bo cai dat Windows bang Inno Setup ($Iscc)..."
    & $Iscc (Join-Path $ProjectRoot "packaging\installer.iss")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Output "Da tao bo cai dat thanh cong tai: $ProjectRoot\dist\installer\GonAI_Setup_1.0.0.exe"
} else {
    Write-Output "Khong tim thay ISCC.exe (Inno Setup 6), chi giu ban GonAI.exe."
}
