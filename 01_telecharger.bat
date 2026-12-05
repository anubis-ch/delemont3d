@echo off
chcp 65001 >nul
echo Delemont3D - telechargement : pilote Vieille Ville
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\01_telecharger.ps1" -Zone pilote
echo.
pause
