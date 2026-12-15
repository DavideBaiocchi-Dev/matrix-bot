@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
title Aggiorna Matrix Bot

echo ============================================
echo    AGGIORNA IL BOT   PC -^> GitHub -^> VM
echo ============================================
echo.

rem ---------- 1) Manda il codice su GitHub ----------
echo [1/2] Mando il codice su GitHub...
git add -A
git diff --cached --quiet
if errorlevel 1 (
    set "MSG="
    set /p MSG="      Cosa hai cambiato? ^(invio = 'aggiornamenti'^): "
    if "!MSG!"=="" set "MSG=aggiornamenti"
    git commit -m "!MSG!"
    if errorlevel 1 goto :errore_git
) else (
    echo       Nessuna modifica nuova, salto il commit.
)
rem Prima si scende, poi si sale. Se qualcuno ha messo un commit su GitHub -
rem un'altra macchina, o una modifica fatta dal web - il push viene rifiutato,
rem e il messaggio di Git parla di "fetch first" invece che di login. Con la
rem pull davanti quel caso non si presenta proprio.
echo       Scarico quello che c'e' gia' su GitHub...
git pull --ff-only origin main
if errorlevel 1 (
    echo.
    echo  Il tuo PC e GitHub sono andati per strade diverse: ci sono modifiche
    echo  di qua e di la' che non si incastrano da sole.
    echo  Guarda cosa hai in locale con:  git status
    goto :fine
)

git push origin main
if errorlevel 1 goto :errore_git
echo       OK, codice su GitHub.
echo.

rem ---------- 2) Fallo scaricare alla VM e riavvia ----------
call :leggi_vm
if not defined VMHOST goto :fine

echo [2/2] Aggiorno il bot sulla VM ^(!VMHOST!^)...
echo.
ssh -i "%USERPROFILE%\.ssh\ssh-key-2026-07-26.key" !VMHOST! "bash ~/MATRIX-B0T/deploy.sh"
if errorlevel 1 goto :errore_ssh
echo.
echo ============================================
echo    FATTO. Il bot gira col codice nuovo.
echo ============================================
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


:errore_git
echo.
echo  ERRORE: il push su GitHub non e' riuscito.
echo.
echo  Se parla di "rejected" o "fetch first": su GitHub c'e' un commit che
echo  qui non hai. Si risolve con:  git pull origin main
echo  Se chiede una password o dice "authentication failed": e' il login.
goto :fine


:errore_ssh
echo.
echo  ERRORE: non sono riuscito a collegarmi alla VM, oppure il deploy e' fallito.
echo  Controlla l'indirizzo dentro vm-config.txt e che la chiave SSH sia al suo posto.
goto :fine


:fine
echo.
pause
