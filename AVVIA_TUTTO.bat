@echo off
rem === Avvia Lavalink (motore musica) + bot Matrix in locale ===
cd /d "%~dp0"

rem Porta di Lavalink: application.yml legge ${PORT}, su Render la mette Render, qui la mettiamo noi
set "PORT=2333"

rem Il bot deve puntare al Lavalink locale invece che a Render
set "LAVALINK_URI=http://127.0.0.1:2333"

rem Trova java (Temurin 21 installato via winget)
set "JAVA_EXE=java"
where java >nul 2>nul
if errorlevel 1 (
    for /d %%J in ("C:\Program Files\Eclipse Adoptium\jre-21*") do set "JAVA_EXE=%%J\bin\java.exe"
)

echo [1/2] Avvio Lavalink...
start "Lavalink" /d "%~dp0lavalink" cmd /k ""%JAVA_EXE%" -jar Lavalink.jar"

echo Aspetto che Lavalink sia pronto...
:wait_lavalink
timeout /t 3 /nobreak >nul
curl -s -o nul -H "Authorization: youshallnotpass" http://127.0.0.1:2333/version
if errorlevel 1 goto wait_lavalink

echo [2/2] Avvio il bot Matrix...
py main.py

pause
