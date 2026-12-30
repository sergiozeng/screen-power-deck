@echo off
cd /d "%~dp0"

set "PYW="
if exist "%~dp0.venv\Scripts\pythonw.exe" set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if not defined PYW if exist "%~dp0venv\Scripts\pythonw.exe" set "PYW=%~dp0venv\Scripts\pythonw.exe"
if not defined PYW for %%I in (pythonw.exe) do if not defined PYW set "PYW=%%~$PATH:I"
if not defined PYW (
    for %%V in (314 313 312 311 310 39) do if not defined PYW if exist "C:\Python%%V\pythonw.exe" (
        set "PYW=C:\Python%%V\pythonw.exe"
    )
)

if not defined PYW (
    echo [错误] 未找到 pythonw.exe，请先安装 Python 3 并勾选 "Add Python to PATH"。
    pause
    exit /b 1
)

start "" "%PYW%" "%~dp0screen_power_tool.pyw" %*
