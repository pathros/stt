@echo off
setlocal
REM Actualiza las librerias del programa (faster-whisper, yt-dlp, etc.).
REM No cambia el codigo ni config\config.json. Vive DENTRO de la carpeta
REM del programa, junto a Transcribir.bat.
set "STT_HOME=%~dp0"
set "STT_EXE=%STT_HOME%\.venv\Scripts\stt.exe"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"

cd /d "%STT_HOME%" 2>nul
if not exist "%STT_EXE%" (
  echo.
  echo  Primero abra Instalar.bat, en esta misma carpeta.
  echo.
  pause
  exit /b 1
)

echo.
echo  Actualizando las librerias del programa. Hace falta internet.
echo  No cierre esta ventana hasta que diga Listo.
echo.

"%STT_EXE%" actualizar
echo.
pause
