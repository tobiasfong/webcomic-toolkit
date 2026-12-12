"""
tools/episode.py — an episode of STILLS: one JSON file that drives every picture's render and records every
decision.

Built on the first manga-video episode (2026-11-27/28, 87 stills from the author's script), where this file, the
review page (review_server.py) and the repairs (still_fix.py) took a script to approved stills.

The file lives with the stills, in this server's output (gitignored), e.g. output/<project>/<episode>/episode.json:

    {
      "project": "<bible project>", "episode": "ep01", "size": [1536, 864], "seed_base": 20261127,
      "style": "<style sentence appended to every frame prompt>",
      "scenes":   {"<scene_id>": {"place": "<place words>", "costumes": {"<character_id>": "<costume words>"},
                                  "bg_pool": [...], "bg_count": 3, "extras_lead": "...", "plate": "<image>",
                                  "room_word": "hall", "bg_lead": "{n} classmates seated at the round tables"}},
      "sections": {"A": "<title>", ...},
      "frames": [
        {"no": 1, "section": "A", "scene": "<scene_id>",
         "script": ["<the script's lines on this picture>"], "staging": "<the author's staging line>",
         "chars":  ["<character_id>", ...],     # each gets its bible picture as a reference, cited "image N"
         "extras": ["<character_id>", ...],     # in the picture but described in words only (crowds)
         "costumes": {"<character_id>": "<costume words for this frame only>"},
         "desc": {"<character_id>": "<a frame-only description>"},   # e.g. the bible's "smug smile" taken out
         "prompt": "<scene sentence; {place} is replaced by the scene's place words>",
         "reuse": null,                          # or the number of the frame whose picture this one shows
         "status": "todo | queued | rendering | review | reroll | fix | approved",
         "renders": [{"file": "frames/p01_123.png", "seed": 123, "kind": "render|edit"}],
         "approved": "approved/p01.png",
         "notes": "<the author's note>", "note_applied": false,
         "qc": {"state": "pending|fail|fixing|pass", "issues": [...], "fixes": [...]}}
      ]
    }

THE PROMPT follows the repo's AGENTS.md ("A CG OR NEW POSE FROM AN APPROVED SPRITE"): only the bible pictures as
references, padded on their own backdrop; the place in words; each character's description RESOLVED FROM THE BIBLE
(never retyped), with a per-scene or per-frame costume or description swapped in; then "Each keeps the face, hair
and costume of their own reference image."

What the first episode taught, and where it lives in this file:
  * The bible's expression words beat the prompt's ("calm, composed", "a faintly smug smile" came back on frames
    that asked for shock). `desc` replaces a character's description for one frame -- extras included.
  * Klein copies a tight reference's crop: `padded()` pads every bible picture ~18% taller on its own backdrop.
  * The author's notes come BEFORE a reroll. A reroll asked for while a note is unapplied is held (`hold_reroll`)
    until the prompt carries the note -- his rule, after a reroll that ignored his note.
  * An approved picture stays approved through a reroll until a new one is approved, and its card then shows only
    the approved picture, so a rejected version cannot be picked by mistake.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # the character server
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import characters as ch  # noqa: E402
import klein_workflow as kw  # noqa: E402

# Where an episode goes by default: this server's output (the author's rule: images go there).
# Installed from PyPI that is ~/character-panel-mcp/output (or WEBCOMIC_CHAR_OUTPUT), the same folder server.py uses.
import _home  # noqa: E402
OUTPUT_ROOT = (os.path.join(ROOT, "output") if _home.IN_REPO else
               os.environ.get("WEBCOMIC_CHAR_OUTPUT", os.path.join(_home.HOME, "output")))

class _CrossProcessLock:
    """Reentrant within a process AND exclusive across processes. The review page, a render queue and a fix
    script all write the same episode.json; a thread lock let two of them interleave (2026-11-29: the file came
    out as one whole copy followed by the tail of another, and a render step died on the shared .tmp file).
    Held around every load-modify-save, so no writer's update is lost to another's."""

    def __init__(self, name: str):
        import tempfile
        self._t = threading.RLock()
        self._depth = 0
        self._fh = None
        self._path = os.path.join(tempfile.gettempdir(), name)

    def __enter__(self):
        self._t.acquire()
        if self._depth == 0:
            import time
            self._fh = open(self._path, "a+b")
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        self._fh.seek(0)
                        msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    time.sleep(0.05)
        self._depth += 1
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        if self._depth == 0:
            try:
                if os.name == "nt":
                    import msvcrt
                    self._fh.seek(0)
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            finally:
                self._fh.close()
                self._fh = None
        self._t.release()
        return False


# Kept across importlib.reload (the review page reloads this module before every render): a fresh lock object made
# mid-save opened a second handle on the lock file while the old one held it, and the page waited on ITSELF forever
# (2026-12-03, two inserted pictures queued at once).
LOCK = globals().get("LOCK") or _CrossProcessLock("character_panel_episode.lock")
STATUSES = ("todo", "queued", "rendering", "review", "reroll", "fix", "approved")
QC_STATES = ("pending", "fail", "fixing", "pass")


def _bible():
    return ch      # a function, so the tests can stand a fake bible in for the real one


# --------------------------------------------------------------------------- #
# the file
# --------------------------------------------------------------------------- #

def default_path(project: str, episode: str) -> str:
    return os.path.join(OUTPUT_ROOT, project, episode, "episode.json")


def load(path: str) -> dict:
    with LOCK, open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path: str, ep: dict) -> None:
    with LOCK:
        tmp = f"{path}.{os.getpid()}.tmp"      # never a temp file another writer shares
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ep, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)


def frame(ep: dict, no: int) -> dict:
    for f in ep["frames"]:
        if f["no"] == no:
            return f
    raise KeyError(f"no picture {no}")


def update(path: str, no: int, **fields) -> dict:
    """Read-modify-write one frame under the lock (the review page and its render worker both write)."""
    with LOCK:
        ep = load(path)
        frame(ep, no).update(fields)
        save(path, ep)
        return frame(ep, no)


def create(path: str, project: str, episode: str, frames: list[dict], scenes: dict | None = None,
           sections: dict | None = None, style: str = "", size=(1536, 864), seed_base: int = 1) -> dict:
    """Write a new episode file. Refuses to overwrite one: the file is the record of every decision."""
    if os.path.exists(path):
        raise FileExistsError(f"{path} exists; edit its frames with set_frame instead of starting over")
    nos = [f.get("no") for f in frames]
    if len(set(nos)) != len(nos) or any(not isinstance(n, int) for n in nos):
        raise ValueError("every frame needs a unique integer `no`")
    for f in frames:
        f.setdefault("status", "todo")
        f.setdefault("renders", [])
        f.setdefault("chars", [])
        f.setdefault("extras", [])
    ep = {"project": project, "episode": episode, "size": list(size), "seed_base": seed_base, "style": style,
          "scenes": scenes or {}, "sections": sections or {}, "frames": sorted(frames, key=lambda f: f["no"])}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    problems = check_cast(ep)
    if problems:
        raise ValueError("characters not in the bible: " + "; ".join(problems))
    save(path, ep)
    return ep


def check_cast(ep: dict) -> list[str]:
    """Every character a frame names must be in the bible -- a description typed from memory is the one rule."""
    ch = _bible()
    bad = []
    for f in ep["frames"]:
        for cid in set(f.get("chars", []) + f.get("extras", []) + f.get("bg", [])):
            if not ch.get_character(cid, project=ep["project"]):
                bad.append(f"picture {f['no']}: {cid}")
    return bad


# --------------------------------------------------------------------------- #
# the prompt
# --------------------------------------------------------------------------- #

def _char(project: str, cid: str) -> dict:
    e = _bible().get_character(cid, project=project)
    if not e:
        raise KeyError(f"{cid} is not in the {project} bible")
    return e


def padded(ep_dir: str, project: str, cid: str, top: float | None = None) -> str:
    """The character's primary bible picture on a canvas 12% wider and 18% taller, in its own backdrop color
    (AGENTS.md trap 2: Klein copies a tight reference's crop, 17 cut-off renders in 40 before padding, 0 in 9
    after). `top` keeps only that fraction of the figure from the top, for a close-up. Cached per bible picture."""
    src = _char(project, cid)["ref_paths"][0]
    out = os.path.join(ep_dir, "_padded", cid + (f"_top{int(top * 100)}" if top else "") + ".png")
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        return out
    im = Image.open(src).convert("RGB")
    if top:
        im = im.crop((0, 0, im.width, int(im.height * top)))
    canvas = Image.new("RGB", (int(im.width * 1.12), int(im.height * 1.18)), im.getpixel((6, 6)))
    canvas.paste(im, ((canvas.width - im.width) // 2, (canvas.height - im.height) // 2))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    canvas.save(out)
    return out


def describe(ep: dict, f: dict, cid: str) -> str:
    """A character's description for this frame: the frame's own `desc` if it has one, else the bible's, with the
    scene's or frame's costume swapped in after the first ';'."""
    own = (f.get("desc") or {}).get(cid)   # set_frame(desc=None) clears overrides by storing None
    if own:
        return own.rstrip(". ")
    scene = ep.get("scenes", {}).get(f.get("scene") or "", {})
    costume = {**scene.get("costumes", {}), **f.get("costumes", {})}.get(cid)
    d = _char(ep["project"], cid)["description"].rstrip(". ")
    return d.split(";")[0] + "; " + costume if costume else d


def bg_chars(ep: dict, f: dict) -> list[str]:
    """Background people for a frame, given as REFERENCE IMAGES so Klein fills a room with known people in the
    right style instead of inventing strangers: the frame's own `bg`, else a few from the scene's bg_pool picked
    deterministically by frame number."""
    if "bg" in f:
        return list(f["bg"])
    scene = ep.get("scenes", {}).get(f.get("scene") or "", {})
    pool = [c for c in scene.get("bg_pool", []) if c not in f.get("chars", []) and c not in f.get("extras", [])]
    if not pool:
        return []
    k = scene.get("bg_count", 3)
    start = (f["no"] * 2) % len(pool)
    return [pool[(start + i) % len(pool)] for i in range(min(k, len(pool)))]


def _props(ep: dict, f: dict, _unused: str | None = None) -> list[tuple[str, dict]]:
    """The frame's registered props ("props": [id, ...]), from output/<project>/_props/props.json, each with its reference image's path. Each goes in as a reference after the characters, named in the
    prompt by "name_in_prompt" (default: the prop's name) with its description. A prop drawn in words only needs
    no entry here."""
    # A scene's own props come first: a prop that lives in the place (the plush in his room) must reach EVERY
    # picture there, or the ones that only name it in words get a new one each time (2026-11-30, episode 3).
    scene = ep.get("scenes", {}).get(f.get("scene") or "", {})
    ids = list(dict.fromkeys(scene.get("props", []) + f.get("props", [])))
    if not ids:
        return []
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output", ep["project"], "_props")
    reg = json.load(open(os.path.join(base, "props.json"), encoding="utf-8"))
    out = []
    for pid in ids:
        p = dict(reg[pid])
        p.setdefault("name_in_prompt", p.get("prompt_name") or p["name"])
        p["path"] = os.path.join(base, p["reference"])
        out.append((pid, p))
    return out


def prompt_for(ep: dict, f: dict) -> str:
    scene = ep.get("scenes", {}).get(f.get("scene") or "", {})
    room = scene.get("room_word", "room")          # what the place is called in the prompt ("hall", "office")
    parts = [f["prompt"].replace("{place}", scene.get("place", "")).strip()]
    for i, cid in enumerate(f.get("chars", []), 1):
        parts.append(f"The character from image {i}: {describe(ep, f, cid)}.")
    extras = f.get("extras", [])
    if extras:
        lead = f.get("extras_lead") or scene.get("extras_lead") or "Also in the picture:"
        # the count is stated, so the listed people are the WHOLE rest of the room (the author's rule: nobody
        # beyond them is added)
        parts.append(lead + " " + "; ".join(describe(ep, f, c) for c in extras)
                     + f". These {len(extras)} are the only other people in the {room}.")
    n = len(f.get("chars", []))
    bg = bg_chars(ep, f)
    if bg and scene.get("bg_sentence"):
        # a scene whose background person is ONE fixed figure in a fixed place (a patient in the bed, 2026-12-01:
        # without him every picture of the sickroom showed an empty bed), said in the scene's own words
        who = ", ".join(f"the character from image {n + 1 + i}" for i in range(len(bg)))
        parts.append(scene["bg_sentence"].format(who=who, desc="; ".join(
            _char(ep["project"], c)["description"].rstrip(". ") for c in bg)))
    elif bg:
        # Each background person is tied to its own image and drawn once, as ONE group on one side. The old
        # wording ("spread out across the background, and they are image 2, image 3: desc; desc") drew the pair
        # twice, once on each side, and copied the foreground character into the background (2026-12-06, ep07
        # pictures 10 and 12: "GET RID OF CLONES").
        seated = scene.get("bg_lead", "{n} people seated at the tables").format(n=len(bg))
        who = "; ".join(f"the character from image {n + 1 + i}, {_char(ep['project'], c)['description'].rstrip('. ')}"
                        for i, c in enumerate(bg))
        parts.append(f"The only other people in the {room} are {seated}, standing together as one small group on "
                     f"one side of the background, each a different person drawn once: {who}.")
    props = _props(ep, f)
    for i, (pid, p) in enumerate(props):
        parts.append(f"The {p['name_in_prompt']} is the one shown in image {n + 1 + len(bg) + i}: {p['description']}.")
    if scene.get("plate"):
        # the place as an IMAGE: an empty plate keeps strangers out where words could not
        parts.append(f"The setting is the room shown in image {n + 1 + len(bg) + len(props)}, exactly as it is "
                     f"there, with only the characters named above in it.")
    if n > 1 or (n == 1 and bg):
        parts.append("Each keeps the face, hair and costume of their own reference image.")
    elif n == 1:
        parts.append("The character keeps the face and hair of the reference image.")
    # A frame may carry its own style line. A picture with nobody in it needs one: an episode style that says how
    # "every character" moves makes Klein put strangers into an empty driveway to obey it.
    style = f.get("style") or ep.get("style")
    if style:
        parts.append(style)
    return " ".join(parts)


def refs_for(path: str, ep: dict, f: dict) -> list[str]:
    ep_dir = os.path.dirname(os.path.abspath(path))
    crops = f.get("ref_top", {})        # {character_id: fraction of the reference's height to keep}
    refs = [padded(ep_dir, ep["project"], c, crops.get(c)) for c in f.get("chars", []) + bg_chars(ep, f)]
    refs += [p["path"] for _, p in _props(ep, f, ep_dir)]
    plate =ep.get("scenes", {}).get(f.get("scene") or "", {}).get("plate")
    if plate:
        refs.append(plate if os.path.isabs(plate) else os.path.join(ep_dir, plate))
    return refs


# --------------------------------------------------------------------------- #
# render and record
# --------------------------------------------------------------------------- #

def render(path: str, no: int) -> str | None:
    """Render one frame on a fresh seed, record it, and put it up for Claude's check."""
    ep = load(path)
    f = frame(ep, no)
    if f.get("reuse") or f.get("status") == "fix":   # "fix": a stale queued reroll must not overwrite that intent
        return None
    if f.get("skip_once"):            # a queued reroll called off: the page has no way to take one out of its line
        update(path, no, skip_once=False)
        return None
    if not f.get("prompt"):
        raise ValueError(f"picture {no} has no prompt yet")
    ep_dir = os.path.dirname(os.path.abspath(path))
    done = f.get("render_count", len([r for r in f.get("renders", []) if r.get("kind") == "render"]))
    seed = ep.get("seed_base", 1) + no + 1000 * done          # render_count survives a cleanup of old renders
    w, h = ep.get("size", [1536, 864])
    was_approved = f.get("status") == "approved"
    if not was_approved:
        update(path, no, status="rendering")
    try:
        boxes = [(b["desc"], tuple(b["box"])) for b in f.get("layout", [])] or None
        out = kw.generate(prompt_for(ep, f), os.path.join(ep_dir, "frames"), w, h, seed=seed, stem=f"p{no:02d}",
                          refs=refs_for(path, ep, f) or None, boxes=boxes, add_style=False,   # the episode's style
                          # ref_megapixels: a smaller size per reference for a big group shot. Eight references
                          # at 1.0 ran ~324 s a step against ~3 s for one (2026-12-12): render time climbs far
                          # faster than the reference count, so a crowded picture is where to trade size for time.
                          megapixels=float(f.get("ref_megapixels", 1.0)),
                          # The timeout counts QUEUE time too. An eight-reference picture took ~87 min
                          # (2026-12-12) and every picture behind it hit the old 900 s and lost its record,
                          # though ComfyUI rendered them all. Klein renders one at a time, so wait it out.
                          timeout=4 * 3600)
    except Exception:
        if not was_approved:
            update(path, no, status="reroll")
        raise
    with LOCK:
        ep = load(path)
        f = frame(ep, no)
        f.setdefault("renders", []).append({"file": _rel(ep_dir, out), "seed": seed, "kind": "render"})
        f["status"] = "approved" if was_approved else "review"
        f["render_count"] = done + 1
        f["qc"] = {"state": "pending", "issues": [], "fixes": []}   # Claude checks every new render first
        save(path, ep)
    return out


def _rel(ep_dir: str, file: str) -> str:
    return os.path.relpath(os.path.abspath(file), ep_dir).replace("\\", "/")


def attach(path: str, no: int, file: str, kind: str = "edit") -> dict:
    """Record a repaired picture (a box edit, an erase, the author's own edit) as the newest version of a frame."""
    if not os.path.isfile(file):
        raise FileNotFoundError(file)
    ep_dir = os.path.dirname(os.path.abspath(path))
    with LOCK:
        ep = load(path)
        f = frame(ep, no)
        f.setdefault("renders", []).append({"file": _rel(ep_dir, file), "kind": kind})
        if f.get("status") != "approved":
            f["status"] = "review"
        f.setdefault("qc", {"state": "pending", "issues": [], "fixes": []})["state"] = "pending"
        save(path, ep)
        return f


def check(path: str, no: int, state: str, note: str = "") -> dict:
    """Claude's check of a frame before the author sees it: pending | fail (note says what) | fixing (note says
    how) | pass (note says what was fixed, if anything)."""
    if state not in QC_STATES:
        raise ValueError(f"state must be one of {QC_STATES}")
    with LOCK:
        ep = load(path)
        f = frame(ep, no)
        q = f.setdefault("qc", {"state": "pending", "issues": [], "fixes": []})
        q["state"] = state
        if note:
            q.setdefault("issues" if state == "fail" else "fixes", []).append(note)
        save(path, ep)
        return f


def approve(path: str, no: int, index: int = -1) -> dict:
    ep_dir = os.path.dirname(os.path.abspath(path))
    with LOCK:
        ep = load(path)
        f = frame(ep, no)
        src = os.path.join(ep_dir, f["renders"][index]["file"])
        dst = os.path.join(ep_dir, "approved", f"p{no:02d}.png")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(dst)):
            shutil.copyfile(src, dst)
        f["approved"] = _rel(ep_dir, dst)
        f["status"] = "approved"
        f["render_count"] = f.get("render_count", len([r for r in f.get("renders", []) if r.get("kind") == "render"]))
        f["renders"] = [{"file": f["approved"], "kind": "approved"}]   # the card shows only the approved picture
        save(path, ep)
        return f


def insert_after(path: str, after: int, fields: dict) -> dict:
    """Insert a new picture right after picture `after`: every later picture moves up one number, and its approved
    file (approved/pNN.png) is renamed with it, highest first so nothing is overwritten. Frame files in frames/ keep
    their names (they are referenced by path). Run only while nothing is rendering or editing: a job that is writing
    to a picture by number would land on the wrong one.
    fields: the new frame's own keys (staging, script, chars, prompt, renders...); its number and section are set here."""
    ep_dir = os.path.dirname(os.path.abspath(path))
    with LOCK:
        ep = load(path)
        later = sorted((f for f in ep["frames"] if f["no"] > after), key=lambda f: -f["no"])
        for f in later:
            old, new = f["no"], f["no"] + 1
            a_old = os.path.join(ep_dir, "approved", f"p{old:02d}.png")
            a_new = os.path.join(ep_dir, "approved", f"p{new:02d}.png")
            if os.path.exists(a_old):
                os.replace(a_old, a_new)
            rel_old, rel_new = f"approved/p{old:02d}.png", f"approved/p{new:02d}.png"
            if f.get("approved") == rel_old:
                f["approved"] = rel_new
            for r in f.get("renders", []):
                if r["file"] == rel_old:
                    r["file"] = rel_new
            f["no"] = new
        base = frame(ep, after)
        nf = {"section": base.get("section"), "scene": base.get("scene"), "script": [], "staging": "", "chars": [],
              "extras": [], "costumes": {}, "prompt": "", "reuse": None, "notes": "", "renders": [],
              "status": "review"}
        nf.update(fields)
        nf["no"] = after + 1
        ep["frames"].append(nf)
        ep["frames"].sort(key=lambda f: f["no"])
        save(path, ep)
        return nf


def unqueue(path: str, nos: list[int], mark_skip: bool = True) -> list[int]:
    """Call off queued renders. A picture waiting in the queue goes back to what it was ("review" with renders,
    "todo" without; an approved picture stays approved). mark_skip: also set skip_once, so a page that still holds
    the number in its line skips it when its turn comes (render() reloads this module before each picture, so this
    works on a page started before the unqueue endpoint existed). The page's /unqueue takes the number out of its
    line itself and passes mark_skip=False. A render already running is not stopped.
    Added 2026-12-06: an approved picture's leftover reroll had no way out of the line, and the author asked
    "What's the point of saving and hiding an extra take...just remove it.\""""
    done = []
    with LOCK:
        ep = load(path)
        for no in nos:
            f = frame(ep, no)
            if f.get("status") == "rendering":
                continue
            if f.get("status") == "queued":
                f["status"] = "review" if f.get("renders") else "todo"
            if mark_skip:
                f["skip_once"] = True
            done.append(no)
        save(path, ep)
    return done


def mark_queued(path: str, no: int) -> None:
    """A picture queued again renders again: clear a skip left by an earlier unqueue."""
    if frame(load(path), no).get("skip_once"):
        update(path, no, skip_once=False)


def hold_reroll(path: str, no: int) -> bool:
    """True (and the frame set to wait) when a reroll must wait for the author's note to be applied first."""
    f = frame(load(path), no)
    if (f.get("notes") or "").strip() and not f.get("note_applied"):
        update(path, no, status="fix", reroll_after_note=True)
        return True
    return False


def summary(path: str) -> dict:
    """What needs attention: counts, notes not yet applied, frames waiting for Claude's check or the author's."""
    ep = load(path)
    fr = [f for f in ep["frames"] if not f.get("reuse")]
    counts: dict[str, int] = {}
    for f in fr:
        counts[f.get("status", "todo")] = counts.get(f.get("status", "todo"), 0) + 1
    return {
        "episode": f"{ep['project']} {ep['episode']}", "pictures": len(fr), "counts": counts,
        "notes_to_apply": [{"no": f["no"], "note": f["notes"], "reroll_asked": bool(f.get("reroll_after_note")),
                            # the version he picked on the page: a fix starts from THIS file, not the newest
                            "picked": ((f.get("renders") or [{}])[f["picked"]].get("file")
                                       if isinstance(f.get("picked"), int) and 0 <= f["picked"] < len(f.get("renders") or [])
                                       else None)}
                           for f in fr if (f.get("notes") or "").strip() and not f.get("note_applied")
                           and f.get("status") != "approved"],
        "to_check": [f["no"] for f in fr if f.get("status") == "review"
                     and (f.get("qc") or {}).get("state") in (None, "pending")],
        "waiting_for_author": [f["no"] for f in fr if f.get("status") == "review"
                               and (f.get("qc") or {}).get("state") == "pass"],
        "fixing": [f["no"] for f in fr if (f.get("qc") or {}).get("state") == "fixing"
                   and f.get("status") != "approved"],
    }


# the names the command line and the first episode's scripts used
add = attach
qc = check


def select(ep: dict, keys: list[str]) -> list[int]:
    nos = []
    for k in keys:
        if k.isdigit():
            nos.append(int(k))
        elif k == "pending":
            nos += [f["no"] for f in ep["frames"] if f.get("status") in ("todo", "reroll", "queued")
                    and not f.get("reuse")]
        else:
            nos += [f["no"] for f in ep["frames"] if f.get("section") == k and not f.get("reuse")
                    and f.get("status") != "approved"]
    return nos


CLI = """
    python tools/episode.py render  <episode.json> <no|A|B..|pending> ...
    python tools/episode.py prompt  <episode.json> <no>          # print the prompt, render nothing
    python tools/episode.py add     <episode.json> <no> <file>   # record a repaired picture as a version
    python tools/episode.py approve <episode.json> <no> [index]  # copy that version to approved/pNN.png
    python tools/episode.py qc      <episode.json> <no> <pending|fail|fixing|pass> ["note"]   # Claude's check
    python tools/episode.py status  <episode.json>
"""

if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(CLI)
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "render":
        for no in select(load(path), sys.argv[3:]):
            print(no, render(path, no), flush=True)
    elif cmd == "prompt":
        ep = load(path)
        print(prompt_for(ep, frame(ep, int(sys.argv[3]))))
    elif cmd == "add":
        attach(path, int(sys.argv[3]), sys.argv[4])
    elif cmd == "qc":
        check(path, int(sys.argv[3]), sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else "")
    elif cmd == "approve":
        approve(path, int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else -1)
    elif cmd == "status":
        print(json.dumps(summary(path), ensure_ascii=False, indent=1))
    else:
        raise SystemExit(CLI)
