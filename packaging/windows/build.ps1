$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $Root
try {
    uv sync --frozen --no-dev
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    uv run --frozen --no-dev --with pyinstaller pyinstaller --noconfirm --clean packaging/windows/document_formatter.spec
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    $IsccCandidates = @(
        $(if ($cmd) { $cmd.Source }),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $Iscc = $IsccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $Iscc) {
        throw "Inno Setup 6 (ISCC.exe) not found. Install Inno Setup 6 and rerun."
    }

    & $Iscc "packaging\windows\installer.iss"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "Installer built: $Root\Output\DocumentFormatter-Setup.exe"
} finally {
    Pop-Location
}
