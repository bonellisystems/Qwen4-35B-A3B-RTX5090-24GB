<#
.SYNOPSIS
  Installs a global `qwen4` command shim into %USERPROFILE%\.local\bin so you can run `qwen4` from any terminal.
#>
$ErrorActionPreference = "Stop"
$TargetDir = Join-Path $env:USERPROFILE ".local\bin"
New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
$Launcher = (Resolve-Path (Join-Path $PSScriptRoot "qwen4.ps1")).Path
$ShimPath = Join-Path $TargetDir "qwen4.cmd"

@"
@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Launcher" %*
"@ | Set-Content -Path $ShimPath -Encoding ASCII

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not ($userPath -split ";" | Where-Object { $_.TrimEnd("\") -ieq $TargetDir.TrimEnd("\") })) {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$TargetDir", "User")
    Write-Host "Added $TargetDir to User PATH (open a new terminal for PATH to take effect)." -ForegroundColor Yellow
}
Write-Host "Installed global shim: $ShimPath -> $Launcher" -ForegroundColor Green
Write-Host "Try: qwen4 help | qwen4 status | qwen4 start -bg"
