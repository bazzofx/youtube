# Get current directory
$wd = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }

# Find video folders and get max number
$maxNumber = 0
Get-ChildItem -Path $wd -Directory | Where-Object { $_.Name -match '^video\d+$' } | ForEach-Object {
    $num = [int]($_.Name -replace 'video', '')
    if ($num -gt $maxNumber) { $maxNumber = $num }
}

# Create next video folder
$videoFolderName = "video$($maxNumber + 1)"
$videoFolderPath = Join-Path $wd $videoFolderName
New-Item -ItemType Directory -Path $videoFolderPath -Force | Out-Null

# Create subfolders (songs = input audio, work = scratch, final = finished MP4)
"songs", "work", "final" | ForEach-Object {
    New-Item -ItemType Directory -Path (Join-Path $videoFolderPath $_) -Force | Out-Null
}

# Copy the manifest template into the new project
$template = Join-Path $wd "_tools\manifest.template.txt"
if (Test-Path $template) {
    Copy-Item $template (Join-Path $videoFolderPath "manifest.txt") -Force
}

Write-Host "Created: $videoFolderName" -ForegroundColor Green
Write-Host "Next: add songs to $videoFolderName\songs, edit manifest.txt (background/overlay = filenames from _library), then run _tools\mergeMP4 $videoFolderName" -ForegroundColor Yellow
