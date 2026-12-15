@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
title Riavvia Matrix Bot

echo ============================================
echo    RIAVVIA IL BOT   ^(senza aggiornarlo^)
echo ============================================
echo.

call :leggi_vm
if not defined VMHOST goto :fine

echo Riavvio matrix-bot.service su !VMHOST! ...
ssh -i "%USERPROFILE%\.ssh\ssh-key-2026-07-26.key" !VMHOST! "sudo systemctl restart matrix-bot.service; sleep 3; systemctl is-active matrix-bot.service"
if errorlevel 1 goto :errore_ssh
echo.
echo Se sopra c'e' scritto 'active' il bot e' tornato online.
echo NOTA: dopo un riavvio il vault e' chiuso. Su Discord rifai:
echo       neo sblocca vault ^<la-tua-passphrase^>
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


:errore_ssh
echo.
echo  ERRORE: non sono riuscito a collegarmi alla VM.
echo  Controlla l'indirizzo dentro vm-config.txt.
goto :fine


:fine
echo.
pause
