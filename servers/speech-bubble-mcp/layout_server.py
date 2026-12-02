"""
layout_server.py -- a local page for placing bubbles by hand, shot by shot.

Each shot shows the frame its bubbles are held on, lettered exactly as the encode will letter it (the same plan()
and drawing code), with a handle over every bubble:
  * drag a bubble to move it                          -> its "at"
  * drag the small bar on its right edge to resize    -> its "max_width" (the text re-wraps)
  * drag the dot to move where its tail points        -> its "tail"
Every drop re-renders that shot and saves at once. The words are never edited here: they come from the author's
script, and this page only decides where they sit.

The layout file it reads and writes:
    {"project": "...", "lang": "en",
     "shots": [{"id": "14", "frame": "C:/.../hold/p14.png", "script": ["..."],
                "bubbles": [{"id": "p14_1", "kind": "speech", "text": "...", "tail": [x, y], "at": [x, y],
                             "max_width": 0.3}, ...]}]}
Positions are fractions of the frame. The preview is lettered at 1920x1080, the encode size, and then shrunk, so it
shows exactly what the video will.

    python layout_server.py <layout.json> [port]      -> http://127.0.0.1:<port>/   (default 8766)

Listens on 127.0.0.1 only, and serves only the frames named in the layout file.
"""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bubbles as bb  # noqa: E402
import store  # noqa: E402

PATH = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ""
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8766
PAGE_FILE = os.path.join(HERE, "layout_page.html")      # re-read per load, so page edits need no restart
PREVIEW_W, PREVIEW_H = 960, 540       # what the page shows
ENCODE_W, ENCODE_H = 1920, 1080       # what the bubbles are lettered at, the size every shot is encoded at
LOCK = threading.Lock()
RENDER_LOCK = threading.Lock()
FRAMES: dict[str, Image.Image] = {}


def load() -> dict:
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def save(doc: dict):
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PATH)


def frame(shot: dict) -> Image.Image:
    key = (shot["frame"], os.path.getmtime(shot["frame"]))     # a replaced hold frame shows on the next load
    if key not in FRAMES:
        with Image.open(shot["frame"]) as im:
            FRAMES[key] = im.convert("RGBA").resize((ENCODE_W, ENCODE_H), Image.LANCZOS)
    return FRAMES[key]


def render(doc: dict, shot: dict) -> tuple[bytes, list[dict]]:
    """The lettered preview of one shot, and each bubble's body box and tail as fractions of the frame.

    Lettered at the ENCODE size and only then shrunk for the page. Lettering the half-size frame directly does not
    scale: type sizes round and the padding does not shrink with the frame, so on episode 5 (2026-12-02) a bubble
    whose first line sat 10 px inside the top edge here sat 27 px ABOVE it in the video -- the author placed it by
    this page and lost the line."""
    style = bb.Style.from_dict(store.get_project(doc["project"]))
    W, H = ENCODE_W, ENCODE_H
    base = frame(shot)
    placed = bb.plan(shot["bubbles"], doc.get("lang", "en"), (W, H), style, image=base)
    img = Image.alpha_composite(base, bb.layer((W, H), placed)).convert("RGB")
    img = img.resize((PREVIEW_W, PREVIEW_H), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    boxes = []
    for b, p in zip(shot["bubbles"], placed):
        ex, ey = p.extents()
        boxes.append({"id": p.id, "kind": p.body.kind,
                      "box": [(p.cx - ex) / W, (p.cy - ey) / H, (p.cx + ex) / W, (p.cy + ey) / H],
                      "at": [round(p.cx / W, 4), round(p.cy / H, 4)],
                      "tail": b.get("tail") if isinstance(b.get("tail"), list) else None,
                      "max_width": b.get("max_width", style.max_width),
                      "lines": p.body.layout.lines})
    return buf.getvalue(), boxes


def find(doc, sid):
    for s in doc["shots"]:
        if str(s["id"]) == str(sid):
            return s
    raise KeyError(f"no shot {sid}")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            path = self.path.split("?")[0]
            if path == "/":
                with open(PAGE_FILE, encoding="utf-8") as f:
                    return self.send(200, f.read(), "text/html; charset=utf-8")
            if path == "/state":
                doc = load()
                return self.send(200, {"project": doc["project"], "lang": doc.get("lang", "en"), "path": PATH,
                                       "shots": [{"id": s["id"], "script": s.get("script", []),
                                                  "note": s.get("note", ""), "n": len(s["bubbles"])}
                                                 for s in doc["shots"]]})
            if path.startswith("/render/"):
                # one render at a time: two at once dropped connections (2026-11-30), and the page then waited forever
                with RENDER_LOCK:
                    doc = load()
                    shot = find(doc, path.rsplit("/", 1)[1])
                    jpg, boxes = render(doc, shot)
                return self.send(200, {"boxes": boxes, "image": "data:image/jpeg;base64,"
                                       + __import__("base64").b64encode(jpg).decode("ascii")})
            return self.send(404, {"error": "not found"})
        except Exception as e:
            traceback.print_exc()
            return self.send(500, {"error": str(e)})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/move":
                with LOCK:
                    doc = load()
                    shot = find(doc, body["shot"])
                    b = next(x for x in shot["bubbles"] if x["id"] == body["id"])
                    for k in ("at", "tail", "max_width"):
                        if k in body and body[k] is not None:
                            v = body[k]
                            b[k] = [round(float(v[0]), 4), round(float(v[1]), 4)] if isinstance(v, list) \
                                else max(0.08, min(0.95, round(float(v), 4)))
                    save(doc)
                jpg, boxes = render(doc, shot)
                return self.send(200, {"boxes": boxes, "image": "data:image/jpeg;base64,"
                                       + __import__("base64").b64encode(jpg).decode("ascii")})
            return self.send(404, {"error": "not found"})
        except Exception as e:
            traceback.print_exc()
            return self.send(500, {"error": str(e)})


def main() -> None:
    """Entry point, both for `python layout_server.py` and the installed `speech-bubble-layout`
    command; PATH and PORT are read from the command line when this module loads."""
    if not PATH or not os.path.isfile(PATH):
        sys.exit("usage: speech-bubble-layout <layout.json> [port]   (or: python layout_server.py ...)")
    print(f"http://127.0.0.1:{PORT}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()


if __name__ == "__main__":
    main()
