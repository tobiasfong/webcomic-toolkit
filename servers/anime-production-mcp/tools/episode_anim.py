"""
episode_anim.py -- animate a whole episode's approved stills, one take at a time, through ONE runner.

An "episode" is the character-panel server's episode file (episode.json) and the folder it sits in. Everything this
module reads or writes about the episode lives in that folder, so a new episode needs no new code:

    episode.json            the pictures; a frame may carry "start_frame" / "end_frame" (paths relative to the folder)
                            and "anim_length": 97 for a 4 s take (default 49, 2 s),
                            and "clips": {"b": {"start_frame", "end_frame"}} for a picture that is two clips joined
                            at approval (the second clip's shot is "<episode>_p<NN>b", its prompt motions["<no>b"])
    motions.json            {"<no>": "<LTX motion prompt>", "<no>b": "<second clip's prompt>", ...}
    motions_checked.json    {"<no>": "<hash of the prompt it was checked as>"} -- a prompt must be checked against
                            its still before it renders (an edited prompt must be checked again)
    animation_log.jsonl     one line per take: {"no", "ok", "seconds", "takes": [{"shot_id", "seed", "view", ...}]};
                            a second clip's line has "no": "<no>b" (a string, so the picture's own takes stay apart)
    anim_queue.json         the runner's line: [{"no", "seeds"}, ...], {"no", "clip", "seeds"} for a second clip
    anim_runner.json        the runner's heartbeat and the take it is rendering now
    shot_edits.json         per-picture edits applied when a take is approved (see approve_take)

Why one runner (learned on a 72-picture episode, 2026-12-01): several scripts submitting at once took turns in the
ComfyUI queue, so every fix waited behind other shots, and stopping a script whose job was RENDERING threw that take
away (ComfyUI finished it; nothing recorded it). Here every request joins one line, `front` jumps it ahead, and
taking pictures out of the line never touches the take being rendered.

Shots are named "<episode>_p<NN>", their FINALs "FINAL_<episode>_p<NN>.webp" in the episode's folder (shots.final_dir).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEARTBEAT_S = 15
STALE_S = 90          # a runner whose heartbeat is older than this is gone
# props and places a motion prompt can conjure; any of these a prompt names but the author's staging does not is
# flagged, to be checked on the still before the prompt passes (three wrong props reached LTX before this existed)
WATCH = ("glass", "wine", "check", "guitar", "case", "phone", "letter", "invitation", "document", "paper",
         "page", "book", "desk", "table", "chair", "bed", "door", "doorway", "corridor", "window", "street", "car",
         "truck", "watch", "lanyard", "badge", "bag", "jacket", "sheet", "floor", "wall", "bookshelf", "elevator",
         "stethoscope", "pen", "hand")


# --------------------------------------------------------------------------- files

class Episode:
    def __init__(self, episode_path: str):
        self.path = os.path.abspath(episode_path)
        if not os.path.isfile(self.path):
            raise FileNotFoundError(self.path)
        self.dir = os.path.dirname(self.path)
        doc = _read(self.path)
        self.project, self.name = doc["project"], doc["episode"]
        self.frames = {f["no"]: f for f in doc["frames"]}

    def f(self, name):
        return os.path.join(self.dir, name)

    def shot(self, no) -> str:
        # An inserted picture is numbered "45b": pad the digits, keep the letter (its takes are named ep11_p45b_...).
        if isinstance(no, str):
            digits = no.rstrip("abcdefghijklmnopqrstuvwxyz")
            return f"{self.name}_p{int(digits):02d}{no[len(digits):]}"
        return f"{self.name}_p{no:02d}"

    def final(self, no: int) -> str:
        import shots as sh
        return os.path.join(sh.final_dir(self.project, self.shot(no)), f"FINAL_{self.shot(no)}.webp")

    def motions(self) -> dict:
        return _read(self.f("motions.json"), {})

    def checked(self) -> dict:
        return _read(self.f("motions_checked.json"), {})

    def log(self) -> list[dict]:
        p = self.f("animation_log.jsonl")
        if not os.path.isfile(p):
            return []
        with open(p, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]


def _read(path, default=None):
    if not os.path.isfile(path):
        if default is None:
            raise FileNotFoundError(path)
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _write(path, data):
    # one temp name per THREAD (the runner's heartbeat and its main loop both write the runner file), and a short
    # retry, because Windows refuses the replace while another process has the file open for reading
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    for i in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    os.replace(tmp, path)


class _Lock:
    """A cross-process lock on the queue file (the tool and the runner both write it)."""

    def __init__(self, path):
        self.path = path + ".lock"

    def __enter__(self):
        t0 = time.time()
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                if time.time() - os.path.getmtime(self.path) > 30:     # left behind by a crash
                    os.remove(self.path)
                elif time.time() - t0 > 20:
                    raise TimeoutError(f"queue lock busy: {self.path}")
                time.sleep(0.1)

    def __exit__(self, *a):
        os.close(self.fd)
        os.remove(self.path)


def prompt_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------- prompt check

def check_prompts(episode_path: str, nos: list[int]) -> list[dict]:
    """Each picture's motion prompt beside the author's staging and lines, with the prop/place words it names that
    the author did not -- the things to look for on the approved still before marking the prompt checked."""
    ep = Episode(episode_path)
    m = ep.motions()
    out = []
    for no in nos:
        f = ep.frames[no]
        prompt = m.get(str(no), "")
        author = " ".join([f.get("staging") or ""] + list(f.get("script", []))).lower()
        named = {w for w in WATCH if re.search(rf"\b{w}s?\b", prompt.lower())}
        out.append({"no": no, "prompt": prompt, "staging": f.get("staging", ""),
                    "check_on_still": sorted(w for w in named if not re.search(rf"\b{w}", author)),
                    "still": os.path.join(ep.dir, "approved", f"p{no:02d}.png"),
                    "checked": ep.checked().get(str(no)) == prompt_hash(prompt) if prompt else False})
    return out


def mark_checked(episode_path: str, nos: list[int]) -> list[int]:
    ep = Episode(episode_path)
    m, done = ep.motions(), ep.checked()
    for no in nos:
        if str(no) not in m:
            raise KeyError(f"picture {no} has no motion prompt")
        done[str(no)] = prompt_hash(m[str(no)])
    _write(ep.f("motions_checked.json"), done)
    return nos


def unchecked(ep: Episode, nos: list) -> list:
    """`nos` may hold a second clip's key ("69b") as well as picture numbers."""
    m, done = ep.motions(), ep.checked()
    return [no for no in nos if str(no) not in m or done.get(str(no)) != prompt_hash(m[str(no)])]


def _label(e: dict) -> int | str:
    return f"{e['no']}{e['clip']}" if e.get("clip") else e["no"]


# --------------------------------------------------------------------------- the line

def runner_state(ep: Episode) -> dict | None:
    s = _read(ep.f("anim_runner.json"), {})
    if s and time.time() - s.get("heartbeat", 0) < STALE_S:
        return s
    return None


def queue(episode_path: str, nos: list[int], seeds: list[int] | None = None, front: bool = False,
          force: bool = False, clip: str | None = None, after: int | None = None) -> dict:
    """Put pictures in the episode's one line and make sure its runner is going. A picture already in the line has
    its seeds replaced and keeps its place unless `front`. Refuses pictures whose current prompt is unchecked.
    `clip` ("b") queues each picture's second clip (its "clips" entry in episode.json) instead of the picture.
    `after` puts the new entries right behind that picture's entry in the line (or at the end if it is not there)."""
    ep = Episode(episode_path)
    unknown = [no for no in nos if no not in ep.frames]
    if unknown:     # 2026-12-19: "126b" queued as a picture (it is clip "b" of 126) crashed the runner on pickup
        raise ValueError(f"no picture {unknown} in episode.json; a second clip is queued as its picture with clip='b'")
    if clip:
        missing = [no for no in nos if clip not in (ep.frames[no].get("clips") or {})]
        if missing:
            raise ValueError(f"no clip {clip!r} in episode.json for pictures {missing}")
    keys = [f"{no}{clip}" if clip else no for no in nos]
    bad = unchecked(ep, keys)
    if bad and not force:
        return {"queued": [], "refused_unchecked": bad,
                "next": "check_motion_prompts on them, look at each still, then mark_motion_prompts_checked"}
    seeds = seeds or [1]
    qp = ep.f("anim_queue.json")
    with _Lock(qp):
        q = _read(qp, [])
        q = [e for e in q if _label(e) not in keys] if front else q
        have = {_label(e): e for e in q}
        new = []
        for no, key in zip(nos, keys):
            if key in have:
                have[key]["seeds"] = seeds
            else:
                new.append({"no": no, "clip": clip, "seeds": seeds} if clip else {"no": no, "seeds": seeds})
        if front:
            q = new + q
        elif after is not None:
            at = next((i + 1 for i, e in enumerate(q) if _label(e) == after), len(q))
            q = q[:at] + new + q[at:]
        else:
            q = q + new
        _write(qp, q)
    started = False
    if runner_state(ep) is None:
        _spawn(ep)
        started = True
    return {"queued": keys, "line": [_label(e) for e in q], "runner_started": started}


def unqueue(episode_path: str, nos: list[int]) -> dict:
    """Take pictures out of the line. The take being rendered is never touched: it finishes and is recorded."""
    ep = Episode(episode_path)
    qp = ep.f("anim_queue.json")
    with _Lock(qp):
        q = _read(qp, [])
        kept = [e for e in q if e["no"] not in nos]      # a picture's second clip leaves with it
        _write(qp, kept)
    cur = (runner_state(ep) or {}).get("current")
    return {"removed": sorted(set(nos) & {e["no"] for e in q}), "line": [_label(e) for e in kept],
            "rendering_now": cur, "note": "a picture rendering now finishes and is recorded" if cur else ""}


def _spawn(ep: Episode):
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    log = open(ep.f("anim_runner.log"), "a", encoding="utf-8")
    cmd = [sys.executable, os.path.abspath(__file__), "run", ep.path]
    # CREATE_BREAKAWAY_FROM_JOB: the MCP host runs this server inside a job object, and a runner left in it is killed
    # when the server process exits. On 2026-12-03 one died between ComfyUI finishing a take and logging it: no error,
    # the take never reached the log, and the line sat "rendering" with the GPU idle. Fall back to the plain launch
    # where the job forbids breaking away.
    try:
        subprocess.Popen(cmd, cwd=HERE, stdout=log, stderr=log, stdin=subprocess.DEVNULL, close_fds=True,
                         creationflags=flags | (0x01000000 if os.name == "nt" else 0))
    except OSError:
        subprocess.Popen(cmd, cwd=HERE, stdout=log, stderr=log, stdin=subprocess.DEVNULL, close_fds=True,
                         creationflags=flags)
    _write(ep.f("anim_runner.json"), {"pid": None, "heartbeat": time.time(), "current": None, "starting": True})


def run(episode_path: str):
    """The runner: pop the head of the line, render it, log it, repeat until the line is empty."""
    sys.path.insert(0, HERE)
    import server  # noqa: E402  (the anime-production server's own animate_shot)
    ep = Episode(episode_path)
    state = {"pid": os.getpid(), "heartbeat": time.time(), "current": None}
    stop = threading.Event()

    def beat():
        while not stop.is_set():
            state["heartbeat"] = time.time()
            _write(ep.f("anim_runner.json"), state)
            stop.wait(HEARTBEAT_S)
    threading.Thread(target=beat, daemon=True).start()
    try:
        while True:
            qp = ep.f("anim_queue.json")
            with _Lock(qp):
                q = _read(qp, [])
                if not q:
                    break
                job = q.pop(0)
                _write(qp, q)
            ep = Episode(episode_path)              # re-read: start/end frames and prompts may have changed
            no, clip = job["no"], job.get("clip")
            key = _label(job)                       # 69, or "69b" for its second clip
            state["current"] = {"no": key, "seeds": job["seeds"], "since": time.time()}
            t0 = time.time()
            try:                                    # everything per job inside: one bad entry must not end the line
                f = ep.frames[no]
                prompt = ep.motions().get(str(key))
                if not prompt or unchecked(ep, [key]):
                    raise ValueError("prompt missing or not checked against its still")
                src = (f.get("clips") or {}).get(clip, {}) if clip else f
                if clip and not src.get("start_frame"):
                    raise ValueError(f"clip {clip!r} of picture {no} has no start_frame in episode.json")
                start = os.path.join(ep.dir, src["start_frame"]) if src.get("start_frame") else \
                    os.path.join(ep.dir, "approved", f"p{no:02d}.png")
                end = os.path.join(ep.dir, src["end_frame"]) if src.get("end_frame") else None
                length = int(src.get("anim_length") or 49)    # 49 (2 s) or 97 (4 s) at LTX-2.5's 24 fps
                if length not in (49, 97):
                    raise ValueError(f"anim_length {length}: LTX-2.5 is clean at 49 or 97 frames")
                r = server.animate_shot(ep.project, ep.shot(no) + (clip or ""), start, prompt, seeds=job["seeds"],
                                        length=length, last_frame_path=end)
                rec = {"no": key, "ok": True, "seconds": round(time.time() - t0), "size": r["size"],
                       "takes": [{k: t[k] for k in ("shot_id", "seed", "view", "maxdev")} for t in r["takes"]]}
            except Exception as e:      # keep going; the failure is in the log
                rec = {"no": key, "ok": False, "seconds": round(time.time() - t0), "error": f"{type(e).__name__}: {e}"}
            with open(ep.f("animation_log.jsonl"), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(json.dumps(rec, ensure_ascii=False)[:300], flush=True)
            state["current"] = None
    finally:
        stop.set()
        state["current"], state["heartbeat"] = None, 0
        _write(ep.f("anim_runner.json"), state)


# --------------------------------------------------------------------------- status and approval

def status(episode_path: str) -> dict:
    ep = Episode(episode_path)
    m, done = ep.motions(), ep.checked()
    takes: dict[int, list] = {}
    fails: dict[int, str] = {}
    for r in ep.log():
        if r["ok"]:
            takes.setdefault(r["no"], []).extend(t["shot_id"] for t in r["takes"])
        else:
            fails[r["no"]] = r.get("error", "")
    line = [_label(e) for e in _read(ep.f("anim_queue.json"), [])]
    run_s = runner_state(ep)
    rows = []
    for no in sorted(ep.frames):
        rows.append({"no": no,
                     "prompt": "checked" if str(no) in m and done.get(str(no)) == prompt_hash(m[str(no)])
                     else ("unchecked" if str(no) in m else "missing"),
                     "takes": len(takes.get(no, [])), "newest_take": (takes.get(no) or [None])[-1],
                     "approved": os.path.isfile(ep.final(no)), "queued": no in line,
                     "last_error": fails.get(no) if no not in takes else None})
    return {"episode": f"{ep.project} {ep.name}", "approved": sum(r["approved"] for r in rows), "of": len(rows),
            "no_take_yet": [r["no"] for r in rows if not r["takes"]],
            "waiting_review": [r["no"] for r in rows if r["takes"] and not r["approved"]],
            "line": line, "rendering_now": (run_s or {}).get("current"), "runner_alive": run_s is not None,
            "pictures": rows,
            # second clips ("69b"): their takes, joined to the picture's own take at approval (shot_edits final_from)
            "clips": {k: {"takes": len(takes.get(k, [])), "newest_take": (takes.get(k) or [None])[-1],
                          "queued": k in line, "last_error": fails.get(k) if k not in takes else None}
                      for k in sorted({str(r["no"]) for r in ep.log() if isinstance(r["no"], str)} |
                                      {str(x) for x in line if isinstance(x, str)})}}


def approve_take(episode_path: str, no: int, shot_id: str | None = None) -> dict:
    """Publish a take as the picture's FINAL, then apply that picture's entry in shot_edits.json, if any:
        {"final_from": "<file>"}       a finished version built outside the take (a two-clip join, an overlay)
                                       is copied over the FINAL -- relative paths are from the FINAL's folder
        {"keep_12fps": [a, b]}         keep only frames a..b of the 12 fps grid
        {"drop_12fps": [a, b]}         cut frames a..b (a stall, a glitch)
    The default take is the picture's newest successful one. An edit is applied once per take."""
    import shots as sh
    from tools import motion
    ep = Episode(episode_path)
    if shot_id is None:
        mine = [t["shot_id"] for r in ep.log() if r["ok"] and r["no"] == no for t in r["takes"]]
        if not mine:
            raise ValueError(f"picture {no} has no successful take")
        shot_id = mine[-1]
    e = sh.approve(shot_id, ep.shot(no))
    final = e["published"]["webp"]
    edits_p = ep.f("shot_edits.json")
    edits = _read(edits_p, {})
    ed = edits.get(str(no))
    applied = None
    if ed and ed.get("applied_to") != shot_id:
        if ed.get("final_from"):
            src = ed["final_from"]
            src = src if os.path.isabs(src) else os.path.join(os.path.dirname(final), src)
            shutil.copy2(src, final)
            applied = f"FINAL replaced with {os.path.basename(src)}"
        else:
            n = len(motion.expand_frames(final, 12))
            if ed.get("keep_12fps"):
                a, b = ed["keep_12fps"]
                drop = [i for i in range(n) if i < a or i > b]
            elif ed.get("drop_12fps"):
                a, b = ed["drop_12fps"]
                drop = list(range(a, b + 1))
            else:
                drop = []
            if drop:
                tmp = final.replace(".webp", "_cut.webp")
                motion.cut_frames(final, tmp, drop)
                shutil.move(tmp, final)
                applied = f"cut {len(drop)} of {n} frames"
        ed["applied_to"] = shot_id
        _write(edits_p, edits)
    return {"no": no, "final": final, "shot_id": shot_id, "edit_applied": applied}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        sys.exit("usage: episode_anim.py run <episode.json>")
