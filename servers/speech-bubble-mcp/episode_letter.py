"""
episode_letter.py -- letter a whole animated episode, from its approved animations to one lettered video.

An "episode" is the character-panel server's episode file (episode.json): every picture's script lines are its
bubbles' words. The animations are the anime-production server's approved FINALs. The steps:

    build_plain_shots     FINAL_<episode>_pNN.webp -> plain/<episode>_pNN.mp4 (1920x1080, 24 fps, each WebP frame
                          held for its own duration, so trims and speed changes play as approved)
    tail_sheets           gridded contact sheets of every speaking shot's HOLD frame (its last frame, which the
                          bubbles sit on), labeled with who speaks -- to read each speaker's position off
    build_layout          lettering_layout.json for the layout page (layout_server.py): every bubble from the script
                          with a recommended position; the author's own placements survive a rebuild
    letter                every shot lettered from that layout, then the episode joined into one video

Files beside the episode (no code per episode):

    tails.json            {"tails": {"<no>": {"<speaker as the script writes it>": [x, y]}},
                           "second_tails": {"<no>": [x, y]}}   -- fractions of the frame; a picture in
                          second_tails gets a double-layered balloon (one line said by two characters at once)
    lettering.json        {"timing": {"cps", "min_read", "lead", "fade", "tail", "target"},
                           "screen": {"<no>": {"seed": [x, y], "zoom": 1.08}},   -- a phone screen held still with a
                          push-in, its chat line drawn into the screen's own bubble (see Episode.screens, screen.py)
                           "extra": {"<no>": [bubble, ...]}}   -- lettering that is not a script line ("TO BE
                          CONTINUED"); target = the episode's length in seconds (the last shot's hold is stretched to
                          land on it, e.g. the end of its song), 0 for none
                           "parts": {"<no>": [seconds, ...]}   -- where each next speaker's clip begins in a FINAL
                          joined from several takes, one speaker each (see _plan)
    lettering_layout.json the layout page's file; lettering_log.json; concat_list.txt

Script lines: "Caption text: ..." / "Second caption text: ..." become captions, a line in _underscores_ a thought,
anything else speech; "<Speaker> second bubble: ..." is the same speaker's next bubble. "<Speaker> (off-screen): ..."
is a hexagon; it gets a tail only when tails.json gives that speaker one (a voice from a phone in the picture).
"""
from __future__ import annotations

import io
import json
import os
import re
import struct
import subprocess

import numpy as np
from PIL import Image, ImageDraw

import video

HERE = os.path.dirname(os.path.abspath(__file__))
ANIME_OUTPUT = os.environ.get("WEBCOMIC_ANIME_OUTPUT",
                              os.path.join(os.path.dirname(HERE), "anime-production-mcp", "output"))
FPS, W, H = 24, 1920, 1080
TIMING = {"cps": 24.0,       # reading speed, characters a second (the author's call: 17 felt slow)
          "min_read": 1.2,   # shortest time a bubble is up before the next one comes in
          "lead": 0.4,       # into the shot before the first bubble
          "fade": 0.3,       # each bubble's fade-in
          "tail": 0.6,       # after the last bubble has been read
          "target": 0.0}     # the episode's length; 0 = whatever the shots add up to
QUOTES = "\"“”「」"
KEEP = ("id", "kind", "text", "at", "tail", "max_width", "double")


class Episode:
    def __init__(self, episode_path: str):
        self.path = os.path.abspath(episode_path)
        self.dir = os.path.dirname(self.path)
        with open(self.path, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.project, self.name = doc["project"], doc["episode"]
        self.frames = sorted(doc["frames"], key=lambda f: f["no"])
        self.out = os.path.join(ANIME_OUTPUT, self.project)
        # a sorted project (one with takes/, as an episode series is) keeps each episode's FINALs, plain/ and
        # lettered/ in <project>/<episode>/ and the finished videos in <project>/videos/ (store.episode_home)
        sorted_ = os.path.isdir(os.path.join(self.out, "takes"))
        self.home = os.path.join(self.out, self.name) if sorted_ else self.out
        self.videos = os.path.join(self.out, "videos") if sorted_ else self.out

    def f(self, name):
        return os.path.join(self.dir, name)

    def shot(self, no):
        return f"{self.name}_p{no:02d}"

    def final(self, no):
        return os.path.join(self.home, f"FINAL_{self.shot(no)}.webp")

    def plain(self, no):
        return os.path.join(self.home, "plain", f"{self.shot(no)}.mp4")

    def plain_after(self, no):
        return os.path.join(self.home, "plain", f"{self.shot(no)}_after.mp4")

    def after(self):
        """lettering.json "after": {"<no>": "<webp>"} -- a clip played straight after picture no's lettered shot,
        unlettered, so the bubbles sit on the end of the first part (a two-clip picture whose line belongs to its
        first clip). Relative paths are from the FINALs' folder."""
        s = _read(self.f("lettering.json"), {})
        return {int(k): (v if os.path.isabs(v) else os.path.join(self.home, v)) for k, v in s.get("after", {}).items()}

    def parts(self):
        """lettering.json "parts": {"<no>": [seconds, ...]} -- a FINAL joined from one clip per speaker: where each
        clip after the first begins, so that speaker's bubble comes in as they start talking."""
        s = _read(self.f("lettering.json"), {})
        return {int(k): [float(x) for x in v] for k, v in s.get("parts", {}).items()}

    def src(self, f):
        """The picture whose animation a frame plays (a frame may reuse another's)."""
        return int(f["reuse"]) if f.get("reuse") else f["no"]

    def settings(self):
        s = _read(self.f("lettering.json"), {})
        return {**TIMING, **s.get("timing", {})}, {int(k): v for k, v in s.get("extra", {}).items()}

    def screens(self):
        """lettering.json "screen": {"<no>": {"seed": [x, y], "zoom": 1.08, ...}} -- a picture that is a phone (or
        any screen) held still with a slow push-in instead of an animation. With a "seed" (a point inside the
        empty message bubble the picture shows, as fractions of the frame), its non-caption lines are drawn INTO
        that bubble at the screen's angle (screen.py) rather than as balloons; captions stay captions. Optional:
        "zoom", "tol", "font", "color", "max_px", "pad", "px" (an exact size), "rotate" (degrees anticlockwise),
        "line_gap", "edge" (see screen.plan), "labels" (the app's own text, see screen.add_labels), "still" (a
        cleaned copy of the approved still to use, relative to the episode folder)."""
        s = _read(self.f("lettering.json"), {})
        return {int(k): v for k, v in s.get("screen", {}).items()}

    def still(self, f):
        p = f.get("approved") or ""
        return p if os.path.isabs(p) else os.path.join(self.dir, p)

    def on_screen(self, no):
        """True when picture no's spoken lines are drawn on its screen, not as balloons."""
        return bool(self.screens().get(no, {}).get("seed"))

    def tails(self):
        t = _read(self.f("tails.json"), {})
        return ({int(k): v for k, v in t.get("tails", {}).items()},
                {int(k): v for k, v in t.get("second_tails", {}).items()})


def _read(path, default):
    if not os.path.isfile(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def durations(path):
    """Each frame's duration (ms) in an animated WebP, read from its ANMF chunks (Pillow does not expose them)."""
    b = open(path, "rb").read()
    i, out = 12, []
    while i + 8 <= len(b):
        tag, n = b[i:i + 4], struct.unpack("<I", b[i + 4:i + 8])[0]
        if tag == b"ANMF":
            out.append(int.from_bytes(b[i + 8 + 12:i + 8 + 15], "little"))
        i += 8 + n + (n & 1)
    return out


# --------------------------------------------------------------------------- plain shots

def build_plain_shots(episode_path: str, nos: list[int] | None = None) -> list[dict]:
    ep = Episode(episode_path)
    ff = video.find_ffmpeg()
    done = []
    after = ep.after()
    screens = ep.screens()
    t, _ = ep.settings()
    jobs = []
    for f in ep.frames:
        no = f["no"]
        if nos and no not in nos:
            continue
        if f.get("reuse"):
            continue                                   # plays the other picture's shot
        if no in screens:
            done.append(_screen_shot(ep, f, screens[no], t))
            continue
        jobs.append((no, ep.final(no), ep.plain(no)))
        if no in after:
            jobs.append((no, after[no], ep.plain_after(no)))
    for no, src, out in jobs:
        if not os.path.isfile(src):
            done.append({"no": no, "error": "no FINAL"})
            continue
        done.append({"no": no, "plain": out, "seconds": _encode_plain(ff, src, out)})
    return done


def _encode_plain(ff: str, src: str, out: str) -> float:
    """An animated WebP as a plain video."""
    os.makedirs(os.path.dirname(out), exist_ok=True)
    proc = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "bmp", "-r",
                             str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                             "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    im, owed, n = Image.open(src), 0.0, 0
    for k, ms in enumerate(durations(src)):
        im.seek(k)
        a = np.asarray(im.convert("RGB"))
        top = (a.shape[0] - H) // 2                     # 1088-high takes lose 4 px top and bottom
        buf = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(a[top:top + H, :W])).save(buf, "BMP")
        owed += ms * FPS / 1000                         # carry the rounding so the length stays true
        reps = int(round(owed))
        owed -= reps
        for _ in range(reps):
            proc.stdin.write(buf.getvalue())
        n += reps
    proc.stdin.close()
    proc.wait()
    return round(n / FPS, 2)


def _screen_shot(ep: Episode, f: dict, cfg: dict, t: dict) -> dict:
    """A screen picture's plain shot: its approved still with a slow push-in, its spoken lines (if it has a seed)
    drawn into the screen's message bubble. Long enough for every line to be read, so lettering holds nothing."""
    import screen
    no, still = f["no"], (os.path.join(ep.dir, cfg["still"]) if cfg.get("still") else ep.still(f))
    if not os.path.isfile(still):
        return {"no": no, "error": "no approved still"}
    lines = [parse(l) for l in f.get("script", [])]
    shown = [b["text"] for b in lines if b["kind"] != "caption"] if cfg.get("seed") else []
    text = " ".join(shown) or None
    secs = t["lead"] + sum(t["fade"] + max(t["min_read"], len(b["text"]) / t["cps"]) for b in lines) + t["tail"]
    r = screen.render(still, ep.plain(no), max(secs, float(cfg.get("min_seconds", 2.0))), text, cfg.get("seed"),
                      start=t["lead"], fade=t["fade"], zoom=float(cfg.get("zoom", 1.08)), fps=FPS,
                      tol=int(cfg.get("tol", 5)), font=cfg.get("font"), color=tuple(cfg.get("color", (20, 20, 20))),
                      max_px=int(cfg.get("max_px", 0)), pad=tuple(cfg.get("pad", (0.07, 0.10))),
                      px=int(cfg.get("px", 0)), rotate=float(cfg.get("rotate", 0)),
                      line_gap=float(cfg.get("line_gap", 0.28)), edge=float(cfg.get("edge", 0.02)),
                      labels=cfg.get("labels"))
    return {"no": no, "plain": r["path"], "seconds": r["seconds"], "screen": True, "font_px": r["font_px"]}


# --------------------------------------------------------------------------- bubbles from the script

def parse(line):
    m = re.match(r"^([^:]{1,160}):\s*(.*)$", line)     # a label can carry a long description of the speaker
    label, text = (m.group(1).strip(), m.group(2).strip()) if m else ("", line.strip())
    if "caption" in label.lower():
        return {"kind": "caption", "text": text}
    speaker = re.sub(r"\s*\(?second bubble\)?$", "", label, flags=re.I)
    text = re.sub(r"_(\s+)_(?=\S)", r"\1", text) if re.fullmatch(r"_[^_]+_(\s+_[^_]+_)+", text) else text   # Word can
    # split one italic line into runs ("_The boss_ _is here!_"): one thought, not two marked spans
    if len(text) > 1 and text[0] == "_" and text[-1] == "_":
        return {"kind": "thought", "speaker": speaker, "text": text[1:-1].strip()}
    if text and text[0] in QUOTES:
        text = text[1:]
    if text and text[-1] in QUOTES:
        text = text[:-1]
    kind = "offscreen" if re.search(r"off-?\s?screen", label, re.I) else "speech"
    return {"kind": kind, "speaker": speaker, "text": text.strip()}


def speakers(ep: Episode) -> dict[int, list[str]]:
    out = {}
    for f in ep.frames:
        sp = []
        for line in f.get("script", []):
            b = parse(line)
            if b["kind"] != "caption" and ep.on_screen(f["no"]):
                continue                                # drawn on the screen, no balloon and no tail
            if b["kind"] != "caption" and b["speaker"] not in sp:
                sp.append(b["speaker"])
        if sp:
            out[f["no"]] = sp
    return out


def hold_frame(ep: Episode, no: int) -> Image.Image:
    if not os.path.isfile(ep.final(no)) and os.path.isfile(ep.plain(no)):    # a screen picture: its plain shot
        tmp = ep.f(f"hold_p{no:02d}.tmp.png")
        video.grab_frame(ep.plain(no), tmp)
        with Image.open(tmp) as im:
            f = im.convert("RGB").resize((W, H))
        os.remove(tmp)
        return f
    im = Image.open(ep.final(no))
    im.seek(im.n_frames - 1)
    f = im.convert("RGB")
    top = (f.height - H) // 2
    return f.crop((0, top, W, top + H))


def tail_sheets(episode_path: str, out_dir: str | None = None) -> dict:
    """Gridded contact sheets (16 shots each, grid in tenths, the middle lines red) of every speaking shot's hold
    frame, labeled "<no> <speakers' initials>". Read each speaker's mouth off them as [x, y] fractions into tails.json."""
    ep = Episode(episode_path)
    sp = speakers(ep)
    out_dir = out_dir or ep.f("tail_sheets")
    os.makedirs(out_dir, exist_ok=True)
    ab = lambda s: "".join(w[0] for w in s.split() if w[0].isupper())          # noqa: E731
    CW, CH, cols = 384, 216, 4
    items, sheets = list(sp.items()), []
    for part in range(0, len(items), 16):
        chunk = items[part:part + 16]
        rows = (len(chunk) + cols - 1) // cols
        s = Image.new("RGB", (cols * CW, rows * CH), "black")
        d = ImageDraw.Draw(s)
        for i, (no, who) in enumerate(chunk):
            x, y = (i % cols) * CW, (i // cols) * CH
            s.paste(hold_frame(ep, no).resize((CW, CH)), (x, y))
            for k in range(1, 10):
                c = (255, 60, 60) if k == 5 else (0, 220, 255)
                d.line([(x + k * CW / 10, y), (x + k * CW / 10, y + CH)], fill=c)
                d.line([(x, y + k * CH / 10), (x + CW, y + k * CH / 10)], fill=c)
            lab = f"{no} " + "/".join(ab(t) for t in who)
            d.rectangle([x, y, x + 8 * len(lab) + 6, y + 13], fill="black")
            d.text((x + 3, y + 1), lab, fill="yellow")
        p = os.path.join(out_dir, f"tails_{part // 16 + 1}.png")
        s.save(p)
        sheets.append({"sheet": p, "pictures": [n for n, _ in chunk]})
    have, _ = ep.tails()
    missing = {no: [w for w in who if w not in have.get(no, {})] for no, who in sp.items()}
    return {"sheets": sheets, "speakers": {str(k): v for k, v in sp.items()},
            "missing_tails": {str(k): v for k, v in missing.items() if v}}


def bubble_specs(ep: Episode) -> dict[int, list[dict]]:
    tails, second = ep.tails()
    out = {}
    for f in ep.frames:
        specs = []
        for i, line in enumerate(f.get("script", [])):
            b = parse(line)
            if b["kind"] != "caption" and ep.on_screen(f["no"]):
                continue                                # drawn into the screen's own bubble by its plain shot
            b["id"] = f"p{f['no']:02d}_{i + 1}"
            if b["kind"] != "caption":
                tail = tails.get(f["no"], {}).get(b["speaker"])
                if tail is None and b["kind"] == "offscreen":
                    specs.append(b)
                    continue
                if tail is None:
                    raise ValueError(f"picture {f['no']}: no tail for {b['speaker']!r} in tails.json")
                b["tail"] = tail
                if f["no"] in second:
                    b["double"] = {"tail": second[f["no"]]}
            specs.append(b)
        out[f["no"]] = specs
    return out


def recommend(specs):
    """Starting positions (the author's rules: never over a face; captions top-left then top-right, narrow enough to
    clear heads): speech and thought centered under the speaker at 70% of the frame height, pushed sideways off an
    earlier bubble."""
    placed, caps = [], 0
    for b in specs:
        if b["kind"] == "caption":
            b["at"] = "top-left" if caps == 0 else "top-right"
            b["max_width"] = 0.32
            caps += 1
            continue
        tx, ty = b.get("tail", (0.5, 0.3))
        x, y = min(0.84, max(0.16, tx)), min(0.85, max(0.70, ty + 0.30))
        for _ in range(4):
            clash = next((p for p in placed if abs(p[0] - x) < 0.30 and abs(p[1] - y) < 0.16), None)
            if not clash:
                break
            x = min(0.84, max(0.16, clash[0] + 0.32 if clash[0] < 0.55 else clash[0] - 0.32))
        b["at"] = [round(x, 3), round(y, 3)]
        placed.append((x, y))
    return specs


def build_layout(episode_path: str) -> dict:
    ep = Episode(episode_path)
    _, extra = ep.settings()
    specs = bubble_specs(ep)
    out_p = ep.f("lettering_layout.json")
    old = {}
    for s in _read(out_p, {"shots": []})["shots"]:
        for b in s["bubbles"]:
            old[b["id"]] = b
    hold_dir = ep.f("hold")
    os.makedirs(hold_dir, exist_ok=True)
    shots = []
    for f in ep.frames:
        no = f["no"]
        bs = recommend([dict(b) for b in specs[no]]) + [dict(b) for b in extra.get(no, [])]
        for b in bs:
            for k in ("at", "max_width", "tail", "start", "start_exact"):     # his placements and timings win over the recommendation
                if b["id"] in old and k in old[b["id"]]:
                    b[k] = old[b["id"]][k]
        hp = os.path.join(hold_dir, f"p{no:02d}.png")
        hold_frame(ep, ep.src(f)).save(hp)
        shots.append({"id": str(no), "frame": hp, "script": f.get("script", []), "bubbles": bs})
    tmp = out_p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"project": ep.project, "lang": "en", "shots": shots}, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, out_p)
    return {"layout": out_p, "shots": len(shots), "bubbles": sum(len(s["bubbles"]) for s in shots),
            "doubles": [s["id"] for s in shots for b in s["bubbles"] if b.get("double")]}


# --------------------------------------------------------------------------- lettering

def _plan(shot, base, t, parts=()):
    """Each bubble's start and the shot's length. A bubble may carry its own "start" (seconds into the shot): it
    comes in no earlier than that -- for a line that must wait for the action (a cough after the man sits up).
    "start_exact" brings it in at exactly that time even while the bubble before is still being read -- for a
    second speaker who talks before the first line could be read through (a two-clip picture whose b clip is the
    second speaker).

    `parts` = where each next speaker's clip begins (Episode.parts). A change of speaker moves on to the next clip,
    and that speaker's bubble comes in "lead" seconds after they start talking, whether or not the line before has
    been read: waiting for it brought the bubble in seconds after they had finished, and holding the clip before
    until it was read put a pause between the two (the author turned down both, episode 13).

    The shot lasts until every bubble has been read, one after another; what the clips do not cover is held on the
    last frame."""
    start, starts, need = t["lead"], [], 0.0
    part, who = 0, None
    for b in shot["bubbles"]:
        read = max(t["min_read"], len(b["text"]) / t["cps"])
        at = None
        if b["kind"] != "caption":
            if who is not None and b.get("speaker") != who and part < len(parts):
                at = parts[part] + t["lead"]
                start = max(start, at)
                part += 1
            who = b.get("speaker")
        if b.get("start_exact") is not None:
            at = float(b["start_exact"])
            need = max(need, at + read + t["tail"])
        else:
            if b.get("start") is not None:
                start = max(start, float(b["start"]))
            at = start if at is None else at
            need = max(need, start + read + t["tail"])
        starts.append(round(at, 3))
        start = max(start, at + t["fade"] + read) if at >= start else start + t["fade"] + read
    return starts, max(base, need) if shot["bubbles"] else base


def letter(episode_path: str, nos: list[int] | None = None, assemble: bool = True, letter_video=None) -> dict:
    """Letter every shot (or `nos`) from the layout page's file, exactly as the author placed it, then join the
    episode. `letter_video` is the speech-bubble server's own tool (passed in, to keep this module importable)."""
    ep = Episode(episode_path)
    t, _ = ep.settings()
    with open(ep.f("lettering_layout.json"), encoding="utf-8") as fh:
        doc = json.load(fh)
    reuse = {f["no"]: ep.src(f) for f in ep.frames}
    base = {int(s["id"]): video.probe(ep.plain(reuse[int(s["id"])]))["duration"] for s in doc["shots"]}
    parts = ep.parts()
    plans = {int(s["id"]): _plan(s, base[int(s["id"])], t, parts.get(int(s["id"]), ())) for s in doc["shots"]}
    length = {no: p[1] for no, p in plans.items()}
    last = int(doc["shots"][-1]["id"])
    length[last] += max(0.0, t["target"] - sum(length.values()))
    log_p = ep.f("lettering_log.json")
    rows = {r["no"]: r for r in _read(log_p, [])}
    for s in doc["shots"]:
        no = int(s["id"])
        if nos and no not in nos:
            continue
        src = ep.plain(reuse[no])
        if not s["bubbles"]:
            # plays as its plain animation; letter_video needs a bubble to hold a shot longer, so a `target` that
            # must stretch the LAST shot needs that shot to carry lettering (a "TO BE CONTINUED" in "extra")
            rows[no] = {"no": no, "file": src, "seconds": base[no], "lettered": False}
            continue
        starts, _ = plans[no]
        bubbles = [dict({k: b[k] for k in KEEP if k in b}, start=st) for b, st in zip(s["bubbles"], starts)]
        r = letter_video(project=ep.project, source=src, bubbles=bubbles, lang="en", name=ep.shot(no),
                         fade=t["fade"], hold=f"{max(0.0, length[no] - base[no]):.3f}")
        rows[no] = {"no": no, "file": r["path"], "seconds": r["seconds"], "held": r.get("held"), "lettered": True}
    after = ep.after()
    for no, r in rows.items():
        if no in after:
            r["after"] = ep.plain_after(no)
    ordered = [rows[int(s["id"])] for s in doc["shots"] if int(s["id"]) in rows]
    with open(log_p, "w", encoding="utf-8") as fh:
        json.dump(ordered, fh, indent=1)
    res = {"lettered": [r["no"] for r in ordered if nos is None or r["no"] in nos]}
    if assemble and len(ordered) == len(doc["shots"]):
        res.update(join(ep, [x for r in ordered
                             for x in ([r, {"no": r["no"], "file": r["after"]}] if r.get("after") else [r])]))
    elif assemble:
        res["not_assembled"] = "some shots have not been lettered yet"
    return res


def join(ep: Episode, rows) -> dict:
    """Join the lettered shots end to end without re-encoding (ffmpeg's concat reader, stream copy -- seconds, where
    re-encoding frame by frame took ~15 minutes). Every shot comes out of the same encoder at the same size and
    rate, so the streams join cleanly. Writes <project>_<episode>_en.mp4 and a timeline beside it, in the project's
    videos/ when it has one."""
    ff = video.find_ffmpeg()
    out = os.path.join(ep.videos, f"{ep.project}_{ep.name}_en.mp4")
    os.makedirs(ep.videos, exist_ok=True)
    lst = ep.f("concat_list.txt")
    with open(lst, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write("file '" + r["file"].replace("\\", "/").replace("'", "'\\''") + "'\n")
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", out], check=True, stdin=subprocess.DEVNULL)
    t, timeline = 0.0, []
    for r in rows:
        d = video.probe(r["file"])["duration"]
        timeline.append({"no": r["no"], "start": round(t, 3), "seconds": round(d, 3)})
        t += d
    with open(out.replace(".mp4", "_timeline.json"), "w", encoding="utf-8") as fh:
        json.dump({"total_seconds": round(t, 3), "pictures": timeline}, fh, indent=1)
    return {"episode_video": out, "seconds": round(t, 2)}
