param(
    [string]$OutputName = "GameControl"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $projectRoot ".venv-build\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    py -3 -m venv (Join-Path $projectRoot ".venv-build")
    & $python -m pip install --upgrade pip pyinstaller
}

& $python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name $OutputName `
    (Join-Path $projectRoot "main.py")

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

Write-Host "Built:" (Join-Path $projectRoot ("dist\{0}.exe" -f $OutputName))
