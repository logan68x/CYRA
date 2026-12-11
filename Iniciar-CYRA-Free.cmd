@echo off
setlocal
cd /d "%~dp0"
set "CYRA_PYTHON=%~dp0.build-free\Scripts\pythonw.exe"
if not exist "%CYRA_PYTHON%" set "CYRA_PYTHON=pythonw.exe"
start "CYRA Free" "%CYRA_PYTHON%" "%~dp0main_free.py"
endlocal
