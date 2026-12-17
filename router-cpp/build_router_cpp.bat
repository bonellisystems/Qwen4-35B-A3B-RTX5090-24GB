@echo off
setlocal
set "DIR=%~dp0"
if "%DIR:~-1%"=="\" set "DIR=%DIR:~0,-1%"
if not defined VCVARS64 set "VCVARS64=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
call "%VCVARS64%" >nul || exit /b 1
cl /nologo /O2 /std:c++20 /EHsc /W3 /DWIN32_LEAN_AND_MEAN /DNOMINMAX "%DIR%\qwen4_router_cpp.cpp" /Fo:"%DIR%\qwen4_router_cpp.obj" /Fe:"%DIR%\qwen4_router_cpp.exe" ws2_32.lib || exit /b 1
del /q "%DIR%\qwen4_router_cpp.obj" 2>nul
echo === BUILT %DIR%\qwen4_router_cpp.exe ===
