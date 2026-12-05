@echo off
if not exist "%~dp0data" mkdir "%~dp0data"
echo Temperatures d ete (satellite) - journal : data\log_chaleur.txt
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\03_telecharger_chaleur.ps1" -Oui > "%~dp0data\log_chaleur.txt" 2>&1
echo FIN >> "%~dp0data\log_chaleur.txt"
