@echo off
if not exist "%~dp0data" mkdir "%~dp0data"
echo Telechargement automatique (commune) - journal : data\log_commune.txt
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\01_telecharger.ps1" -Zone commune -Oui > "%~dp0data\log_commune.txt" 2>&1
echo FIN >> "%~dp0data\log_commune.txt"
