# Matrix Bot

Bot Discord modulare in **Python** (`discord.py` + `aiohttp`) per la gestione di community, ticket interattivi con tracciamento stato in tempo reale, verifica OAuth2 e modulo musica.

## Funzionalità principali
- **Ticket System interattivo** (`main.py`): apertura ticket privati per categoria tramite Select Menu e View persistenti, con chiusura e permessi per ruoli staff.
- **Tracciamento ordini/richieste live** (`orders.py`): pagina web pubblica (`/order/<id>`) con aggiornamento automatico via endpoint JSON (`/order/<id>.json`) e macchina a stati controllata dai pulsanti del ticket.
- **Verifica membri via OAuth2 & Backup** (`verify_oauth.py`, `setup-verify-https.sh`): flusso OAuth2 ufficiale di Discord (`identify` + `guilds.join`) con salvataggio atomico dei token e ripristino membri.
- **Modulo Musica** (`music.py`, `music_bot.py`): player vocale separabile in locale o su VM.
- **Deploy & DevOps**: `Dockerfile`, `.dockerignore` e script di deploy/autoupdate su VM Linux (`deploy.sh`, `autoupdate.sh`, `install-autoupdate.sh`).

## Stack
- Python 3, `discord.py`, `aiohttp`, `python-dotenv`, Docker

## Avvio rapido
```bash
pip install -r requirements.txt
# crea un file .env con TOKEN=il_tuo_token_discord
python main.py
```
