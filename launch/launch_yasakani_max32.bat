@echo off
set "PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin;%PATH%"
D:\BUILT-TOOLS\QWEN4-35B-A3B\tools\yasakani\.venv\Scripts\yasakani.exe serve --model-dir D:\BUILT-TOOLS\QWEN4-35B-A3B\models\yasakani-max32 --port 8765 %*
