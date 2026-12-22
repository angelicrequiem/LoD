@echo off
title The Legend of Dragoon: Reborn - AI Voice Mod Installer
setlocal
set "SCRIPT=%~dp0lod_voice_installer.py"
if exist "C:\Users\angel\.gemini\antigravity\scratch\opencross-voice-pack\.venv\Scripts\pythonw.exe" (
    start "" "C:\Users\angel\.gemini\antigravity\scratch\opencross-voice-pack\.venv\Scripts\pythonw.exe" "%SCRIPT%"
) else (
    start "" pythonw "%SCRIPT%"
)
