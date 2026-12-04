@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
if not defined CUDA_PATH set "CUDA_PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2"
if not defined VCVARS64 set "VCVARS64=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"

call "%VCVARS64%" || exit /b 1
set "PATH=%CUDA_PATH%\bin\x64;%CUDA_PATH%\bin;%PATH%"

if /I not "%~1"=="--incremental" (
  if exist "%ROOT%\repos\basalt\build" rmdir /s /q "%ROOT%\repos\basalt\build"
)
if not exist "%ROOT%\repos\basalt\build\build.ninja" (
  cmake -G Ninja ^
    -S "%ROOT%\repos\basalt" ^
    -B "%ROOT%\repos\basalt\build" ^
    -DCMAKE_BUILD_TYPE=Release ^
    -DBASALT_MODELS=qwen4exp ^
    -DBUILD_TESTING=OFF ^
    -DCMAKE_C_COMPILER=cl ^
    -DCMAKE_CXX_COMPILER=cl ^
    "-DCUDAToolkit_ROOT=%CUDA_PATH%" ^
    "-DCMAKE_CUDA_COMPILER=%CUDA_PATH%\bin\nvcc.exe" || exit /b 1
)
cmake --build "%ROOT%\repos\basalt\build" -j 6 || exit /b 1
echo === BASALT BUILD COMPLETE ===
