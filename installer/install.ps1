# Clip Studio installer for Windows. Run by "Install Clip Studio.bat" (double-click).
# Or straight from the web:  irm https://raw.githubusercontent.com/OlatokunboAjayi/clip-studio/main/installer/install.ps1 | iex
# 'Continue': Windows PowerShell 5.1 turns any stderr line from a program into a fatal error under 'Stop'.
# Every step is checked explicitly instead (-ErrorAction Stop on cmdlets, Native after programs).
$ErrorActionPreference = 'Continue'
# Older Windows 10 PowerShell defaults to TLS 1.0, which GitHub refuses.
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
$ProgressPreference = 'SilentlyContinue'
$ZipUrl = 'https://github.com/OlatokunboAjayi/clip-studio/releases/latest/download/ClipStudio.zip'
$src = $null
if ($MyInvocation.MyCommand.Path) { $src = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path) }
if (-not $src -or -not (Test-Path (Join-Path $src 'clipbot'))) {
    Write-Host '  Downloading the latest Clip Studio...' -ForegroundColor Yellow
    $tmp = Join-Path $env:TEMP ('clipstudio_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $tmp -ErrorAction Stop | Out-Null
    Invoke-WebRequest $ZipUrl -OutFile (Join-Path $tmp 'c.zip') -UseBasicParsing -ErrorAction Stop
    Expand-Archive (Join-Path $tmp 'c.zip') -DestinationPath $tmp -Force -ErrorAction Stop
    $src = $tmp
}
$app = Join-Path $env:LOCALAPPDATA 'ClipStudio\app'
# Files from a downloaded zip carry Windows' "from the internet" mark; clear it so nothing gets blocked mid-install.
Get-ChildItem $src -Recurse -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue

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
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'The Python installer (uv) is missing. If your antivirus removed it, open Windows Security > Protection history, restore it, and run this again.'
}

Step 2 'Copying Clip Studio...'
New-Item -ItemType Directory -Force $app -ErrorAction Stop | Out-Null
Get-ChildItem $app -Exclude '.venv' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
Copy-Item (Join-Path $src 'clipbot'), (Join-Path $src 'pyproject.toml'), (Join-Path $src 'installer\clip.ico'), (Join-Path $src 'installer\uninstall.ps1') $app -Recurse -Force -ErrorAction Stop

Step 3 'Installing (about 300 MB: 2 minutes on fast internet, up to 15 on slow Wi-Fi)...'
$env:UV_HTTP_TIMEOUT = '300'
$env:UV_CONCURRENT_DOWNLOADS = '4'
$py = Join-Path $app '.venv\Scripts\python.exe'
if ((Test-Path $py) -and ((Start-Process $py -ArgumentList '-c', 'import sys' -NoNewWindow -Wait -PassThru).ExitCode -ne 0)) {
    Remove-Item (Join-Path $app '.venv') -Recurse -Force -ErrorAction SilentlyContinue   # broken or half-removed: rebuild it
}
if (-not (Test-Path $py)) {
    uv venv (Join-Path $app '.venv') --python 3.12 --quiet --clear   # --clear: replace a leftover half-removed folder
    Native 'Could not set up Python. Restart your computer and run the installer again.'
}
$ok = $false
foreach ($try in 1..3) {
    uv pip install --python $py $app --quiet
    if ($LASTEXITCODE -eq 0) { $ok = $true; break }
    Write-Host "  Network hiccup, retrying ($try/3)..." -ForegroundColor DarkYellow
}
if (-not $ok) { throw 'Install failed. Check your internet connection and run the installer again.' }
# The speech model needs a recent Microsoft Visual C++ runtime; older PCs crash without it.
& $py -c "import ctranslate2, faster_whisper" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host '  Installing the Microsoft Visual C++ runtime (Windows may ask for permission)...' -ForegroundColor DarkYellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Microsoft.VCRedist.2015+.x64 -e --silent --accept-package-agreements --accept-source-agreements | Out-Null
    } else {
        $vc = Join-Path $env:TEMP 'vc_redist.x64.exe'
        Invoke-WebRequest 'https://aka.ms/vs/17/release/vc_redist.x64.exe' -OutFile $vc -UseBasicParsing -ErrorAction Stop
        Start-Process $vc -ArgumentList '/install', '/quiet', '/norestart' -Wait
    }
    & $py -c "import ctranslate2, faster_whisper" 2>$null
    Native 'The speech engine will not start on this PC. Install the Microsoft Visual C++ Redistributable (x64) from https://aka.ms/vs/17/release/vc_redist.x64.exe, then run this again. Very old processors (before about 2011) are not supported.'
}

Step 4 'Downloading video tools (ffmpeg) and creating shortcuts...'
& $py -c "from clipbot import product; product.ensure_ffmpeg(); print('ok')" | Out-Null
Native 'Could not download the video tools (ffmpeg). Check your internet and run the installer again.'
$doc = & $py -m clipbot doctor 2>&1 | Out-String
if ($doc -notmatch 'READY') { Write-Host $doc; throw 'Clip Studio installed but a part is missing. Run the installer again.' }
$launcher = Join-Path $app 'Clip Studio.bat'
Set-Content $launcher "@echo off`r`ntitle Clip Studio (keep open while you use it)`r`nset HF_HUB_DOWNLOAD_TIMEOUT=60`r`n`"%~dp0.venv\Scripts\python.exe`" -m clipbot`r`nif errorlevel 1 pause`r`n" -Encoding ASCII
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @((Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'), [Environment]::GetFolderPath('Desktop'))) {
    try {
        $lnk = $ws.CreateShortcut((Join-Path $dir 'Clip Studio.lnk'))
        $lnk.TargetPath = $launcher
        $lnk.WorkingDirectory = $app
        $lnk.IconLocation = (Join-Path $app 'clip.ico')
        $lnk.WindowStyle = 7   # start minimized
        $lnk.Save()
    } catch { Write-Host "  (Couldn't add a shortcut in $dir; use the Start Menu.)" -ForegroundColor DarkYellow }
}
# Uninstall: a Start Menu shortcut and an entry in Settings > Apps (per-user, no admin needed).
$un = Join-Path $app 'uninstall.ps1'
$unCmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$un`""
$lnk = $ws.CreateShortcut((Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Uninstall Clip Studio.lnk'))
$lnk.TargetPath = 'powershell.exe'
$lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$un`""
$lnk.IconLocation = (Join-Path $app 'clip.ico')
$lnk.Save()
$ver = (Select-String -Path (Join-Path $app 'clipbot\product.py') -Pattern 'VERSION = "([^"]+)"').Matches[0].Groups[1].Value
$reg = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipStudio'
New-Item $reg -Force | Out-Null
$props = @{ DisplayName = 'Clip Studio'; DisplayVersion = $ver; Publisher = 'Clip Studio'; DisplayIcon = (Join-Path $app 'clip.ico');
            UninstallString = $unCmd; InstallLocation = $app; NoModify = 1; NoRepair = 1 }
foreach ($k in $props.Keys) { New-ItemProperty $reg -Name $k -Value $props[$k] -Force | Out-Null }

Write-Host "`n  Done! Clip Studio is opening in your browser." -ForegroundColor Green
Write-Host "  Next time, open it from the 'Clip Studio' icon on your desktop.`n"
if (-not $env:CLIP_NO_LAUNCH) { Start-Process $launcher -WindowStyle Minimized }

} catch {
    Write-Host "`n  Install didn't finish: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Nothing you made was touched. Fix the problem above and run the installer again.`n"
    $global:LASTEXITCODE = 1
}
