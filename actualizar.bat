@echo off
rem Descarga la version nueva. No sube nada ni cambia tus facturas, tus datos o tu configuracion.
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
title Actualizar el Asistente de facturas
if not exist ".venv\Scripts\python.exe" goto falta
rem Todo en una linea: este archivo puede cambiar mientras se actualiza.
".venv\Scripts\python.exe" -m asistente.actualizar & pause & exit /b

:falta
echo Primero abre instalar.bat.
pause
exit /b 1
