@echo off
setlocal
set "ROOT=%~dp0.."
if not defined CUDA_PATH set "CUDA_PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2"
set "PATH=%CUDA_PATH%\bin\x64;%CUDA_PATH%\bin;%PATH%"
set "BASALT_SAM=1"
cd /d "%ROOT%\repos\basalt"
.\bin\basalt.exe serve --config "%ROOT%\configs\basalt_config_16slots.json" %*
