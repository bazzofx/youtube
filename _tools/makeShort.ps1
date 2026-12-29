<#
.SYNOPSIS
    Renders a YouTube Short (9:16) from a background image, a quote and a song.

.DESCRIPTION
    Reads a quote from a text file (one quote per line), applies a slow
    Ken Burns zoom to the background image, fades the quote in/out with a
    soft shadow, adds a mild cinematic grade + vignette, and mixes a song
    quietly underneath with fade in/out.
    Output: shorts\final\short_<title>_<date>_youtube.mp4

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\makeShort.ps1
    powershell -ExecutionPolicy Bypass -File .\makeShort.ps1 -Duration 45 -MusicStart 30
    powershell -ExecutionPolicy Bypass -File .\makeShort.ps1 -Background bg_zen_1.jpg -Music "video1\songs\song (1).mp3" -Duration 30
    powershell -ExecutionPolicy Bypass -File .\makeShort.ps1 -Scope
    powershell -ExecutionPolicy Bypass -File .\makeShort.ps1 -Scope -ScopeColor "#4FC3F7" -ScopeZoom 3 -ScopeDot
#>
param(
    [string]$QuoteFile = "",        # default: shorts\quotes.txt (first non-comment line)
    [string]$Background = "",       # filename in _library\backgrounds, or a full path
    [string]$Music = "",            # path to the music file (default: shorts\music, then _library\songs)
    [int]$MusicStart = 20,          # seconds into the song to start
    [int]$Duration = 45,
    [string]$Title = "",            # output name base (default: first words of the quote)
    [string]$Font = "",             # font path (default: first .ttf in _library\fonts, else Segoe UI Light)
    [switch]$Scope,                 # overlay an audio-reactive vectorscope
    [string]$ScopeColor = "#A55200",# scope ring color, hex RRGGBB (default burnt orange)
    [string]$ScopeFade = "#050A0F", # scope trail color, hex RRGGBB (default near-black)
    [int]$ScopeZoom = 5,            # scope pattern zoom factor
    [string]$ScopeMode = "polar",   # polar | lissajous | lissajous_xy
    [switch]$ScopeDot,              # draw dots instead of lines
    [switch]$ScopeNoMirror,         # disable the mirror=x look
    [switch]$Fast
)

$ErrorActionPreference = "Stop"

# --- locate ffmpeg / ffprobe ----------------------------------------------
$ffCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ffCmd) { throw "ffmpeg not found in PATH." }
$ff = $ffCmd.Source
$ffprobeCmd = Get-Command ffprobe -ErrorAction SilentlyContinue
if (-not $ffprobeCmd) { throw "ffprobe not found in PATH." }
$ffprobe = $ffprobeCmd.Source

# --- resolve folders -------------------------------------------------------
$root = if ($PSScriptRoot) { Split-Path $PSScriptRoot -Parent } else { (Get-Location).Path }
$libBackgrounds = Join-Path $root "_library\backgrounds"
$workDir  = Join-Path $root "shorts\work"
$finalDir = Join-Path $root "shorts\final"
New-Item -ItemType Directory -Path $workDir, $finalDir -Force | Out-Null

# --- quote -----------------------------------------------------------------
if (-not $QuoteFile) { $QuoteFile = Join-Path $root "shorts\quotes.txt" }
if (-not (Test-Path $QuoteFile)) { throw "Quote file not found: $QuoteFile" }
$quote = Get-Content $QuoteFile | Where-Object {
    $_.Trim() -and -not $_.TrimStart().StartsWith("#")
} | Select-Object -First 1
if (-not $quote) { throw "No quote found in $QuoteFile (first non-comment, non-empty line is used)." }
$quote = $quote.Trim()

# auto-wrap long quotes into lines of ~28 chars (drawtext has no auto-wrap)
$words = $quote -split '\s+'
$lines = @(); $current = ""
foreach ($w in $words) {
    if ($current.Length -gt 0 -and ($current + " " + $w).Length -gt 28) {
        $lines += $current; $current = $w
    } else {
        $current = if ($current.Length -eq 0) { $w } else { $current + " " + $w }
    }
}
if ($current) { $lines += $current }
$quoteFile = Join-Path $workDir "quote.txt"
# IMPORTANT: no trailing newline - drawtext's textfile renders NOTHING if the
# file ends with CRLF (Set-Content appends one by default; use -NoNewline)
Set-Content -Path $quoteFile -Value ($lines -join "`n") -Encoding UTF8 -NoNewline

# --- background ------------------------------------------------------------
if ($Background) {
    $bgFile = if (Test-Path $Background) { $Background } else { Join-Path $libBackgrounds $Background }
} else {
    $bgFile = (Get-ChildItem $libBackgrounds -File -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -First 1).FullName
}
if (-not $bgFile -or -not (Test-Path $bgFile)) {
    throw "No background image found. Put one in _library\backgrounds or pass -Background."
}

# --- music -----------------------------------------------------------------
if (-not $Music) {
    $musicCandidates = @(
        Join-Path $root "shorts\music",
        Join-Path $root "_library\songs"
    )
    foreach ($m in $musicCandidates) {
        if (Test-Path $m) {
            $Music = (Get-ChildItem $m -File -Filter *.mp3 -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -First 1).FullName
            if ($Music) { break }
        }
    }
}
if (-not $Music -or -not (Test-Path $Music)) { throw "No music file found. Pass -Music or add an mp3 to shorts\music." }

# --- font ------------------------------------------------------------------
# priority: -Font param (path or filename in _library\fonts) ->
#           first .ttf in _library\fonts -> Windows system fonts
if (-not $Font) {
    $custom = Get-ChildItem (Join-Path $root "_library\fonts") -File -Filter *.ttf -ErrorAction SilentlyContinue |
        Sort-Object Name | Select-Object -First 1
    if ($custom) { $Font = $custom.FullName }
} elseif (-not (Test-Path $Font)) {
    # -Font given as a bare filename -> look inside _library\fonts
    $inLib = Join-Path $root "_library\fonts\$Font"
    if (Test-Path $inLib) { $Font = $inLib }
}
if (-not $Font) {
    $Font = foreach ($cand in @("segoeuil.ttf", "segoeui.ttf", "georgia.ttf", "arial.ttf")) {
        $p = Join-Path $env:WINDIR "Fonts\$cand"
        if (Test-Path $p) { $p; break }
    }
}
if (-not $Font -or -not (Test-Path $Font)) { throw "No usable font found. Put a .ttf in _library\fonts or pass -Font <path>." }

# --- title -----------------------------------------------------------------
if (-not $Title) {
    $Title = (($quote -split '\s+') | Select-Object -First 3) -join "_"
}
$Title = $Title -replace '[^A-Za-z0-9_-]', '_'
$date = Get-Date -Format yyyyMMdd
$outFile = Join-Path $finalDir ("short_{0}_{1}_youtube.mp4" -f $Title, $date)

# --- build ffmpeg args -----------------------------------------------------
$totalFrames = $Duration * 30
$fadeOutStart = $Duration - 0.5
$audioFadeOut = $Duration - 2

# copy the font into shorts\fonts and reference it with a relative path -
# fontfile= with a drive-letter colon is a pain to escape in filter graphs
$fontsDir = Join-Path $root "shorts\fonts"
New-Item -ItemType Directory -Path $fontsDir -Force | Out-Null
Copy-Item $Font (Join-Path $fontsDir "font.ttf") -Force

$preset = if ($Fast) { "ultrafast" } else { "medium" }
$crf    = if ($Fast) { "23" } else { "19" }

$vf = "[0:v]scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840," +
      "eq=contrast=1.05:saturation=1.1," +
      "zoompan=z='min(1+0.15*on/$totalFrames,1.2)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${totalFrames}:s=1080x1920:fps=30[bg]"

if ($Scope) {
    # audio-reactive vectorscope, screen-blended over the background
    # (dark scope background stays transparent-ish; colored lines glow on top)
    if ($ScopeMode -notin @("polar", "lissajous", "lissajous_xy")) {
        throw "ScopeMode must be polar, lissajous or lissajous_xy (got: $ScopeMode)"
    }
    $sc = $ScopeColor.Trim().TrimStart('#'); if ($sc.Length -ne 6) { throw "ScopeColor must be #RRGGBB (got: $ScopeColor)" }
    $sf = $ScopeFade.Trim().TrimStart('#');  if ($sf.Length -ne 6) { throw "ScopeFade must be #RRGGBB (got: $ScopeFade)" }
    $scR = [Convert]::ToInt32($sc.Substring(0, 2), 16); $scG = [Convert]::ToInt32($sc.Substring(2, 2), 16); $scB = [Convert]::ToInt32($sc.Substring(4, 2), 16)
    $sfR = [Convert]::ToInt32($sf.Substring(0, 2), 16);  $sfG = [Convert]::ToInt32($sf.Substring(2, 2), 16);  $sfB = [Convert]::ToInt32($sf.Substring(4, 2), 16)
    $scopeMirror = if ($ScopeNoMirror) { "none" } else { "x" }
    $scopeDraw   = if ($ScopeDot) { "dot" } else { "line" }

    $audioMap = "[amout]"
    $vf += ";[1:a]asplit=2[am][asc];" +
           "[am]volume=0.25,afade=t=in:st=0:d=2,afade=t=out:st=${audioFadeOut}:d=2[amout];" +
           "[asc]avectorscope=m=${ScopeMode}:mirror=${scopeMirror}:draw=${scopeDraw}:s=1080x1920:r=30:zoom=${ScopeZoom}:rc=${scR}:gc=${scG}:bc=${scB}:rf=${sfR}:gf=${sfG}:bf=${sfB}[scope];" +
           "[bg][scope]blend=all_mode=screen"
} else {
    $audioMap = "1:a"
    $vf += ";[bg]null"
}
$vf += ",vignette=PI/6," +
       "drawtext=fontfile=shorts/fonts/font.ttf:textfile=shorts/work/quote.txt:fontsize=72:fontcolor=white:" +
       "borderw=2:bordercolor=black@0.45:shadowx=2:shadowy=2:shadowcolor=black@0.6:" +
       "line_spacing=14:x=(w-text_w)/2:y=(h-text_h)/2:" +
       "alpha='clip((t-1.5)/1,0,1)*clip(($Duration-1.5-t)/1,0,1)'," +
       "fade=t=in:st=0:d=0.5,fade=t=out:st=${fadeOutStart}:d=0.5,format=yuv420p[v]"

$ffargs = @("-y")
$ffargs += @("-i", $bgFile)
$ffargs += @("-stream_loop", "-1", "-ss", $MusicStart, "-i", $Music)
$ffargs += @("-filter_complex", $vf)
$ffargs += @("-map", "[v]", "-map", $audioMap)
$ffargs += @("-c:v", "libx264", "-preset", $preset, "-crf", $crf, "-pix_fmt", "yuv420p", "-r", "30")
$ffargs += @("-c:a", "aac", "-b:a", "192k")
if (-not $Scope) { $ffargs += @("-af", "volume=0.25,afade=t=in:st=0:d=2,afade=t=out:st=${audioFadeOut}:d=2") }
$ffargs += @("-t", $Duration, "-movflags", "+faststart")
$ffargs += @($outFile)

# --- run (via temp .bat + cmd, avoids PS 5.1 stderr redirection bug) -------
function Invoke-FFmpeg([string[]]$ArgsList, [string]$ErrLog) {
    $quoted = ($ArgsList | ForEach-Object { '"' + ($_ -replace '"', '""') + '"' }) -join ' '
    $bat = Join-Path $workDir "run_ffmpeg.bat"
    Set-Content -Path $bat -Value ("@echo off`r`ncd /d `"$root`"`r`n`"$ff`" $quoted 2> `"$ErrLog`"`r`nexit /b %ERRORLEVEL%") -Encoding ASCII
    cmd /d /c $bat
    return $LASTEXITCODE
}

Write-Host "Quote     : $quote"
Write-Host "Background: $bgFile"
Write-Host "Music     : $Music (start $MusicStart s)"
Write-Host "Scope     : $(if ($Scope) { "ON - $ScopeMode, ring $ScopeColor" } else { 'off' })"
Write-Host "Duration  : $Duration s | Font: $Font"
Write-Host "Output    : $outFile"
Write-Host "Rendering..."

$log1 = Join-Path $workDir "ffmpeg_stage1.log"
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$code = Invoke-FFmpeg $ffargs $log1
if ($code -ne 0 -or -not (Test-Path $outFile) -or (Get-Item $outFile).Length -eq 0) {
    $ErrorActionPreference = $prevEap
    Get-Content $log1 -Tail 20 | ForEach-Object { Write-Host $_ -ForegroundColor Red }
    throw "ffmpeg failed (exit $code) - log: $log1"
}
$ErrorActionPreference = $prevEap

$dur = [double]((& $ffprobe -v error -show_entries format=duration -of csv=p=0 $outFile 2>$null) | Select-Object -Last 1)
Write-Host "Done: $outFile ($([math]::Round($dur)) s)" -ForegroundColor Green
