@echo off
chcp 65001 >nul
echo Delemont3D - telechargement : toute la commune (environ 6 a 8 Go)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\01_telecharger.ps1" -Zone commune
echo.
pause
