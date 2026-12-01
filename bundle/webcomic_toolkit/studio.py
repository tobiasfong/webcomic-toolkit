"""
studio.py -- Webcomic Studio: one local app with a tab per tool page.

A project picker, an episode picker and a tab bar. Each tab is a tool's OWN page, unchanged, served by
that tool's own process on its own port:

  * Stills review  -- the character server's review page   (tools/review_server.py, from port 8765)
  * Bubble layout  -- the speech-bubble server's layout page (layout_server.py, from port 8766)

This app draws no art, edits no files and runs no AI. It finds a project's episodes, starts the right
page for the episode picked (or finds it already running), and shows it in a frame. ARCHITECTURE.md
(section 2 and 9) is the plan it follows.

    python studio.py                 start in the background and print the address (default port 8760)
    python studio.py --open          the same, and open it in the browser
    python studio.py --status        is it running?
    python studio.py --stop          stop it (the tool pages keep running; they render on their own)
    python studio.py --foreground    run in this window, for debugging

`webcomic-toolkit studio` runs the same thing. Standard library only, so any Python can start it; each
page is started with its OWN server's interpreter, because the review page renders through ComfyUI.

Pages are never stopped from here. The review page may be rendering, and a render is never interrupted;
a page for another episode is started on the next free port instead.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_FILE = os.path.join(HERE, "studio_page.html")       # re-read per load, so page edits need no restart
DEFAULT_PORT = 8760
STATE_DIR = os.path.join(os.path.expanduser("~"), ".webcomic-toolkit")
PID_FILE = os.path.join(STATE_DIR, "studio.pid")
LOG_FILE = os.path.join(STATE_DIR, "studio.log")
PAGE_PORTS = range(8765, 8785)                             # where tool pages may live
PREFERRED = {"review": 8765, "layout": 8766}               # each page's own default port
LAYOUT_NAMES = ("lettering_layout.json",)                  # a layout file beside an episode


# --- where the two servers are -------------------------------------------------------------------------

def _repo_servers() -> str | None:
    """The servers/ folder of a clone this file sits in (bundle/webcomic_toolkit/ -> ../../servers)."""
    d = os.path.normpath(os.path.join(HERE, "..", "..", "servers"))
    return d if os.path.isfile(os.path.join(d, "character-panel-mcp", "server.py")) else None


def _venv_python(server_dir: str) -> str | None:
    for rel in (("Scripts", "python.exe"), ("bin", "python")):
        p = os.path.join(server_dir, ".venv", *rel)
        if os.path.isfile(p):
            return p
    return None


def _installed_dir(module: str) -> str | None:
    try:
        spec = importlib.util.find_spec(module)
    except (ImportError, ValueError):
        return None
    if spec and spec.submodule_search_locations:
        return list(spec.submodule_search_locations)[0]
    return None


def _load_home(server_dir: str):
    """The server's own _home.py, so where its data lives is decided by the server, not copied here."""
    p = os.path.join(server_dir, "_home.py")
    spec = importlib.util.spec_from_file_location("_studio_home_" + str(abs(hash(server_dir))), p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def locate() -> dict:
    """Each page's script, the interpreter to run it with, and where episodes live."""
    out = {"review": None, "layout": None, "output": None, "where": None}
    repo = _repo_servers()
    if repo:
        cp, sb = os.path.join(repo, "character-panel-mcp"), os.path.join(repo, "speech-bubble-mcp")
        out["where"] = "clone"
        py = _venv_python(cp)
        if py:
            out["review"] = [py, "-u", os.path.join(cp, "tools", "review_server.py")]
        py = _venv_python(sb)
        if py and os.path.isfile(os.path.join(sb, "layout_server.py")):
            out["layout"] = [py, "-u", os.path.join(sb, "layout_server.py")]
        home = _load_home(cp).HOME
    else:
        cp, sb = _installed_dir("character_panel_mcp"), _installed_dir("speech_bubble_mcp")
        out["where"] = "installed"
        if cp:
            out["review"] = [sys.executable, "-u", os.path.join(cp, "tools", "review_server.py")]
            home = _load_home(cp).HOME
        else:
            home = os.path.join(os.path.expanduser("~"), "character-panel-mcp")
        if sb:
            out["layout"] = [sys.executable, "-u", os.path.join(sb, "layout_server.py")]
    out["output"] = os.environ.get("WEBCOMIC_CHAR_OUTPUT", os.path.join(home, "output"))
    return out


LOC: dict = {}


# --- what a project has ----------------------------------------------------------------------------------

def projects() -> dict:
    """{project: [{"episode", "review": path|None, "layout": path|None}]}, from <output>/<project>/<ep>/."""
    root = LOC.get("output")
    found: dict = {}
    if not root or not os.path.isdir(root):
        return found
    for proj in sorted(os.listdir(root)):
        pdir = os.path.join(root, proj)
        if not os.path.isdir(pdir) or proj.startswith(("_", ".")):
            continue
        eps = []
        for ep in sorted(os.listdir(pdir)):
            edir = os.path.join(pdir, ep)
            epi = os.path.join(edir, "episode.json")
            if not os.path.isfile(epi):
                continue
            lay = next((os.path.join(edir, n) for n in LAYOUT_NAMES if os.path.isfile(os.path.join(edir, n))), None)
            eps.append({"episode": ep, "review": epi, "layout": lay})
        if eps:
            found[proj] = eps
    return found


# --- the tool pages ---------------------------------------------------------------------------------------

def _get(port: int, path: str = "/state", timeout: float = 1.0) -> dict:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _layout_matches(state: dict, path: str) -> bool:
    """An older layout page does not report its file: match it by project and shot ids instead."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return False
    return (state.get("project") == doc.get("project")
            and [s.get("id") for s in state.get("shots", [])] == [s.get("id") for s in doc.get("shots", [])])


def _probe(port: int):
    try:
        st = _get(port, timeout=1.0)
    except OSError:
        return None
    except ValueError:
        return ("other", None, {})
    if "episode" in st and "frames" in (st.get("episode") or {}):
        return ("review", st.get("path"), st)
    if "shots" in st:
        return ("layout", st.get("path"), st)
    return ("other", None, st)


def survey() -> dict:
    """Every port in PAGE_PORTS: what answers there. {port: ("review"|"layout"|"other", path|None, state)}.

    All ports at once: on Windows a refused connection to a closed local port takes about two seconds
    (the connect is retried), so one at a time made switching episodes take most of a minute."""
    from concurrent.futures import ThreadPoolExecutor
    ports = list(PAGE_PORTS)
    with ThreadPoolExecutor(max_workers=len(ports)) as pool:
        found = list(pool.map(_probe, ports))
    return {p: r for p, r in zip(ports, found) if r}


KNOWN: dict = {}        # (kind, normalized path) -> port, for pages this app found or started


def _key(kind: str, path: str) -> tuple:
    return kind, os.path.normcase(os.path.abspath(path))


def _port_free(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) != 0


def open_page(kind: str, path: str) -> dict:
    """Find the page for this file already running, or start it. Never stops a page."""
    if kind not in ("review", "layout"):
        raise ValueError(f"unknown page {kind!r}")
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    port = KNOWN.get(_key(kind, path))
    if port:                                           # a page found before: still there, still this file?
        r = _probe(port)
        if r and r[0] == kind and ((r[1] and _same(r[1], path)) or (kind == "layout" and not r[1]
                                                                    and _layout_matches(r[2], path))):
            return {"url": f"http://127.0.0.1:{port}/", "port": port, "started": False}
        KNOWN.pop(_key(kind, path), None)
    seen = survey()
    for port, (k, p, st) in seen.items():
        if k == kind and ((p and _same(p, path)) or (kind == "layout" and not p and _layout_matches(st, path))):
            KNOWN[_key(kind, path)] = port
            return {"url": f"http://127.0.0.1:{port}/", "port": port, "started": False}
    cmd = LOC.get(kind)
    if not cmd:
        server = "character-panel" if kind == "review" else "speech-bubble"
        raise RuntimeError(f"the {server} server is not installed where this app can find it")
    order = [PREFERRED[kind]] + [p for p in PAGE_PORTS if p != PREFERRED[kind]]
    port = next((p for p in order if p not in seen and _port_free(p)), None)
    if port is None:
        raise RuntimeError(f"no free port in {PAGE_PORTS.start}-{PAGE_PORTS.stop - 1}")
    log_name = "review_server.log" if kind == "review" else "layout_server.log"
    log = open(os.path.join(os.path.dirname(path), log_name), "ab")
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
             | getattr(subprocess, "CREATE_NO_WINDOW", 0)) if os.name == "nt" else 0
    subprocess.Popen(cmd + [path, str(port)], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                     cwd=os.path.dirname(cmd[-1]), creationflags=flags, close_fds=True,
                     start_new_session=(os.name != "nt"))
    for _ in range(60):
        time.sleep(0.5)
        try:
            _get(port)
            KNOWN[_key(kind, path)] = port
            return {"url": f"http://127.0.0.1:{port}/", "port": port, "started": True}
        except OSError:
            continue
    raise RuntimeError(f"the page did not start; see {os.path.join(os.path.dirname(path), log_name)}")


# --- this app's own server --------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (
            body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8"))
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _local(self) -> bool:
        """Only this machine's own pages may drive the app (another site in the same browser may not)."""
        host = (self.headers.get("Host") or "").split(":")[0]
        origin = self.headers.get("Origin")
        ok_host = host in ("127.0.0.1", "localhost")
        ok_origin = origin is None or origin.split("://", 1)[-1].split(":")[0] in ("127.0.0.1", "localhost")
        return ok_host and ok_origin

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "local requests only"})
        path = self.path.split("?")[0]
        try:
            if path == "/":
                with open(PAGE_FILE, encoding="utf-8") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if path == "/api/projects":
                return self._send(200, {"projects": projects(), "output": LOC.get("output"),
                                        "have": {k: bool(LOC.get(k)) for k in ("review", "layout")}})
            if path == "/api/ping":
                return self._send(200, {"ok": True, "app": "webcomic-studio"})
            return self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001 -- report, never die
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def do_POST(self):
        if not self._local():
            return self._send(403, {"error": "local requests only"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/api/open":
                # only files this app listed: never a path the page made up
                listed = {e[body.get("kind")] for eps in projects().values() for e in eps
                          if body.get("kind") in ("review", "layout") and e.get(body.get("kind"))}
                if not any(_same(body.get("path", ""), p) for p in listed):
                    return self._send(400, {"error": "not a file this app listed"})
                return self._send(200, open_page(body["kind"], body["path"]))
            return self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})


def serve(port: int) -> None:
    LOC.update(locate())
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(PID_FILE, "w", encoding="utf-8") as f:
        f.write(f"{os.getpid()} {port}")
    print(f"http://127.0.0.1:{port}/", flush=True)
    try:
        srv.serve_forever()
    finally:
        try:
            os.remove(PID_FILE)
        except OSError:
            pass


def _recorded() -> tuple[int, int] | None:
    try:
        pid, port = open(PID_FILE, encoding="utf-8").read().split()
        return int(pid), int(port)
    except (OSError, ValueError):
        return None


def _alive(port: int) -> bool:
    try:
        return _get(port, "/api/ping").get("app") == "webcomic-studio"
    except (OSError, ValueError):
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="webcomic-toolkit studio",
                                 description="One local app with a tab for each tool page.")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--open", action="store_true", help="open it in the browser too")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--status", action="store_true", help="say whether it is running")
    g.add_argument("--stop", action="store_true", help="stop it (tool pages keep running)")
    g.add_argument("--foreground", action="store_true", help="run in this window")
    a = ap.parse_args(argv)

    rec = _recorded()
    if a.status:
        if rec and _alive(rec[1]):
            print(f"running: http://127.0.0.1:{rec[1]}/  (pid {rec[0]})")
            return 0
        print("not running")
        return 1
    if a.stop:
        if not rec or not _alive(rec[1]):
            print("not running")
            return 0
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(rec[0]), "/F"], capture_output=True)
        else:
            os.kill(rec[0], 15)
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
        print("stopped (the tool pages keep running)")
        return 0
    if a.foreground:
        serve(a.port)
        return 0

    if rec and _alive(rec[1]):
        url = f"http://127.0.0.1:{rec[1]}/"
        print(url)
    else:
        if not _port_free(a.port):
            print(f"port {a.port} is in use by something else; pass --port")
            return 2
        os.makedirs(STATE_DIR, exist_ok=True)
        log = open(LOG_FILE, "ab")
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                 | getattr(subprocess, "CREATE_NO_WINDOW", 0)) if os.name == "nt" else 0
        subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "--foreground", "--port", str(a.port)],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=HERE, creationflags=flags,
                         close_fds=True, start_new_session=(os.name != "nt"))
        url = f"http://127.0.0.1:{a.port}/"
        for _ in range(40):
            time.sleep(0.25)
            if _alive(a.port):
                break
        else:
            print(f"it did not start; see {LOG_FILE}")
            return 1
        print(url)
    if a.open:
        webbrowser.open(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
