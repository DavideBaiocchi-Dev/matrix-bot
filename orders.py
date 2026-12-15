"""Ordini dello shop e pagina pubblica di tracciamento (/order/<id>).

Ogni ticket di ordine crea un record tracciabile. Lo staff lo fa avanzare dai
pulsanti del ticket (pagamento, inizio consegna, percentuale, fine); il cliente segue lo stato
dalla pagina, che si aggiorna da sola leggendo /order/<id>.json.
"""
import json
import os
import time
import uuid
from urllib.parse import urlparse

from aiohttp import web

DB_PATH = "orders.json"

# Stati in ordine di avanzamento: (chiave, titolo, testo sotto il titolo)
STATI = {
    "awaiting_payment": ("WAITING FOR PAYMENT",
                         "Complete the payment in your Discord ticket. This page updates by itself."),
    "paid": ("PAYMENT CONFIRMED",
             "Thanks! Your delivery starts shortly — usually within 20 minutes to 12 hours."),
    "delivering": ("DELIVERY IN PROGRESS",
                   "Your order is being delivered right now. Follow the progress below."),
    "delivered": ("DELIVERED",
                  "Your order is complete. Thank you for choosing Matrix!"),
}
PASSI = ["ORDER IN", "PAYMENT", "DELIVERY", "DELIVERED"]
EVENTI = {"paid": "Payment confirmed", "delivering": "Delivery started", "delivered": "Order delivered"}


def _carica() -> dict:
    try:
        with open(DB_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _salva(db: dict) -> None:
    tmp = DB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=1)
    os.replace(tmp, DB_PATH)


def crea(user_id: int, prodotto: str, dettaglio: str, prezzo: float, channel_id: int) -> dict:
    db = _carica()
    ordine = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "product": prodotto,
        "detail": dettaglio,
        "price": prezzo,
        "channel_id": channel_id,
        "status": "awaiting_payment",
        "created": int(time.time()),
        "updated": int(time.time()),
        "progress": 0,
        "events": [{"t": int(time.time()), "text": "Order placed"}],
    }
    db[ordine["id"]] = ordine
    _salva(db)
    return ordine


def da_id(order_id: str):
    return _carica().get(order_id)


def da_canale(channel_id: int):
    """Ordine collegato a un canale ticket (il piu' recente)."""
    trovati = [o for o in _carica().values() if o.get("channel_id") == channel_id]
    return max(trovati, key=lambda o: o["created"]) if trovati else None


def _evento(o: dict, testo: str) -> None:
    o.setdefault("events", []).append({"t": int(time.time()), "text": testo})
    o["updated"] = int(time.time())


def imposta_stato(order_id: str, stato: str):
    db = _carica()
    if order_id not in db or stato not in STATI:
        return None
    o = db[order_id]
    if o["status"] != stato:
        o["status"] = stato
        if stato == "delivered":
            o["progress"] = 100
        _evento(o, EVENTI.get(stato, stato))
    _salva(db)
    return o


def imposta_progresso(order_id: str, percento: int):
    """Avanzamento della consegna (0-100); a 100 l'ordine e' consegnato."""
    db = _carica()
    o = db.get(order_id)
    if not o:
        return None
    percento = max(0, min(100, int(percento)))
    if o["status"] in ("awaiting_payment", "paid"):
        o["status"] = "delivering"
        _evento(o, EVENTI["delivering"])
    o["progress"] = percento
    if percento >= 100:
        if o["status"] != "delivered":
            o["status"] = "delivered"
            _evento(o, EVENTI["delivered"])
    else:
        _evento(o, f"Delivery {percento}% complete")
    _salva(db)
    return o


def base_url() -> str:
    """https://host del bot: ORDERS_BASE_URL, altrimenti l'host della verifica OAuth."""
    esplicito = os.getenv("ORDERS_BASE_URL", "").strip().rstrip("/")
    if esplicito:
        return esplicito
    try:
        import verify_oauth
        redirect = verify_oauth._cfg()[2]
        if redirect:
            u = urlparse(redirect)
            return f"{u.scheme}://{u.netloc}"
    except Exception:
        pass
    return ""


def link(ordine: dict) -> str:
    return f"{base_url()}/order/{ordine['id']}"


# --- pagina pubblica -----------------------------------------------------------

def _pubblico(o: dict) -> dict:
    """Solo i campi che la pagina puo' mostrare (niente ID Discord)."""
    titolo, testo = STATI[o["status"]]
    if o["status"] == "delivered":
        progresso = 100
    elif o["status"] == "delivering":
        progresso = o.get("progress", 0)
    else:
        progresso = 0
    return {
        "id": o["id"], "product": o["product"], "detail": o["detail"], "price": o["price"],
        "status": o["status"], "title": titolo, "text": testo,
        "step": {"awaiting_payment": 2, "paid": 3, "delivering": 3, "delivered": 4}[o["status"]],
        "created": o["created"], "updated": o["updated"],
        "progress": progresso,
        "events": list(reversed(o.get("events", [])))[:20],
    }


_PAGINA = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#050806">
<title>Order tracker · Matrix</title>
<style>
:root{--bg:#050806;--card:rgba(12,20,15,.86);--line:rgba(46,232,138,.16);--green:#2EE88A;--amber:#ffb547;
--text:#f2f5f3;--muted:#8d9a92;--dim:#55625a}
*{box-sizing:border-box}html,body{margin:0}
body{min-height:100vh;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
padding:0 16px 40px}
canvas{position:fixed;inset:0;width:100%;height:100%;opacity:.22;z-index:0;pointer-events:none}
.wrap{position:relative;z-index:1;max-width:520px;margin:0 auto}
.top{height:4px;margin:0 -16px;background:linear-gradient(90deg,var(--green),#1b8f57 60%,transparent)}
header{display:flex;align-items:center;gap:12px;padding:22px 0 8px}
.logo{width:42px;height:42px;border-radius:12px;display:grid;place-items:center;background:#0d1a12;border:1px solid var(--line);
font-weight:900;color:var(--green);font-size:20px}
.brand b{display:block;font-size:20px;letter-spacing:.06em}.brand span{font-size:11px;letter-spacing:.3em;color:var(--muted)}
.kicker{margin:30px 0 10px;text-align:center;font-size:12px;letter-spacing:.42em;color:var(--accent);font-weight:700}
h1{margin:0;text-align:center;font-size:clamp(28px,8vw,40px);line-height:1.05;letter-spacing:.06em;font-weight:900}
.sub{margin:14px auto 0;max-width:420px;text-align:center;color:var(--muted);font-size:16px;line-height:1.5}
.card{margin-top:22px;padding:22px;border-radius:20px;background:var(--card);border:1px solid var(--line);
backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);box-shadow:0 24px 60px rgba(0,0,0,.5)}
.status{display:flex;align-items:center;gap:10px;font-size:13px;letter-spacing:.28em;font-weight:800;color:var(--accent)}
.dot{width:9px;height:9px;border-radius:50%;background:var(--accent);box-shadow:0 0 12px var(--accent);animation:pulse 1.6s infinite}
.ring{position:relative;width:190px;height:190px;margin:22px auto 6px}
.ring svg{width:100%;height:100%;transform:rotate(-90deg)}
.ring circle{fill:none;stroke-width:12}.ring .bg{stroke:#14231a}
.ring .fg{stroke:var(--accent);stroke-linecap:round;transition:stroke-dashoffset 1s ease;filter:drop-shadow(0 0 8px var(--accent))}
.ring .in{position:absolute;inset:0;display:grid;place-content:center;text-align:center}
.ring .in b{font-size:44px;font-weight:900;font-variant-numeric:tabular-nums}.ring .in span{font-size:11px;letter-spacing:.3em;color:var(--muted)}
.ev{list-style:none;margin:14px 0 0;padding:0}.ev li{display:flex;gap:12px;align-items:baseline;padding:10px 0;border-bottom:1px dashed var(--line)}
.ev li:last-child{border-bottom:0}.ev time{flex:none;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums;width:92px}
.ev span{font-size:15px}.ev li:first-child span{color:var(--accent);font-weight:700}
.grid{display:grid;grid-template-columns:1fr 1fr;border-radius:16px;overflow:hidden;border:1px solid var(--line)}
.cell{padding:16px;border-bottom:1px dashed var(--line)}.cell:nth-child(odd){border-right:1px dashed var(--line)}
.lab{font-size:11px;letter-spacing:.3em;color:var(--muted);font-weight:700}
.val{margin-top:8px;font-size:20px;font-weight:800}.val.big{font-size:30px;color:var(--green)}
.oid{grid-column:1/-1;border-bottom:0;border-right:0!important;display:flex;gap:12px;align-items:baseline}
.oid code{font-size:13px;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pill{display:inline-block;padding:7px 14px;border-radius:999px;border:1px solid var(--line);font-size:12px;letter-spacing:.3em;
font-weight:800;color:var(--green);background:rgba(46,232,138,.06)}
.steps{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:18px}
.bar{height:8px;border-radius:99px;background:#16241b}
.st.done .bar{background:var(--green)}.st.now .bar{background:var(--accent);animation:pulse 1.6s infinite}
.st b{display:block;margin-top:10px;font-size:13px;color:var(--dim)}.st i{font-style:normal;display:block;font-size:11px;letter-spacing:.12em;
margin-top:4px;color:var(--dim);font-weight:700}
.st.done b,.st.done i{color:var(--green)}.st.now b,.st.now i{color:var(--accent)}
.note{margin-top:16px;padding-top:14px;border-top:1px dashed var(--line);color:var(--muted);font-size:15px}
.live{display:flex;justify-content:center;align-items:center;gap:14px;margin-top:22px;font-size:12px;letter-spacing:.24em;color:var(--muted)}
.live .g{color:var(--green);font-weight:800}
button{font:inherit;font-size:12px;letter-spacing:.24em;font-weight:800;color:var(--text);background:transparent;
border:1px solid var(--line);border-radius:12px;padding:10px 14px;cursor:pointer}
footer{margin-top:26px;text-align:center;font-size:11px;letter-spacing:.3em;color:var(--dim)}
@keyframes pulse{50%{opacity:.45}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}canvas{display:none}}
</style></head>
<body style="--accent:#2EE88A"><canvas id="rain"></canvas><div class="wrap"><div class="top"></div>
<header><div class="logo">M</div><div class="brand"><b>MATRIX</b><span>ORDER TRACKER</span></div></header>
<div class="kicker">LIVE ORDER</div><h1 id="title"></h1><p class="sub" id="text"></p>
<section class="card"><div class="status"><span class="dot"></span><span id="badge"></span></div>
<div class="ring"><svg viewBox="0 0 200 200"><circle class="bg" cx="100" cy="100" r="84"/>
<circle class="fg" id="arc" cx="100" cy="100" r="84" stroke-dasharray="527.8" stroke-dashoffset="527.8"/></svg>
<div class="in"><b id="pct">0%</b><span>COMPLETE</span></div></div></section>
<section class="card"><div class="grid">
<div class="cell"><div class="lab">YOUR ORDER</div><div class="val" id="product"></div></div>
<div class="cell"><div class="lab">PRICE</div><div class="val big" id="price"></div></div>
<div class="cell"><div class="lab">DETAILS</div><div class="val" id="detail" style="font-size:16px"></div></div>
<div class="cell"><div class="lab">PLACED</div><div class="val" id="created" style="font-size:16px"></div></div>
<div class="cell oid"><span class="lab">ORDER</span><code id="oid"></code></div></div></section>
<section class="card"><span class="pill">YOUR DELIVERY</span><div class="steps" id="steps"></div>
<div class="note" id="note"></div></section>
<section class="card"><span class="pill">ACTIVITY</span><ul class="ev" id="events"></ul></section>
<div class="live"><span class="g">● LIVE</span><span id="ago">UPDATED NOW</span><button id="refresh">↻ REFRESH</button></div>
<footer>MATRIX · SECURITY · DELIVERY</footer></div>
<script>
var DATA=__DATA__,PASSI=__PASSI__,COLORI={awaiting_payment:'#ffb547',paid:'#2EE88A',delivering:'#2EE88A',delivered:'#2EE88A'},
BADGE={awaiting_payment:'AWAITING PAYMENT',paid:'PAYMENT CONFIRMED',delivering:'DELIVERING',delivered:'COMPLETED'},
NOTE={awaiting_payment:'Waiting for your payment — follow the instructions in your ticket.',
paid:'Payment received — your delivery starts shortly.',delivering:'Delivery in progress.',delivered:'Delivered — enjoy your order!'},last=Date.now();
function ora(t){return new Date(t*1000).toLocaleString([], {day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})}
function nb(t){return String(t).replace(/-/g,'\u2011')}
function eur(v){return '€'+Number(v).toFixed(2)}
function show(d){DATA=d;document.body.style.setProperty('--accent',COLORI[d.status]);
document.getElementById('title').textContent=d.title;document.getElementById('text').textContent=d.text;
document.getElementById('badge').textContent=BADGE[d.status];
var pct=d.progress;document.getElementById('pct').textContent=pct+'%';
document.getElementById('arc').style.strokeDashoffset=527.8*(1-pct/100);
var ev='';(d.events||[]).forEach(function(e){ev+='<li><time>'+ora(e.t)+'</time><span></span></li>'});
var ul=document.getElementById('events');ul.innerHTML=ev;
(d.events||[]).forEach(function(e,i){ul.children[i].querySelector('span').textContent=nb(e.text)});
document.getElementById('product').textContent=nb(d.product);document.getElementById('price').textContent=eur(d.price);
document.getElementById('detail').textContent=nb(d.detail);
document.getElementById('created').textContent=ora(d.created);
document.getElementById('oid').textContent=d.id;
var h='';PASSI.forEach(function(p,i){var n=i+1,cl=n<d.step||d.status==='delivered'?'done':n===d.step?'now':'';
h+='<div class="st '+cl+'"><div class="bar"></div><b>0'+n+'</b><i>'+p+'</i></div>'});
document.getElementById('steps').innerHTML=h;document.getElementById('note').textContent=d.status==='delivering'&&d.progress>0?'Delivery '+d.progress+'% complete — more on the way.':NOTE[d.status];last=Date.now();tick()}
function tick(){var s=Math.round((Date.now()-last)/1000);document.getElementById('ago').textContent=s<3?'UPDATED NOW':'UPDATED '+s+'S AGO'}
function load(){fetch(location.pathname+'.json',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(d){if(d)show(d)}).catch(function(){})}
document.getElementById('refresh').onclick=load;show(DATA);setInterval(load,10000);setInterval(tick,1000);
(function(){if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;var c=document.getElementById('rain'),x=c.getContext('2d'),s=16,d=[];
function r(){c.width=innerWidth;c.height=innerHeight;d=Array(Math.ceil(c.width/s)).fill(0).map(function(){return Math.random()*-60})}
r();addEventListener('resize',r);var ch='01アイウエオカキクケコサシスセソ';
setInterval(function(){x.fillStyle='rgba(5,8,6,.12)';x.fillRect(0,0,c.width,c.height);x.fillStyle=getComputedStyle(document.body).getPropertyValue('--accent');
x.font=s+'px monospace';d.forEach(function(y,i){x.fillText(ch[Math.random()*ch.length|0],i*s,y*s);d[i]=y*s>c.height&&Math.random()>.975?0:y+1})},70)})();
</script></body></html>"""


def _non_trovato() -> web.Response:
    return web.Response(status=404, content_type="text/html", text=(
        "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<body style='margin:0;min-height:100vh;display:grid;place-items:center;background:#050806;color:#8d9a92;"
        "font-family:system-ui'><p>Order not found.</p>"))


async def pagina(request: web.Request) -> web.Response:
    o = _carica().get(request.match_info["order_id"])
    if not o:
        return _non_trovato()
    dati = json.dumps(_pubblico(o)).replace("</", "<\\/")
    corpo = _PAGINA.replace("__DATA__", dati).replace("__PASSI__", json.dumps(PASSI))
    return web.Response(text=corpo, content_type="text/html", headers={"Cache-Control": "no-store"})


async def dati(request: web.Request) -> web.Response:
    o = _carica().get(request.match_info["order_id"])
    if not o:
        return web.json_response({"error": "not found"}, status=404)
    return web.json_response(_pubblico(o), headers={"Cache-Control": "no-store"})


def registra(app: web.Application) -> None:
    app.router.add_get("/order/{order_id}.json", dati)
    app.router.add_get("/order/{order_id}", pagina)
