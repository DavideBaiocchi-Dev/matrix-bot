@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
title Log Matrix Bot

echo ============================================
echo    LOG DEL BOT IN DIRETTA
echo ============================================
echo.
echo Serve a capire perche' il bot e' morto o cosa sta facendo.
echo Premi CTRL+C per uscire.
echo.

call :leggi_vm
if not defined VMHOST goto :fine

ssh -i "%USERPROFILE%\.ssh\ssh-key-2026-07-26.key" !VMHOST! "journalctl -u matrix-bot.service -n 80 -f --no-pager"
goto :fine


:leggi_vm
if exist "%~dp0vm-config.txt" (
    set /p VMHOST=<"%~dp0vm-config.txt"
    goto :eof
)
echo Prima volta: mi serve l'indirizzo della VM Oracle.
echo Formato:  utente@indirizzo     esempio:  ubuntu@140.238.10.20
set "VMHOST="
set /p VMHOST="      VM: "
if "!VMHOST!"=="" goto :eof
>"%~dp0vm-config.txt" echo !VMHOST!
echo       Salvato in vm-config.txt. Se sbagli, cancella quel file.
echo.
goto :eof


:fine
echo.
pause
