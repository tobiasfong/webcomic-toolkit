"""A local review page for an episode file (see episode.py): every frame on one page, grouped by section, with
the script lines it carries and the author's staging line. Approve picks a render and copies it to
approved/pNN.png; Reroll queues a fresh seed, which a worker thread renders one at a time (ComfyUI is serial)
while the page refreshes itself. Notes are saved with the frame, for edits that need a person (box edits).

    python tools/review_server.py <episode.json> [port]     -> http://127.0.0.1:<port>/   (default 8765)

Listens on 127.0.0.1 only. Serves images from the episode folder and nowhere else.
"""
import json
import mimetypes
import os
import queue
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import episode  # noqa: E402

PATH = os.path.abspath(sys.argv[1])
EP_DIR = os.path.dirname(PATH)
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
JOBS: "queue.Queue[int]" = queue.Queue()
ERRORS: dict[int, str] = {}


def worker():
    while True:
        no = JOBS.get()
        try:
            episode.render(PATH, no)
            ERRORS.pop(no, None)
        except Exception as e:  # keep the worker alive; show the failure on the card
            ERRORS[no] = f"{type(e).__name__}: {e}"
            traceback.print_exc()
        finally:
            JOBS.task_done()


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Frame review</title>
<style>
:root{--bg:#f6f5f3;--card:#fff;--ink:#1d1c1a;--mute:#6b6862;--line:#e2dfda;--ok:#2f7d4f;--warn:#b26a00;--accent:#3a5bd9}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#21201e;--ink:#ecebe8;--mute:#a19d96;--line:#34322f;--ok:#5fbf86;--warn:#e0a040;--accent:#8aa2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header b{font-size:17px}.counts{color:var(--mute)}label{color:var(--mute)}
main{padding:16px;max-width:1500px;margin:0 auto}h2{margin:28px 0 10px;font-size:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(440px,1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;display:flex;flex-direction:column}
.card img.main{width:100%;aspect-ratio:16/9;object-fit:contain;background:#000;display:block;cursor:zoom-in}
.ph{aspect-ratio:16/9;display:grid;place-items:center;color:var(--mute);background:var(--line)}
.body{padding:10px 12px;display:flex;flex-direction:column;gap:6px}
.top{display:flex;justify-content:space-between;align-items:center}.no{font-weight:700}
.st{font-size:12px;padding:2px 8px;border-radius:99px;border:1px solid var(--line);color:var(--mute)}
.st.approved{color:var(--ok);border-color:var(--ok)}.st.review{color:var(--accent);border-color:var(--accent)}
.st.rendering,.st.queued,.st.reroll{color:var(--warn);border-color:var(--warn)}
.script{margin:0;padding-left:18px;font-size:14px}.staging{color:var(--mute);font-size:13px;font-style:italic}
.thumbs{display:flex;gap:6px;flex-wrap:wrap}.thumbs img{height:46px;border-radius:4px;border:2px solid transparent;cursor:pointer}
.thumbs img.sel{border-color:var(--accent)}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
button{font:inherit;padding:6px 12px;border-radius:7px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
button.ok{background:var(--ok);border-color:var(--ok);color:#fff}textarea{width:100%;font:inherit;font-size:13px;min-height:2.4em;padding:6px;border-radius:6px;border:1px solid var(--line);background:var(--bg);color:var(--ink)}
.err{color:#c0392b;font-size:12px}#zoom{position:fixed;inset:0;background:rgba(0,0,0,.9);display:none;place-items:center;z-index:9}#zoom img{max-width:98vw;max-height:96vh}
</style></head><body>
<header><b id="title">Frame review</b><span class="counts" id="counts"></span>
<label><input type="checkbox" id="only"> only frames waiting for me</label></header>
<main id="main"></main><div id="zoom" onclick="this.style.display='none'"><img></div>
<script>
let state=null, sel={};
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const only=document.getElementById('only');
try{only.checked=localStorage.getItem('only')==='1'}catch(e){}
only.onchange=()=>{try{localStorage.setItem('only',only.checked?'1':'0')}catch(e){};draw()};
async function post(url,body){await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});await load()}
async function load(){const r=await fetch('/state');state=await r.json();draw()}
function draw(){
  if(!state)return;const ep=state.episode;document.getElementById('title').textContent=(ep.project||'')+' '+(ep.episode||'')+' frame review';
  const c={};ep.frames.forEach(f=>c[f.status]=(c[f.status]||0)+1);
  document.getElementById('counts').textContent=Object.entries(c).map(([k,v])=>v+' '+k).join(' · ');
  const notes={};document.querySelectorAll('textarea[data-no]').forEach(t=>{if(document.activeElement===t||t.dataset.dirty)notes[t.dataset.no]=t.value});
  const main=document.getElementById('main');let html='';
  for(const [sec,title] of Object.entries(ep.sections||{'':''})){
    const fs=ep.frames.filter(f=>(f.section||'')===sec&&(!only.checked||['review','rendering','queued','reroll'].includes(f.status)));
    if(!fs.length)continue;html+=`<h2>${esc(sec)} · ${esc(title)}</h2><div class="grid">`;
    for(const f of fs){
      const rs=f.renders||[];const i=sel[f.no]??rs.length-1;const cur=f.reuse?null:(f.status==='approved'&&f.approved&&sel[f.no]===undefined?f.approved:(rs[i]||{}).file);
      const img=f.reuse?`<div class="ph">reuses picture ${f.reuse}</div>`:cur?`<img class="main" src="/img/${esc(cur)}?v=${rs.length}" onclick="zoom(this.src)">`:`<div class="ph">${esc(f.status)}</div>`;
      const thumbs=rs.length>1?`<div class="thumbs">${rs.map((r,j)=>`<img src="/img/${esc(r.file)}" class="${j===i?'sel':''}" title="${esc(r.kind||'')} ${esc(r.seed||'')}" onclick="pick(${f.no},${j})">`).join('')}</div>`:'';
      const busy=['rendering','queued'].includes(f.status);
      html+=`<div class="card">${img}<div class="body"><div class="top"><span class="no">Picture ${f.no}</span><span class="st ${esc(f.status)}">${esc(f.status)}</span></div>
      ${thumbs}<ul class="script">${(f.script||[]).map(l=>`<li>${esc(l)}</li>`).join('')}</ul><div class="staging">${esc(f.staging)}</div>
      ${state.errors[f.no]?`<div class="err">${esc(state.errors[f.no])}</div>`:''}
      ${f.reuse?'':`<div class="row"><button class="ok" ${rs.length&&!busy?'':'disabled'} onclick="post('/approve',{no:${f.no},index:${i}})">Approve this one</button>
      <button ${busy?'disabled':''} onclick="post('/reroll',{no:${f.no}})">${rs.length?'Reroll':'Render'}</button></div>
      <textarea data-no="${f.no}" placeholder="Note (what to fix)" oninput="this.dataset.dirty=1">${esc(notes[f.no]??f.notes??'')}</textarea>
      <div class="row"><button onclick="saveNote(${f.no})">Save note</button></div>`}</div></div>`}
    html+='</div>'}
  main.innerHTML=html}
function pick(no,j){sel[no]=j;draw()}
function zoom(src){const z=document.getElementById('zoom');z.querySelector('img').src=src;z.style.display='grid'}
async function saveNote(no){const t=document.querySelector(`textarea[data-no="${no}"]`);delete t.dataset.dirty;await post('/note',{no,note:t.value})}
load();setInterval(()=>{if(!document.querySelector('textarea[data-dirty]')&&!document.activeElement.matches('textarea'))load()},4000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/state":
            return self._send(200, json.dumps({"episode": episode.load(PATH), "errors": ERRORS}))
        if self.path.startswith("/img/"):
            rel = self.path[5:].split("?")[0]
            full = os.path.abspath(os.path.join(EP_DIR, rel))
            if not full.startswith(EP_DIR + os.sep) or not os.path.isfile(full):
                return self._send(404, "not found", "text/plain")
            with open(full, "rb") as f:
                return self._send(200, f.read(), mimetypes.guess_type(full)[0] or "application/octet-stream")
        self._send(404, "not found", "text/plain")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        no = int(body.get("no", 0))
        if self.path == "/approve":
            episode.approve(PATH, no, int(body.get("index", -1)))
        elif self.path == "/reroll":
            episode.update(PATH, no, status="queued")
            JOBS.put(no)
        elif self.path == "/note":
            episode.update(PATH, no, notes=str(body.get("note", "")))
        else:
            return self._send(404, "{}")
        self._send(200, "{}")


if __name__ == "__main__":
    for f in episode.load(PATH)["frames"]:          # resume anything left queued by a previous run
        if f.get("status") in ("queued", "rendering"):
            JOBS.put(f["no"])
    threading.Thread(target=worker, daemon=True).start()
    print(f"review page: http://127.0.0.1:{PORT}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
