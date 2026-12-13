# Build a browser version of BeatStrike with pygbag (Windows / PowerShell).
#
#   .\build_web.ps1            build into web_stage\build\web
#   .\build_web.ps1 -Serve     build, then serve at http://localhost:8000
#
# Music is NOT included by default (assets\music holds commercial recordings).
# To ship music you have the rights to, put .ogg files (or .mp3/.wav if ffmpeg
# is installed) in .\web_music\ first.
param([switch]$Serve)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$stage = "web_stage"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path "$stage\assets", "$stage\music", "$stage\charts" | Out-Null

Copy-Item main.py, fp.py, bp.py, character.py, timing.py, webcompat.py, dialogue.json -Destination $stage
Get-ChildItem assets | Where-Object { $_.Name -notin @("music", "frame_debug") } |
    Copy-Item -Destination "$stage\assets" -Recurse

if (Test-Path web_music) {
    $hasFfmpeg = [bool](Get-Command ffmpeg -ErrorAction SilentlyContinue)
    Get-ChildItem web_music -File | ForEach-Object {
        if ($_.Extension -eq ".ogg") {
            Copy-Item $_.FullName "$stage\music"
        } elseif ($hasFfmpeg) {
            ffmpeg -loglevel error -y -i $_.FullName -c:a libvorbis -q:a 4 "$stage\music\$($_.BaseName).ogg"
        } else {
            Write-Warning "skipping $($_.Name) (needs ffmpeg to convert to .ogg)"
        }
    }
}

if ($Serve) {
    python -m pygbag $stage
} else {
    python -m pygbag --build $stage
    Write-Host "Built: $stage\build\web  (or $stage\build\web.zip)"
}
