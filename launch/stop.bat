@echo off
taskkill /F /IM strata.exe 2>nul
taskkill /F /IM strata-vision.exe 2>nul
taskkill /F /IM basalt.exe 2>nul
taskkill /F /IM basalt-vision.exe 2>nul
echo Stopped local Qwen4 inference servers.
