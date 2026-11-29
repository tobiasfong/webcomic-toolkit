"""
tools/still_fix.py — fixing one part of an approved-looking still without rerolling it.

Every function here is a repair that WORKED on the first manga-video episode (2026-11-27/28), each written down
with the failure that came before it, because each of those failures looked like the obvious way to do it.

THE ORDER OF PREFERENCE, the author's:
  1. Klein redraws it (box_edit). He objected, more than once, to lines traced in code: "Why are YOU tracing it
     instead of asking Klein to redraw it? It looks weird."
  2. The picture's own pixels moved, never new ones drawn: mirror_region (his idea for a left hand where a right
     should be), shrink_feature (a smile 30% smaller when four Klein redraws kept its width).
  3. His own edit, taken onto the lossless picture: take_author_edit.
Never patch hand pixels by drawing them. Never hand him a paint-over as the fix.

All functions write NEW files and never touch the source.
"""

from __future__ import annotations

import json
import os

import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # the character server
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import klein_workflow as kw  # noqa: E402


def _rgb(path: str) -> Image.Image:
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    return Image.open(path).convert("RGB")


def _stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def wipe(img: Image.Image, boxes, keep_dark: int | None = None) -> Image.Image:
    """Fill each box from its surroundings (OpenCV inpaint) so nothing of what was there is left for Klein to copy
    back -- without this a redrawn hand came back with the old one showing through, the author's "ghost hands".
    keep_dark: leave pixels darker than this alone (a dark jacket that a ghost sits in front of)."""
    a = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    m = np.zeros(a.shape[:2], np.uint8)
    for x0, y0, x1, y1 in boxes:
        m[int(y0):int(y1), int(x0):int(x1)] = 255
    if keep_dark:
        m[np.asarray(img.convert("L")) < keep_dark] = 0
    a = cv2.inpaint(a, m, 7, cv2.INPAINT_TELEA)
    return Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB))


def _fill_from_above(img: Image.Image, box) -> Image.Image:
    """Fill a box with the rows directly above it, mirrored downward: right for a background of vertical bands
    (a wall pilaster, a door frame), where a flat fill came back flat 3 times in 3."""
    a = np.asarray(img).copy()
    x0, y0, x1, y1 = [int(v) for v in box]
    for y in range(y0, y1):
        a[y, x0:x1] = a[max(0, y0 - 1 - (y - y0)), x0:x1]
    return Image.fromarray(a)


def _ring_color(a: np.ndarray, box, pad: int = 6) -> np.ndarray:
    x0, y0, x1, y1 = [int(v) for v in box]
    H, W = a.shape[:2]
    m = np.zeros((H, W), bool)
    m[max(0, y0 - pad):min(H, y1 + pad), max(0, x0 - pad):min(W, x1 + pad)] = True
    m[y0:y1, x0:x1] = False
    return np.median(a[m], axis=0)


def box_edit(image_path: str, out_dir: str, box, old: str, new: str, instruction: str, seed: int,
             target=None, scale: int = 3, margin: int = 30, clear: bool = True, keep_dark: int | None = None,
             extra_refs: list[str] | None = None, stem: str | None = None) -> dict:
    """Klein redraws what is in `box` [x0, y0, x1, y1]; only the box comes back.

    THE FORMAT IS THE FIX. A Remove row for what is there and a New row (`from: null`) for what replaces it
    (klein_workflow.edit_rows). With the generation row format every boxed edit "copied" the old hand back.
    The instruction is a short sentence citing <old_1> and <new_1>, e.g. "In <ref_image_0>, draw her relaxed
    open left hand with four fingers and one thumb <new_1> over the patch <old_1>. Keep the rest of the image
    completely unchanged."; `old` describes the WIPED patch ("A blurred patch below the woman's sleeve cuff"),
    `new` the thing to draw, with its pose and which hand it is spelled out.

    target: a smaller box INSIDE `box` for the new thing -- a layout box sets size as well as place, so
        "make it smaller" needs a smaller box. The old thing is still removed over the whole of `box`.
    scale: the box and a `margin` around it are cut out and enlarged this many times before Klein sees them.
        Boxes under ~40 px fail outright (blobs, gray patches); at 3x a 60-90 px hand redraws.
    clear: wipe the box first (see wipe()). Leave it on: without it Klein copies what is there.
    extra_refs: more reference images after the crop, cited <ref_image_1>... (a character's bible picture).

    On the first episode it fixed hands on three pictures where rerolls kept failing, from three takes each with
    the author picking one -- a handful of cases, not a rate. Two limits it did NOT get past:
      * WHICH HAND it draws. A raised hand facing the viewer came back with the thumb on the outer side however
        the words asked -- 0 of 5. Use mirror_region on the hand instead.
      * WIDTH OF A SMILE. Four redraws with a 30%-smaller target box came back the same width. Use
        shrink_feature.
    """
    src = _rgb(image_path)
    x0, y0, x1, y1 = [int(v) for v in box]
    work = wipe(src, [box], keep_dark) if clear else src
    cx0, cy0 = max(0, x0 - margin), max(0, y0 - margin)
    cx1, cy1 = min(src.width, x1 + margin), min(src.height, y1 + margin)
    crop = work.crop((cx0, cy0, cx1, cy1))
    big = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)
    os.makedirs(out_dir, exist_ok=True)
    name = stem or _stem(image_path)
    big_p = os.path.join(out_dir, f"_{name}_boxcrop.png")
    big.save(big_p)
    W, H = big.size

    def local(b):
        return ((b[0] - cx0) * scale, (b[1] - cy0) * scale, (b[2] - cx0) * scale, (b[3] - cy0) * scale)

    rows = kw.edit_rows(local((x0, y0, x1, y1)), local(target or (x0, y0, x1, y1)), old, new, W, H)
    raw = kw.generate(instruction.rstrip() + " " + json.dumps(rows, ensure_ascii=False), out_dir, W, H, seed=seed,
                      refs=[big_p] + list(extra_refs or []), megapixels=min(1.0, W * H / (1024 * 1024)),
                      stem=f"_{name}_boxraw", add_style=False)
    # References are encoded at <= 1 MP, like a normal render. They used to be encoded at the ENLARGED canvas's
    # size: a whole-interior box at 3x was ~2.5 MP, times the crop plus two character refs, ~10 MP of tokens --
    # 15+ minutes a take instead of 60-90 s (found 2026-11-30). Only the box is pasted back, so the crop's own
    # resolution as a reference does not decide the result's sharpness.
    small = Image.open(raw).convert("RGB").resize(big.size, Image.LANCZOS).resize(crop.size, Image.LANCZOS)
    m = Image.new("L", src.size, 0)
    m.paste(255, (x0 - 6, y0 - 6, x1 + 6, y1 + 6))
    m = m.filter(ImageFilter.GaussianBlur(4))
    patched = work.copy()
    patched.paste(small, (cx0, cy0))
    out_img = Image.composite(patched, src, m)
    out = os.path.join(out_dir, f"{name}_box_s{seed}.png")
    out_img.save(out)
    diff = np.abs(np.asarray(out_img, float) - np.asarray(src, float))[y0:y1, x0:x1].mean()
    return {"path": out, "seed": seed, "mean_change_in_box": round(float(diff), 1)}


ROOM = ("The room behind, empty: the walls and whatever stands far back, matching the room around it, slightly "
        "soft as it is further away; nobody is there. Soft anime shading.")


def erase(image_path: str, out_dir: str, boxes, seed: int, room: str = ROOM, fill: str = "flat",
          scale: int = 2, margin: int = 24, stem: str | None = None) -> dict:
    """Remove people or things from the background, one box at a time: each box is FILLED first so Klein has
    nothing left to copy back, then Klein paints it as the room, and only the box is pasted back. Boxes must not
    touch anyone who stays. (His instruction on a crowded frame: "Do NOT reroll. Just erase them.")

    fill: "flat" -- the median color of the ring around the box (worked for figures at the back of a hall);
          "above" -- the rows just above the box, mirrored down (for a small patch on a background of vertical
          bands, where a flat fill came back flat 3 times in 3).
    room: what the box should become, in words ("the gilded wall and a tall night window, nobody there").
    """
    img = _rgb(image_path)
    for i, box in enumerate(boxes, 1):
        x0, y0, x1, y1 = [int(v) for v in box]
        if fill == "above":
            work = _fill_from_above(img, box)
        else:
            a = np.asarray(img).copy()
            a[y0:y1, x0:x1] = _ring_color(a, box).astype(np.uint8)
            work = Image.fromarray(a)
        W0, H0 = work.size
        cx0, cy0, cx1, cy1 = max(0, x0 - margin), max(0, y0 - margin), min(W0, x1 + margin), min(H0, y1 + margin)
        crop = work.crop((cx0, cy0, cx1, cy1))
        big = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)
        os.makedirs(out_dir, exist_ok=True)
        big_p = os.path.join(out_dir, "_erase_crop.png")
        big.save(big_p)
        W, H = big.size
        b = ((x0 - cx0) * scale, (y0 - cy0) * scale, (x1 - cx0) * scale, (y1 - cy0) * scale)
        rows = kw.edit_rows(b, b, "A filled patch in the background.", room, W, H)
        instr = ("In <ref_image_0>, paint the filled patch <old_1> as the room behind <new_1>, matching the room "
                 "around it. Keep the rest of the image completely unchanged.")
        raw = kw.generate(instr + " " + json.dumps(rows, ensure_ascii=False), out_dir, W, H, seed=seed + i,
                          refs=[big_p], megapixels=W * H / (1024 * 1024), stem="_erase_raw", add_style=False)
        small = Image.open(raw).convert("RGB").resize(big.size, Image.LANCZOS).resize(crop.size, Image.LANCZOS)
        m = Image.new("L", work.size, 0)
        m.paste(255, (x0 - 3, y0 - 3, x1 + 3, y1 + 3))
        m = m.filter(ImageFilter.GaussianBlur(3))
        patched = work.copy()
        patched.paste(small, (cx0, cy0))
        img = Image.composite(patched, img, m)
    out = os.path.join(out_dir, f"{stem or _stem(image_path)}_erased_s{seed}.png")
    img.save(out)
    return {"path": out, "seed": seed, "boxes": [list(b) for b in boxes]}


def _boxes(mask: np.ndarray, min_area: int) -> list[list[int]]:
    n, _, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    return [[int(s[0]), int(s[1]), int(s[0] + s[2]), int(s[1] + s[3])] for s in st[1:] if s[4] >= min_area]


def _overlaps(a, b) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def take_author_edit(base_path: str, edited_path: str, out_path: str, regions=None, pad: int = 6) -> dict:
    """The author edits a picture himself (a smile, an erased finger) and the copy that reaches Claude is often a
    compressed preview. Take ONLY the areas he changed from his copy onto the lossless base, so the rest of the
    picture stays exactly the base.

    regions: the boxes to take, if known. Otherwise the STRONG changes are found and taken: pixels that differ by
        more than 45 of 255 in some channel, grown by 2 px, in connected areas of 80 px or more. Measured on three
        of his edits (a finger stub erased, a hand, a smile): exactly his edit each time, nothing else -- where a
        smoothed average difference had listed eleven areas of compression on a carved door and missed the stub.
    Also returned, NOT taken: `weaker`, areas whose average difference is noticeable but small. A soft change
        lives there (his removal of an orange rim light along a sleeve), and so does compression on fine carving;
        no threshold told them apart. zoom_grid each one and pass the real ones back in `regions`, with the
        strong ones.
    """
    base = _rgb(base_path)
    ed = _rgb(edited_path)
    if ed.size != base.size:
        raise ValueError(f"sizes differ: base {base.size}, edited {ed.size}")
    a, b = np.asarray(base, np.int16), np.asarray(ed, np.int16)
    strong = _boxes(cv2.dilate((np.abs(a - b).max(2) > 45).astype(np.uint8), np.ones((5, 5), np.uint8)), 80)
    weak = [w for w in _boxes(cv2.blur(np.abs(a - b).mean(2).astype(np.float32), (9, 9)) > 6, 200)
            if not any(_overlaps(w, s) for s in strong)]
    taken = [list(r) for r in regions] if regions is not None else strong
    m = Image.new("L", base.size, 0)
    for x0, y0, x1, y1 in taken:
        m.paste(255, (int(x0) - pad, int(y0) - pad, int(x1) + pad, int(y1) + pad))
    m = m.filter(ImageFilter.GaussianBlur(2))
    Image.composite(ed, base, m).save(out_path)
    return {"path": out_path, "taken": taken, "strong": strong, "weaker": weak}


def _feature_mask(a: np.ndarray, box, core) -> np.ndarray:
    """A drawn feature's strokes -- those dark strokes that pass through its middle (`core`) -- closed and
    filled, so what they enclose (teeth) comes with them. Strokes that merely cross the box (a jaw outline a few
    pixels from a mouth's corner) are left out: a plain box took them too and smeared the jaw."""
    H, W = a.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    lum = a.mean(axis=2)
    inb = np.zeros((H, W), bool)
    inb[y0:y1, x0:x1] = True
    ring = np.zeros((H, W), bool)
    ring[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6] = True
    skin = np.median(lum[ring & ~inb])
    ink = (inb & (lum < skin - 14)).astype(np.uint8)
    n, lab = cv2.connectedComponents(ink, connectivity=8)
    c0, c1, c2, c3 = [int(v) for v in core]
    keep = set(np.unique(lab[c1:c3, c0:c2])) - {0}
    ink = np.isin(lab, list(keep)).astype(np.uint8)
    shape = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    cnts, _ = cv2.findContours(shape, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    filled = np.zeros_like(shape)
    cv2.drawContours(filled, cnts, -1, 1, thickness=-1)
    return np.maximum(filled, ink)


def shrink_feature(image_path: str, out_path: str, box, core, factor: float, center=None,
                   original_path: str | None = None) -> dict:
    """Make a drawn feature (a mouth, a smile line) smaller with ITS OWN PIXELS: lift it off, fill the skin under
    it from the skin around, and put the same strokes back at `factor` about its center (or `center`). The curve
    and the stroke weight stay -- it is the same line made shorter, not a traced one. Use it when Klein keeps the
    size: four redraws of a smile with a 30%-smaller box came back the same width.

    box: [x0, y0, x1, y1] around the feature. Measure it on a full-resolution gridded zoom (zoom_grid): a box read
        off a scaled-down sheet once landed on an EYE.
    core: a small box in the feature's middle; only strokes passing through it count as the feature.
    original_path: the picture before any redraw, when the feature itself came from a box edit. Everything OUTSIDE
        the feature is then taken from the original -- a Klein redraw of a mouth also moved the jaw and chin
        outlines by a pixel or two, which the author saw at once as "his face out of alignment".
    """
    cur = np.asarray(_rgb(image_path)).astype(np.float32)
    H, W = cur.shape[:2]
    feat = _feature_mask(cur, box, core)
    if not feat.any():
        raise ValueError("no strokes found through `core`; check the boxes on a gridded zoom")
    hole = cv2.dilate(feat, np.ones((3, 3), np.uint8))
    hole[(cur.mean(axis=2) < 90) & (feat == 0)] = 0      # never fill over another outline next to it
    base = cv2.inpaint(cur.astype(np.uint8), hole, 5, cv2.INPAINT_TELEA).astype(np.float32)
    alpha = cv2.GaussianBlur(cv2.dilate(feat, np.ones((2, 2), np.uint8)).astype(np.float32), (3, 3), 0.7)
    ys, xs = np.where(feat > 0)
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    tx, ty = (center if center else (cx, cy))
    M = np.array([[factor, 0, tx - factor * cx], [0, factor, ty - factor * cy]], np.float32)
    a2 = np.clip(cv2.warpAffine(alpha, M, (W, H), flags=cv2.INTER_CUBIC), 0, 1)
    p2 = cv2.warpAffine(cur * alpha[..., None], M, (W, H), flags=cv2.INTER_CUBIC)
    col = np.where(a2[..., None] > 1e-3, p2 / np.maximum(a2[..., None], 1e-3), 0)
    out = base * (1 - a2[..., None]) + np.clip(col, 0, 255) * a2[..., None]
    if original_path:
        orig = np.asarray(_rgb(original_path)).astype(np.float32)
        new_feat = _feature_mask(out, box, core)
        keep = cv2.dilate(np.maximum(feat, new_feat).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32)
        keep = cv2.GaussianBlur(keep, (5, 5), 1.0)
        out = out * keep[..., None] + orig * (1 - keep[..., None])
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(out_path)
    return {"path": out_path, "feature": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
            "factor": factor}


def mirror_region(image_path: str, out_path: str, zone, base_rows, tip_rows, skin_sat: float = 0.40,
                  skin_val: float = 0.78, start_row: int | None = None, shift=(0, 0), supersample: int = 4) -> dict:
    """See _mirror_region. Runs at `supersample`x and scales back: a reflection across a tilted line rebuilds
    every pixel from its neighbors, and at 1x that left a hand visibly softer than the picture around it (the
    author: "All 3 are smeared"). start_row: rows above it are left exactly as drawn (the wrist and forearm),
    so the forearm's edge stays in line -- mirroring the top of the wrist too left a pale step there.
    shift: (dx, dy) to move the mirrored hand, e.g. (3, 0) when it sits a little too far left."""
    s = max(1, int(supersample))
    src = _rgb(image_path)
    x0, y0, x1, y1 = [int(v) for v in zone]
    m = 24
    cx0, cy0 = max(0, x0 - m), max(0, y0 - m)
    cx1, cy1 = min(src.width, x1 + m), min(src.height, y1 + m)
    crop = src.crop((cx0, cy0, cx1, cy1))
    big = crop.resize((crop.width * s, crop.height * s), Image.LANCZOS)
    tmp_in = out_path + ".ss_in.png"
    tmp_out = out_path + ".ss_out.png"
    big.save(tmp_in)

    def up(v, o):
        return (v - o) * s

    r = _mirror_region(tmp_in, tmp_out, (up(x0, cx0), up(y0, cy0), up(x1, cx0), up(y1, cy0)),
                       (up(base_rows[0], cy0), up(base_rows[1], cy0)), (up(tip_rows[0], cy0), up(tip_rows[1], cy0)),
                       skin_sat, skin_val, None if start_row is None else up(start_row, cy0),
                       (shift[0] * s, shift[1] * s), unit=s)
    small = Image.open(tmp_out).convert("RGB").resize(crop.size, Image.LANCZOS)
    out = src.copy()
    out.paste(small, (cx0, cy0))
    out.save(out_path)
    for t in (tmp_in, tmp_out):
        os.remove(t)
    r["path"] = out_path
    r["base"] = [round(r["base"][0] / s + cx0, 1), round(r["base"][1] / s + cy0, 1)]
    r["tip"] = [round(r["tip"][0] / s + cx0, 1), round(r["tip"][1] / s + cy0, 1)]
    return r


def _mirror_region(image_path: str, out_path: str, zone, base_rows, tip_rows, skin_sat: float = 0.40,
                   skin_val: float = 0.78, start_row: int | None = None, shift=(0, 0), unit: int = 1) -> dict:
    """Mirror a hand (or any limb end) in place, ACROSS ITS OWN LENGTH: the line from the middle of its base
    (`base_rows`, the rows just above the cuff) to the middle of its tip (`tip_rows`). The thumb changes side
    while the wrist stays on the cuff and the hand keeps its direction. This is the fix for a left hand drawn
    where a right should be -- the author's idea: "cut out his hand and mirror it".

    What did not work first, so nobody tries it again:
      * Mirroring the WHOLE PICTURE and box-editing there: the thumb stays on the same side relative to the face,
        because the face is mirrored too. 0 of 2.
      * Asking Klein for the other hand in words, or for its back: still the thumb on the outer side, 0 of 5.
      * A left-right flip of the hand about a vertical line: the hand leaned the other way and came off the wrist.
    Follow with box_edit on the WRIST ONLY ("Get Klein to redraw the wrist or it'll look weird").

    zone: [x0, y0, x1, y1] containing the hand down to the cuff (nothing below the cuff is touched).
    The hand is found as unsaturated, bright pixels (skin against a saturated background); check skin_sat and
    skin_val against the picture when the background is pale.
    """
    im = np.asarray(_rgb(image_path))
    H, W = im.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in zone]
    hsv = cv2.cvtColor(im, cv2.COLOR_RGB2HSV)
    skin = (hsv[..., 1] < skin_sat * 255) & (hsv[..., 2] > skin_val * 255)
    zm = np.zeros((H, W), bool)
    zm[y0:y1, x0:x1] = True
    skin &= zm
    if not skin.any():
        raise ValueError("no skin found in the zone; adjust skin_sat / skin_val")
    k7, k5, k3 = 7 * unit, 5 * unit, 3 * unit        # sizes in 1x pixels: the outline comes with the skin
    hand = cv2.morphologyEx(cv2.dilate(skin.astype(np.uint8), np.ones((k7, k7), np.uint8)), cv2.MORPH_CLOSE,
                            np.ones((k5, k5), np.uint8))
    cnts, _ = cv2.findContours(hand, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    hand = np.zeros((H, W), np.uint8)
    cv2.drawContours(hand, [max(cnts, key=cv2.contourArea)], -1, 1, thickness=-1)
    hand = hand.astype(bool) & zm

    def mid(rows, m):
        ys, xs = np.where(m[rows[0]:rows[1]])
        if not len(xs):
            raise ValueError(f"nothing found in rows {rows}")
        return np.array([xs.mean(), ys.mean() + rows[0]])

    p, q = mid(base_rows, skin), mid(tip_rows, hand)
    u = (q - p) / np.linalg.norm(q - p)
    R = 2 * np.outer(u, u) - np.eye(2)                      # reflection across the line through p along u
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx, dy = shift
    src = np.stack([xx - dx - p[0], yy - dy - p[1]], -1) @ R.T + p    # a reflection is its own inverse
    mx, my = src[..., 0].astype(np.float32), src[..., 1].astype(np.float32)
    if start_row is not None:              # rows above stay as drawn: lift only the hand below them
        hand[:int(start_row)] = False
    fl = cv2.remap(im, mx, my, cv2.INTER_LANCZOS4)
    fm = cv2.remap(hand.astype(np.float32), mx, my, cv2.INTER_LINEAR)
    fm[y1:] = 0
    if start_row is not None:
        fm[:int(start_row)] = 0
    bare = (hand & (fm < 0.5)).astype(np.uint8)
    wall = cv2.inpaint(im, cv2.dilate(bare, np.ones((k3, k3), np.uint8)) | (hand & (fm >= 0.5)).astype(np.uint8),
                       7 * unit, cv2.INPAINT_TELEA)
    base = np.where(hand[..., None], wall, im).astype(np.float32)
    fm = cv2.GaussianBlur(fm, (0, 0), 0.6 * unit)
    out = base * (1 - fm[..., None]) + fl.astype(np.float32) * fm[..., None]
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(out_path)
    return {"path": out_path, "base": p.round(1).tolist(), "tip": q.round(1).tolist(),
            "next": "box_edit the WRIST only, wiped, so it joins the cuff in one line"}


def zoom_grid(image_paths: list[str], box, out_path: str, scale: int = 4, step: int = 10) -> dict:
    """The same region of one or more pictures side by side, enlarged and gridded in the pictures' own pixel
    coordinates -- the way to MEASURE a box before an edit (never off a scaled-down sheet) and to compare takes.
    Look at this instead of the full pictures: it is a fraction of the cost."""
    x0, y0, x1, y1 = [int(v) for v in box]
    tiles = []
    for p in image_paths:
        c = _rgb(p).crop((x0, y0, x1, y1))
        c = c.resize((c.width * scale, c.height * scale), Image.LANCZOS)
        d = ImageDraw.Draw(c)
        for x in range(x0 - x0 % step + step, x1, step):
            d.line([((x - x0) * scale, 0), ((x - x0) * scale, c.height)], fill=(0, 220, 255))
            d.text(((x - x0) * scale + 2, 2), str(x), fill=(255, 40, 40))
        for y in range(y0 - y0 % step + step, y1, step):
            d.line([(0, (y - y0) * scale), (c.width, (y - y0) * scale)], fill=(0, 220, 255))
            d.text((2, (y - y0) * scale + 2), str(y), fill=(255, 40, 40))
        tiles.append(c)
    out = Image.new("RGB", (sum(t.width for t in tiles) + 10 * (len(tiles) - 1), tiles[0].height), "white")
    x = 0
    for t in tiles:
        out.paste(t, (x, 0))
        x += t.width + 10
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    out.save(out_path)
    return {"path": out_path, "pictures": image_paths, "box": [x0, y0, x1, y1]}


def changed(a_path: str, b_path: str, out_path: str | None = None, threshold: float = 12.0) -> dict:
    """Where two versions of a picture differ: the bounding box of every pixel that changed by more than
    `threshold` (of 255), and optionally a heat map. Check this after every repair -- it is how a redraw that also
    moved a jaw outline, invisible at a glance, was found."""
    a = np.asarray(_rgb(a_path), np.float32)
    b = np.asarray(_rgb(b_path), np.float32)
    d = np.abs(a - b).mean(2)
    ys, xs = np.where(d > threshold)
    if out_path:
        Image.fromarray(np.clip(d * 4, 0, 255).astype(np.uint8)).save(out_path)
    return {"changed_pixels": int(len(xs)),
            "box": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if len(xs) else None,
            "heat_map": out_path}
