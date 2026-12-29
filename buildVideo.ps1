<#
.SYNOPSIS
    Builds a finished video for a ZenWarriorSounds project folder.

.DESCRIPTION
    Reads <videoN>\manifest.txt for options, uses ALL audio files found in
    <videoN>\songs\ (in name order), concatenates them (with optional
    crossfade), loops the background image (optionally blended with an overlay
    loop), and renders the final MP4 into <videoN>\final\.

    Songs live inside the project folder (videoN\songs\). Background images and
    overlay loops are NOT copied into the project: manifest.txt references them
    by filename from the shared library (_library\backgrounds, _library\overlays),
    so swapping visuals is just an edit to manifest.txt.

    If the target duration (manifest target_duration or -Loop, 3600 s) is
    longer than the song set, the songs are repeated in order (s1..sn, s1..sn,
    ...) inside a single continuous audio mix until the target is reached -
    no chunk looping, so there are no audio joins/glitches.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Minutes 5 -Fast
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -YouTube
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Instagram -Minutes 5
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Loop
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Loop -Instagram
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Full
#>
param(
    [string]$VideoFolder = "",
    [int]$Minutes = 0,
    [switch]$Fast,
    [switch]$Instagram,
    [switch]$YouTube,
    [switch]$Loop,
    [switch]$Full
)

$ErrorActionPreference = "Stop"

# --- locate ffmpeg ---------------------------------------------------------
$ffCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ffCmd) { throw "ffmpeg not found in PATH. Install it (choco install ffmpeg) or add it to PATH." }
$ff = $ffCmd.Source

$ffprobeCmd = Get-Command ffprobe -ErrorAction SilentlyContinue
if (-not $ffprobeCmd) { throw "ffprobe not found in PATH (it is installed together with ffmpeg)." }
$ffprobe = $ffprobeCmd.Source

# --- resolve project folder ------------------------------------------------
# project root = the folder this script lives in, unless it sits in _tools\
$scriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$root = if ((Split-Path $scriptDir -Leaf) -eq '_tools') { Split-Path $scriptDir -Parent } else { $scriptDir }
if (-not $VideoFolder) {
    $latest = Get-ChildItem -Path $root -Directory |
        Where-Object { $_.Name -match '^video\d+$' } |
        Sort-Object { [int]($_.Name -replace 'video', '') } |
        Select-Object -Last 1
    if (-not $latest) { throw "No videoN folder found. Run Initialize.ps1 first." }
    $VideoFolder = $latest.Name
}
$proj = Join-Path $root $VideoFolder
if (-not (Test-Path $proj)) { throw "Project folder not found: $proj" }

# --- parse manifest (options only) -----------------------------------------
$manifest = Join-Path $proj "manifest.txt"
if (-not (Test-Path $manifest)) {
    # self-heal: create a default manifest for this project (same defaults as
    # Initialize.ps1) instead of failing with "manifest.txt missing"
    $num = if ($VideoFolder -match '^video(\d+)$') { [int]$matches[1] } else { 0 }
    $date = Get-Date -Format ddMMyyyy
    $bgName = "bg{0}.png" -f $num
    $bgDir = Join-Path $root "_library\backgrounds"
    if (-not (Test-Path (Join-Path $bgDir $bgName))) {
        $firstBg = (Get-ChildItem $bgDir -File -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -First 1).Name
        if ($firstBg) { $bgName = $firstBg }
    }
    @(
        "# ============================================================",
        "# $VideoFolder - manifest (auto-created by buildVideo.ps1)",
        "# ============================================================",
        "",
        ("title = video{0}_youtube_{1}" -f $num, $date),
        ("background = {0}" -f $bgName),
        ("background_instagram = {0}" -f $bgName),
        "overlay = none",
        "crossfade = 3",
        "target_duration = 3600",
        "",
        "# Songs are read automatically from the songs\ folder."
    ) | Set-Content $manifest -Encoding UTF8
    Write-Host "manifest.txt was missing - created a default one in $proj (edit it to taste)" -ForegroundColor Yellow
}

$meta = @{}
foreach ($line in (Get-Content $manifest)) {
    # strip inline comments: anything from a '#' (preceded by space or line start) to EOL
    $t = $line -replace '\s*#.*$', ''
    $t = $t.Trim()
    if (-not $t) { continue }
    if ($t -match '^([A-Za-z_]+)\s*=\s*(.+)$') { $meta[$matches[1]] = $matches[2].Trim(); continue }
}

# songs: ALL audio files in the project's songs\ folder (created by Initialize.ps1),
# in name order - the manifest no longer lists songs
$songsDir = Join-Path $proj "songs"
$audioExt = @('.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac', '.wma')
$songs = @()
if (Test-Path $songsDir) {
    $songs = Get-ChildItem $songsDir -File |
        Where-Object { $audioExt -contains $_.Extension.ToLower() } |
        Sort-Object Name |
        ForEach-Object { $_.Name }
}
if ($songs.Count -eq 0) {
    throw "No songs found in $songsDir - put audio files there (Initialize.ps1 creates the folder)."
}

# -Instagram renders a 45 s short using only the FIRST song from the list
if ($Instagram -and $songs.Count -gt 1) {
    $songs = @($songs[0])
    Write-Host "Instagram short: using only the first song ($($songs[0]))" -ForegroundColor Yellow
}

# title (sanitized for use in a filename)
$title = if ($meta.ContainsKey("title")) { $meta["title"] -replace '[^A-Za-z0-9_-]', '_' } else { $VideoFolder }
$cross   = if ($meta.ContainsKey("crossfade")) { [int]$meta["crossfade"] } else { 0 }
# overlay(s): default "overlay" (one filename or comma-separated list, stacked
# in order). With -Instagram, "overlay_instagram" is used instead when present -
# set it to "none" to disable overlays for Instagram entirely.
$ovKey = "overlay"
if ($Instagram -and $meta.ContainsKey("overlay_instagram")) {
    $igVal = $meta["overlay_instagram"].Trim()
    if ($igVal -ne "") { $ovKey = "overlay_instagram" }
}
$hasOverlay = $meta.ContainsKey($ovKey) -and $meta[$ovKey].Trim() -ne "" -and $meta[$ovKey].Trim() -ne "none"
$ovNames = @()
if ($hasOverlay) {
    $ovNames = @($meta[$ovKey] -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($ovNames.Count -eq 0) { $hasOverlay = $false }
}

# shared library folders (backgrounds/overlays are referenced, never copied)
$libBackgrounds = Join-Path $root "_library\backgrounds"
$libOverlays    = Join-Path $root "_library\overlays"

# --- render mode -----------------------------------------------------------
# preview (-Minutes): single capped render to work\, for quick verification
# loop (-Loop or manifest target_duration): repeat the song list in order in
#   one continuous mix until the target is reached (-Loop targets 1 hour)
# instagram (-Instagram): always a 45 s short from the FIRST song, no looping
# full (-Full): ignore target_duration/-Loop - use all songs at natural length
if ($Minutes -lt 0) { throw "-Minutes must be 0 (unset) or a positive number of minutes." }
$isPreview = $Minutes -gt 0
$targetSec = 0
if ($meta.ContainsKey("target_duration")) { $targetSec = [int]$meta["target_duration"] }
$loopMode   = (-not $isPreview) -and (-not $Instagram) -and (-not $Full) -and ($Loop -or $targetSec -gt 0)
$loopTarget = if ($Loop) { 3600 } else { $targetSec }
if ($Loop -and $isPreview) { Write-Host "Note: -Loop is ignored during a preview (-Minutes)." -ForegroundColor Yellow }
if ($Full -and ($Loop -or $targetSec -gt 0) -and -not $isPreview) {
    Write-Host "Note: -Full renders the natural length of all songs - target_duration/-Loop ignored." -ForegroundColor Yellow
}
if ($Instagram -and ($Loop -or $targetSec -gt 0)) {
    Write-Host "Note: -Instagram always renders a 45 s short from the first song - loop/target_duration ignored." -ForegroundColor Yellow
}
$capSeconds = 0
if ($isPreview) { $capSeconds = $Minutes * 60 }
elseif ($loopMode) { $capSeconds = $loopTarget }
elseif ($Instagram) { $capSeconds = 45 }

# -Fast uses ultrafast encoding for quick preview checks (lower quality, fine to verify)
$preset = if ($Fast) { "ultrafast" } else { "medium" }
$crf    = if ($Fast) { "23" } else { "19" }

# --- format -----------------------------------------------------------------
# -YouTube   -> 1920x1080 landscape (default)
# -Instagram -> 1080x1920 portrait (9:16)
if ($Instagram -and $YouTube) { throw "Choose either -YouTube or -Instagram, not both." }
if ($Instagram) { $W = 1080; $H = 1920; $formatName = "instagram (1080x1920)"; $formatTag = "instagram" }
else            { $W = 1920; $H = 1080; $formatName = "youtube (1920x1080)"; $formatTag = "youtube" }

# --- assemble ffmpeg arguments ---------------------------------------------
$ffargs = @("-y")

# input 0: background image (looped), taken from the shared library.
# "background_instagram" overrides the image for -Instagram renders (same
# pattern as overlay_instagram); falls back to "background" when absent.
$bgKey = "background"
if ($Instagram -and $meta.ContainsKey("background_instagram")) {
    $igBg = $meta["background_instagram"].Trim()
    if ($igBg -ne "") { $bgKey = "background_instagram" }
}
if ($meta.ContainsKey($bgKey)) {
    $bgName = $meta[$bgKey]
} else {
    $bgName = (Get-ChildItem $libBackgrounds -File | Sort-Object Name | Select-Object -First 1).Name
    if (-not $bgName) { throw "No background in manifest.txt and _library\backgrounds is empty." }
}
$bgFile = Join-Path $libBackgrounds $bgName
if (-not (Test-Path $bgFile)) { throw "Background not found in _library\backgrounds: $bgName" }
# still image -> "-loop 1"; animated background (gif/video) -> replay it endlessly
# (the gif demuxer has no "-loop" option, so "-loop 1" would fail on a .gif)
if ([IO.Path]::GetExtension($bgFile) -match '^\.(gif|mp4|mov|webm|mkv)$') {
    $ffargs += @("-stream_loop", "-1", "-i", $bgFile)
} else {
    $ffargs += @("-loop", "1", "-i", $bgFile)
}

# background fills the whole frame (full-bleed cover crop) in every format
$vf = "[0:v]scale=${W}:${H}:force_original_aspect_ratio=increase,crop=${W}:${H},format=yuv420p,setsar=1[bg]"
$videoOut = "[bg]"
$songBase = 1

# overlay loops (one or more), each blended on top of the previous ----------
if ($hasOverlay) {
    $prevLabel = "[bg]"
    for ($i = 0; $i -lt $ovNames.Count; $i++) {
        $ovFile = Join-Path $libOverlays $ovNames[$i]
        if (-not (Test-Path $ovFile)) { throw "Overlay not found in _library\overlays: $($ovNames[$i])" }
        $ffargs += @("-stream_loop", "-1", "-i", $ovFile)
        $ovIdx = 1 + $i
        $outLabel = if ($i -eq $ovNames.Count - 1) { "out" } else { "v$i" }
        $vf += ";[${ovIdx}:v]scale=${W}:${H},format=yuva420p,setsar=1[ov$i];${prevLabel}[ov$i]blend=all_mode=softlight:all_opacity=0.3[$outLabel]"
        $prevLabel = "[$outLabel]"
    }
    $songBase = 1 + $ovNames.Count
    $videoOut = "[out]"
}

# song files (all from the project's songs\ folder, in name order) ----------
$songFiles = @()
foreach ($song in $songs) {
    $songFile = Join-Path $songsDir $song
    if (-not (Test-Path $songFile)) { throw "Song not found: $songFile" }
    $songFiles += $songFile
}

# loop mode: repeat the song list IN ORDER (s1..sn, s1..sn, ...) until the
# cumulative duration reaches the target. Durations are probed so the repeat
# count is exact; the whole mix is then rendered in ONE pass (no chunk loop).
$expandedFiles = @()
if ($loopMode) {
    $prevEap2 = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $cum = 0.0
    $i = 0
    $guard = 0
    while ($cum -lt $loopTarget -and $guard -lt 500) {
        $f = $songFiles[$i % $songFiles.Count]
        $dur = [double]((& $ffprobe -v error -show_entries format=duration -of csv=p=0 $f 2>$null) | Select-Object -Last 1)
        if ($dur -le 0) { throw "Could not read the duration of $f" }
        $expandedFiles += $f
        # each song after the first overlaps the previous one by the crossfade
        if ($expandedFiles.Count -eq 1) { $cum += $dur } else { $cum += $dur - $cross }
        $i++
        $guard++
    }
    $ErrorActionPreference = $prevEap2
    Write-Host "Songs repeated: $($songFiles.Count) songs -> $($expandedFiles.Count) plays (~$([math]::Round($cum / 60, 1)) min)" -ForegroundColor Yellow
} else {
    $expandedFiles = $songFiles
}

# song inputs ---------------------------------------------------------------
foreach ($f in $expandedFiles) { $ffargs += @("-i", $f) }

# audio filter: normalize each song, then concat or crossfade ----------------
$norm = @()
for ($i = 0; $i -lt $expandedFiles.Count; $i++) {
    $idx = $songBase + $i
    $norm += "[${idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[n$i]"
}
if ($cross -gt 0 -and $expandedFiles.Count -ge 2) {
    $chain = @()
    $prev = "[n0]"
    for ($i = 1; $i -lt $expandedFiles.Count; $i++) {
        $label = if ($i -eq $expandedFiles.Count - 1) { "amix" } else { "x$i" }
        $chain += "${prev}[n$i]acrossfade=d=$cross[$label]"
        $prev = "[$label]"
    }
    $audioFilter = ($norm -join ";") + ";" + ($chain -join ";")
} else {
    $refs = ((0..($expandedFiles.Count - 1)) | ForEach-Object { "[n$_]" }) -join ""
    $audioFilter = ($norm -join ";") + ";" + "${refs}concat=n=$($expandedFiles.Count):v=0:a=1[amix]"
}

# fade the audio out at the cap so capped renders (-Minutes, Instagram, loop)
# don't end on a hard cut mid-song. manifest: fade_out = <seconds> (0 = off)
$audioOut = "[amix]"
$fadeOut = if ($meta.ContainsKey("fade_out")) { [double]$meta["fade_out"] } else { 4 }
if ($capSeconds -gt 0 -and $fadeOut -gt 0 -and $capSeconds -gt $fadeOut) {
    $fadeStart = $capSeconds - $fadeOut
    $audioFilter += ";[amix]afade=t=out:st=${fadeStart}:d=${fadeOut}[aout]"
    $audioOut = "[aout]"
}

# finalize arguments --------------------------------------------------------
$ffargs += @("-filter_complex", ($vf + ";" + $audioFilter))
$ffargs += @("-map", $videoOut, "-map", $audioOut)
$ffargs += @("-c:v", "libx264", "-preset", $preset, "-crf", $crf, "-pix_fmt", "yuv420p", "-r", "30")
$ffargs += @("-c:a", "aac", "-b:a", "192k")
if ($capSeconds -gt 0) { $ffargs += @("-t", $capSeconds) }
$ffargs += @("-shortest", "-movflags", "+faststart")

$date = Get-Date -Format ddMMyyyy
# skip the trailing date when the title already ends with it (auto titles like
# video1_youtube_19102026 would otherwise produce _19102026_19102026)
$datePart = if ($title -match "_$date$") { "" } else { "_$date" }
$workDir  = Join-Path $proj "work"
$finalDir = Join-Path $proj "final"
New-Item -ItemType Directory -Path $workDir, $finalDir -Force | Out-Null
if ($isPreview) {
    # previews land in final\ too (name keeps the "Nm" suffix so they are
    # easy to tell apart from the full renders)
    $outFile = Join-Path $finalDir ("{0}{1}_{2}_{3}m.mp4" -f $title, $datePart, $formatTag, $Minutes)
} elseif ($loopMode) {
    if ($Loop) {
        $outFile = Join-Path $finalDir ("1_hour_{0}{1}_{2}.mp4" -f $title, $datePart, $formatTag)
    } else {
        $outFile = Join-Path $finalDir ("{0}{1}_{2}.mp4" -f $title, $datePart, $formatTag)
    }
} else {
    $outFile = Join-Path $finalDir ("{0}{1}_{2}.mp4" -f $title, $datePart, $formatTag)
}
$ffargs += @($outFile)

# --- run -------------------------------------------------------------------
Write-Host "Project   : $VideoFolder"
Write-Host "Songs     : $($songs.Count) ($($songs -join ', '))"
Write-Host "Background: $bgName"
Write-Host "Overlay   : $(if ($hasOverlay) { $ovNames -join ', ' } else { '(none)' })"
Write-Host "Crossfade : $cross s"
if ($isPreview) {
    Write-Host "Duration  : PREVIEW - first $Minutes min"
} elseif ($Instagram) {
    Write-Host "Duration  : INSTAGRAM SHORT - 45 s, first song only"
} elseif ($Full) {
    Write-Host "Duration  : FULL - all songs in songs\, natural length (no loop)"
} elseif ($loopMode) {
    if ($Loop) {
        Write-Host "Duration  : LOOP - songs repeated in order to at least 1 hour"
    } else {
        Write-Host "Duration  : LOOP - songs repeated in order to at least $targetSec s (manifest target_duration)"
    }
} else {
    Write-Host "Duration  : full song length (no target)"
}
Write-Host "Preset    : $preset (crf $crf)"
Write-Host "Format    : $formatName"
Write-Host "Output    : $outFile"

# --- run -------------------------------------------------------------------
# ffmpeg is run through a temporary .bat file via cmd /c so that cmd (not
# PowerShell) owns the process. PowerShell 5.1's stderr redirection (2> log)
# can make "& ffmpeg" return BEFORE ffmpeg has finished, so the next step
# reads a half-written file. cmd waits for the real exit code and redirects
# stderr natively.
function Invoke-FFmpeg([string[]]$ArgsList, [string]$ErrLog) {
    if ($IsLinux) {      # the container has no cmd, and PowerShell 7 waits for ffmpeg by itself
        & $ff @ArgsList 2> $ErrLog | Out-Null
        return $LASTEXITCODE
    }
    $quoted = ($ArgsList | ForEach-Object { '"' + ($_ -replace '"', '""') + '"' }) -join ' '
    $bat = Join-Path $workDir "run_ffmpeg.bat"
    Set-Content -Path $bat -Value ("@echo off`r`n`"$ff`" $quoted 2> `"$ErrLog`"`r`nexit /b %ERRORLEVEL%") -Encoding ASCII
    cmd /d /c $bat
    return $LASTEXITCODE
}

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"

Write-Host "Running ffmpeg (single pass)..."
$log1 = Join-Path $workDir "ffmpeg_stage1.log"
$code1 = Invoke-FFmpeg $ffargs $log1
if ($code1 -ne 0 -or -not (Test-Path $outFile) -or (Get-Item $outFile).Length -eq 0) {
    $ErrorActionPreference = $prevEap
    Get-Content $log1 -Tail 20 | ForEach-Object { Write-Host $_ -ForegroundColor Red }
    throw "ffmpeg failed (exit $code1) - log: $log1"
}

$ErrorActionPreference = $prevEap
Write-Host "Done: $outFile" -ForegroundColor Green


function cookInstagram{.\buildVideo.ps1 -Instagram -Minutes 1}

function cookyoutube{.\buildVideo.ps1 -youtube}