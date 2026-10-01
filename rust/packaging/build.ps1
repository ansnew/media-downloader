$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
& (Join-Path $PSScriptRoot "fetch-tools.ps1")
Set-Location $Root
cargo build --release -p md-app -p anika
$Release = Join-Path $Root "rust\target\release"
$Bin = Join-Path $Root "rust\resources\bin"
$Dist = Join-Path $Root "rust\dist"
New-Item -ItemType Directory -Force -Path $Dist | Out-Null
Copy-Item (Join-Path $Release "md-app.exe") $Dist -Force
Copy-Item (Join-Path $Release "anika.exe") $Dist -Force
Copy-Item (Join-Path $Root "app_flags.json") $Dist -Force
foreach ($name in @("ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe", "tool_versions.json")) {
    Copy-Item (Join-Path $Bin $name) $Release -Force
    Copy-Item (Join-Path $Bin $name) $Dist -Force
}
Write-Host "Release binaries, FFmpeg, and yt-dlp are in $Dist"
Write-Host "Compile rust\packaging\setup.iss with Inno Setup to build MediaDownloader_Setup.exe"
