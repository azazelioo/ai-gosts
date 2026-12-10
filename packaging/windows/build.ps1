$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $Root
try {
    uv sync --frozen --no-dev
    uv run --with pyinstaller pyinstaller --noconfirm --clean packaging/windows/document_formatter.spec

    $IsccCandidates = @(
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Iscc) {
        throw "Inno Setup 6 (ISCC.exe) not found. Install Inno Setup 6 and rerun."
    }

    & $Iscc "packaging\windows\installer.iss"
    Write-Host "Installer built: $Root\Output\DocumentFormatter-Setup.exe"
} finally {
    Pop-Location
}
