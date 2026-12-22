# Clip Studio uninstaller for Windows.
# Removes the app, its shortcuts and its entry in Settings > Apps.
# Your clips and settings (in %APPDATA%\ClipStudio) are kept unless you say otherwise.
$ErrorActionPreference = 'Continue'
$app  = Join-Path $env:LOCALAPPDATA 'ClipStudio\app'
$data = Join-Path $env:APPDATA 'ClipStudio'
Write-Host "`n  Uninstall Clip Studio`n" -ForegroundColor White

# Close Clip Studio first (only its own processes).
Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($app, 'OrdinalIgnoreCase') } |
    Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

foreach ($dir in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) {
    foreach ($n in 'Clip Studio.lnk', 'Uninstall Clip Studio.lnk') { Remove-Item (Join-Path $dir $n) -Force -ErrorAction SilentlyContinue }
}
Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipStudio' -Recurse -Force -ErrorAction SilentlyContinue

$keep = $true
if ($env:CLIP_UNINSTALL_DATA -eq '1') { $keep = $false }
elseif (-not $env:CLIP_UNINSTALL_QUIET) {
    $a = Read-Host "  Also delete your clips, sounds and settings in $data ? Type YES to delete, or press Enter to keep them"
    if ($a -ceq 'YES') { $keep = $false }
}
if (-not $keep) { Remove-Item $data -Recurse -Force -ErrorAction SilentlyContinue; Write-Host '  Deleted your clips and settings.' }
else { Write-Host "  Kept your clips and settings in $data" }

# PowerShell has already read this script into memory, so the folder holding it can be removed right away.
# Done before we say "uninstalled", so an immediate reinstall can't race a half-deleted folder.
Write-Host '  Removing the app...'
Remove-Item -LiteralPath $app -Recurse -Force -ErrorAction SilentlyContinue
if (Test-Path $app) { Start-Sleep -Seconds 2; Remove-Item -LiteralPath $app -Recurse -Force -ErrorAction SilentlyContinue }
if (Test-Path $app) { Write-Host "  Some files are in use. Restart your PC and delete $app" -ForegroundColor DarkYellow }
Write-Host "`n  Clip Studio is uninstalled.`n" -ForegroundColor Green
if (-not $env:CLIP_UNINSTALL_QUIET) { Start-Sleep -Seconds 3 }
