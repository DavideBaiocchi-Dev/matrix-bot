@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Matrix Music (PC)

echo ============================================
echo    BOT MUSICA IN LOCALE
echo ============================================
echo.

rem ---------- Token: la prima volta si crea .env.musica ----------
if not exist ".env.musica" (
    > ".env.musica" echo MUSICA_TOKEN=
    >> ".env.musica" echo MUSICA_TRIGGER=neo
    >> ".env.musica" echo # vuoto = tutti nel server; altrimenti ID separati da virgola
    >> ".env.musica" echo MUSICA_SOLO_ID=
    echo Prima volta: incolla il token del bot musica dopo MUSICA_TOKEN=
    echo poi salva, chiudi il Blocco note e premi un tasto qui.
    notepad ".env.musica"
    pause
)

rem ---------- Ambiente Python separato (solo la prima volta) ----------
if not exist "venv-musica\Scripts\python.exe" (
    echo Preparo l'ambiente Python, solo la prima volta...
    py -3.12 -m venv venv-musica
    if errorlevel 1 goto :errore
)
echo Controllo le dipendenze...
"venv-musica\Scripts\python.exe" -m pip install -q --disable-pip-version-check -U "discord.py[voice]>=2.7,<3" yt-dlp[default] python-dotenv
if errorlevel 1 goto :errore

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo.
    echo  ATTENZIONE: ffmpeg non trovato. Installalo con:  winget install Gyan.FFmpeg
    echo  poi chiudi e riapri questa finestra.
    goto :fine
)

echo.
echo Avvio il bot musica. Lascia aperta questa finestra; CTRL+C per spegnerlo.
echo.
"venv-musica\Scripts\python.exe" music_bot.py
goto :fine

:errore
echo.
echo  ERRORE durante la preparazione. Leggi il messaggio qui sopra.

:fine
echo.
pause
