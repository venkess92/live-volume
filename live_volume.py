"""Live NSE volume dashboard. Python 3.9+, no pip installs.
Run:  python live_volume.py   (login user is "me", password is APP_PASSWORD)
Set UPSTOX_TOKEN (Analytics Token) for real data, else DEMO data is shown."""
import base64, gzip, hmac, json, os, random, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("UPSTOX_TOKEN", "").strip()
PASSWORD = os.environ.get("APP_PASSWORD", "")
PORT = int(os.environ.get("PORT", "8000"))
SYMBOLS = ["SWIGGY", "PATANJALI", "TMPV", "BSE", "NTPC", "CIPLA", "PNB", "CANBK",
           "GAIL", "BIOCON", "COFORGE", "COALINDIA"]   # edit this list
MASTER = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
QUOTES = "https://api.upstox.com/v3/market-quote/quotes?instrument_key="
keys, cache = {}, {"at": 0, "data": None}


def get(url, auth=False):
    head = {"Accept": "application/json", "User-Agent": "Mozilla/5.0"}
    if auth:
        head["Authorization"] = "Bearer " + TOKEN
    with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=20) as r:
        return r.read()


def load_keys():
    """Map each symbol to its equity key and nearest-expiry future key."""
    rows = json.loads(gzip.decompress(get(MASTER)))
    now = time.time() * 1000
    for s in SYMBOLS:
        eq = next((r["instrument_key"] for r in rows if r.get("segment") == "NSE_EQ"
                   and r.get("trading_symbol") == s), None)
        futs = [r for r in rows if r.get("segment") == "NSE_FO" and r.get("instrument_type") == "FUT"
                and r.get("underlying_symbol") == s and r.get("expiry", 0) > now]
        if eq:
            fut = min(futs, key=lambda r: r["expiry"])["instrument_key"] if futs else None
            keys[s] = (eq, fut)


def live():
    if not keys:
        load_keys()
    wanted = [k for pair in keys.values() for k in pair if k]
    raw = json.loads(get(QUOTES + urllib.parse.quote(",".join(wanted), safe=","), True))
    q = {v["instrument_token"]: v for v in raw["data"].values()}
    out = []
    for s, (eq, fut) in keys.items():
        e, f = q.get(eq), q.get(fut, {})
        if not e:
            continue
        prev = e["last_price"] - e["net_change"]
        out.append(dict(s=s, price=e["last_price"], pct=e["net_change"] / prev * 100 if prev else 0,
                        vol=e["volume"], vwap=e["average_price"], buy=e["total_buy_quantity"],
                        sell=e["total_sell_quantity"], oi=f.get("oi", 0), poi=f.get("previous_oi", 0)))
    return out


demo_state = {}
def demo():
    out = []
    for s in SYMBOLS:
        d = demo_state.setdefault(s, dict(base=random.randint(100, 2000), vol=random.randint(10**5, 10**7),
                                          poi=10**6, oi=10**6 + random.randint(-90000, 90000), move=random.uniform(-3, 3)))
        d["move"] += random.uniform(-.1, .1)
        d["vol"] += random.randint(0, 40000)
        price = d["base"] * (1 + d["move"] / 100)
        out.append(dict(s=s, price=price, pct=d["move"], vol=d["vol"], vwap=d["base"], buy=random.randint(1000, 90000),
                        sell=random.randint(1000, 90000), oi=d["oi"], poi=d["poi"]))
    return out


PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="apple-mobile-web-app-capable" content="yes">
<title>Live volume board</title><style>
:root{color-scheme:light dark;--bg:#f3f6f8;--ink:#14212b;--line:#cfd9e0;--up:#08785a;--down:#c0304a}
@media(prefers-color-scheme:dark){:root{--bg:#101b24;--ink:#e6eef3;--line:#2b3e4c;--up:#3fd0a3;--down:#ff7189}}
body{max-width:600px;margin:0 auto;padding:12px 14px env(safe-area-inset-bottom);background:var(--bg);color:var(--ink);font:16px system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);padding:8px 0}
input,select{font:16px system-ui;padding:10px;min-width:0;flex:1}.ctl{display:flex;gap:8px}
h1{font-size:20px;margin:0 0 4px}.row{border-top:1px solid var(--line);padding:10px 0}
.top{display:flex;justify-content:space-between;gap:8px;font-variant-numeric:tabular-nums}
.bar{height:12px;background:var(--line);margin:6px 0}.bar i{display:block;height:100%}
.up{color:var(--up)}.down{color:var(--down)}small{opacity:.8}</style>
<header><h1>Volume board</h1><p id="status">Loading...</p><div class="ctl"><input id="find" placeholder="Search stock"><select id="order"><option value="vol">Top volume</option><option value="pct">Top gainers</option></select></div></header><canvas id="flow" style="width:100%;height:380px" role="img" aria-label="Animated volume flow; details in the list below"></canvas><div id="list"></div><script>
let last={};
const n=x=>Math.round(x).toLocaleString('en-IN');
async function tick(){
 try{
  const d=await (await fetch('/data')).json();
  if(d.error) throw Error(d.error);
  const rows=d.rows.filter(r=>r.s.includes(find.value.trim().toUpperCase())).sort((a,b)=>b[order.value]-a[order.value]), max=Math.max(1,...rows.map(r=>r.vol));
  nodes=rows.map(r=>({s:r.s,up:r.pct>=0,pct:r.pct,size:Math.sqrt(r.vol/max),hit:last[r.s]!==undefined&&r.vol>last[r.s]?performance.now():0}));
  list.innerHTML=rows.map(r=>{
   const up=r.pct>=0, c=up?'up':'down', added=last[r.s]===undefined?0:r.vol-last[r.s];
   last[r.s]=r.vol;
   const oc=r.poi?(r.oi-r.poi)/r.poi*100:null;
   const tag=oc===null?'No OI':up?(oc>=0?'Long build-up':'Short covering'):(oc>=0?'Short build-up':'Long unwinding');
   return `<div class="row"><div class="top"><b>${r.s}</b><span class="${c}">${r.price.toFixed(2)} (${r.pct.toFixed(2)}%)</span></div>
   <div class="bar"><i style="width:${r.vol/max*100}%;background:var(--${c})"></i></div>
   <div class="top"><span>Vol ${n(r.vol)}</span><span>+${n(added)} new</span></div>
   <small>${tag}${oc===null?'':' (OI '+oc.toFixed(1)+'%)'}, ${r.price>=r.vwap?'above':'below'} VWAP. Pending buy ${n(r.buy)}, sell ${n(r.sell)}</small></div>`}).join('');
  status.textContent=(d.demo?'DEMO data (random, not real). ':'Upstox data. ')+'Updated '+new Date().toLocaleTimeString();
 }catch(e){status.textContent='Update failed, numbers may be old: '+e.message}
 setTimeout(tick,3000);
}
const status=document.getElementById('status'),find=document.getElementById('find');tick();

// Animation: volume streams from the centre to each stock
let nodes=[];
const cv=document.getElementById('flow'), g=cv.getContext('2d');
const still=matchMedia('(prefers-reduced-motion: reduce)').matches;
function draw(t){
 const w=cv.clientWidth,h=380,d=devicePixelRatio||1;
 if(cv.width!==Math.round(w*d)){cv.width=Math.round(w*d);cv.height=h*d}
 g.setTransform(d,0,0,d,0,0);g.clearRect(0,0,w,h);
 const css=getComputedStyle(document.documentElement), col=k=>css.getPropertyValue(k).trim();
 const up=col('--up'),down=col('--down'),ink=col('--ink'),cx=w/2,cy=h/2;
 nodes.forEach((o,i)=>{
  const a=i/nodes.length*Math.PI*2-Math.PI/2;
  const x=cx+Math.cos(a)*(w/2-38), y=cy+Math.sin(a)*(h/2-42);
  const mx=(cx+x)/2-Math.sin(a)*45, my=(cy+y)/2+Math.cos(a)*45, c=o.up?up:down;
  g.strokeStyle=g.fillStyle=c;g.globalAlpha=.3;g.lineWidth=1+o.size*4;
  g.beginPath();g.moveTo(cx,cy);g.quadraticCurveTo(mx,my,x,y);g.stroke();
  g.globalAlpha=1;
  for(let k=0;k<5;k++){
   const p=((still?0:t*(.00012+o.size*.00025))+k/5)%1, q=1-p;
   g.beginPath();g.arc(q*q*cx+2*q*p*mx+p*p*x, q*q*cy+2*q*p*my+p*p*y, 1.5+o.size*2,0,7);g.fill();
  }
  const age=(performance.now()-o.hit)/900, r=18+o.size*16;
  if(o.hit&&age<1&&!still){g.globalAlpha=1-age;g.lineWidth=2;g.beginPath();g.arc(x,y,r+age*14,0,7);g.stroke()}
  g.globalAlpha=.22;g.beginPath();g.arc(x,y,r,0,7);g.fill();
  g.globalAlpha=1;g.lineWidth=1.5;g.stroke();
  g.fillStyle=ink;g.textAlign='center';g.font='600 10px system-ui';g.fillText(o.s,x,y);
  g.fillText((o.up?'+':'')+o.pct.toFixed(1)+'%',x,y+12);
 });
 const ups=nodes.filter(o=>o.up).length;
 g.textAlign='center';g.font='700 22px system-ui';
 g.fillStyle=up;g.fillText('▲ '+ups,cx,cy-6);
 g.fillStyle=down;g.fillText('▼ '+(nodes.length-ups),cx,cy+22);
 requestAnimationFrame(draw);
}
requestAnimationFrame(draw);
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = b"Basic " + base64.b64encode(("me:" + PASSWORD).encode())
        if PASSWORD and not hmac.compare_digest(self.headers.get("Authorization", "").encode("latin-1"), ok):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="board"')
            self.end_headers()
            return
        if self.path == "/data":
            try:
                if time.time() - cache["at"] > 2:
                    cache.update(data=live() if TOKEN else demo(), at=time.time())
                body = {"rows": cache["data"], "demo": not TOKEN}
            except Exception as ex:
                body = {"error": str(ex)}
            data, kind = json.dumps(body).encode(), "application/json"
        else:
            data, kind = PAGE.encode(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if TOKEN and not PASSWORD:
        raise SystemExit("Set APP_PASSWORD before using a real token")
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80)); ip = sock.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    print("On your phone (same Wi-Fi) open http://%s:%d" % (ip, PORT), "(live)" if TOKEN else "(DEMO data)")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
