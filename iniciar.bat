@echo off
rem Abre la aplicacion. Al cerrar esta ventana, la aplicacion se apaga.
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
title Asistente de facturas
if not exist ".venv\Scripts\python.exe" goto falta
".venv\Scripts\python.exe" -m asistente
if errorlevel 1 pause
exit /b

:falta
echo Primero abre instalar.bat.
pause
exit /b 1
