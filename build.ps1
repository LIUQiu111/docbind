param(
    [switch]$Zip
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name DocBind `
    --icon "docbind\resources\icon.ico" `
    --version-file "build\version_info.txt" `
    --manifest "build\DocBind.manifest" `
    --add-data "docbind\resources;docbind\resources" `
    --collect-all customtkinter `
    --collect-all tkinterdnd2 `
    --collect-data docxcompose `
    --collect-data babel `
    --exclude-module pymupdf.layout `
    --exclude-module onnxruntime `
    --exclude-module torch `
    --exclude-module torchvision `
    --exclude-module transformers `
    --exclude-module presidio `
    --exclude-module spacy `
    --exclude-module sklearn `
    --exclude-module scipy `
    --exclude-module pandas `
    --exclude-module matplotlib `
    --exclude-module IPython `
    --exclude-module pytest `
    --exclude-module tensorflow `
    --exclude-module cv2 `
    --exclude-module numba `
    app.py

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

Copy-Item "README.md" "dist\DocBind\README.md" -Force
Copy-Item "docbind\resources\icon.ico" "dist\DocBind\DocBind.ico" -Force

if ($Zip) {
    $zipPath = "dist\DocBind-1.0.0-win64.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
    Compress-Archive -Path "dist\DocBind\*" -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "Wrote $zipPath"
}

Write-Host "Built dist\DocBind\DocBind.exe"
