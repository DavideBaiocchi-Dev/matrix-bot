"""Verifica con OAuth2 di Discord e ripristino dei membri in un altro server.

Il membro preme "Verify", autorizza Neo sulla pagina ufficiale di Discord
(scope identify + guilds.join) e riceve il ruolo Verified. Il bot salva i suoi
token in verified_members.json: se il server viene perso, "neo restore members"
lanciato nel server nuovo riaggiunge tutti quelli che avevano verificato.

Configurazione: "neo oauth" su Discord (salva in verify_config.json), oppure .env sulla VM:
    DISCORD_CLIENT_ID      ID dell'applicazione (Developer Portal -> OAuth2)
    DISCORD_CLIENT_SECRET  Client Secret (Developer Portal -> OAuth2)
    VERIFY_REDIRECT_URL    es. https://verify.example.com/verify/callback,
                           da aggiungere anche tra i Redirects nel Portal
"""
import asyncio
import html
import json
import logging
import os
import re
import time
from urllib.parse import urlencode

import aiohttp
from aiohttp import web

API = "https://discord.com/api/v10"
DB_PATH = "verified_members.json"
CONFIG_PATH = "verify_config.json"
SCOPE = "identify guilds.join"

_lock = asyncio.Lock()


def _norm(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (nome or "").lower())


def _cfg():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            file_cfg = json.load(f)
    except (FileNotFoundError, ValueError):
        file_cfg = {}
    return (
        (os.getenv("DISCORD_CLIENT_ID") or file_cfg.get("client_id", "")).strip(),
        (os.getenv("DISCORD_CLIENT_SECRET") or file_cfg.get("client_secret", "")).strip(),
        (os.getenv("VERIFY_REDIRECT_URL") or file_cfg.get("redirect_url", "")).strip(),
    )


def salva_config(client_id: str, client_secret: str, redirect_url: str) -> None:
    """Salvata da "neo oauth": leggibile solo dall'utente del bot."""
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"client_id": client_id, "client_secret": client_secret, "redirect_url": redirect_url}, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_PATH)


def attiva() -> bool:
    """True se le tre variabili sono impostate."""
    return all(_cfg())


def link_autorizzazione(guild_id: int) -> str:
    client_id, _, redirect = _cfg()
    return "https://discord.com/oauth2/authorize?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": SCOPE,
        "state": str(guild_id),
    })


# --- archivio token ----------------------------------------------------------

def _carica() -> dict:
    try:
        with open(DB_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _salva(db: dict) -> None:
    # Scrittura atomica, leggibile solo dall'utente del bot: sono token di accesso.
    tmp = DB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, DB_PATH)


def conteggio() -> int:
    return sum(1 for r in _carica().values() if not r.get("revocato"))


async def _salva_token(user: dict, tok: dict) -> None:
    async with _lock:
        db = _carica()
        db[str(user["id"])] = {
            "username": user.get("username", ""),
            "access_token": tok["access_token"],
            "refresh_token": tok["refresh_token"],
            "expires_at": int(time.time()) + int(tok.get("expires_in", 0)),
            "verified_at": db.get(str(user["id"]), {}).get("verified_at") or int(time.time()),
        }
        _salva(db)


async def _token_valido(session: aiohttp.ClientSession, uid: str, rec: dict):
    """Access token valido per l'utente; lo rinnova se scade entro un'ora. None se revocato."""
    if rec.get("revocato"):
        return None
    if rec.get("expires_at", 0) - time.time() > 3600:
        return rec["access_token"]
    client_id, secret, _ = _cfg()
    async with session.post(f"{API}/oauth2/token", data={
        "grant_type": "refresh_token",
        "refresh_token": rec["refresh_token"],
    }, auth=aiohttp.BasicAuth(client_id, secret)) as r:
        dati = await r.json(content_type=None)
        ok = r.status == 200
    async with _lock:
        db = _carica()
        if not ok:
            # invalid_grant: l'utente ha tolto l'autorizzazione a Neo.
            db.setdefault(uid, rec)["revocato"] = True
            _salva(db)
            return None
        db[uid].update(
            access_token=dati["access_token"],
            refresh_token=dati["refresh_token"],
            expires_at=int(time.time()) + int(dati.get("expires_in", 0)),
        )
        _salva(db)
    return dati["access_token"]


# --- pagina di ritorno dopo l'autorizzazione ---------------------------------

def _avatar_url(user: dict) -> str:
    uid = int(user.get("id", 0))
    if user.get("avatar"):
        return f"https://cdn.discordapp.com/avatars/{uid}/{user['avatar']}.png?size=128"
    return f"https://cdn.discordapp.com/embed/avatars/{(uid >> 22) % 6}.png"


_CSS = """
:root{--bg:#050806;--card:rgba(12,20,15,.82);--line:rgba(46,232,138,.22);--green:#2EE88A;--red:#ff5c6c;
--text:#f2f5f3;--muted:#8d9a92}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{min-height:100vh;display:grid;place-items:center;padding:16px;background:var(--bg);color:var(--text);
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;overflow:hidden}
canvas{position:fixed;inset:0;width:100%;height:100%;opacity:.35;z-index:0}
.glow{position:fixed;width:520px;height:520px;border-radius:50%;background:radial-gradient(circle,var(--accent) 0%,transparent 65%);
opacity:.16;filter:blur(30px);top:50%;left:50%;transform:translate(-50%,-50%);z-index:0}
.card{position:relative;z-index:1;width:100%;max-width:400px;padding:32px 28px 26px;border-radius:22px;text-align:center;
background:var(--card);border:1px solid var(--line);border-color:color-mix(in srgb,var(--accent) 24%,transparent);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
box-shadow:0 0 0 1px rgba(0,0,0,.4),0 30px 80px rgba(0,0,0,.6),0 0 60px -20px var(--accent);animation:up .5s ease-out both}
.server{display:inline-flex;align-items:center;gap:8px;padding:6px 12px 6px 6px;border-radius:999px;background:rgba(255,255,255,.04);
border:1px solid rgba(255,255,255,.07);font-size:13px;color:var(--muted);font-weight:600;letter-spacing:.02em}
.server img{width:22px;height:22px;border-radius:50%}
.badge{position:relative;width:104px;height:104px;margin:26px auto 18px}
.badge img.av{width:104px;height:104px;border-radius:50%;border:3px solid var(--accent);box-shadow:0 0 28px -4px var(--accent)}
.mark{position:absolute;right:-4px;bottom:-4px;width:40px;height:40px;border-radius:50%;background:var(--accent);
display:grid;place-items:center;border:4px solid #0c140f;animation:pop .45s .35s cubic-bezier(.2,1.6,.4,1) both}
.mark svg{width:20px;height:20px}.mark path{stroke:#04110a;stroke-width:3.4;fill:none;stroke-linecap:round;stroke-linejoin:round;
stroke-dasharray:30;stroke-dashoffset:30;animation:draw .4s .7s ease-out forwards}
.solo{width:96px;height:96px;margin:26px auto 18px;border-radius:50%;display:grid;place-items:center;
background:rgba(255,92,108,.1);border:2px solid var(--accent);box-shadow:0 0 28px -6px var(--accent)}
.solo svg{width:40px;height:40px}.solo path{stroke:var(--accent);stroke-width:3.2;fill:none;stroke-linecap:round}
h1{margin:0;font-size:28px;letter-spacing:-.02em;color:var(--accent)}
.who{margin:8px 0 0;font-size:17px;font-weight:600}
p{margin:10px 0 0;color:var(--muted);font-size:15px;line-height:1.5}
.btn{display:block;margin-top:24px;padding:14px;border-radius:12px;background:var(--accent);color:#04110a;font-weight:800;
font-size:15px;text-decoration:none;letter-spacing:.02em;box-shadow:0 8px 24px -8px var(--accent)}
.btn:active{transform:scale(.98)}
.foot{margin-top:18px;font-size:12px;color:#5d6a62;letter-spacing:.04em}
@keyframes up{from{opacity:0;transform:translateY(14px)}}
@keyframes pop{from{transform:scale(0)}}
@keyframes draw{to{stroke-dashoffset:0}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}.mark path{stroke-dashoffset:0}canvas{display:none}}
"""

_RAIN = """
(function(){if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
var c=document.getElementById('rain'),x=c.getContext('2d'),s=16,d=[];
function r(){c.width=innerWidth;c.height=innerHeight;d=Array(Math.ceil(c.width/s)).fill(0).map(function(){return Math.random()*-60})}
r();addEventListener('resize',r);var ch='01アイウエオカキクケコサシスセソ';
setInterval(function(){x.fillStyle='rgba(5,8,6,.12)';x.fillRect(0,0,c.width,c.height);x.fillStyle=getComputedStyle(document.body).getPropertyValue('--accent');
x.font=s+'px monospace';d.forEach(function(y,i){x.fillText(ch[Math.random()*ch.length|0],i*s,y*s);d[i]=y*s>c.height&&Math.random()>.975?0:y+1})},60)})();
"""


def _pagina(titolo: str, testo: str, ok: bool, user: dict = None, guild=None) -> web.Response:
    accent = "#2EE88A" if ok else "#ff5c6c"
    e = html.escape
    server = ""
    link = "https://discord.com/channels/@me"
    if guild is not None:
        icona = f'<img src="{e(str(guild.icon.with_size(64).url))}" alt="">' if getattr(guild, "icon", None) else ""
        server = f'<div class="server">{icona}{e(guild.name)}</div>'
        link = f"https://discord.com/channels/{guild.id}"
    if ok and user:
        nome = user.get("global_name") or user.get("username", "")
        figura = (f'<div class="badge"><img class="av" src="{e(_avatar_url(user))}" alt="">'
                  '<div class="mark"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></div></div>')
        chi = f'<div class="who">Welcome, {e(nome)}</div>'
    else:
        segno = ('<path d="M5 12.5l4.5 4.5L19 7.5"/>' if ok else '<path d="M7 7l10 10M17 7L7 17"/>')
        figura = f'<div class="solo"><svg viewBox="0 0 24 24">{segno}</svg></div>'
        chi = ""
    bottone = "Open Discord" if ok else "Back to Discord"
    corpo = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#050806">
<title>{e(titolo)} · Matrix</title><style>{_CSS}</style></head>
<body style="--accent:{accent}"><canvas id="rain"></canvas><div class="glow"></div>
<main class="card">{server}{figura}<h1>{e(titolo)}</h1>{chi}<p>{e(testo)}</p>
<a class="btn" href="{e(link)}">{bottone}</a><div class="foot">MATRIX SECURITY · DXVEBLUD.DEV</div></main>
<script>{_RAIN}</script></body></html>"""
    return web.Response(text=corpo, content_type="text/html")


def crea_callback(bot):
    """Handler aiohttp per VERIFY_REDIRECT_URL."""

    async def callback(request: web.Request) -> web.Response:
        if request.query.get("error"):
            return _pagina("Verification cancelled", "No worries — press Verify again in #verify whenever you're ready.", False,
                           guild=bot.get_guild(int(request.query["state"])) if request.query.get("state", "").isdigit() else None)
        code = request.query.get("code")
        state = request.query.get("state", "")
        if not code or not state.isdigit() or not attiva():
            return _pagina("Invalid link", "Open the verification again from #verify.", False)

        client_id, secret, redirect = _cfg()
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(f"{API}/oauth2/token", data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect,
                }, auth=aiohttp.BasicAuth(client_id, secret)) as r:
                    tok = await r.json(content_type=None)
                    if r.status != 200:
                        logging.warning(f"Verify: token exchange failed {r.status}: {tok}")
                        return _pagina("Verification failed", "The link has expired. Try again from #verify.", False)
                async with session.get(f"{API}/users/@me",
                                       headers={"Authorization": f"Bearer {tok['access_token']}"}) as r:
                    user = await r.json(content_type=None)
            await _salva_token(user, tok)
        except Exception:
            logging.exception("Verify: OAuth callback failed")
            return _pagina("Verification failed", "Something went wrong. Try again in a minute.", False)

        guild = bot.get_guild(int(state))
        if guild:
            ruolo = next((r for r in guild.roles if _norm(r.name) == "verified"), None)
            membro = guild.get_member(int(user["id"]))
            try:
                if membro and ruolo:
                    await membro.add_roles(ruolo, reason="Neo: OAuth verification")
            except Exception:
                logging.exception(f"Verify: could not give Verified to {user.get('username')}")
        logging.info(f"Verify: {user.get('username')} ({user['id']}) verified via OAuth")
        return _pagina("You're verified", "Your access is unlocked. Head back to Discord to explore the server.",
                       True, user=user, guild=guild)

    return callback


# --- ripristino dei membri -----------------------------------------------------

async def ripristina(guild, avanzamento=None) -> dict:
    """Aggiunge a `guild` tutti i membri salvati. Ritorna i conteggi."""
    ruolo = next((r for r in guild.roles if _norm(r.name) == "verified"), None)
    bot_token = os.getenv("TOKEN", "")
    esito = {"added": 0, "already": 0, "revoked": 0, "failed": 0}
    utenti = list(_carica().items())

    async with aiohttp.ClientSession() as session:
        for i, (uid, rec) in enumerate(utenti, 1):
            if guild.get_member(int(uid)):
                esito["already"] += 1
                continue
            token = await _token_valido(session, uid, rec)
            if not token:
                esito["revoked"] += 1
                continue
            corpo = {"access_token": token}
            if ruolo:
                corpo["roles"] = [str(ruolo.id)]
            for _ in range(5):
                async with session.put(f"{API}/guilds/{guild.id}/members/{uid}", json=corpo,
                                       headers={"Authorization": f"Bot {bot_token}"}) as r:
                    if r.status == 429:
                        attesa = (await r.json(content_type=None)).get("retry_after", 2)
                        await asyncio.sleep(float(attesa) + 0.5)
                        continue
                    if r.status == 201:
                        esito["added"] += 1
                    elif r.status == 204:
                        esito["already"] += 1
                    else:
                        esito["failed"] += 1
                        logging.warning(f"Restore: {uid} -> {r.status} {await r.text()}")
                    break
            await asyncio.sleep(0.5)
            if avanzamento and i % 25 == 0:
                await avanzamento(i, len(utenti), esito)
    return esito
