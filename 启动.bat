@echo off
chcp 936 >nul
cd /d "%~dp0"
title 音视频工具集
set "PYTHONPATH=%~dp0libs;%~dp0"
set "RT=C:\Users\GRZ.DESKTOP-T1A6SN4\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python"

if not exist "%RT%\python.exe" goto try_py
"%RT%\python.exe" app.py --check
if errorlevel 1 goto failed
start "" "%RT%\pythonw.exe" app.py %*
exit /b 0

:try_py
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3 app.py --check
if errorlevel 1 goto failed
start "" py -3w app.py %*
exit /b 0

:try_python
where python >nul 2>nul
if errorlevel 1 goto no_python
python app.py --check
if errorlevel 1 goto failed
start "" python app.py %*
exit /b 0

:no_python
echo.
echo 未找到 Python 3.10 及以上版本。
echo 请先安装 Python，或把本文件里的 RT 变量改成你的 Python 安装目录。
echo.
pause
exit /b 1

:failed
echo.
echo 启动失败，请把上面的信息发给开发者。
echo 如果是缺少模块，可先在本目录执行：
echo     python -m pip install mcap tkinterdnd2 zstandard lz4 openpyxl
echo.
pause
exit /b 1
