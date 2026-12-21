@echo off
cd /d "%~dp0ComfyUI_windows_portable"
powershell -NoProfile -Command "try { $r = Invoke-RestMethod 'http://127.0.0.1:8188/system_stats' -TimeoutSec 2; if ($r.system.comfyui_version) { exit 0 } } catch {}; exit 1"
if not errorlevel 1 (
  start "" "http://127.0.0.1:8188"
  exit /b
)
python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --listen 127.0.0.1 --port 8188 --auto-launch --reserve-vram 1.0
pause
