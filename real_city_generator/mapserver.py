"""Local web server hosting the area picker map (Leaflet + OSM tiles)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_server = None
_thread = None
_pending = []          # selections posted by the page, consumed by Blender
_current = {"bbox": None}
_lock = threading.Lock()

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Real City Generator - Pick Area</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
:root{--bg:#1d1f22;--panel:#2a2d31;--fg:#e8e8e8;--mut:#9aa0a6;--acc:#f0a030;--ok:#5cb85c;--bad:#e0605a}
html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,sans-serif}
#map{position:absolute;inset:0}
#panel{position:absolute;z-index:1000;top:12px;left:56px;width:330px;max-width:calc(100% - 80px);background:var(--panel);
 border-radius:10px;padding:14px;box-shadow:0 6px 24px #0008}
h1{font-size:15px;margin:0 0 10px}
input,select,button{font:inherit;border-radius:6px;border:1px solid #444;background:#1d1f22;color:var(--fg);padding:7px 9px}
.row{display:flex;gap:6px;margin:6px 0}.row>*{flex:1}
button{cursor:pointer;background:#3a3e44}button:hover{background:#474c53}
button.primary{background:var(--acc);color:#1d1f22;border:none;font-weight:600}
button.on{outline:2px solid var(--acc)}
#info{color:var(--mut);font-size:13px;margin-top:6px}#info b{color:var(--fg)}
#msg{margin-top:8px;font-size:13px;min-height:18px}
.warn{color:var(--bad)}.good{color:var(--ok)}
#results{max-height:160px;overflow:auto;margin-top:4px}
#results div{padding:5px 6px;cursor:pointer;border-radius:4px;font-size:13px}#results div:hover{background:#3a3e44}
.attr{font-size:11px;color:var(--mut);margin-top:8px}
</style></head><body>
<div id="map"></div>
<div id="panel">
 <h1>Real City Generator</h1>
 <div class="row"><input id="q" placeholder="Search a place (e.g. Shibuya, Tokyo)"><button id="go" style="flex:0 0 auto">Search</button></div>
 <div id="results"></div>
 <div class="row">
  <select id="preset"><option value="">Presets...</option></select>
  <select id="size"><option value="0.5">0.5 km</option><option value="1" selected>1 km</option>
   <option value="2">2 km</option><option value="3">3 km</option><option value="4">4 km</option></select>
 </div>
 <div class="row"><button id="draw">Drag a box</button><button id="center">Box at map center</button></div>
 <div id="info">No area selected</div>
 <div class="row"><button class="primary" id="send" disabled>Send to Blender</button></div>
 <div id="msg"></div>
 <div class="attr">Map data &copy; OpenStreetMap contributors. Max area 4 &times; 4 km.</div>
</div>
<script>
const PRESETS = __PRESETS__;
const MAXKM = 4.0;
const map = L.map('map',{zoomControl:true}).setView([35.6595,139.7005],15);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,
  attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);
let rect=null, bbox=null, drawing=false, start=null;
const $=id=>document.getElementById(id);
function kmSize(b){const lat=(b[0]+b[2])/2;return[(b[3]-b[1])*111.32*Math.cos(lat*Math.PI/180),(b[2]-b[0])*110.57]}
function setBox(b){
  let [w,h]=kmSize(b);
  if(w>MAXKM||h>MAXKM){ // shrink around center
    const cl=(b[0]+b[2])/2, cn=(b[1]+b[3])/2;
    const sw=Math.min(w,MAXKM)/w, sh=Math.min(h,MAXKM)/h;
    const dl=(b[2]-b[0])/2*sh, dn=(b[3]-b[1])/2*sw; b=[cl-dl,cn-dn,cl+dl,cn+dn];[w,h]=kmSize(b);
    $('msg').innerHTML='<span class="warn">Clamped to 4 km</span>';
  }
  bbox=b;
  if(rect) rect.setBounds([[b[0],b[1]],[b[2],b[3]]]);
  else rect=L.rectangle([[b[0],b[1]],[b[2],b[3]]],{color:'#f0a030',weight:2,fillOpacity:.12}).addTo(map);
  $('info').innerHTML=`<b>${w.toFixed(2)} &times; ${h.toFixed(2)} km</b><br>S ${b[0].toFixed(5)} W ${b[1].toFixed(5)}<br>N ${b[2].toFixed(5)} E ${b[3].toFixed(5)}`;
  $('send').disabled=false;
}
function boxAt(lat,lon,km){const dl=km/2/110.57, dn=km/2/(111.32*Math.cos(lat*Math.PI/180));return[lat-dl,lon-dn,lat+dl,lon+dn]}
PRESETS.forEach((p,i)=>{const o=document.createElement('option');o.value=i;o.textContent=p.name;$('preset').appendChild(o)});
$('preset').onchange=e=>{const p=PRESETS[e.target.value];if(!p)return;const b=boxAt(p.lat,p.lon,p.km);setBox(b);fit(b)};
$('center').onclick=()=>{const c=map.getCenter();setBox(boxAt(c.lat,c.lng,parseFloat($('size').value)))};
$('draw').onclick=()=>{drawing=!drawing;$('draw').classList.toggle('on',drawing);
  if(drawing){map.dragging.disable();$('msg').textContent='Drag on the map to draw the area'}else map.dragging.enable()};
map.on('mousedown',e=>{if(!drawing)return;start=e.latlng});
map.on('mousemove',e=>{if(!drawing||!start)return;const a=start,b=e.latlng;
  setBox([Math.min(a.lat,b.lat),Math.min(a.lng,b.lng),Math.max(a.lat,b.lat),Math.max(a.lng,b.lng)])});
map.on('mouseup',()=>{if(!drawing)return;start=null;drawing=false;$('draw').classList.remove('on');map.dragging.enable();$('msg').textContent=''});
async function search(){
  const q=$('q').value.trim(); if(!q) return; $('results').textContent='Searching...';
  try{const r=await fetch('https://nominatim.openstreetmap.org/search?format=json&limit=6&q='+encodeURIComponent(q));
    const js=await r.json(); $('results').innerHTML='';
    if(!js.length) $('results').textContent='No results';
    js.forEach(x=>{const d=document.createElement('div');d.textContent=x.display_name;d.onclick=()=>{
      const lat=+x.lat, lon=+x.lon; map.setView([lat,lon],15); setBox(boxAt(lat,lon,parseFloat($('size').value))); $('results').innerHTML=''};
      $('results').appendChild(d)});
  }catch(e){$('results').textContent='Search failed: '+e}
}
$('go').onclick=search; $('q').onkeydown=e=>{if(e.key==='Enter')search()};
$('send').onclick=async()=>{
  try{const r=await fetch('/select',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bbox})});
    $('msg').innerHTML=r.ok?'<span class="good">Sent! Switch to Blender and press "Generate City".</span>':'<span class="warn">Blender did not accept the area</span>';
  }catch(e){$('msg').innerHTML='<span class="warn">Blender is not reachable. Is it still running?</span>'}
};
function fit(b){map.invalidateSize();map.fitBounds([[b[0],b[1]],[b[2],b[3]]],{padding:[40,40],maxZoom:17})}
fetch('/current').then(r=>r.json()).then(js=>{if(js.bbox){setBox(js.bbox);fit(js.bbox);setTimeout(()=>fit(js.bbox),300)}}).catch(()=>{});
window.addEventListener('resize',()=>map.invalidateSize());
</script></body></html>
"""


class _Handler(BaseHTTPRequestHandler):
    presets_json = "[]"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE.replace("__PRESETS__", self.presets_json), "text/html")
        elif self.path == "/current":
            with _lock:
                self._send(200, json.dumps(_current))
        else:
            self._send(404, "{}")

    def do_POST(self):
        if self.path != "/select":
            return self._send(404, "{}")
        try:
            n = min(int(self.headers.get("Content-Length", "0")), 10000)
            js = json.loads(self.rfile.read(n))
            b = [float(v) for v in js["bbox"]]
            if len(b) != 4 or not (-90 <= b[0] < b[2] <= 90 and -180 <= b[1] < b[3] <= 180):
                raise ValueError("bad bbox")
        except Exception as e:
            return self._send(400, json.dumps({"error": str(e)}))
        with _lock:
            _pending.append(b)
            _current["bbox"] = b
        self._send(200, '{"ok":true}')


def start(presets, current_bbox=None):
    """Start (or reuse) the server; returns its URL."""
    global _server, _thread
    _Handler.presets_json = json.dumps(presets)
    with _lock:
        _current["bbox"] = list(current_bbox) if current_bbox else None
    if _server is None:
        _server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        _thread = threading.Thread(target=_server.serve_forever, daemon=True)
        _thread.start()
    return "http://127.0.0.1:%d/" % _server.server_address[1]


def pop_selection():
    with _lock:
        if _pending:
            b = _pending[-1]
            _pending.clear()
            return b
    return None


def stop():
    global _server, _thread
    if _server is not None:
        _server.shutdown()
        _server.server_close()
        _server = None
        _thread = None
