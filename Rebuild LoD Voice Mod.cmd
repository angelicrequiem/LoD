@echo off
setlocal
set "PY=C:\Users\angel\.gemini\antigravity\scratch\opencross-voice-pack\.venv\Scripts\python.exe"
"%PY%" "%~dp0mod\build_mod.py"
if errorlevel 1 (
  echo.
  echo Build failed!
  pause
  exit /b 1
)
echo.
echo Legend of Dragoon AI Voice Mod compiled and installed to Severed Chains.
pause
