@echo off
cd /d "%~dp0"
call Restore-Jarvis.bat --studio
if errorlevel 1 exit /b 1
call VoiceLab\VoiceLab.bat
