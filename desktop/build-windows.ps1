# Prerequisites: Python 3.12 installed; pip install pywebview pyinstaller completed.
# Run on Windows. Output: dist/DriverSeat/DriverSeat.exe (onedir).
$ErrorActionPreference = "Stop"

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    python -m PyInstaller --noconfirm --windowed --name DriverSeat --add-data "desktop/ui.html;." --add-data "driverseat.py;." --paths "." desktop/app.py
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}
