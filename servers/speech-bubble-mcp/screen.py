"""
screen.py -- text on a screen drawn in the picture (a chat message on a phone), and a slow push-in on a still.

A chat message is not a speech balloon: the picture already shows the app with an EMPTY message bubble, held at
whatever angle the phone is held. The words belong inside that bubble, on the screen's own plane, so they are laid
out flat and then mapped onto the bubble with a perspective transform -- tilted and foreshortened exactly as the
screen is.

FINDING THE BUBBLE. One point inside it (a fraction of the frame) is enough: the bubble is a flat, pale, even field,
so a flood fill from that point within a small tolerance gives its shape. Its four edges are straight lines with
rounded corners, so each edge is FITTED to the boundary pixels along its middle (the rounded corners are left out)
and the corners are where the fitted lines cross. A bubble cut off by the frame still has four visible edges or
parts of them; corners that fall outside the frame are fine, since only the text area has to be on screen. Pixels
on the frame border are not an edge of the bubble and are left out of the fit.

THE MESSAGE ARRIVES WHOLE. It slides up the screen's own "up" (not the frame's) while it fades in, as a new message
does in a chat app, and never types itself out word by word: that would read as the phone's owner typing.

THE PUSH-IN. The whole picture, message included, scales from 1 to `zoom` over the shot with an ease in and out,
anchored on the message (or the frame's center when there is none), so the anchor stays still on screen and the
crop never leaves the picture. The still is enlarged once to the final zoom's resolution, so no frame is upscaled.
"""
from __future__ import annotations

import io
import math
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import video

FONT_CANDIDATES = (os.environ.get("SPEECH_BUBBLE_SCREEN_FONT"),
                   "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
                   "/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def _font_path(path: str | None) -> str:
    for p in (path,) + FONT_CANDIDATES:
        if p and os.path.isfile(p):
            return p
    raise FileNotFoundError("No font for screen text; pass `font` or set SPEECH_BUBBLE_SCREEN_FONT.")


# --------------------------------------------------------------------------- the bubble's shape

def bubble_mask(img: Image.Image, seed, tol: int = 5) -> np.ndarray:
    """The connected region around `seed` (pixels) whose brightness is within `tol` of the seed's."""
    g = np.asarray(img.convert("L")).astype(np.int16)
    sx, sy = int(seed[0]), int(seed[1])
    v = int(round(g[max(0, sy - 4):sy + 5, max(0, sx - 4):sx + 5].mean()))
    near = Image.fromarray(np.where(np.abs(g - v) <= tol, 255, 0).astype(np.uint8)).copy()   # fromarray shares a buffer floodfill cannot write
    ImageDraw.floodfill(near, (sx, sy), 128, thresh=0)
    m = np.asarray(near) == 128
    # fill holes: anything not reachable from the border through non-bubble pixels
    outside = Image.fromarray(np.where(m, 0, 255).astype(np.uint8)).copy()
    pad = Image.new("L", (outside.width + 2, outside.height + 2), 255)
    pad.paste(outside, (1, 1))
    ImageDraw.floodfill(pad, (0, 0), 7, thresh=0)
    return np.asarray(pad)[1:-1, 1:-1] != 7


def _hull(pts: np.ndarray) -> np.ndarray:
    p = sorted(map(tuple, pts))
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])  # noqa: E731
    lo, hi = [], []
    for q in p:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(p):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], q) <= 0:
            hi.pop()
        hi.append(q)
    return np.array(lo[:-1] + hi[:-1], float)


def _simplify(poly: np.ndarray, n: int) -> np.ndarray:
    """Drop the vertex whose removal loses the least area until n remain."""
    poly = list(poly)
    while len(poly) > n:
        best, k = None, 0
        for i in range(len(poly)):
            a, b, c = poly[i - 1], poly[i], poly[(i + 1) % len(poly)]
            area = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
            if best is None or area < best:
                best, k = area, i
        poly.pop(k)
    return np.array(poly)


def _cr(a, b) -> float:
    """The 2D cross product (numpy 2 dropped 2-vector np.cross)."""
    return float(a[0] * b[1] - a[1] * b[0])


def _fit_line(pts: np.ndarray):
    """(point, unit direction) of the total-least-squares line through pts."""
    c = pts.mean(0)
    _, _, vt = np.linalg.svd(pts - c)
    return c, vt[0]


def _cross_lines(l1, l2):
    (p, d), (q, e) = l1, l2
    A = np.array([d, -e]).T
    s = np.linalg.solve(A, q - p)[0]
    return p + s * d


def bubble_quad(mask: np.ndarray) -> np.ndarray:
    """The bubble's four corners as [top-left, top-right, bottom-right, bottom-left] in pixels, from four fitted
    edges. Edges along the frame border (where the frame cut the bubble off) are skipped."""
    H, W = mask.shape
    er = mask.copy()
    er[1:, :] &= mask[:-1, :]
    er[:-1, :] &= mask[1:, :]
    er[:, 1:] &= mask[:, :-1]
    er[:, :-1] &= mask[:, 1:]
    by, bx = np.nonzero(mask & ~er)
    keep = (bx > 1) & (bx < W - 2) & (by > 1) & (by < H - 2)
    bpts = np.stack([bx[keep], by[keep]], 1).astype(float)
    ys, xs = np.nonzero(mask)
    hull = _hull(np.stack([xs, ys], 1))
    on_border = lambda p: p[0] <= 1 or p[0] >= W - 2 or p[1] <= 1 or p[1] >= H - 2  # noqa: E731
    # the polygon of the visible bubble, then its long edges that are not the frame's
    poly = _simplify(hull, 8)
    segs = []
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        if on_border(a) and on_border(b) and (abs(a[0] - b[0]) < 3 or abs(a[1] - b[1]) < 3):
            continue                                            # a cut along the frame edge
        segs.append((np.linalg.norm(b - a), a, b))
    # merge nearly collinear neighbors, then take the four longest as the bubble's edges
    lines = []
    for L, a, b in sorted(segs, key=lambda s: -s[0]):
        d = (b - a) / max(L, 1e-6)
        if any(abs(abs(float(np.dot(d, e))) - 1) < 0.004 and abs(_cr(d, a - p)) < 6 for p, e in lines):
            continue
        # boundary pixels along this edge's middle 70%, within 4 px of it
        rel = bpts - a
        t = rel @ d
        dist = np.abs(rel[:, 0] * d[1] - rel[:, 1] * d[0])
        sel = bpts[(t > 0.15 * L) & (t < 0.85 * L) & (dist < 4)]
        lines.append(_fit_line(sel) if len(sel) >= 10 else (a, d))
        if len(lines) == 4:
            break
    if len(lines) < 4:
        raise ValueError("Could not find four edges of the bubble; move the seed or raise the tolerance.")
    # order the edges around the bubble by their normals' angle, then cross neighbors
    c = np.array([xs.mean(), ys.mean()])
    ang = []
    for p, d in lines:
        n = np.array([d[1], -d[0]])
        if np.dot(p - c, n) < 0:
            n = -n
        ang.append(math.atan2(n[1], n[0]))
    order = np.argsort(ang)
    L4 = [lines[i] for i in order]
    corners = np.array([_cross_lines(L4[i - 1], L4[i]) for i in range(4)])
    # label: top-left is the corner nearest the frame's top-left in the bubble's own sense
    s = corners.sum(1)
    k = int(np.argmin(s))
    corners = np.roll(corners, -k, axis=0)
    # clockwise on screen (y down): the next corner should be to the right of top-left
    if _cr(corners[1] - corners[0], corners[3] - corners[0]) < 0:
        corners = np.array([corners[0], corners[3], corners[2], corners[1]])
    return corners


# --------------------------------------------------------------------------- perspective

def _coeffs(src, dst):
    """PIL PERSPECTIVE coefficients that map OUTPUT points dst to INPUT points src."""
    A, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return np.linalg.solve(np.array(A, float), np.array(b, float)).tolist()


def _inset(q, f):
    """The quad shrunk toward its center by fraction f along both of its own axes (bilinear)."""
    q = np.asarray(q, float)
    def at(u, v):
        top = q[0] + (q[1] - q[0]) * u
        bot = q[3] + (q[2] - q[3]) * u
        return top + (bot - top) * v
    return np.array([at(f[0], f[1]), at(1 - f[0], f[1]), at(1 - f[0], 1 - f[1]), at(f[0], 1 - f[1])])


# --------------------------------------------------------------------------- the message

def _wrap(draw, text, font, width):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def flat_text(text: str, size_px, font: str | None = None, color=(20, 20, 20), max_px: int = 0,
              line_gap: float = 0.28, px: int = 0):
    """The message laid out flat in a (w, h) box: the largest font that fits (capped at max_px), or exactly `px`,
    left-aligned, the block centered top to bottom. Returns (RGBA image, font px)."""
    w, h = int(size_px[0]), int(size_px[1])
    fp = _font_path(font)
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    lo, hi, best = (int(px), int(px), None) if px else (8, max(9, int(max_px or h)), None)
    while lo <= hi:
        mid = (lo + hi) // 2
        f = ImageFont.truetype(fp, mid)
        lines = _wrap(probe, text, f, w)
        asc, desc = f.getmetrics()
        step = (asc + desc) * (1 + line_gap)
        if len(lines) * step - line_gap * (asc + desc) <= h and all(probe.textlength(l, font=f) <= w for l in lines):
            best, lo = (mid, lines, step, asc + desc), mid + 1
        else:
            hi = mid - 1
    if best is None:
        raise ValueError(f"The message does not fit in the bubble at {px} px." if px else
                         "The message does not fit in the bubble even at 8 px.")
    px, lines, step, lh = best
    f = ImageFont.truetype(fp, px)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    block = len(lines) * step - (step - lh)
    y = (h - block) / 2
    for line in lines:
        d.text((0, y), line, font=f, fill=color + (255,))
        y += step
    return im, px


# --------------------------------------------------------------------------- labels on the screen

def add_labels(img: Image.Image, labels, scale: float = 1.0) -> Image.Image:
    """Short lines of the app's own text (a chat's contact name on its title bar), each drawn at its own angle:
    {"text", "at": [x, y] (fractions of the frame, the text's center), "angle" (degrees anticlockwise),
     "px" (size in the STILL's pixels), "color" (default white), "font", and "up_from": [x, y] (fractions: a
     seed inside a bubble on the same screen, whose side edges give the screen's "up" for the letters' lean)}. The still is cleaned of the model's
    made-up lettering first (by a Klein Remove edit), never painted over."""
    out = img.convert("RGBA")
    for lb in labels or []:
        f = ImageFont.truetype(_font_path(lb.get("font") or _bold_font()), max(6, round(float(lb["px"]) * scale)))
        box = ImageDraw.Draw(Image.new("L", (8, 8))).textbbox((0, 0), lb["text"], font=f)
        w, h = box[2] - box[0] + 8, box[3] - box[1] + 8
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((4 - box[0], 4 - box[1]), lb["text"], font=f,
                                   fill=tuple(lb.get("color", (255, 255, 255))) + (255,))
        cx, cy = lb["at"][0] * out.width, lb["at"][1] * out.height
        if lb.get("up_from"):
            # A phone tipped back in depth: the screen's own "up" is not square to its rows. Take it from the
            # side edges of a bubble on the same screen (interpolated to the label's x), so the letters' upright
            # strokes lean with the phone's sides. Rotation alone left them standing straight (his note, 2026-12-20).
            q = bubble_quad(bubble_mask(out, (lb["up_from"][0] * out.width, lb["up_from"][1] * out.height),
                                        int(lb.get("tol", 5))))
            left, right = q[0] - q[3], q[1] - q[2]
            t = np.clip((cx - (q[0][0] + q[3][0]) / 2) / max(1.0, (q[1][0] + q[2][0] - q[0][0] - q[3][0]) / 2), 0, 1)
            up = left * (1 - t) + right * t
            up = up / np.linalg.norm(up)
            a = np.radians(float(lb.get("angle", 0)))
            u = np.array([np.cos(a), -np.sin(a)])
            c = np.array([cx, cy])
            quad = [c - u * w / 2 + up * h / 2, c + u * w / 2 + up * h / 2, c + u * w / 2 - up * h / 2,
                    c - u * w / 2 - up * h / 2]
            layer = layer.transform(out.size, Image.PERSPECTIVE,
                                    _coeffs([(0, 0), (w, 0), (w, h), (0, h)], [tuple(p) for p in quad]),
                                    Image.BICUBIC)
            out.alpha_composite(layer)
            continue
        layer = layer.rotate(float(lb.get("angle", 0)), resample=Image.BICUBIC, expand=True)
        out.alpha_composite(layer, (round(cx - layer.width / 2), round(cy - layer.height / 2)))
    return out.convert("RGB")


def _bold_font():
    for p in ("C:/Windows/Fonts/segoeuisb.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if os.path.isfile(p):
            return p
    return None


# --------------------------------------------------------------------------- the shot

def plan(still: Image.Image, text: str | None, seed_frac=None, *, tol: int = 5, pad=(0.07, 0.10),
         font: str | None = None, color=(20, 20, 20), max_px: int = 0, zoom: float = 1.08,
         out=(1920, 1080), px: int = 0, rotate: float = 0.0, line_gap: float = 0.28,
         edge: float = 0.02, labels=None) -> dict:
    """Everything the shot needs, measured once on the still: the bubble's quad, the flat text and where it goes,
    and the push-in's anchor. Coordinates in the result are in the ENLARGED still (out x zoom).

    px      an exact font size (in the enlarged still's pixels) instead of the largest that fits; with the
            on-screen check it can fail -- then lower `pad` to give the text more of the bubble
    rotate  degrees ANTICLOCKWISE on screen, turning the text about its own center, for when the fitted edges
            read a degree off from the eye's sense of the screen
    line_gap  space between lines, as a fraction of the line height
    edge    the margin the text keeps from the frame's edge at the final zoom, as a fraction of its width"""
    W, H = int(round(out[0] * zoom)), int(round(out[1] * zoom))
    big = still.convert("RGB").resize((W, H), Image.LANCZOS)
    big = add_labels(big, labels, scale=W / still.width) if labels else big
    res = {"big": big, "zoom": zoom, "out": out, "quad": None, "text": None,
           "anchor": (W / 2, H / 2)}
    if not text:
        return res
    seed = (seed_frac[0] * W, seed_frac[1] * H)
    quad = bubble_quad(bubble_mask(big, seed, tol))
    # the flat box keeps the bubble's own proportions (mean of opposite edges)
    fw = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    fh = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    # shrink the text area from the bottom until all of it is on screen at the final zoom
    shrink = 1.0
    for _ in range(90):
        tq = _inset(quad, pad)
        tq[3] = tq[0] + (tq[3] - tq[0]) * shrink
        tq[2] = tq[1] + (tq[2] - tq[1]) * shrink
        if rotate:
            a_ = math.radians(-rotate)                                   # y points down: minus is anticlockwise
            R = np.array([[math.cos(a_), -math.sin(a_)], [math.sin(a_), math.cos(a_)]])
            c_ = tq.mean(0)
            tq = (tq - c_) @ R.T + c_
        flat, got = flat_text(text, (fw * (1 - 2 * pad[0]), fh * (1 - 2 * pad[1]) * shrink), font, color, max_px,
                              px=px, line_gap=line_gap)
        warped = warp(flat, tq, (W, H))
        a = np.asarray(warped.split()[-1])
        ys, xs = np.nonzero(a > 8)
        cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
        x0, y0 = cx * (1 - 1 / zoom), cy * (1 - 1 / zoom)
        x1, y1 = x0 + W / zoom, y0 + H / zoom
        margin = edge * W
        if (xs.min() >= x0 + margin and xs.max() <= x1 - margin and ys.min() >= y0 + margin
                and ys.max() <= y1 - margin):
            break
        shrink *= 0.97
    else:
        raise ValueError("The message cannot be fitted on screen; lower the zoom or move the seed.")
    res.update(quad=quad.round(1).tolist(), text_quad=tq, flat=flat, font_px=got, anchor=(cx, cy),
               flat_size=flat.size)
    return res


def warp(flat: Image.Image, quad, size, dy: float = 0.0) -> Image.Image:
    """The flat image mapped onto quad (pixels of `size`), moved dy of its own height along the screen's up."""
    w, h = flat.size
    src = [(0, dy * h), (w, dy * h), (w, h + dy * h), (0, h + dy * h)]
    return flat.transform(size, Image.PERSPECTIVE, _coeffs(src, [tuple(p) for p in quad]), Image.BICUBIC)


def _ease(p):
    p = min(1.0, max(0.0, p))
    return p * p * (3 - 2 * p)


def frame_at(pl: dict, t: float, total: float, start: float, fade: float, slide: float = 0.10) -> Image.Image:
    big = pl["big"]
    if pl.get("flat") is not None and t >= start:
        p = (t - start) / fade if fade > 0 else 1.0
        op = min(1.0, p)
        e = (1 - min(1.0, p)) ** 3
        layer = warp(pl["flat"], pl["text_quad"], big.size, dy=-slide * e)   # src shifted: text sits lower, rises
        if op < 0.998:
            r, g, b, a = layer.split()
            layer = Image.merge("RGBA", (r, g, b, a.point(lambda v, k=op: round(v * k))))
        img = big.convert("RGBA")
        img.alpha_composite(layer)
        img = img.convert("RGB")
    else:
        img = big
    s = 1 + (pl["zoom"] - 1) * _ease(t / total if total > 0 else 1)
    W, H = big.size
    ax, ay = pl["anchor"]
    # scale about the anchor, measured against the zoom-1 view (the whole enlarged still)
    vw, vh = W / s, H / s
    x0 = ax - (ax / W) * vw
    y0 = ay - (ay / H) * vh
    return img.resize(pl["out"], Image.LANCZOS, box=(x0, y0, x0 + vw, y0 + vh))


def render(still_path: str, out_path: str, seconds: float, text: str | None = None, seed=None, *,
           start: float = 0.4, fade: float = 0.3, zoom: float = 1.08, fps: int = 24, tol: int = 5,
           font: str | None = None, color=(20, 20, 20), max_px: int = 0, pad=(0.07, 0.10),
           px: int = 0, rotate: float = 0.0, line_gap: float = 0.28, edge: float = 0.02, labels=None,
           preview_at: list[float] | None = None) -> dict:
    """Encode the shot (or, with preview_at, save stills at those seconds beside out_path)."""
    with Image.open(still_path) as im:
        pl = plan(im, text, seed, tol=tol, pad=tuple(pad), font=font, color=tuple(color), max_px=max_px,
                  zoom=zoom, px=px, rotate=rotate, line_gap=line_gap, edge=edge, labels=labels)
    info = {"quad": pl["quad"], "font_px": pl.get("font_px"), "seconds": round(seconds, 3)}
    if preview_at:
        stem = os.path.splitext(out_path)[0]
        info["previews"] = []
        for t in preview_at:
            p = f"{stem}_preview_{t:05.2f}s.png"
            frame_at(pl, t, seconds, start, fade).save(p)
            info["previews"].append(p)
        return info
    ff = video.find_ffmpeg()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    proc = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "bmp", "-r", str(fps),
                             "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt",
                             "yuv420p", "-movflags", "+faststart", out_path], stdin=subprocess.PIPE)
    n = int(round(seconds * fps))
    for i in range(n):
        buf = io.BytesIO()
        frame_at(pl, i / fps, seconds, start, fade).save(buf, "BMP")
        proc.stdin.write(buf.getvalue())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed on {out_path}")
    info.update(path=out_path, frames=n)
    return info
