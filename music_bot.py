"""Bot musica da far girare sul PC (AVVIA-MUSICA.bat).

YouTube blocca l'IP della VM Oracle, quindi la musica gira qui, dall'IP di
casa, con un bot Discord separato (token suo in .env.musica). Il bot sulla VM
ignora i comandi musica: risponde solo questo.

Comandi uguali a prima: "neo play <titolo|link>", "neo skip", "neo queue"...
"""
import logging
import os

import discord
from dotenv import load_dotenv

import music

load_dotenv(".env.musica")
TOKEN = os.getenv("MUSICA_TOKEN", "").strip()
TRIGGER = (os.getenv("MUSICA_TRIGGER") or "neo").strip().lower()
# Vuoto = chiunque nel server puo' usare la musica. Altrimenti ID separati da virgola.
_SOLO = {int(x) for x in os.getenv("MUSICA_SOLO_ID", "").replace(" ", "").split(",") if x.isdigit()}

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
client = discord.Client(intents=intents)

_PERMESSI = discord.Permissions(
    view_channel=True, send_messages=True, embed_links=True, read_message_history=True,
    connect=True, speak=True)


@client.event
async def on_ready():
    logging.info("✅ Bot musica online come %s", client.user)
    logging.info("Link per invitarlo in un server: %s",
                 discord.utils.oauth_url(client.user.id, permissions=_PERMESSI))


@client.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return
    testo = (message.content or "").strip()
    low = testo.lower()
    if not low.startswith(TRIGGER + " "):
        return
    rest = testo[len(TRIGGER) + 1:].strip()
    if not music.e_comando(rest.lower()):
        return
    if _SOLO and message.author.id not in _SOLO:
        return
    try:
        await music.comando(message, rest, TRIGGER)
    except Exception as e:
        logging.exception("Comando musica fallito")
        await message.channel.send(f"⚠️ Error: `{str(e)[:180]}`")


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Manca MUSICA_TOKEN in .env.musica")
    client.run(TOKEN, log_handler=None)
