@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title VoiceLab
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "PATH=%~dp0tools;%PATH%"
"envs\server\Scripts\python.exe" -X utf8 server.py %*
if errorlevel 1 pause
endlocal
