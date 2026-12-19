"""Watch an episode's animation line from the agent's side: it keeps the laptop awake (the agent's background task
holds the app's keep-awake; the runner does not) and it notices a DEAD runner, which counting log lines never did.

Usage (anime-production venv): python tools/watch_line.py <episode.json> [--each]
  Every 15 s: a line with work in it and no live runner (heartbeat older than STALE_S) gets the runner restarted,
  with the tail of anim_runner.log printed; after 3 restarts it gives up and exits 2 so the agent hears of it.
  Exits 0 when the line is empty and the runner idle. With --each it also exits after each new take lands, printing
  it, so the agent can send takes one at a time and start the watcher again.
Built 2026-12-19, after a bad queue entry killed the runner and a log-counting watcher waited 15 minutes on nothing."""
import json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import episode_anim as ea  # noqa: E402

path, each = os.path.abspath(sys.argv[1]), "--each" in sys.argv
ep = ea.Episode(path)
log = ep.f("animation_log.jsonl")
seen = os.path.getsize(log) if os.path.exists(log) else 0
restarts = 0
while True:
    time.sleep(15)
    if os.path.exists(log) and os.path.getsize(log) > seen:
        with open(log, encoding="utf-8") as fh:
            fh.seek(seen)
            new = fh.read()
        seen += len(new.encode("utf-8"))
        for line in new.splitlines():
            r = json.loads(line)
            print("LANDED", r["no"], r["takes"][-1]["view"] if r["ok"] else "FAILED " + r["error"], flush=True)
        if each:
            sys.exit(0)
    q = ea._read(ep.f("anim_queue.json"), [])
    st = ea.runner_state(ep)
    if not q and (st is None or not st.get("current")):
        print("line empty", flush=True)
        sys.exit(0)
    if q and st is None:
        if restarts >= 3:
            print("RUNNER DEAD after 3 restarts; line:", [ea._label(e) for e in q], flush=True)
            sys.exit(2)
        tail = open(ep.f("anim_runner.log"), encoding="utf-8", errors="replace").read()[-800:]
        print("RUNNER DEAD, restarting. Log tail:\n" + tail, flush=True)
        ea._spawn(ep)
        restarts += 1
