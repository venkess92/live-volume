"""Live NSE volume dashboard. Python 3.9+, no pip installs.
Run:  python live_volume.py   (login user is "me", password is APP_PASSWORD)
Set UPSTOX_TOKEN (Analytics Token) for real data, (no token, no data)."""
import base64, gzip, hmac, json, os, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("UPSTOX_TOKEN", "").strip()
PASSWORD = os.environ.get("APP_PASSWORD", "")
PORT = int(os.environ.get("PORT", "8000"))
MASTER = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
QUOTES = "https://api.upstox.com/v3/market-quote/quotes?instrument_key="
keys, hist, cache = {}, {}, {"at": 0, "data": None}


def get(url, auth=False):
    head = {"Accept": "application/json", "User-Agent": "Mozilla/5.0"}
    if auth:
        head["Authorization"] = "Bearer " + TOKEN
    with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=20) as r:
        return r.read()


def load_keys():
    """Every NSE F&O stock: equity key and nearest-expiry future key."""
    rows = json.loads(gzip.decompress(get(MASTER)))
    now = time.time() * 1000
    eq = {r["trading_symbol"]: r["instrument_key"] for r in rows if r.get("segment") == "NSE_EQ"}
    futs = [r for r in rows if r.get("segment") == "NSE_FO" and r.get("instrument_type") == "FUT"
            and r.get("expiry", 0) > now and r.get("underlying_symbol") in eq]
    for r in sorted(futs, key=lambda r: r["expiry"]):
        keys.setdefault(r["underlying_symbol"], (eq[r["underlying_symbol"]], r["instrument_key"]))


def live():
    if not keys:
        load_keys()
    wanted = [k for pair in keys.values() for k in pair if k]
    q = {}
    for i in range(0, len(wanted), 200):
        raw = json.loads(get(QUOTES + urllib.parse.quote(",".join(wanted[i:i + 200]), safe=","), True))
        q.update({v["instrument_token"]: v for v in raw["data"].values()})
    out = []
    for s, (eq, fut) in keys.items():
        e, f = q.get(eq), q.get(fut, {})
        if not e:
            continue
        prev = e["last_price"] - e["net_change"]
        out.append(dict(s=s, price=e["last_price"], pct=e["net_change"] / prev * 100 if prev else 0,
                        vol=e["volume"], vwap=e["average_price"], buy=e["total_buy_quantity"],
                        sell=e["total_sell_quantity"], oi=f.get("oi", 0), poi=f.get("previous_oi", 0)))
    now = time.time()
    for r in out:
        h = hist.setdefault(r["s"], [])
        if h and now - h[-1][0] > 6 * 3600:
            h.clear()
        if not h or now - h[-1][0] >= 15:
            h.append((now, round(r["pct"], 2)))
            del h[:-240]
    top = sorted(out, key=lambda r: abs(r["pct"]), reverse=True)[:20]
    return [dict(r, h=hist[r["s"]] + [(now, round(r["pct"], 2))]) for r in top]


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
<header><h1>Volume board</h1><p id="status">Loading...</p><div class="ctl"><input id="find" placeholder="Search stock"><select id="order"><option value="move">Biggest move</option><option value="vol">Top volume</option></select></div></header><canvas id="flow" style="width:100%;height:460px" role="img" aria-label="Timeline of percent change for the top movers; details in the list below"></canvas><div id="list"></div><script>
let last={};
const n=x=>Math.round(x).toLocaleString('en-IN');
async function tick(){
 try{
  const d=await (await fetch('/data')).json();
  if(d.error) throw Error(d.error);
  const rows=d.rows.filter(r=>r.s.includes(find.value.trim().toUpperCase())).sort((a,b)=>order.value==='vol'?b.vol-a.vol:Math.abs(b.pct)-Math.abs(a.pct)), max=Math.max(1,...rows.map(r=>r.vol));
  lines=d.rows;
  list.innerHTML=rows.map(r=>{
   const up=r.pct>=0, c=up?'up':'down', added=last[r.s]===undefined?0:r.vol-last[r.s];
   last[r.s]=r.vol;
   const oc=r.poi?(r.oi-r.poi)/r.poi*100:null;
   const tag=oc===null?'No OI':up?(oc>=0?'Long build-up':'Short covering'):(oc>=0?'Short build-up':'Long unwinding');
   return `<div class="row"><div class="top"><b>${r.s}</b><span class="${c}">${r.price.toFixed(2)} (${r.pct.toFixed(2)}%)</span></div>
   <div class="bar"><i style="width:${r.vol/max*100}%;background:var(--${c})"></i></div>
   <div class="top"><span>Vol ${n(r.vol)}</span><span>+${n(added)} new</span></div>
   <small>${tag}${oc===null?'':' (OI '+oc.toFixed(1)+'%)'}, ${r.price>=r.vwap?'above':'below'} VWAP. Pending buy ${n(r.buy)}, sell ${n(r.sell)}</small></div>`}).join('');
  status.textContent='Top 20 movers, Upstox data. '+'Updated '+new Date().toLocaleTimeString();
 }catch(e){status.textContent='Update failed, numbers may be old: '+e.message}
 setTimeout(tick,3000);
}
const status=document.getElementById('status'),find=document.getElementById('find');tick();

// Timeline: each stock branches off the 0% line (previous close)
let lines=[];
const cv=document.getElementById('flow'), g=cv.getContext('2d');
const still=matchMedia('(prefers-reduced-motion: reduce)').matches;
function draw(t){
 const w=cv.clientWidth,h=460,d=devicePixelRatio||1;
 if(cv.width!==Math.round(w*d)){cv.width=Math.round(w*d);cv.height=h*d}
 g.setTransform(d,0,0,d,0,0);g.clearRect(0,0,w,h);
 const css=getComputedStyle(document.documentElement),col=k=>css.getPropertyValue(k).trim();
 const times=lines.flatMap(l=>l.h.map(p=>p[0])),t0=Math.min(...times),t1=Math.max(...times,t0+60);
 const top=Math.max(1,...lines.flatMap(l=>l.h.map(p=>Math.abs(p[1]))));
 const X=s=>56+(s-t0)/(t1-t0)*(w-146),Y=v=>225-v/top*200;
 g.strokeStyle=col('--ink');g.lineWidth=4;g.beginPath();g.moveTo(0,225);g.lineTo(w-90,225);g.stroke();
 let labels=[];
 lines.forEach((l,i)=>{
  const c=col(l.pct>=0?'--up':'--down'),pts=l.h.map(p=>[X(p[0]),Y(p[1])]);
  const path=()=>{g.beginPath();g.moveTo(8,225);g.bezierCurveTo(34,225,30,pts[0][1],pts[0][0],pts[0][1]);pts.forEach(p=>g.lineTo(p[0],p[1]))};
  g.strokeStyle=c;g.globalAlpha=.18;g.lineWidth=6;path();g.stroke();
  g.globalAlpha=.85;g.lineWidth=1.4;path();g.stroke();
  if(!still){g.globalAlpha=1;g.lineWidth=2.5;g.setLineDash([14,500]);g.lineDashOffset=-((t*.09+i*67)%514);path();g.stroke();g.setLineDash([])}
  const end=pts[pts.length-1];g.globalAlpha=1;g.fillStyle=c;
  g.beginPath();g.arc(end[0],end[1],3,0,7);g.fill();
  labels.push({y:end[1],end,c,text:l.s+' '+(l.pct>0?'+':'')+l.pct.toFixed(1)+'%'});
 });
 labels.sort((a,b)=>a.y-b.y);
 labels.forEach((l,i)=>l.ly=Math.max(l.y,i?labels[i-1].ly+13:8));
 for(let i=labels.length-1,max=434;i>=0;i--,max-=13)labels[i].ly=Math.min(labels[i].ly,max);
 g.font='600 10px system-ui';g.textAlign='left';
 labels.forEach(l=>{g.fillStyle=l.c;g.fillText(l.text,w-86,l.ly+3)});
 if(lines.length){
  const clock=s=>new Date(s*1000).toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit'});
  g.fillStyle=col('--ink');g.fillText(clock(t0),56,455);g.textAlign='right';g.fillText(clock(t1),w-90,455);
 }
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
                    if not TOKEN:
                        raise RuntimeError("UPSTOX_TOKEN is not set in Render Environment")
                    cache.update(data=live(), at=time.time())
                body = {"rows": cache["data"]}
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
    print("On your phone (same Wi-Fi) open http://%s:%d" % (ip, PORT), "(live)" if TOKEN else "(no token)")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
