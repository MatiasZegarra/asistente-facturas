@echo off
rem Prepara la aplicacion en esta laptop. Se puede repetir sin perder nada.
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
title Instalar el Asistente de facturas

rem Hace falta Python 3.13 de 64 bits.
set "PRUEBA=import sys; sys.exit(sys.version_info[:2] != (3, 13) or sys.maxsize < 2**32)"
set "PY="
py -3.13 -c "%PRUEBA%" >nul 2>nul && set "PY=py -3.13"
if not defined PY python -c "%PRUEBA%" >nul 2>nul && set "PY=python"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY goto sinpython

echo Preparando los componentes. Hace falta internet y puede tardar unos minutos.
if not exist ".venv\Scripts\python.exe" (%PY% -m venv .venv || goto fallo)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary :all: -r requirements.txt
if errorlevel 1 goto fallo
".venv\Scripts\python.exe" -m asistente.instalar
pause
exit /b

:sinpython
echo.
echo Falta Python 3.13. Abre otra ventana de comandos, ejecuta esta linea y vuelve a abrir instalar.bat:
echo.
echo     winget install -e --id Python.Python.3.13
echo.
echo Tambien puedes descargarlo de https://www.python.org/downloads/windows/ (version 3.13, 64 bits).
pause
exit /b 1

:fallo
echo.
echo No se pudo completar. Revisa tu conexion a internet y vuelve a abrir instalar.bat.
pause
exit /b 1
