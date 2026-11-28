"""Block until every picture in the given section(s) has a render waiting to be checked (or the page reports an
error for one), then print them. Used to wake Claude for the check-and-repair pass, a section at a time.
Usage: python tools/wait_section.py C [D ...]"""
import json
import sys
import time
import urllib.request

secs = set(sys.argv[1:])
while True:
    try:
        d = json.load(urllib.request.urlopen("http://127.0.0.1:8765/state", timeout=10))
    except Exception:
        time.sleep(30)
        continue
    fr = [f for f in d["episode"]["frames"] if f.get("section") in secs and not f.get("reuse")
          and f.get("status") != "approved"]
    busy = [f["no"] for f in fr if f["status"] in ("queued", "rendering", "todo")]
    if not busy:
        print("ready:", [(f["no"], f["status"], (f.get("qc") or {}).get("state")) for f in fr])
        print("errors:", {k: v for k, v in d["errors"].items() if int(k) in {f["no"] for f in fr}})
        break
    time.sleep(30)
