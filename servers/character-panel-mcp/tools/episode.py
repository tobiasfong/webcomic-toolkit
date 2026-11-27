"""Episode file: one JSON per episode that drives every frame render and records every decision.

The file lives with the episode's output (gitignored), e.g. output/<project>/<episode>/episode.json:

    {
      "project": "<bible project>", "episode": "ep01", "size": [1536, 864], "seed_base": 20261127,
      "style": "<style sentence appended to every frame prompt>",
      "scenes":   {"<scene_id>": {"place": "<place words>", "costumes": {"<character_id>": "<costume words>"}}},
      "sections": {"A": "<title>", ...},
      "frames": [
        {"no": 1, "section": "A", "scene": "<scene_id>",
         "script": ["<the script's lines on this picture>"], "staging": "<the author's staging line>",
         "chars":  ["<character_id>", ...],     # each gets its bible picture as a reference, in this order
         "extras": ["<character_id>", ...],     # in the picture but described in words only (crowds)
         "costumes": {"<character_id>": "<costume words for this frame only>"},
         "prompt": "<scene sentence; {place} is replaced by the scene's place words>",
         "reuse": null,                          # or the number of the frame whose picture this one shows
         "status": "todo | queued | rendering | review | reroll | approved",
         "renders": [{"file": "frames/p01_123.png", "seed": 123, "kind": "render|edit"}],
         "approved": "approved/p01.png", "notes": ""}
      ]
    }

The prompt follows AGENTS.md, "A CG OR NEW POSE FROM AN APPROVED SPRITE": only the bible pictures as references,
padded on their own backdrop; the place in words; each character's description RESOLVED FROM THE BIBLE (never
retyped), with a per-scene or per-frame costume swapped in; then "Each keeps the face, hair and costume ...".

CLI (character-panel venv):
    python tools/episode.py render  <episode.json> <no|A|B..|pending> ...
    python tools/episode.py prompt  <episode.json> <no>          # print the prompt, render nothing
    python tools/episode.py add     <episode.json> <no> <file>   # record an edit (box edit etc.) as a render
    python tools/episode.py approve <episode.json> <no> [index]  # copy that render to approved/pNN.png
"""
import json
import os
import shutil
import sys
import threading

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import characters as ch  # noqa: E402
import klein_workflow as kw  # noqa: E402

LOCK = threading.RLock()


def load(path):
    with LOCK, open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, ep):
    with LOCK:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ep, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)


def frame(ep, no):
    for f in ep["frames"]:
        if f["no"] == no:
            return f
    raise KeyError(f"no frame {no}")


def update(path, no, **fields):
    """Read-modify-write one frame under the lock (the review page and the render worker both write)."""
    with LOCK:
        ep = load(path)
        frame(ep, no).update(fields)
        save(path, ep)
        return ep


def _char(project, cid):
    e = ch.get_character(cid, project=project)
    if not e:
        raise SystemExit(f"{cid} is not in the {project} bible")
    return e


def padded(ep_dir, project, cid):
    """The character's primary bible picture on a canvas 12% wider and 18% taller, in its own backdrop color
    (AGENTS.md trap 2: Klein copies a tight reference's crop). Cached until the bible picture changes."""
    src = _char(project, cid)["ref_paths"][0]
    out = os.path.join(ep_dir, "_padded", cid + ".png")
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        return out
    im = Image.open(src).convert("RGB")
    canvas = Image.new("RGB", (int(im.width * 1.12), int(im.height * 1.18)), im.getpixel((6, 6)))
    canvas.paste(im, ((canvas.width - im.width) // 2, (canvas.height - im.height) // 2))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    canvas.save(out)
    return out


def _desc(project, cid, costume=None):
    d = _char(project, cid)["description"].rstrip(". ")
    if costume:
        d = d.split(";")[0] + "; " + costume
    return d


def prompt_for(ep, f):
    scene = ep.get("scenes", {}).get(f.get("scene") or "", {})
    costumes = {**scene.get("costumes", {}), **f.get("costumes", {})}
    text = f["prompt"].replace("{place}", scene.get("place", "")).strip()
    parts = [text]
    for i, cid in enumerate(f.get("chars", []), 1):
        parts.append(f"The character from image {i}: {_desc(ep['project'], cid, costumes.get(cid))}.")
    extras = f.get("extras", [])
    if extras:
        parts.append("Also in the picture: " + "; ".join(_desc(ep["project"], c, costumes.get(c)) for c in extras)
                     + ".")
    n = len(f.get("chars", []))
    if n > 1:
        parts.append("Each keeps the face, hair and costume of their own reference image.")
    elif n == 1:
        parts.append("The character keeps the face and hair of the reference image.")
    if ep.get("style"):
        parts.append(ep["style"])
    return " ".join(parts)


def render(path, no):
    """Render one frame on a fresh seed, record it, and mark it for review."""
    ep = load(path)
    f = frame(ep, no)
    if f.get("reuse"):
        return None
    if not f.get("prompt"):
        raise ValueError(f"picture {no} has no prompt yet")
    ep_dir = os.path.dirname(os.path.abspath(path))
    refs = [padded(ep_dir, ep["project"], c) for c in f.get("chars", [])]
    seed = ep.get("seed_base", 1) + no + 1000 * len([r for r in f.get("renders", []) if r.get("kind") == "render"])
    w, h = ep.get("size", [1536, 864])
    update(path, no, status="rendering")
    try:
        out = kw.generate(prompt_for(ep, f), os.path.join(ep_dir, "frames"), w, h, seed=seed,
                          stem=f"p{no:02d}", refs=refs or None, add_style=False)
    except Exception:
        update(path, no, status="reroll")
        raise
    with LOCK:
        ep = load(path)
        f = frame(ep, no)
        f.setdefault("renders", []).append({"file": os.path.relpath(out, ep_dir).replace("\\", "/"),
                                            "seed": seed, "kind": "render"})
        f["status"] = "review"
        save(path, ep)
    return out


def add(path, no, file, kind="edit"):
    ep_dir = os.path.dirname(os.path.abspath(path))
    with LOCK:
        ep = load(path)
        f = frame(ep, no)
        f.setdefault("renders", []).append({"file": os.path.relpath(os.path.abspath(file), ep_dir)
                                            .replace("\\", "/"), "kind": kind})
        f["status"] = "review"
        save(path, ep)


def approve(path, no, index=-1):
    ep_dir = os.path.dirname(os.path.abspath(path))
    with LOCK:
        ep = load(path)
        f = frame(ep, no)
        src = os.path.join(ep_dir, f["renders"][index]["file"])
        dst = os.path.join(ep_dir, "approved", f"p{no:02d}.png")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        f["approved"] = os.path.relpath(dst, ep_dir).replace("\\", "/")
        f["status"] = "approved"
        save(path, ep)


def select(ep, keys):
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


if __name__ == "__main__":
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "render":
        for no in select(load(path), sys.argv[3:]):
            print(no, render(path, no), flush=True)
    elif cmd == "prompt":
        ep = load(path)
        print(prompt_for(ep, frame(ep, int(sys.argv[3]))))
    elif cmd == "add":
        add(path, int(sys.argv[3]), sys.argv[4])
    elif cmd == "approve":
        approve(path, int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else -1)
    else:
        raise SystemExit(__doc__)
