$ErrorActionPreference = "Stop"
$Bin = Join-Path $PSScriptRoot "..\resources\bin"
New-Item -ItemType Directory -Force -Path $Bin | Out-Null

$ffmpeg = Join-Path $Bin "ffmpeg.exe"
$ffprobe = Join-Path $Bin "ffprobe.exe"
$ytdlp = Join-Path $Bin "yt-dlp.exe"

if (-not (Test-Path $ffmpeg) -or -not (Test-Path $ffprobe)) {
    Write-Host "Downloading FFmpeg..."
    $zip = Join-Path $env:TEMP "media-downloader-ffmpeg.zip"
    $extract = Join-Path $env:TEMP "media-downloader-ffmpeg"
    Invoke-WebRequest -Uri "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip" -OutFile $zip
    if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $extract
    $foundFfmpeg = Get-ChildItem $extract -Recurse -Filter ffmpeg.exe | Select-Object -First 1
    $foundProbe = Get-ChildItem $extract -Recurse -Filter ffprobe.exe | Select-Object -First 1
    if (-not $foundFfmpeg -or -not $foundProbe) { throw "FFmpeg archive did not contain ffmpeg.exe and ffprobe.exe" }
    Copy-Item $foundFfmpeg.FullName $ffmpeg -Force
    Copy-Item $foundProbe.FullName $ffprobe -Force
    Remove-Item $zip -Force
    Remove-Item $extract -Recurse -Force
}

if (-not (Test-Path $ytdlp)) {
    Write-Host "Downloading yt-dlp..."
    Invoke-WebRequest -Uri "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" -OutFile $ytdlp
}

$ffmpegRelease = Invoke-RestMethod -Uri "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest" -Headers @{ "User-Agent" = "media-downloader" }
$ytdlpVersion = (& $ytdlp --version).Trim()
@{
    ffmpeg = [string]$ffmpegRelease.tag_name
    ffmpeg_published = [string]$ffmpegRelease.published_at
    ytdlp = [string]$ytdlpVersion
} | ConvertTo-Json | Set-Content -Path (Join-Path $Bin "tool_versions.json") -Encoding utf8

Write-Host "Bundled tools are in $Bin"
