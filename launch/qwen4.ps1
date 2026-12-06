<#
.SYNOPSIS
  Daily-driver CLI launcher for Qwen4-35B-A3B (Basalt NVFP4 + DFlash2) on RTX 5090 Laptop 24 GB.

.EXAMPLE
  qwen4                          # Start recommended 512K int8 (1-slot) server in foreground
  qwen4 start -bg                # Start in background and wait until model is loaded
  qwen4 start -Mode 4slots -bg   # Start 4-slot concurrent 512K server in background
  qwen4 start -Mode 1m           # Start 1M context (nvfp4 KV) server in foreground
  qwen4 status                   # Show server health, VRAM, clocks, and 175W power state
  qwen4 ui                       # Open Basalt live stats/chat UI in browser
  qwen4 bench                    # Run 51-check intelligence + speed suite against running server
  qwen4 stop                     # Stop local server and confirm VRAM released
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet("start", "stop", "status", "ui", "bench", "logs", "help")]
    [string]$Command = "start",

    [Alias("m")]
    [ValidateSet("1slot", "4slots", "1m")]
    [string]$Mode = "1slot",

    [Alias("bg")]
    [switch]$Background,

    [switch]$Open,

    [int]$Port = 8091,

    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BasaltDir = Join-Path $Root "repos\basalt"
$BasaltExe = Join-Path $BasaltDir "bin\basalt.exe"
$VenvPython = Join-Path $BasaltDir ".venv\Scripts\python.exe"
$LogFile = Join-Path $Root "launch\qwen4_server.log"

$CudaPath = if ($env:CUDA_PATH) { $env:CUDA_PATH } else { "C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2" }
$CudaBinX64 = Join-Path $CudaPath "bin\x64"
$CudaBin = Join-Path $CudaPath "bin"
$env:PATH = "$CudaBinX64;$CudaBin;$env:PATH"

$ConfigMap = @{
    "1slot"  = Join-Path $Root "configs\basalt_config.json"
    "4slots" = Join-Path $Root "configs\basalt_config_4slots.json"
    "1m"     = Join-Path $Root "configs\basalt_config_1m.json"
}

$BaseUrl = "http://127.0.0.1:$Port"

function Get-GpuSnapshot {
    try {
        $line = nvidia-smi --query-gpu=name,memory.used,memory.total,power.draw,enforced.power.limit,power.max_limit,clocks.gr,clocks.mem,temperature.gpu --format=csv,noheader,nounits 2>$null | Select-Object -First 1
        if (-not $line) { return $null }
        $p = $line -split ",\s*"
        return [PSCustomObject]@{
            Name        = $p[0]
            VramUsed    = [int]$p[1]
            VramTotal   = [int]$p[2]
            PowerW      = [double]$p[3]
            EnforcedW   = [double]$p[4]
            MaxW        = [double]$p[5]
            SmMhz       = [int]$p[6]
            MemMhz      = [int]$p[7]
            TempC       = [int]$p[8]
        }
    } catch {
        return $null
    }
}

function Get-ServerHealth {
    try {
        return Invoke-RestMethod -Uri "$BaseUrl/health" -TimeoutSec 2 -ErrorAction Stop
    } catch {
        return $null
    }
}

function Show-Endpoints {
    Write-Host ""
    Write-Host "  OpenAI API    : $BaseUrl/v1  (model: qwen4-35b-a3b)" -ForegroundColor Cyan
    Write-Host "  Anthropic API : $BaseUrl/v1/messages" -ForegroundColor Cyan
    Write-Host "  Live Stats UI : $BaseUrl/" -ForegroundColor Cyan
    Write-Host ""
}

function Show-Help {
    Write-Host @"
qwen4 — Basalt NVFP4 + DFlash2 launcher for RTX 5090 Laptop (24 GB)

Commands:
  qwen4 [start] [-Mode 1slot|4slots|1m] [-bg] [-Open] [-Port 8091] [-- extra basalt args]
      1slot   512K int8 elastic KV, 1 slot  (default — fastest single-stream: ~436 tok/s)
      4slots  512K int8 elastic KV, 4 slots (multi-agent / parallel IDE + chat)
      1m      1M nvfp4 KV, 1 slot           (full 1,048,576 token context)
      -bg     Run detached in background and wait until weights are loaded
      -Open   Open live stats UI in your browser once ready

  qwen4 status   Show server health, VRAM, clocks, temperature, and enforced wattage
  qwen4 stop     Stop Basalt server cleanly and verify VRAM is freed
  qwen4 ui       Open $BaseUrl/ in default browser
  qwen4 logs     Tail background server log ($LogFile)
  qwen4 bench    Run 51-check intelligence + speed suite (~45 s) against running server

Client environment (OpenAI / Claude Code):
  OPENAI_BASE_URL=$BaseUrl/v1  OPENAI_API_KEY=local  MODEL=qwen4-35b-a3b
  ANTHROPIC_BASE_URL=$BaseUrl  ANTHROPIC_AUTH_TOKEN=local
"@
}

switch ($Command) {
    "help" {
        Show-Help
        exit 0
    }

    "ui" {
        Start-Process "$BaseUrl/"
        exit 0
    }

    "logs" {
        if (Test-Path $LogFile) {
            Get-Content $LogFile -Tail 60 -Wait
        } else {
            Write-Host "No background log file yet at $LogFile" -ForegroundColor Yellow
        }
        exit 0
    }

    "status" {
        $gpu = Get-GpuSnapshot
        $h = Get-ServerHealth
        Write-Host "=== Qwen4-35B-A3B (Basalt NVFP4 + DFlash2) ===" -ForegroundColor White
        if ($h) {
            $state = if ($h.loaded) { "READY" } elseif ($h.loading) { "LOADING" } else { "UP" }
            $color = if ($h.loaded) { "Green" } else { "Yellow" }
            Write-Host ("  Server : {0}  model={1}  ctx={2:N0}  vision={3}" -f $state, $h.model, $h.max_context, $h.images) -ForegroundColor $color
            Show-Endpoints
        } else {
            Write-Host "  Server : STOPPED ($BaseUrl not responding)" -ForegroundColor DarkGray
        }
        if ($gpu) {
            $pwrColor = if ($gpu.EnforcedW -ge 150) { "Green" } else { "Yellow" }
            Write-Host ("  GPU    : {0} | VRAM {1}/{2} MiB | Temp {3} C | SM {4} MHz | Mem {5} MHz" -f $gpu.Name, $gpu.VramUsed, $gpu.VramTotal, $gpu.TempC, $gpu.SmMhz, $gpu.MemMhz)
            Write-Host ("  Power  : {0:F1} W draw | Enforced limit {1:F0} W / {2:F0} W max" -f $gpu.PowerW, $gpu.EnforcedW, $gpu.MaxW) -ForegroundColor $pwrColor
            if ($gpu.EnforcedW -lt 150) {
                Write-Host "  Note   : Enforced power limit is under 150 W. Check Legion Space (Performance / Custom 150W+25W) and ACPI\NVDA0820\NPCF." -ForegroundColor Yellow
            }
        }
        exit 0
    }

    "stop" {
        & (Join-Path $PSScriptRoot "stop.bat") | Out-Null
        Start-Sleep -Milliseconds 1200
        $gpu = Get-GpuSnapshot
        if ($gpu) {
            Write-Host ("Stopped Qwen4 server. GPU VRAM: {0}/{1} MiB used ({2} MiB free)." -f $gpu.VramUsed, $gpu.VramTotal, ($gpu.VramTotal - $gpu.VramUsed)) -ForegroundColor Green
        } else {
            Write-Host "Stopped Qwen4 server." -ForegroundColor Green
        }
        exit 0
    }

    "bench" {
        $h = Get-ServerHealth
        if (-not $h -or -not $h.loaded) {
            Write-Host "Server is not loaded at $BaseUrl. Start it first with: qwen4 start -bg" -ForegroundColor Red
            exit 1
        }
        $ts = Get-Date -Format "yyyyMMdd_HHmmss"
        $out = Join-Path $Root "results\run_$ts.json"
        & $VenvPython (Join-Path $Root "bench\bench_baseline.py") --name "Qwen4-35B-A3B Basalt ($ts)" --url $BaseUrl --model "qwen4-35b-a3b" --out $out
        exit $LASTEXITCODE
    }

    "start" {
        if (-not (Test-Path $BasaltExe)) {
            Write-Host "Missing $BasaltExe. Run .\build_basalt.bat first." -ForegroundColor Red
            exit 1
        }
        $existing = Get-ServerHealth
        if ($existing) {
            Write-Host "Qwen4 server is already running on $BaseUrl (model=$($existing.model), ctx=$($existing.max_context), loaded=$($existing.loaded))." -ForegroundColor Yellow
            Write-Host "Run 'qwen4 stop' first to switch modes, or 'qwen4 status' to inspect."
            Show-Endpoints
            if ($Open) { Start-Process "$BaseUrl/" }
            exit 0
        }

        $gpu = Get-GpuSnapshot
        if ($gpu) {
            if ($gpu.EnforcedW -ge 150) {
                Write-Host ("[OK] {0} | Enforced TGP: {1:F0} W / {2:F0} W | Free VRAM: {3} MiB" -f $gpu.Name, $gpu.EnforcedW, $gpu.MaxW, ($gpu.VramTotal - $gpu.VramUsed)) -ForegroundColor Green
            } else {
                Write-Host ("[WARN] Enforced GPU power limit is {0:F0} W (max {1:F0} W). Switch Legion Space to Performance / Custom 150W+25W for full 175 W speed." -f $gpu.EnforcedW, $gpu.MaxW) -ForegroundColor Yellow
            }
            if (($gpu.VramTotal - $gpu.VramUsed) -lt 22000) {
                Write-Host ("[WARN] Only {0} MiB free VRAM detected — close other GPU workloads if expert residency drops." -f ($gpu.VramTotal - $gpu.VramUsed)) -ForegroundColor Yellow
            }
        }

        $cfg = $ConfigMap[$Mode]
        $argList = @("serve", "--config", $cfg, "--port", "$Port")
        if ($ExtraArgs) { $argList += $ExtraArgs }

        Write-Host ("Launching Basalt NVFP4 + DFlash2 [mode={0}, config={1}]..." -f $Mode, (Split-Path $cfg -Leaf)) -ForegroundColor Cyan

        if ($Background) {
            $errLog = Join-Path $Root "launch\qwen4_server.err.log"
            Remove-Item $LogFile, $errLog -ErrorAction SilentlyContinue
            $proc = Start-Process -FilePath $BasaltExe -ArgumentList $argList -WorkingDirectory $BasaltDir -RedirectStandardOutput $LogFile -RedirectStandardError $errLog -WindowStyle Hidden -PassThru
            Write-Host "Waiting for weights to load (PID $($proc.Id))..." -ForegroundColor DarkCyan
            $deadline = (Get-Date).AddSeconds(90)
            $ready = $false
            while ((Get-Date) -lt $deadline) {
                if ($proc.HasExited) {
                    Write-Host "Server exited unexpectedly (code $($proc.ExitCode)). Check $LogFile and $errLog." -ForegroundColor Red
                    if (Test-Path $errLog) { Get-Content $errLog -Tail 25 }
                    exit 1
                }
                $h = Get-ServerHealth
                if ($h -and $h.loaded -eq $true) {
                    $ready = $true
                    $g2 = Get-GpuSnapshot
                    Write-Host ("READY! model={0} | ctx={1:N0} | vision={2} | VRAM={3}/{4} MiB" -f $h.model, $h.max_context, $h.images, $g2.VramUsed, $g2.VramTotal) -ForegroundColor Green
                    Show-Endpoints
                    Write-Host "Manage with: qwen4 status | qwen4 ui | qwen4 logs | qwen4 stop" -ForegroundColor DarkGray
                    if ($Open) { Start-Process "$BaseUrl/" }
                    break
                }
                Start-Sleep -Seconds 1
            }
            if (-not $ready) {
                Write-Host "Timed out waiting for model load. Check 'qwen4 logs'." -ForegroundColor Yellow
                exit 1
            }
            exit 0
        } else {
            Show-Endpoints
            if ($Open) {
                Start-Job -ScriptBlock {
                    param($u)
                    for ($i = 0; $i -lt 60; $i++) {
                        try {
                            $h = Invoke-RestMethod -Uri "$u/health" -TimeoutSec 2
                            if ($h.loaded -eq $true) { Start-Process "$u/"; break }
                        } catch {}
                        Start-Sleep -Seconds 1
                    }
                } -ArgumentList $BaseUrl | Out-Null
            }
            Push-Location $BasaltDir
            try {
                & $BasaltExe @argList
                exit $LASTEXITCODE
            } finally {
                Pop-Location
            }
        }
    }
}
