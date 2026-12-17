@echo off
taskkill /F /IM strata.exe 2>nul
taskkill /F /IM strata-vision.exe 2>nul
taskkill /F /IM basalt.exe 2>nul
taskkill /F /IM basalt-vision.exe 2>nul
taskkill /F /IM yasakani.exe 2>nul
taskkill /F /IM qwen4_router_cpp.exe 2>nul
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'yasakani.*serve|Strata.*server\.py|qwen4_router\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" 2>nul
echo Stopped local Qwen4 inference servers.
