# Clip Studio installer for Windows. Run by "Install Clip Studio.bat" (double-click).
# Or straight from the web:  irm https://raw.githubusercontent.com/OlatokunboAjayi/clip-studio/main/installer/install.ps1 | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$ZipUrl = 'https://github.com/OlatokunboAjayi/clip-studio/releases/latest/download/ClipStudio.zip'
$src = $null
if ($MyInvocation.MyCommand.Path) { $src = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path) }
if (-not $src -or -not (Test-Path (Join-Path $src 'clipbot'))) {
    Write-Host '  Downloading the latest Clip Studio...' -ForegroundColor Yellow
    $tmp = Join-Path $env:TEMP ('clipstudio_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $tmp | Out-Null
    Invoke-WebRequest $ZipUrl -OutFile (Join-Path $tmp 'c.zip') -UseBasicParsing
    Expand-Archive (Join-Path $tmp 'c.zip') -DestinationPath $tmp -Force
    $src = $tmp
}
$app = Join-Path $env:LOCALAPPDATA 'ClipStudio\app'

function Step($n, $msg) { Write-Host "  [$n/4] $msg" -ForegroundColor Yellow }
function Native($what) { if ($LASTEXITCODE -ne 0) { throw $what } }
Write-Host "`n  Clip Studio installer`n" -ForegroundColor White
try {

# An open Clip Studio locks its own files, so close it before updating (only its own processes).
$running = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($app, 'OrdinalIgnoreCase') }
if ($running) {
    Write-Host '  Closing Clip Studio so it can be updated...' -ForegroundColor DarkYellow
    $running | Stop-Process -Force
    Start-Sleep -Seconds 2
}

Step 1 'Getting the Python runtime (uv)...'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression | Out-Null
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Step 2 'Copying Clip Studio...'
New-Item -ItemType Directory -Force $app | Out-Null
Get-ChildItem $app -Exclude '.venv' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
Copy-Item (Join-Path $src 'clipbot'), (Join-Path $src 'pyproject.toml'), (Join-Path $src 'installer\clip.ico') $app -Recurse -Force

Step 3 'Installing (about 300 MB: 2 minutes on fast internet, up to 15 on slow Wi-Fi)...'
$env:UV_HTTP_TIMEOUT = '300'
$env:UV_CONCURRENT_DOWNLOADS = '4'
$py = Join-Path $app '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    uv venv (Join-Path $app '.venv') --python 3.12 --quiet
    Native 'Could not set up Python. Restart your computer and run the installer again.'
}
$ok = $false
foreach ($try in 1..3) {
    uv pip install --python $py $app --quiet
    if ($LASTEXITCODE -eq 0) { $ok = $true; break }
    Write-Host "  Network hiccup, retrying ($try/3)..." -ForegroundColor DarkYellow
}
if (-not $ok) { throw 'Install failed. Check your internet connection and run the installer again.' }

Step 4 'Downloading video tools (ffmpeg) and creating shortcuts...'
& $py -c "from clipbot import product; product.ensure_ffmpeg(); print('ok')" | Out-Null
Native 'Could not download the video tools (ffmpeg). Check your internet and run the installer again.'
$doc = & $py -m clipbot doctor 2>&1 | Out-String
if ($doc -notmatch 'READY') { Write-Host $doc; throw 'Clip Studio installed but a part is missing. Run the installer again.' }
$launcher = Join-Path $app 'Clip Studio.bat'
Set-Content $launcher "@echo off`r`ntitle Clip Studio (keep open while you use it)`r`n`"%~dp0.venv\Scripts\python.exe`" -m clipbot`r`n" -Encoding ASCII
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) {
    $lnk = $ws.CreateShortcut((Join-Path $dir 'Clip Studio.lnk'))
    $lnk.TargetPath = $launcher
    $lnk.WorkingDirectory = $app
    $lnk.IconLocation = (Join-Path $app 'clip.ico')
    $lnk.WindowStyle = 7   # start minimized
    $lnk.Save()
}

Write-Host "`n  Done! Clip Studio is opening in your browser." -ForegroundColor Green
Write-Host "  Next time, open it from the 'Clip Studio' icon on your desktop.`n"
if (-not $env:CLIP_NO_LAUNCH) { Start-Process $launcher -WindowStyle Minimized }

} catch {
    Write-Host "`n  Install didn't finish: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Nothing you made was touched. Fix the problem above and run the installer again.`n"
    $global:LASTEXITCODE = 1
}
