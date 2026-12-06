"""
tools/review_server.py — the local review page for an episode of stills (episode.py).

Every picture on one page, grouped by section, with the script lines it carries and the author's staging line.
  * Approve picks a version and copies it to approved/pNN.png; the card then shows only that picture.
  * Reroll queues a fresh seed for a worker that renders one at a time (ComfyUI is serial). A clicked reroll goes
    to the FRONT of the line: the author is waiting on that card, nobody is waiting on the rest.
  * A reroll asked for while the author's note is not yet applied is HELD for Claude to apply it first.
  * Notes save as he types; "Needs a fix" keeps the picture and asks for a repair, said in the note.
  * Claude's own check shows on each card ("✓ Claude checked it", what was fixed).

    python tools/review_server.py <episode.json> [port]     -> http://127.0.0.1:<port>/   (default 8765)

Started by the server's open_review tool, DETACHED and windowless, so it outlives the MCP process and never
puts a console window over the author's work. Listens on 127.0.0.1 only and serves images from the episode
folder and nowhere else.
"""
from __future__ import annotations

import collections
import importlib
import json
import mimetypes
import os
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import episode  # noqa: E402

PATH = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ""
EP_DIR = os.path.dirname(PATH)
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
PAGE_FILE = os.path.join(HERE, "review_page.html")       # re-read per load, so page edits need no restart
ERRORS: dict[int, str] = {}
QUEUE: "collections.deque[int]" = collections.deque()
CURRENT: list[int] = []          # the picture the worker is rendering right now
AGAIN: set[int] = set()           # asked for again while it was rendering: queue it once that render ends
WAKE = threading.Condition()


def enqueue(no: int, front: bool = False) -> None:
    with WAKE:
        if no in CURRENT:
            AGAIN.add(no)
            return
        if no in QUEUE:
            QUEUE.remove(no)
        (QUEUE.appendleft if front else QUEUE.append)(no)
        WAKE.notify()


def worker() -> None:
    while True:
        with WAKE:
            while not QUEUE:
                WAKE.wait()
            no = QUEUE.popleft()
            CURRENT[:] = [no]
        try:
            importlib.reload(episode)      # prompt-building changes take effect without restarting the page
            episode.render(PATH, no)
            ERRORS.pop(no, None)
        except Exception as e:             # keep the worker alive; show the failure on the card
            ERRORS[no] = f"{type(e).__name__}: {e}"
            traceback.print_exc()
        finally:
            with WAKE:
                CURRENT[:] = []
                if no in AGAIN:
                    AGAIN.discard(no)
                    QUEUE.appendleft(no)
                    WAKE.notify()


def state() -> dict:
    ep = episode.load(PATH)
    for f in ep["frames"]:
        for r in f.get("renders", []):
            # the file's own time, so a picture saved again under the same name shows its new version (a fix
            # overwritten in place once stayed invisible behind the browser's copy)
            p = os.path.join(EP_DIR, r["file"])
            r["v"] = int(os.path.getmtime(p)) if os.path.isfile(p) else 0
    return {"episode": ep, "errors": ERRORS, "queue": list(QUEUE), "current": list(CURRENT), "path": PATH}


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
            with open(PAGE_FILE, encoding="utf-8") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if self.path == "/state":
            return self._send(200, json.dumps(state()))
        if self.path.startswith("/img/"):
            rel = self.path[5:].split("?")[0]
            full = os.path.abspath(os.path.join(EP_DIR, rel))
            if not full.startswith(EP_DIR + os.sep) or not os.path.isfile(full):
                return self._send(404, "not found", "text/plain")
            with open(full, "rb") as f:
                return self._send(200, f.read(), mimetypes.guess_type(full)[0] or "application/octet-stream")
        self._send(404, "not found", "text/plain")

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path == "/queue":                  # from the MCP tool: render these, in this order
                for no in body.get("nos", []):
                    f = episode.frame(episode.load(PATH), int(no))
                    if f.get("status") != "approved":
                        episode.update(PATH, int(no), status="queued")
                    episode.mark_queued(PATH, int(no))
                    enqueue(int(no), front=bool(body.get("front")))
                return self._send(200, "{}")
            if self.path == "/unqueue":                # from the MCP tool: take these out of the line
                with WAKE:
                    gone = [int(n) for n in body.get("nos", []) if int(n) in QUEUE]
                    for n in gone:
                        QUEUE.remove(n)
                episode.unqueue(PATH, gone, mark_skip=False)
                return self._send(200, json.dumps({"unqueued": gone, "rendering": CURRENT[:]}))
            no = int(body.get("no", 0))
            if self.path == "/approve":
                episode.approve(PATH, no, int(body.get("index", -1)))
            elif self.path == "/reroll":
                if episode.hold_reroll(PATH, no):
                    return self._send(200, json.dumps({"held": True}))
                if episode.frame(episode.load(PATH), no).get("status") != "approved":
                    episode.update(PATH, no, status="queued")
                episode.mark_queued(PATH, no)
                enqueue(no, front=True)
            elif self.path == "/pick":
                # the version he is looking at, kept in the episode file so a refresh shows it and a fix starts from it
                episode.update(PATH, no, picked=int(body.get("index", -1)))
            elif self.path == "/fix":
                fields = {"status": "fix"}
                if body.get("index") is not None:
                    fields["picked"] = int(body["index"])
                episode.update(PATH, no, **fields)
            elif self.path == "/note":
                fields = {"notes": str(body.get("note", "")), "note_applied": False}
                if body.get("index") is not None:
                    fields["picked"] = int(body["index"])
                episode.update(PATH, no, **fields)
            else:
                return self._send(404, json.dumps({"error": "unknown action"}))
            self._send(200, "{}")
        except Exception as e:  # tell the page, never fail silently
            traceback.print_exc()
            self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))


if __name__ == "__main__":
    if not PATH or not os.path.isfile(PATH):
        raise SystemExit(__doc__)
    for f in episode.load(PATH)["frames"]:          # resume anything left queued by a previous run
        if f.get("status") in ("queued", "rendering"):
            if f["status"] == "rendering":       # cut off by the restart; it waits in line again
                episode.update(PATH, f["no"], status="queued")
            enqueue(f["no"])
    threading.Thread(target=worker, daemon=True).start()
    print(f"review page: http://127.0.0.1:{PORT}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
