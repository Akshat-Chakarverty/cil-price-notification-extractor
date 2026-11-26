
$ErrorActionPreference = "Stop"

if (-not (Test-Path ".\tesseract\tesseract.exe")) {
    Write-Error "Copy Tesseract to .\tesseract first."
    exit 1
}

pyinstaller --noconfirm --clean --onedir --windowed --name CILExtractor `
  --workpath ".pyi\work" `
  --distpath ".pyi\dist" `
  --collect-all streamlit --copy-metadata streamlit `
  --collect-all duckdb --collect-all pypdfium2 `
  --paths "." `
  --hidden-import coal_parser --hidden-import db `
  --hidden-import cv2 --hidden-import pytesseract --hidden-import openpyxl `
  --add-data "app.py;." `
  --add-data "tesseract;tesseract" `
  "build\run.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed."
}
