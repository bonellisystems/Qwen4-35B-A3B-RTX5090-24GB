@echo off
cd /d D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\basalt
set "PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin;%PATH%"
.\bin\basalt.exe serve --config D:\BUILT-TOOLS\QWEN4-35B-A3B\configs\basalt_config.json
