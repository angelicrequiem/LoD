@echo off
title The Legend of Dragoon: Reborn Launcher
setlocal
set "SCRIPT=%~dp0lod_reborn_launcher.py"
if exist "C:\Users\angel\.gemini\antigravity\scratch\opencross-voice-pack\.venv\Scripts\pythonw.exe" (
    start "" "C:\Users\angel\.gemini\antigravity\scratch\opencross-voice-pack\.venv\Scripts\pythonw.exe" "%SCRIPT%"
) else (
    start "" pythonw "%SCRIPT%"
)
