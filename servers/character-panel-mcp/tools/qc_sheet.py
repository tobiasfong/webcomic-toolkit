"""Inspection sheets for Claude's check of new frames, before the author sees them.

    python tools/qc_sheet.py <episode.json> <no> [<no> ...]      -> frames/_qc/pNN.png, one per frame
    python tools/qc_sheet.py <episode.json> zoom <no> x0 y0 x1 y1 -> frames/_qc/pNN_zoom.png (3x, gridded)

The sheet is the newest render at 1152x648 with a labeled 128 px grid (so a defect can be boxed in frame pixels),
and it prints what the frame SHOULD contain: the people the author's staging names (references), the crowd described
in words, and the count of people in all. What to look for, every frame: extra or missing people, realistic-looking
(non-anime) people, clones of one character, ghosts, bad hands (count fingers on every visible hand), stray props,
outfits off the bible, anyone standing where the staging does not put them.
"""
import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import episode  # noqa: E402


def newest(ep_dir, f):
    return os.path.join(ep_dir, f["renders"][-1]["file"]) if f.get("renders") else None


def grid(im, x0, y0, scale, step):
    d = ImageDraw.Draw(im)
    w, h = im.size
    for x in range(0, w, int(step * scale)):
        d.line([(x, 0), (x, h)], fill=(255, 0, 0), width=1)
        d.text((x + 2, 2), str(int(x0 + x / scale)), fill=(255, 255, 0))
    for y in range(0, h, int(step * scale)):
        d.line([(0, y), (w, y)], fill=(255, 0, 0), width=1)
        d.text((2, y + 2), str(int(y0 + y / scale)), fill=(255, 255, 0))
    return im


def sheet(path, no):
    ep = episode.load(path)
    ep_dir = os.path.dirname(os.path.abspath(path))
    f = episode.frame(ep, no)
    src = newest(ep_dir, f)
    if not src:
        print(no, "no render yet")
        return
    im = Image.open(src).convert("RGB")
    k = 1152 / im.width
    out = grid(im.resize((1152, round(im.height * k)), Image.LANCZOS), 0, 0, k, 128)
    os.makedirs(os.path.join(ep_dir, "frames", "_qc"), exist_ok=True)
    p = os.path.join(ep_dir, "frames", "_qc", f"p{no:02d}.png")
    out.save(p)
    refs = f.get("chars", []) + episode.bg_chars(ep, f)
    print(f"p{no:02d} {os.path.basename(src)} -> {p}")
    print(f"   staging: {f['staging']}")
    print(f"   references ({len(f.get('chars', []))}): {', '.join(f.get('chars', []))}"
          + (f" | seated: {', '.join(episode.bg_chars(ep, f))}" if episode.bg_chars(ep, f) else ""))
    if f.get("extras"):
        print(f"   crowd in words ({len(f['extras'])}): {', '.join(f['extras'])}")
    print(f"   people expected in all: {len(refs) + len(f.get('extras', []))}")


def zoom(path, no, x0, y0, x1, y1):
    ep = episode.load(path)
    ep_dir = os.path.dirname(os.path.abspath(path))
    im = Image.open(newest(ep_dir, episode.frame(ep, no))).convert("RGB").crop((x0, y0, x1, y1))
    im = grid(im.resize((im.width * 3, im.height * 3), Image.LANCZOS), x0, y0, 3, 20)
    p = os.path.join(ep_dir, "frames", "_qc", f"p{no:02d}_zoom.png")
    im.save(p)
    print(p)


if __name__ == "__main__":
    if sys.argv[2] == "zoom":
        zoom(sys.argv[1], *[int(v) for v in sys.argv[3:8]])
    else:
        for n in sys.argv[2:]:
            sheet(sys.argv[1], int(n))
