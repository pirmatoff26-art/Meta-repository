@echo off
setlocal
cd /d "%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "PATH=%CD%\VoiceLab\tools\ollama;%CD%\VoiceLab\tools;%PATH%"
if not exist ".venv\Scripts\pythonw.exe" (
  call Restore-Jarvis.bat
  exit /b
)
if not exist "run" mkdir "run"
start "" ".venv\Scripts\pythonw.exe" -X utf8 "jarvis.py" 2>>"run\startup.log"
endlocal
