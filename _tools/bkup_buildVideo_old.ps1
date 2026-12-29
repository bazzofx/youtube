<#
.SYNOPSIS
    Builds a finished video for a ZenWarriorSounds project folder.

.DESCRIPTION
    Reads <videoN>\manifest.txt, concatenates the listed songs (with optional
    crossfade), loops the background image (optionally blended with an overlay
    loop), and renders the final MP4 into <videoN>\final\.

    Songs live inside the project folder (videoN\songs\). Background images and
    overlay loops are NOT copied into the project: manifest.txt references them
    by filename from the shared library (_library\backgrounds, _library\overlays),
    so swapping visuals is just an edit to manifest.txt.

    If manifest target_duration is longer than the song set, the video is
    rendered once (master chunk) and then stream-copied in a loop up to the
    target duration - the loop step does not re-encode, so a 1-hour video
    from a few songs only encodes the song length once.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Minutes 5 -Fast
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -YouTube
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Instagram -Minutes 5
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Loop
    powershell -ExecutionPolicy Bypass -File .\buildVideo.ps1 video2 -Loop -Instagram
#>
param(
    [string]$VideoFolder = "",
    [int]$Minutes = 0,
    [switch]$Fast,
    [switch]$Instagram,
    [switch]$YouTube,
    [switch]$Loop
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
$root = if ($PSScriptRoot) { Split-Path $PSScriptRoot -Parent } else { (Get-Location).Path }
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

# --- parse manifest --------------------------------------------------------
$manifest = Join-Path $proj "manifest.txt"
if (-not (Test-Path $manifest)) { throw "manifest.txt missing in $proj" }

$meta = @{}
$songs = @()
foreach ($line in (Get-Content $manifest)) {
    # strip inline comments: anything from a '#' (preceded by space or line start) to EOL
    $t = $line -replace '\s*#.*$', ''
    $t = $t.Trim()
    if (-not $t) { continue }
    if ($t -match '^songs\s*:\s*$') { continue }                       # section header
    if ($t -match '^([A-Za-z_]+)\s*=\s*(.+)$') { $meta[$matches[1]] = $matches[2].Trim(); continue }
    if ($t -match '^-\s*(.+)$') { $songs += $matches[1].Trim(); continue }
    $songs += $t
}
if ($songs.Count -eq 0) { throw "No songs listed in $manifest" }

# title (sanitized for use in a filename)
$title = if ($meta.ContainsKey("title")) { $meta["title"] -replace '[^A-Za-z0-9_-]', '_' } else { $VideoFolder }
$cross   = if ($meta.ContainsKey("crossfade")) { [int]$meta["crossfade"] } else { 0 }
# overlay can be one filename or a comma-separated list (stacked in order)
$hasOverlay = $meta.ContainsKey("overlay") -and $meta["overlay"].Trim() -ne ""
$ovNames = @()
if ($hasOverlay) {
    $ovNames = @($meta["overlay"] -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($ovNames.Count -eq 0) { $hasOverlay = $false }
}

# shared library folders (backgrounds/overlays are referenced, never copied)
$libBackgrounds = Join-Path $root "_library\backgrounds"
$libOverlays    = Join-Path $root "_library\overlays"

# --- render mode -----------------------------------------------------------
# preview (-Minutes): single capped render to work\, for quick verification
# loop (-Loop or manifest target_duration): render the song set once into a
#   master chunk, then repeat it N times (concat, no re-encode) until the
#   target is reached - -Loop targets at least 1 hour (3600 s)
if ($Minutes -lt 0) { throw "-Minutes must be 0 (unset) or a positive number of minutes." }
$isPreview = $Minutes -gt 0
$targetSec = 0
if ($meta.ContainsKey("target_duration")) { $targetSec = [int]$meta["target_duration"] }
$loopMode   = (-not $isPreview) -and ($Loop -or $targetSec -gt 0)
$loopTarget = if ($Loop) { 3600 } else { $targetSec }
if ($Loop -and $isPreview) { Write-Host "Note: -Loop is ignored during a preview (-Minutes)." -ForegroundColor Yellow }
$capSeconds = 0
if ($isPreview) { $capSeconds = $Minutes * 60 }
elseif ($loopMode) { $capSeconds = $loopTarget }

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

# input 0: background image (looped), taken from the shared library ----------
if ($meta.ContainsKey("background")) {
    $bgName = $meta["background"]
} else {
    $bgName = (Get-ChildItem $libBackgrounds -File | Sort-Object Name | Select-Object -First 1).Name
    if (-not $bgName) { throw "No background in manifest.txt and _library\backgrounds is empty." }
}
$bgFile = Join-Path $libBackgrounds $bgName
if (-not (Test-Path $bgFile)) { throw "Background not found in _library\backgrounds: $bgName" }
$ffargs += @("-loop", "1", "-i", $bgFile)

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

# song inputs (accept bare filename or songs\filename) ----------------------
foreach ($song in $songs) {
    $songFile = Join-Path $proj $song
    if (-not (Test-Path $songFile)) {
        $alt = Join-Path $proj (Join-Path "songs" $song)
        if (Test-Path $alt) { $songFile = $alt }
        else { throw "Song not found: $song (looked in $proj and $proj\songs)" }
    }
    $ffargs += @("-i", $songFile)
}

# audio filter: normalize each song, then concat or crossfade ----------------
$norm = @()
for ($i = 0; $i -lt $songs.Count; $i++) {
    $idx = $songBase + $i
    $norm += "[${idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[n$i]"
}
if ($cross -gt 0 -and $songs.Count -ge 2) {
    $chain = @()
    $prev = "[n0]"
    for ($i = 1; $i -lt $songs.Count; $i++) {
        $label = if ($i -eq $songs.Count - 1) { "amix" } else { "x$i" }
        $chain += "${prev}[n$i]acrossfade=d=$cross[$label]"
        $prev = "[$label]"
    }
    $audioFilter = ($norm -join ";") + ";" + ($chain -join ";")
} else {
    $refs = ((0..($songs.Count - 1)) | ForEach-Object { "[n$_]" }) -join ""
    $audioFilter = ($norm -join ";") + ";" + "${refs}concat=n=$($songs.Count):v=0:a=1[amix]"
}

# finalize arguments --------------------------------------------------------
$ffargs += @("-filter_complex", ($vf + ";" + $audioFilter))
$ffargs += @("-map", $videoOut, "-map", "[amix]")
$ffargs += @("-c:v", "libx264", "-preset", $preset, "-crf", $crf, "-pix_fmt", "yuv420p", "-r", "30")
$ffargs += @("-c:a", "aac", "-b:a", "192k")
if ($capSeconds -gt 0) { $ffargs += @("-t", $capSeconds) }
$ffargs += @("-shortest", "-movflags", "+faststart")

$date = Get-Date -Format yyyyMMdd
$workDir  = Join-Path $proj "work"
$finalDir = Join-Path $proj "final"
New-Item -ItemType Directory -Path $workDir, $finalDir -Force | Out-Null
if ($isPreview) {
    # previews are scratch files: work\, clearly named, never the final file
    $outFile = Join-Path $workDir ("{0}_{1}_{2}_preview_{3}m.mp4" -f $title, $date, $formatTag, $Minutes)
} elseif ($loopMode) {
    # loop mode: stage 1 writes the master chunk, stage 2 repeats it into final
    $chunkFile = Join-Path $workDir ("master_{0}_{1}_{2}.mp4" -f $title, $date, $formatTag)
    if ($Loop) {
        $outFile = Join-Path $finalDir ("1_hour_{0}_{1}_{2}.mp4" -f $title, $date, $formatTag)
    } else {
        $outFile = Join-Path $finalDir ("{0}_{1}_{2}.mp4" -f $title, $date, $formatTag)
    }
} else {
    $outFile = Join-Path $finalDir ("{0}_{1}_{2}.mp4" -f $title, $date, $formatTag)
}

# stage 1 writes the master chunk in loop mode, the final file otherwise
$stage1Out = if ($loopMode) { $chunkFile } else { $outFile }
$ffargs += @($stage1Out)

# --- run -------------------------------------------------------------------
Write-Host "Project   : $VideoFolder"
Write-Host "Songs     : $($songs.Count) ($($songs -join ', '))"
Write-Host "Background: $bgName"
Write-Host "Overlay   : $(if ($hasOverlay) { $ovNames -join ', ' } else { '(none)' })"
Write-Host "Crossfade : $cross s"
if ($isPreview) {
    Write-Host "Duration  : PREVIEW - first $Minutes min"
} elseif ($loopMode) {
    if ($Loop) {
        Write-Host "Duration  : LOOP FLAG - render once, repeat to at least 1 hour"
    } else {
        Write-Host "Duration  : LOOP - render once, repeat to at least $targetSec s (manifest target_duration)"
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
    $quoted = ($ArgsList | ForEach-Object { '"' + ($_ -replace '"', '""') + '"' }) -join ' '
    $bat = Join-Path $workDir "run_ffmpeg.bat"
    Set-Content -Path $bat -Value ("@echo off`r`n`"$ff`" $quoted 2> `"$ErrLog`"`r`nexit /b %ERRORLEVEL%") -Encoding ASCII
    cmd /d /c $bat
    return $LASTEXITCODE
}

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"

if (-not $loopMode) {
    Write-Host "Running ffmpeg (single pass)..."
} else {
    Write-Host "Stage 1/2: rendering master chunk..."
}
$log1 = Join-Path $workDir "ffmpeg_stage1.log"
$code1 = Invoke-FFmpeg $ffargs $log1
if ($code1 -ne 0 -or -not (Test-Path $stage1Out) -or (Get-Item $stage1Out).Length -eq 0) {
    $ErrorActionPreference = $prevEap
    Get-Content $log1 -Tail 20 | ForEach-Object { Write-Host $_ -ForegroundColor Red }
    throw "ffmpeg failed (exit $code1) - log: $log1"
}

if ($loopMode) {
    # measure the master chunk, then repeat it N times via concat (no re-encode)
    $chunkDur = [double]((& $ffprobe -v error -show_entries format=duration -of csv=p=0 $chunkFile 2>$null) | Select-Object -Last 1)
    if ($chunkDur -le 0) {
        $ErrorActionPreference = $prevEap
        throw "Could not read the master chunk duration from $chunkFile - the stage-1 render is incomplete. Check $log1"
    }
    $N = [int][math]::Ceiling($loopTarget / $chunkDur)
    if ($N -lt 1) { $N = 1 }
    $totalMin = [math]::Round(($N * $chunkDur) / 60, 1)
    Write-Host "Stage 2/2: chunk is $([math]::Round($chunkDur)) s - repeating $N times = $totalMin min (target: at least $([math]::Round($loopTarget / 60)) min)..."
    $listFile = Join-Path $workDir "loop_list.txt"
    $entries = for ($i = 0; $i -lt $N; $i++) { "file '" + ($chunkFile -replace '\\', '/') + "'" }
    Set-Content -Path $listFile -Value $entries -Encoding ASCII
    $log2 = Join-Path $workDir "ffmpeg_stage2.log"
    $ffargs2 = @("-y", "-f", "concat", "-safe", "0", "-i", $listFile, "-c", "copy", "-movflags", "+faststart", $outFile)
    $code2 = Invoke-FFmpeg $ffargs2 $log2
    if ($code2 -ne 0 -or -not (Test-Path $outFile) -or (Get-Item $outFile).Length -eq 0) {
        $ErrorActionPreference = $prevEap
        Get-Content $log2 -Tail 20 | ForEach-Object { Write-Host $_ -ForegroundColor Red }
        throw "ffmpeg loop step failed (exit $code2) - log: $log2"
    }
}

$ErrorActionPreference = $prevEap
Write-Host "Done: $outFile" -ForegroundColor Green
