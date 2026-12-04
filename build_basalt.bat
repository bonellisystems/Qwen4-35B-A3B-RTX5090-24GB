@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
set "CUDA_PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2"
set "PATH=%CUDA_PATH%\bin;%PATH%"
if exist D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\basalt\build rmdir /s /q D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\basalt\build
cmake -G Ninja ^
  -S D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\basalt ^
  -B D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\basalt\build ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DBASALT_MODELS=qwen4exp ^
  -DBUILD_TESTING=OFF ^
  -DCMAKE_C_COMPILER=cl ^
  -DCMAKE_CXX_COMPILER=cl ^
  "-DCUDAToolkit_ROOT=C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA/v13.2" ^
  "-DCMAKE_CUDA_COMPILER=C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA/v13.2/bin/nvcc.exe" || exit /b 1
cmake --build D:\BUILT-TOOLS\QWEN4-35B-A3B\repos\basalt\build -j 6 || exit /b 1
echo === BASALT BUILD COMPLETE ===
