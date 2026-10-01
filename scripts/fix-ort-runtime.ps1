# Repairs the ONNX Runtime DLL layout after a cargo build.
#
# `ort-sys` with `copy-dylibs` occasionally writes a 0-byte DirectML.dll into the
# build output. A zero-byte DLL makes the Windows loader reject every executable
# in that folder (STATUS_INVALID_IMAGE_FORMAT / 0xc0000020), which breaks
# `cargo test` and `cargo run`. This copies the real DLL from the ort cache.
#
# Usage:  powershell -File scripts\fix-ort-runtime.ps1 [-TargetDir C:\md-target]

param(
    [string]$TargetDir = "C:\md-target"
)

$ErrorActionPreference = "Stop"

$cacheRoot = Join-Path $env:LOCALAPPDATA "ort.pyke.io\dfbin\x86_64-pc-windows-msvc"
if (-not (Test-Path $cacheRoot)) {
    Write-Host "ort cache not found at $cacheRoot; nothing to do."
    exit 0
}

$source = Get-ChildItem -Path $cacheRoot -Recurse -Filter "DirectML.dll" -ErrorAction SilentlyContinue |
    Where-Object { $_.Length -gt 0 } |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if ($null -eq $source) {
    Write-Host "No valid DirectML.dll found in the ort cache."
    exit 0
}

$targets = @(
    (Join-Path $TargetDir "debug\DirectML.dll"),
    (Join-Path $TargetDir "debug\deps\DirectML.dll"),
    (Join-Path $TargetDir "debug\examples\DirectML.dll")
)

foreach ($target in $targets) {
    $dir = Split-Path $target -Parent
    if (-not (Test-Path $dir)) { continue }
    $existing = Get-Item $target -ErrorAction SilentlyContinue
    if ($null -ne $existing -and $existing.Length -gt 0) { continue }
    Copy-Item $source.FullName $target -Force
    Write-Host "Repaired $target ($($source.Length) bytes)"
}
