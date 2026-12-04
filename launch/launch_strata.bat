@echo off
set "PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin;%PATH%"
set "STRATA_SMALL_UNR=3"
set "STRATA_Q8_INPLACE=1"
set "STRATA_Q8_INPLACE_MIN_OUT=1"
set "STRATA_Q8_SM60_BPS=6"
D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\Strata\.venv\Scripts\python.exe D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\Strata\terminal\serve\server.py --engine strata --config D:\BUILT-TOOLS\QWEN4-35B-A3B\configs\strata_config.json --host 127.0.0.1 --port 8095 --no-api-key
