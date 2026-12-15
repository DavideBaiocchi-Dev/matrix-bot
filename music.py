"""Musica nelle call vocali: "neo play <titolo o link>", "neo skip", ...

Usa yt-dlp per trovare l'audio (YouTube, SoundCloud, link diretti...) e
ffmpeg per riprodurlo: nessun server Lavalink da tenere acceso.
Serve ffmpeg installato sul sistema (nel Dockerfile c'e' gia').
"""
import asyncio
import collections
import contextlib
import logging
import random
import re
import subprocess
import sys

import discord
import yt_dlp

COLORE = 0x00FF41
FOOTER = "Matrix Security · dxveblud.dev"
MAX_PLAYLIST = 50          # brani massimi presi da una playlist
MAX_CODA = 200             # brani massimi in coda
INATTIVO_SEC = 180         # esce dalla call dopo 3 min senza musica
DA_SOLO_SEC = 60           # esce dalla call dopo 1 min se e' rimasto solo

# YouTube vuole un runtime JavaScript: sulla VM c'e' node (deno se presente).
_JS = {"js_runtimes": {"deno": {}, "node": {}}}

_YTDL_CERCA = {
    **_JS,
    "format": "bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
    "extract_flat": "in_playlist",   # playlist: solo titoli, veloce
    "noplaylist": False,
    "source_address": "0.0.0.0",
}

# Prima parola del comando -> azione. Solo la prima parola: cosi' "neo play
# key glock" non finisce nei comandi delle key.
_AZIONI = {
    "play": "play", "p": "play", "metti": "play", "riproduci": "play", "suona": "play",
    "skip": "skip", "salta": "skip", "next": "skip", "prossima": "skip",
    "pause": "pause", "pausa": "pause",
    "resume": "resume", "riprendi": "resume", "continua": "resume",
    "stop": "stop", "ferma": "stop",
    "leave": "stop", "esci": "stop", "disconnect": "stop", "dc": "stop",
    "queue": "queue", "q": "queue", "coda": "queue", "lista": "queue",
    "np": "np", "nowplaying": "np", "playing": "np", "canzone": "np",
    "volume": "volume", "vol": "volume",
    "loop": "loop", "ripeti": "loop",
    "shuffle": "shuffle", "mescola": "shuffle",
    "clearqueue": "clear", "svuotacoda": "clear",
    "remove": "remove", "togli": "remove",
}


def e_comando(rl: str) -> bool:
    """True se il testo dopo il trigger e' un comando musica."""
    parole = rl.split()
    if not parole:
        return False
    if parole[0] in ("togli", "remove") and not (len(parole) > 1 and parole[1].isdigit()):
        return False  # "togli ruolo ..." / "remove role ..." restano ai ruoli
    return parole[0] in _AZIONI or rl.startswith(("now playing", "in riproduzione"))


def _durata(sec) -> str:
    try:
        sec = int(sec)
    except (TypeError, ValueError):
        return "live"
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


class Brano:
    def __init__(self, titolo, url, durata, chi):
        self.titolo = titolo or "Unknown"
        self.url = url
        self.durata = durata
        self.chi = chi

    def riga(self) -> str:
        return f"[{self.titolo[:70]}]({self.url}) · `{_durata(self.durata)}`"


class Player:
    def __init__(self, guild: discord.Guild, canale_testo, loop):
        self.guild = guild
        self.canale_testo = canale_testo
        self.loop = loop
        self.coda = collections.deque()
        self.attuale = None
        self.volume = 0.5
        self.ripeti = False
        self.lock = asyncio.Lock()
        self.guardia = None

    @property
    def vc(self) -> discord.VoiceClient | None:
        return self.guild.voice_client

    async def avvia_prossimo(self):
        async with self.lock:
            vc = self.vc
            if not vc or not vc.is_connected() or vc.is_playing() or vc.is_paused():
                return
            while self.coda:
                brano = self.coda.popleft()
                try:
                    audio = await self.loop.run_in_executor(None, AudioYtdlp, brano.url)
                except Exception as e:
                    logging.warning("Musica: %s non riproducibile: %s", brano.url, e)
                    await self._manda(f"⚠️ Skipped **{brano.titolo}**: `{str(e)[:150]}`")
                    continue
                sorgente = discord.PCMVolumeTransformer(audio, volume=self.volume)
                self.attuale = brano
                vc.play(sorgente, after=self._finito)
                await self._manda(embed=_embed_brano("🎶 Now playing", brano))
                return
            self.attuale = None

    def _finito(self, errore):
        # Chiamata dal thread audio di discord.py
        if errore:
            logging.warning("Musica: errore di riproduzione: %s", errore)
        if self.ripeti and self.attuale:
            self.coda.appendleft(self.attuale)
        self.attuale = None
        asyncio.run_coroutine_threadsafe(self.avvia_prossimo(), self.loop)

    async def _manda(self, testo=None, embed=None):
        with contextlib.suppress(Exception):
            await self.canale_testo.send(testo, embed=embed)

    def avvia_guardia(self):
        if not self.guardia or self.guardia.done():
            self.guardia = self.loop.create_task(self._guardia())

    async def _guardia(self):
        """Esce dalla call se non suona niente da troppo o se e' rimasto solo."""
        fermo = solo = 0
        while True:
            await asyncio.sleep(15)
            vc = self.vc
            if not vc or not vc.is_connected():
                _players.pop(self.guild.id, None)
                return
            attivo = vc.is_playing() or vc.is_paused() or self.coda
            fermo = 0 if attivo else fermo + 15
            persone = [m for m in vc.channel.members if not m.bot]
            solo = 0 if persone else solo + 15
            if fermo >= INATTIVO_SEC or solo >= DA_SOLO_SEC:
                motivo = "nobody left in the call" if solo >= DA_SOLO_SEC else "nothing playing"
                await self.esci()
                await self._manda(f"👋 Left the voice channel ({motivo}).")
                return

    async def esci(self):
        self.coda.clear()
        self.ripeti = False
        self.attuale = None
        _players.pop(self.guild.id, None)
        vc = self.vc
        if vc:
            vc.stop()
            with contextlib.suppress(Exception):
                await vc.disconnect(force=True)


_players: dict[int, Player] = {}


def _cerca(query: str) -> list[dict]:
    """Titolo/link -> lista di {titolo, url, durata}. Gira in un thread."""
    with yt_dlp.YoutubeDL(_YTDL_CERCA) as ydl:
        q = query if re.match(r"https?://", query) else f"ytsearch1:{query}"
        info = ydl.extract_info(q, download=False)
    if not info:
        return []
    voci = info.get("entries")
    if voci is None:
        voci = [info]
    risultati = []
    for v in voci:
        if not v:
            continue
        url = v.get("webpage_url") or v.get("url") or ""
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={url}"
        if not url and v.get("id"):
            url = f"https://www.youtube.com/watch?v={v['id']}"
        if url:
            risultati.append({"titolo": v.get("title"), "url": url, "durata": v.get("duration")})
        if len(risultati) >= MAX_PLAYLIST:
            break
    return risultati


class AudioYtdlp(discord.FFmpegPCMAudio):
    """yt-dlp scarica l'audio e lo passa a ffmpeg da una pipe.
    YouTube ormai da' 403 se ffmpeg apre il link da solo: il download lo
    deve fare yt-dlp, che sa come chiederlo."""

    def __init__(self, url: str):
        self._ytdlp = subprocess.Popen(
            [sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "--no-playlist",
             "-f", "bestaudio/best", "--js-runtimes", "deno", "--js-runtimes", "node",
             "-o", "-", url],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        super().__init__(self._ytdlp.stdout, pipe=True, options="-vn")

    def cleanup(self):
        super().cleanup()
        with contextlib.suppress(Exception):
            self._ytdlp.kill()
            self._ytdlp.wait(timeout=5)


def _embed_brano(titolo: str, brano: Brano) -> discord.Embed:
    emb = discord.Embed(title=titolo, description=brano.riga(), color=COLORE)
    if brano.chi:
        emb.set_footer(text=f"Requested by {brano.chi} · {FOOTER}")
    return emb


async def comando(message: discord.Message, rest: str, trig: str) -> bool:
    if not message.guild:
        await message.channel.send("Music only works inside a server.")
        return True
    parole = rest.split(maxsplit=1)
    rl = rest.lower()
    azione = "np" if rl.startswith(("now playing", "in riproduzione")) else _AZIONI[parole[0].lower()]
    arg = parole[1].strip() if len(parole) > 1 else ""
    guild = message.guild
    player = _players.get(guild.id)
    vc = guild.voice_client

    if azione == "play":
        return await _play(message, arg, trig)

    if azione == "queue":
        if not player or (not player.attuale and not player.coda):
            await message.channel.send("The queue is empty.")
            return True
        emb = discord.Embed(title="🎵 Queue", color=COLORE)
        if player.attuale:
            emb.add_field(name="Now playing", value=player.attuale.riga(), inline=False)
        if player.coda:
            righe = [f"`{i}.` {b.riga()}" for i, b in enumerate(list(player.coda)[:10], 1)]
            if len(player.coda) > 10:
                righe.append(f"…and **{len(player.coda) - 10}** more")
            emb.add_field(name=f"Up next — {len(player.coda)}", value="\n".join(righe)[:1024], inline=False)
        stato = [f"Volume **{int(player.volume * 100)}%**"]
        if player.ripeti:
            stato.append("🔁 Loop on")
        emb.set_footer(text=" · ".join(stato) + f" · {FOOTER}")
        await message.channel.send(embed=emb)
        return True

    if azione == "np":
        if not player or not player.attuale:
            await message.channel.send("Nothing is playing.")
            return True
        await message.channel.send(embed=_embed_brano("🎶 Now playing", player.attuale))
        return True

    # Da qui in poi: comandi che cambiano la musica, solo da dentro la call
    if not vc or not player:
        await message.channel.send("I'm not in a voice channel.")
        return True
    if not _in_call_con_bot(message.author, vc):
        await message.channel.send("Join my voice channel first.")
        return True

    if azione == "skip":
        if not vc.is_playing() and not vc.is_paused():
            await message.channel.send("Nothing to skip.")
            return True
        saltato = player.attuale
        # attuale a None: con il loop attivo "skip" passa davvero al prossimo
        player.attuale = None
        vc.stop()
        await message.channel.send(f"⏭️ Skipped **{saltato.titolo if saltato else 'track'}**.")
    elif azione == "pause":
        if vc.is_playing():
            vc.pause()
            await message.channel.send(f"⏸️ Paused. `{trig} resume` to continue.")
        else:
            await message.channel.send("Nothing is playing.")
    elif azione == "resume":
        if vc.is_paused():
            vc.resume()
            await message.channel.send("▶️ Resumed.")
        else:
            await message.channel.send("Music is not paused.")
    elif azione == "stop":
        await player.esci()
        await message.channel.send("⏹️ Music stopped, queue cleared, left the call.")
    elif azione == "volume":
        m = re.search(r"\d+", arg)
        if not m:
            await message.channel.send(f"Volume is **{int(player.volume * 100)}%**. Use `{trig} volume 0-150`.")
            return True
        player.volume = max(0, min(150, int(m.group()))) / 100
        if isinstance(vc.source, discord.PCMVolumeTransformer):
            vc.source.volume = player.volume
        await message.channel.send(f"🔊 Volume set to **{int(player.volume * 100)}%**.")
    elif azione == "loop":
        if arg.lower() in ("off", "no", "disattiva"):
            player.ripeti = False
        elif arg.lower() in ("on", "si", "sì", "attiva"):
            player.ripeti = True
        else:
            player.ripeti = not player.ripeti
        await message.channel.send("🔁 Loop **on** (current track repeats)." if player.ripeti else "➡️ Loop **off**.")
    elif azione == "shuffle":
        if len(player.coda) < 2:
            await message.channel.send("Not enough tracks in the queue to shuffle.")
            return True
        brani = list(player.coda)
        random.shuffle(brani)
        player.coda = collections.deque(brani)
        await message.channel.send(f"🔀 Shuffled **{len(brani)}** tracks.")
    elif azione == "clear":
        n = len(player.coda)
        player.coda.clear()
        await message.channel.send(f"🗑️ Removed **{n}** tracks from the queue.")
    elif azione == "remove":
        m = re.search(r"\d+", arg)
        if not m or not (1 <= int(m.group()) <= len(player.coda)):
            await message.channel.send(f"Use `{trig} remove <n>` with a number from `{trig} queue`.")
            return True
        i = int(m.group()) - 1
        brani = list(player.coda)
        tolto = brani.pop(i)
        player.coda = collections.deque(brani)
        await message.channel.send(f"🗑️ Removed **{tolto.titolo}** from the queue.")
    return True


def _in_call_con_bot(membro, vc) -> bool:
    voce = getattr(membro, "voice", None)
    return bool(voce and voce.channel and vc.channel and voce.channel.id == vc.channel.id)


async def _play(message: discord.Message, query: str, trig: str) -> bool:
    guild = message.guild
    voce = getattr(message.author, "voice", None)
    if not voce or not voce.channel:
        await message.channel.send("Join a voice channel first, then use the command.")
        return True
    vc = guild.voice_client
    if not query:
        if vc and vc.is_paused() and _in_call_con_bot(message.author, vc):
            vc.resume()
            await message.channel.send("▶️ Resumed.")
            return True
        await message.channel.send(f"Use `{trig} play <song name or link>`.")
        return True
    query = query.strip("<>")  # link incollati come <https://...> per non avere l'anteprima

    perms = voce.channel.permissions_for(guild.me)
    if not (perms.connect and perms.speak):
        await message.channel.send(f"I can't join or speak in {voce.channel.mention}.")
        return True

    loop = asyncio.get_running_loop()
    attesa = await message.channel.send(f"🔎 Searching **{discord.utils.escape_markdown(query[:80])}**…")
    try:
        trovati = await loop.run_in_executor(None, _cerca, query)
    except Exception as e:
        logging.warning("Musica: ricerca fallita per %r: %s", query, e)
        with contextlib.suppress(Exception):
            await attesa.edit(content=f"⚠️ Nothing found: `{str(e)[:180]}`")
        return True
    if not trovati:
        with contextlib.suppress(Exception):
            await attesa.edit(content="⚠️ Nothing found.")
        return True

    try:
        if not vc or not vc.is_connected():
            vc = await voce.channel.connect(self_deaf=True)
        elif vc.channel.id != voce.channel.id:
            if vc.is_playing() or vc.is_paused():
                await attesa.edit(content=f"I'm already playing in {vc.channel.mention}.")
                return True
            await vc.move_to(voce.channel)
    except Exception as e:
        logging.exception("Musica: connessione alla call fallita")
        with contextlib.suppress(Exception):
            await attesa.edit(content=f"⚠️ Could not join the voice channel: `{str(e)[:180]}`")
        return True

    player = _players.get(guild.id)
    if not player:
        player = _players[guild.id] = Player(guild, message.channel, loop)
    player.canale_testo = message.channel
    player.avvia_guardia()

    spazio = MAX_CODA - len(player.coda)
    nuovi = [Brano(t["titolo"], t["url"], t["durata"], message.author.display_name)
             for t in trovati[:max(0, spazio)]]
    if not nuovi:
        await attesa.edit(content=f"The queue is full ({MAX_CODA} tracks).")
        return True
    occupato = vc.is_playing() or vc.is_paused() or player.attuale is not None
    player.coda.extend(nuovi)

    with contextlib.suppress(Exception):
        if len(nuovi) > 1:
            await attesa.edit(content=f"📃 Added **{len(nuovi)}** tracks to the queue.")
        elif occupato:
            await attesa.edit(content=None, embed=_embed_brano(f"➕ Added to queue · #{len(player.coda)}", nuovi[0]))
        else:
            await attesa.delete()
    await player.avvia_prossimo()
    return True
