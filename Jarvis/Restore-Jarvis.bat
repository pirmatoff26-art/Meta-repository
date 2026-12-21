@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "PYTHONNOUSERSITE=1"
set "UV_CACHE_DIR=%CD%\VoiceLab\.cache"
set "UV_PYTHON_INSTALL_DIR=%CD%\VoiceLab\tools\python"
set "UV_HTTP_TIMEOUT=150"
set "UV_LINK_MODE=hardlink"
set "UV=%CD%\VoiceLab\tools\uv.exe"
if not exist "%UV%" (
  powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $p='VoiceLab/tools'; New-Item -ItemType Directory -Force $p | Out-Null; $zip=$p+'/uv-bootstrap.zip'; curl.exe -fsSL --retry 4 https://files.pythonhosted.org/packages/bf/58/06a44d31faa6c149eb8ff52b5f8788a1a7ab49a99600d648c49c96d0f53d/uv-0.14.0-py3-none-win_amd64.whl -o $zip; if($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $zip).Hash -ne 'bf2aa77b0798ddc74520593c4a89f37deca603761eec08a792587a934f42ecb3'){throw 'uv verification failed'}; Expand-Archive -LiteralPath $zip -DestinationPath ($p+'/bootstrap') -Force; Copy-Item -LiteralPath ($p+'/bootstrap/uv-0.14.0.data/scripts/uv.exe') -Destination ($p+'/uv.exe')"
  if errorlevel 1 goto failed
)
if not exist ".venv\Scripts\python.exe" (
  "%UV%" venv --managed-python --python 3.11 .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -X utf8 restore.py %*
if errorlevel 1 goto failed
if /I "%~1"=="--verify" exit /b 0
call Jarvis.bat
exit /b 0
:failed
echo Restore failed. Check the message above and run Restore-Jarvis.bat again.
pause
exit /b 1
