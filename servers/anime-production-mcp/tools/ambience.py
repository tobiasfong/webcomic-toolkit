"""
ambience.py -- a still that lives for the length of a song.

The soundtrack-video form: one picture holds for the whole track, weather drifts across it, and now and then the
character does something small (a blink, a glance, a slight turn of the head) before settling back into the pose.

TWO SOURCES OF MOTION, kept apart on purpose:

  * IDLE TAKES are short generated clips (LTX, a couple of seconds each) that start on the still and end on it. They
    crossfade in from the still and back out to it, so the picture is never seen to jump. With several characters in
    one picture, give each take a `region`: only that box of the take is shown, feathered over the still, so one
    character moves while everyone else stays exactly as drawn, and anything the take damaged outside the box is
    never seen.
  * WEATHER is drawn here, for the whole length. It is deterministic (same seed, same snowfall), costs no GPU, and
    cannot touch a face. Generated weather on flat cel art reads as heat haze (see AGENTS.md); drawn weather reads
    as weather.

KINDS of weather, each a dict in `effects`:

  snow    soft round flakes, swaying as they fall
  rain    thin streaks along the fall direction
  motes   slow drifting glowing dots: fireflies, dust in a light beam, embers (screen-blended, they add light)
  sprites anything with a shape -- petals, leaves, feathers -- from small transparent PNGs, each one tumbling:
          spinning in the picture plane and turning over (squashed to its edge and back), which is what makes a
          petal read as a petal rather than a sticker sliding down the screen
  light   a large soft glow that drifts and breathes: a lamp, a halo (screen-blended)
  beam    a shaft of light that widens as it travels, swaying and breathing: moonlight or sun through a window
          falling on someone, the rest of the picture dimmed; with `sweep_to` it rests on its target, sweeps over
          to a second one and back, once a `period` (see _Beam)

DEPTH. Every particle kind falls in three layers. The far layer is small, slow and faint; the near layer is large,
fast and blurred, as a lens out of focus would draw it. Parallax between them is what makes the picture read as a
space rather than a flat card behind a screen of dots. Give `occluder` (a matte of the figures: an RGBA PNG or a
white-on-black mask) and the far and middle layers pass BEHIND the figures while the near layer crosses in front.

COMMON FIELDS of an effect: kind, amount (1.0 = the default count), speed (x fall speed), wind (px/s at 1080p,
+ = to the right), gust (how much the wind wanders), sway (x side-to-side drift), color [r,g,b], opacity,
layers (a subset of ["far", "mid", "near"]), mask (a PNG: white = the effect shows here, e.g. only through a
window), seed. `sprites` also takes `paths` (PNG files or folders of them) and `size` (x sprite size); `light`
takes center [x, y] and radius as frame fractions, strength, drift (fraction of the frame), period (s), pulse
(0-1) and dim (0-1, darkens the picture away from the glow, so the light reads as a spotlight on someone);
`motes` takes flicker (0-1).

OVERLAYS are transparent PNGs laid over the picture after the weather, at the picture's size: a title, a logo.
{"path": ..., "breathe": 0.15, "period": 8} lets one brighten and fade a little, on a slow sine.

Frames stream straight to ffmpeg, so a whole song at 1080p never sits in memory.
"""

from __future__ import annotations

import io
import math
import os
import re
import subprocess
import time

import numpy as np
from PIL import Image, ImageFilter

from .assemble import find_ffmpeg

LAYERS = ("far", "mid", "near")
# per layer: size, speed and parallax scale, opacity, blur (px at 1080p)
DEPTH = {"far": (0.55, 0.55, 0.70, 0.0), "mid": (1.0, 1.0, 0.92, 0.0), "near": (2.1, 1.75, 0.85, 2.2)}
# per kind: particles per layer (far, mid, near) at amount 1.0, fall speed px/s at 1080p, sway px, sway period s
KIND = {
    "snow": {"count": (170, 90, 22), "fall": 70.0, "sway": 18.0, "sway_period": 5.0, "size": 2.6,
             "color": (255, 255, 255), "opacity": 0.9},
    "rain": {"count": (230, 120, 34), "fall": 1500.0, "sway": 0.0, "sway_period": 1.0, "size": 1.0,
             "color": (205, 215, 230), "opacity": 0.32},
    "motes": {"count": (30, 18, 6), "fall": -6.0, "sway": 26.0, "sway_period": 9.0, "size": 2.4,
              "color": (255, 236, 170), "opacity": 0.9},
    "sprites": {"count": (22, 13, 4), "fall": 55.0, "sway": 40.0, "sway_period": 6.5, "size": 26.0,
                "color": None, "opacity": 1.0},
}
ANGLES = 16          # sprite rotation steps in the stamp bank
TURNS = 8            # sprite turn-over steps (the squash toward its edge)


# --------------------------------------------------------------------------- pictures

def _cover(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale to cover `size` and crop the middle: a 16:9 still for a 16:9 video is a plain resize."""
    W, H = size
    s = max(W / im.width, H / im.height)
    im = im.resize((max(W, round(im.width * s)), max(H, round(im.height * s))), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def _rgb(im: Image.Image, size) -> np.ndarray:
    return np.asarray(_cover(im.convert("RGB"), size), dtype=np.float32) / 255.0


def _mask(path: str, size) -> np.ndarray:
    """A mask from a PNG: its alpha if it has transparency, else its brightness. Returns HxWx1 in 0-1."""
    im = Image.open(path)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        m = im.convert("RGBA").getchannel("A")
    else:
        m = im.convert("L")
    m = _cover(m, size)
    return (np.asarray(m, dtype=np.float32) / 255.0)[..., None]


def _clip_frames(path: str, size, ffmpeg: str) -> list[np.ndarray]:
    """Every frame of a clip, scaled to cover the video: animated WebP/GIF through PIL, anything else through ffmpeg."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".webp", ".gif", ".png", ".apng"):
        im = Image.open(path)
        out = []
        for i in range(getattr(im, "n_frames", 1)):
            im.seek(i)
            out.append(_rgb(im, size))
        return out
    W, H = size
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    n = len(raw) // (W * H * 3)
    a = np.frombuffer(raw, dtype=np.uint8)[:n * W * H * 3].reshape(n, H, W, 3)
    return [f.astype(np.float32) / 255.0 for f in a]


def _region_mask(region, size, feather: float) -> np.ndarray:
    """A feathered box (frame fractions [x0, y0, x1, y1]) as HxWx1."""
    W, H = size
    x0, y0, x1, y1 = region
    m = Image.new("L", size, 0)
    m.paste(255, (round(x0 * W), round(y0 * H), round(x1 * W), round(y1 * H)))
    if feather > 0:
        m = m.filter(ImageFilter.GaussianBlur(feather))
    return (np.asarray(m, dtype=np.float32) / 255.0)[..., None]


# --------------------------------------------------------------------------- stamps

def _soft_dot(radius: float, blur: float) -> np.ndarray:
    """A round soft dot as premultiplied-ready alpha (h x w)."""
    sigma = max(0.6, radius * 0.6) + blur
    r = int(math.ceil(radius + 3 * sigma)) + 1
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1].astype(np.float32)
    d = np.sqrt(xx * xx + yy * yy)
    core = np.clip(radius + 0.5 - d, 0, 1)
    halo = np.exp(-(d * d) / (2 * sigma * sigma))
    return np.maximum(core * (1.0 if blur == 0 else 0.6), halo * 0.85)


def _streak(length: float, width: float, angle: float, blur: float) -> np.ndarray:
    """A thin line `length` long along `angle` (radians from straight down), fading at both ends."""
    n = int(math.ceil(length / 2 + width + 3 * blur)) + 2
    yy, xx = np.mgrid[-n:n + 1, -n:n + 1].astype(np.float32)
    ux, uy = math.sin(angle), math.cos(angle)           # along the fall
    along = xx * ux + yy * uy
    across = np.abs(-xx * uy + yy * ux)
    half = length / 2
    a = np.clip(width / 2 + 0.6 - across, 0, 1) * np.clip(1 - np.abs(along) / max(half, 1), 0, 1) ** 0.7
    if blur > 0:
        im = Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur))
        a = np.asarray(im, dtype=np.float32) / 255.0
    return a


def _load_sprites(paths) -> list[Image.Image]:
    files = []
    for p in paths or []:
        if os.path.isdir(p):
            files += [os.path.join(p, f) for f in sorted(os.listdir(p)) if f.lower().endswith(".png")]
        else:
            files.append(p)
    out = []
    for f in files:
        im = Image.open(f).convert("RGBA")
        box = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
        if box:
            out.append(im.crop(box))
    if not out:
        raise ValueError("a sprites effect needs `paths`: transparent PNGs, or folders of them")
    return out


def _sprite_bank(sprites: list[Image.Image], longest: float, blur: float) -> list:
    """Per sprite, ANGLES x TURNS stamps (rgb, alpha). Turning over squashes the sprite along its own width and
    shows the other face (mirrored) past the edge, as a thin flat thing does when it flips in the air."""
    bank = []
    for sp in sprites:
        s = longest / max(sp.size)
        base = sp.resize((max(2, round(sp.width * s)), max(2, round(sp.height * s))), Image.LANCZOS)
        per = []
        for t in range(TURNS):
            c = math.cos(math.pi * t / TURNS)                 # 1 .. -1 over the turn
            w = max(1, round(base.width * max(0.14, abs(c))))
            face = base if c >= 0 else base.transpose(Image.FLIP_LEFT_RIGHT)
            sq = face.resize((w, base.height), Image.LANCZOS)
            if c < 0:                                         # the back of a petal is a shade darker
                r, g, b, a = sq.split()
                sq = Image.merge("RGBA", (*(ch.point(lambda v: int(v * 0.86)) for ch in (r, g, b)), a))
            row = []
            for k in range(ANGLES):
                rot = sq.rotate(360.0 * k / ANGLES, resample=Image.BICUBIC, expand=True)
                if blur > 0:
                    rot = rot.filter(ImageFilter.GaussianBlur(blur))
                arr = np.asarray(rot, dtype=np.float32) / 255.0
                row.append((arr[..., :3].copy(), arr[..., 3].copy()))
            per.append(row)
        bank.append(per)
    return bank


# --------------------------------------------------------------------------- compositing

def _over(frame: np.ndarray, rgb, alpha: np.ndarray, x: int, y: int, opacity: float, screen: bool = False):
    """Composite a stamp centered on (x, y), clipped to the frame. `rgb` is a color tuple or an h x w x 3 array."""
    h, w = alpha.shape
    H, W = frame.shape[:2]
    x0, y0 = x - w // 2, y - h // 2
    fx0, fy0, fx1, fy1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if fx0 >= fx1 or fy0 >= fy1:
        return
    sx0, sy0 = fx0 - x0, fy0 - y0
    a = alpha[sy0:sy0 + fy1 - fy0, sx0:sx0 + fx1 - fx0, None] * opacity
    c = rgb if isinstance(rgb, np.ndarray) and rgb.ndim == 1 else (
        rgb[sy0:sy0 + fy1 - fy0, sx0:sx0 + fx1 - fx0] if isinstance(rgb, np.ndarray) else np.asarray(rgb, np.float32))
    dst = frame[fy0:fy1, fx0:fx1]
    if screen:
        dst[:] = 1 - (1 - dst) * (1 - c * a)
    else:
        dst *= 1 - a
        dst += c * a


class _Particles:
    """One effect's particles across its layers, moved in closed form from time t so any frame can be drawn alone."""

    def __init__(self, spec: dict, size, fps: int, unit: float):
        self.kind = spec["kind"]
        d = KIND[self.kind]
        self.size = size
        self.unit = unit                                       # 1.0 at 1080p
        self.rng = np.random.default_rng(int(spec.get("seed", 0)))
        self.fall = d["fall"] * float(spec.get("speed", 1.0)) * unit
        self.wind = float(spec.get("wind", 0.0)) * unit
        self.gust = float(spec.get("gust", 0.3))
        self.sway = d["sway"] * float(spec.get("sway", 1.0)) * unit
        self.sway_period = d["sway_period"]
        self.opacity = float(spec.get("opacity", d["opacity"]))
        self.flicker = float(spec.get("flicker", 0.6))
        color = spec.get("color", d["color"])
        self.color = None if color is None else np.asarray(color, np.float32) / 255.0
        self.layers = [l for l in LAYERS if l in spec.get("layers", LAYERS)]
        self.fps = fps
        amount = float(spec.get("amount", 1.0))
        W, H = size
        self.margin = 80 * unit * (2.5 if self.kind == "sprites" else 1)
        self.groups = []
        sprites = _load_sprites(spec.get("paths")) if self.kind == "sprites" else None
        for li, layer in enumerate(LAYERS):
            if layer not in self.layers:
                continue
            k_size, k_speed, k_op, k_blur = DEPTH[layer]
            n = int(round(d["count"][li] * amount * (W * H) / (1920 * 1080)))
            if n <= 0:
                continue
            g = {"layer": layer, "n": n, "speed": k_speed, "opacity": k_op, "blur": k_blur * unit,
                 "x": self.rng.uniform(0, 1, n), "y": self.rng.uniform(0, 1, n),
                 "phase": self.rng.uniform(0, 2 * math.pi, n), "jit": self.rng.uniform(0.75, 1.25, n)}
            size_px = d["size"] * float(spec.get("size", 1.0)) * k_size * unit
            if self.kind == "snow" or self.kind == "motes":
                g["stamp"] = _soft_dot(size_px, g["blur"])
            elif self.kind == "rain":
                vx, vy = self.wind * k_speed, self.fall * k_speed
                length = math.hypot(vx, vy) / fps * 0.9 * (0.6 + 0.4 * k_size)
                g["stamp"] = _streak(length, max(1.0, 1.1 * k_size * unit), math.atan2(vx, vy), g["blur"] * 0.5)
            else:
                g["bank"] = _sprite_bank(sprites, size_px, g["blur"])
                g["which"] = self.rng.integers(0, len(sprites), n)
                g["spin"] = self.rng.uniform(-1, 1, n) * 0.35          # turns per second in the picture plane
                g["turn"] = self.rng.uniform(0.25, 0.8, n) * self.rng.choice([-1, 1], n)   # flips per second
                g["angle0"] = self.rng.uniform(0, 1, n)
                g["turn0"] = self.rng.uniform(0, 1, n)
            self.groups.append(g)

    def draw(self, frame: np.ndarray, t: float, layers) -> None:
        W, H = self.size
        m = self.margin
        span_x, span_y = W + 2 * m, H + 2 * m
        # the wind wanders slowly so the whole field does not slide like one sheet
        wind_off = self.wind * self.gust * 6.0 * math.sin(2 * math.pi * t / 23.0)
        for g in self.groups:
            if g["layer"] not in layers:
                continue
            v = g["speed"] * g["jit"]
            ys = g["y"] * span_y + self.fall * v * t
            cycles = np.floor(ys / span_y)
            ys = ys - cycles * span_y - m
            # a particle that has gone round once comes back at a new x, so the field never visibly repeats
            reseed = (np.sin((cycles + 1) * 12.9898 + g["phase"] * 78.233) * 43758.5453) % 1.0
            x_base = (g["x"] + reseed) % 1.0
            xs = x_base * span_x + (self.wind * t + wind_off) * g["speed"]
            xs = xs + self.sway * g["speed"] * np.sin(2 * math.pi * t / (self.sway_period * g["jit"]) + g["phase"])
            xs = xs % span_x - m
            op = self.opacity * g["opacity"]
            if self.kind == "motes":
                ys = ys + self.sway * 0.6 * np.cos(2 * math.pi * t / (self.sway_period * 1.3) + g["phase"] * 1.7)
                fl = 1 - self.flicker * 0.5 * (1 + np.sin(2 * math.pi * t / (2.5 * g["jit"]) + g["phase"] * 3))
            for i in range(g["n"]):
                x, y = int(xs[i]), int(ys[i])
                if self.kind in ("snow", "rain"):
                    _over(frame, self.color, g["stamp"], x, y, op)
                elif self.kind == "motes":
                    _over(frame, self.color, g["stamp"], x, y, op * float(fl[i]), screen=True)
                else:
                    a_i = int(((g["angle0"][i] + g["spin"][i] * t) % 1.0) * ANGLES) % ANGLES
                    t_i = int(((g["turn0"][i] + g["turn"][i] * t) % 1.0) * TURNS * 2) % (TURNS * 2)
                    t_i = t_i if t_i < TURNS else 2 * TURNS - 1 - t_i     # turn over and back, never a jump
                    rgb, alpha = g["bank"][int(g["which"][i])][t_i][a_i]
                    if self.color is not None:
                        rgb = self.color
                    _over(frame, rgb, alpha, x, y, op)


class _Light:
    """A large soft glow, screen-blended, drifting and breathing."""

    def __init__(self, spec: dict, size):
        W, H = size
        self.size = size
        cx, cy = spec.get("center", (0.75, 0.2))
        self.c = (cx * W, cy * H)
        self.r = float(spec.get("radius", 0.45)) * max(W, H)
        self.strength = float(spec.get("strength", 0.35))
        self.drift = float(spec.get("drift", 0.03)) * max(W, H)
        self.period = float(spec.get("period", 20.0))
        self.pulse = float(spec.get("pulse", 0.15))
        self.color = np.asarray(spec.get("color", (190, 210, 255)), np.float32) / 255.0
        self.dim = float(spec.get("dim", 0.0))           # darken outside the glow: a spotlight, not just a glow
        self.mask = None
        # a glow field twice the frame, cropped per frame: moving it costs a slice, not a redraw
        s = 4
        gw, gh = (2 * W) // s, (2 * H) // s
        yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
        d2 = ((xx - gw / 2) ** 2 + (yy - gh / 2) ** 2) * (s * s)
        g = np.exp(-d2 / (2 * (self.r / 2.2) ** 2))
        im = Image.fromarray((g * 65535).astype(np.uint16)).resize((2 * W, 2 * H), Image.BILINEAR)
        self.field = np.asarray(im, dtype=np.float32) / 65535.0

    def draw(self, frame: np.ndarray, t: float) -> None:
        W, H = self.size
        ph = 2 * math.pi * t / self.period
        cx = self.c[0] + self.drift * math.sin(ph)
        cy = self.c[1] + self.drift * 0.5 * math.sin(ph * 0.7 + 1.0)
        x0 = int(round(W - cx))
        y0 = int(round(H - cy))
        x0, y0 = max(0, min(W, x0)), max(0, min(H, y0))
        g = self.field[y0:y0 + H, x0:x0 + W, None]
        k = self.strength * (1 + self.pulse * math.sin(ph * 1.9))
        if self.dim > 0:
            frame *= 1 - self.dim * (1 - np.clip(g * 1.6, 0, 1))
        frame[:] = 1 - (1 - frame) * (1 - self.color * g * k)


class _Beam:
    """A shaft of light from a window or the moon: a cone from `origin` toward `target` that WIDENS as it travels
    (width0 at the origin, width1 at the target, fractions of the picture's size), soft at its edges, fading in
    from the origin and out past the target. It sways (the target drifts by `drift` on a slow sine of `period` s)
    and breathes (`pulse`), so over a song the light is seen to move across the person it falls on. `dim` darkens
    the picture outside the beam so the person in it reads as lit. Drawn at a quarter of the size and scaled up:
    the beam is soft everywhere, so nothing is lost and a frame costs a few milliseconds."""

    S = 4

    def __init__(self, spec: dict, size):
        W, H = size
        self.size = size
        self.o = np.asarray(spec.get("origin", (0.25, 0.08)), np.float32)
        self.tg = np.asarray(spec.get("target", (0.55, 0.6)), np.float32)
        self.w0 = float(spec.get("width0", 0.06))
        self.w1 = float(spec.get("width1", 0.32))
        self.strength = float(spec.get("strength", 0.45))
        self.drift = float(spec.get("drift", 0.05))
        self.period = float(spec.get("period", 40.0))
        self.pulse = float(spec.get("pulse", 0.15))
        self.dim = float(spec.get("dim", 0.3))
        self.soft = float(spec.get("softness", 0.45))
        self.color = np.asarray(spec.get("color", (205, 220, 255)), np.float32) / 255.0
        # sweep_to: a second target. Each `period` the beam rests on `target` for `hold` of the cycle, eases over to
        # sweep_to, and eases back: on someone's face, down across them, and back up to the face.
        self.sweep = np.asarray(spec["sweep_to"], np.float32) if spec.get("sweep_to") else None
        self.hold = float(spec.get("hold", 0.4))
        self.mask = None
        gw, gh = max(2, W // self.S), max(2, H // self.S)
        self.gw, self.gh = gw, gh
        yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
        self.px, self.py = (xx + 0.5) / gw, (yy + 0.5) / gh          # fractions, so the geometry is size-free
        self.aspect = W / H

    def field(self, t: float) -> np.ndarray:
        ph = 2 * math.pi * t / self.period
        if self.sweep is not None:
            u = (t / self.period) % 1.0
            h = self.hold
            half = (1 - h) / 2
            p = 0.0 if u < h else (_smooth((u - h) / half) if u < h + half else _smooth((1 - u) / half))
            tg = self.tg + (self.sweep - self.tg) * p
        else:
            tg = self.tg + np.asarray([self.drift * math.sin(ph), self.drift * 0.3 * math.sin(ph * 0.6 + 0.8)],
                                      np.float32)
        breathe = 1 + self.pulse * math.sin(ph * 1.7 + 0.4)
        ax = (tg - self.o) * [self.aspect, 1.0]                    # work in square units
        L = float(np.hypot(*ax))
        u = ax / L
        dx, dy = (self.px - self.o[0]) * self.aspect, self.py - self.o[1]
        s = (dx * u[0] + dy * u[1]) / L                            # 0 at the origin, 1 at the target
        d = np.abs(-dx * u[1] + dy * u[0])                         # distance from the axis
        half = 0.5 * (self.w0 + (self.w1 - self.w0) * np.clip(s, 0, None)) * breathe
        edge = np.clip((half - d) / np.maximum(half * self.soft, 1e-4), 0, 1)
        edge = edge * edge * (3 - 2 * edge)
        along = np.clip(s / 0.15, 0, 1) * np.clip((1.45 - s) / 0.6, 0, 1)
        f = edge * along
        # a float image: 8 bits would band in a gradient this soft once it is scaled up four times
        im = Image.fromarray(np.clip(f, 0, 1).astype(np.float32), "F").resize(self.size, Image.BILINEAR)
        return np.asarray(im, dtype=np.float32)[..., None]

    def draw(self, frame: np.ndarray, t: float) -> None:
        g = self.field(t)
        k = self.strength * (1 + self.pulse * 0.5 * math.sin(2 * math.pi * t / self.period * 2.3))
        if self.dim > 0:
            frame *= 1 - self.dim * (1 - g)
        frame[:] = 1 - (1 - frame) * (1 - self.color * g * k)


# --------------------------------------------------------------------------- the video

def _duration(path: str, ffmpeg: str) -> float:
    err = subprocess.run([ffmpeg, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if not m:
        raise ValueError(f"cannot read the length of {path}")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _canvas(spec: dict | None, size, pic_size, unit: float):
    """The CD-cover layout: a backdrop (a flat color, or a vertical gradient [top, bottom]) with the picture placed
    on it, and a soft drop shadow under the picture. Returns (backdrop HxWx3, (x, y) of the picture)."""
    W, H = size
    pw, ph = pic_size
    bgv = spec.get("background", [(18, 40, 92), (6, 14, 40)]) if spec else (0, 0, 0)
    if isinstance(bgv[0], (int, float)):                # one flat color
        top = bottom = bgv
    else:
        top, bottom = bgv
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    bg = (np.asarray(top, np.float32) * (1 - yy) + np.asarray(bottom, np.float32) * yy) / 255.0
    bg = np.repeat(bg, W, axis=1)
    x = (W - pw) // 2 + int(round(float(spec.get("offset", (0, 0))[0]) * W)) if spec else 0
    y = (H - ph) // 2 + int(round(float(spec.get("offset", (0, 0))[1]) * H)) if spec else 0
    shadow = float(spec.get("shadow", 0.55)) if spec else 0.0
    if shadow > 0:
        m = Image.new("L", size, 0)
        d = int(18 * unit)
        m.paste(255, (x + d // 3, y + d, x + pw + d // 3, y + ph + d))
        m = m.filter(ImageFilter.GaussianBlur(28 * unit))
        bg = bg * (1 - shadow * (np.asarray(m, dtype=np.float32) / 255.0)[..., None])
    return bg, (x, y)


def render(still: str, out: str, seconds: float | None = None, effects: list | None = None,
           idles: list | None = None, audio: str | None = None, audio_start: float = 0.0, start: float = 0.0,
           occluder: str | None = None, size=(1920, 1080), fps: int = 24, fade_in: float = 1.0,
           fade_out: float = 2.0, crf: int = 18, canvas: dict | None = None,
           overlays: list | None = None, ffmpeg: str | None = None) -> dict:
    """Write the video. `seconds` defaults to the audio's length (from `audio_start`). `start` renders a window of
    the timeline from that second on (a preview of the middle of a song): weather and idles are timed from 0, so
    the window shows exactly what the full render shows there.

    idles: [{"clip": path, "at": seconds, "fps": 12, "fade": 0.3, "box": [x0, y0, x1, y1], "feather": 24}]
      Each plays once from `at`, faded in from the still and back out to it. Without `box` the clip is the whole
      picture. With `box` (fractions of the picture) the clip is a take of THAT CROP of the still, animated on its
      own, and it is placed back into the box with feathered edges: one character moves, the rest stays as drawn.
      Animating a crop also gives a small figure's face far more pixels than a full-frame take would.

    canvas: {"height": 0.84, "background": [[r, g, b], [r, g, b]], "shadow": 0.55, "offset": [dx, dy]} -- the
      CD-cover layout: the picture at `height` (a fraction of the video's height, at its own aspect) in the middle
      of a backdrop. Weather, light and idles stay inside the picture. Without `canvas` the picture fills the video.
    """
    t0 = time.time()
    ff = find_ffmpeg(ffmpeg)
    W, H = size = (int(size[0]), int(size[1]))
    unit = H / 1080.0
    if seconds is None:
        if not audio:
            raise ValueError("give `seconds`, or an `audio` file to take the length from")
        seconds = _duration(audio, ff) - audio_start - start
    seconds = float(seconds)
    total = start + seconds
    src = Image.open(still)
    if canvas:
        ph = int(round(float(canvas.get("height", 0.84)) * H))
        pw = int(round(ph * src.width / src.height))
        psize = (pw - pw % 2, ph - ph % 2)
    else:
        psize = size
    backdrop, (px, py) = _canvas(canvas, size, psize, unit) if canvas else (None, (0, 0))
    base = _rgb(src, psize)
    occ = _mask(occluder, psize) if occluder else None
    punit = psize[1] / 1080.0

    systems = []
    for spec in effects or []:
        if spec["kind"] == "light":
            sysm = _Light(spec, psize)
        elif spec["kind"] == "beam":
            sysm = _Beam(spec, psize)
        elif spec["kind"] in KIND:
            sysm = _Particles(spec, psize, fps, punit)
        else:
            raise ValueError(f"unknown effect kind {spec['kind']!r}; one of {sorted(KIND) + ['beam', 'light']}")
        sysm.mask = _mask(spec["mask"], psize) if spec.get("mask") else None
        systems.append(sysm)

    PW, PH = psize
    lays = []
    for o in overlays or []:
        im = _cover(Image.open(o["path"]).convert("RGBA"), psize)
        arr = np.asarray(im, dtype=np.float32) / 255.0
        lays.append((arr[..., :3], arr[..., 3:], float(o.get("breathe", 0.0)), float(o.get("period", 8.0))))
    takes = []
    for idle in idles or []:
        cfps = float(idle.get("fps", 12))
        at = float(idle["at"])
        if idle.get("box"):
            x0, y0, x1, y1 = idle["box"]
            bx0, by0, bx1, by1 = round(x0 * PW), round(y0 * PH), round(x1 * PW), round(y1 * PH)
            frames = _clip_frames(idle["clip"], (bx1 - bx0, by1 - by0), ff)
            feather = float(idle.get("feather", 24)) * punit
            m = Image.new("L", (bx1 - bx0, by1 - by0), 0)
            e = int(math.ceil(feather))
            m.paste(255, (e, e, max(e + 1, bx1 - bx0 - e), max(e + 1, by1 - by0 - e)))
            if feather > 0:
                m = m.filter(ImageFilter.GaussianBlur(feather / 2))
            # the box's own edge along the picture's edge needs no feather: nothing is behind it
            region = (np.asarray(m, dtype=np.float32) / 255.0)[..., None]
            region = _unfeather_edges(region, (bx0, by0, bx1, by1), psize)
            box = (bx0, by0, bx1, by1)
        else:
            frames = _clip_frames(idle["clip"], psize, ff)
            region, box = None, None
        length = len(frames) / cfps
        takes.append({"frames": frames, "fps": cfps, "at": at, "end": at + length, "box": box,
                      "fade": min(float(idle.get("fade", 0.3)), length / 2), "region": region})

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    # BMP over image2pipe, not rawvideo: some ffmpeg builds leave the rawvideo demuxer out (see assemble.py)
    cmd = [ff, "-v", "error", "-y", "-f", "image2pipe", "-vcodec", "bmp", "-r", str(fps), "-i", "-"]
    if audio:
        cmd += ["-ss", f"{audio_start + start:.3f}", "-i", audio]
    cmd += ["-map", "0:v"] + (["-map", "1:a", "-c:a", "aac", "-b:a", "256k"] if audio else [])
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-t", f"{seconds:.3f}",
            "-movflags", "+faststart", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(round(seconds * fps))
    try:
        for k in range(n):
            t = start + k / fps
            cur = base
            for tk in takes:
                if tk["at"] <= t < tk["end"]:
                    local = t - tk["at"]
                    f = tk["frames"][min(len(tk["frames"]) - 1, int(local * tk["fps"]))]
                    w = _smooth(local / tk["fade"]) * _smooth((tk["end"] - t) / tk["fade"]) if tk["fade"] else 1.0
                    if cur is base:
                        cur = base.copy()
                    if tk["box"] is None:
                        cur = cur * (1 - w) + f * w
                    else:
                        x0, y0, x1, y1 = tk["box"]
                        # add only what the take CHANGED since its own first frame. A generated take never matches
                        # the still pixel for pixel (softer lines, a 1 px shift, LTX redrawing the whole crop), so
                        # pasting it, or fading it in, shows both at once along the soft edge: doubled lines and a
                        # faint second head, which he caught on every take (2026-12-21). The change is ~0 wherever
                        # nothing moves, so there the still's own pixels stay.
                        # And where it moves, show the take itself: adding the change there would keep the still's
                        # own sharper lines of the OLD pose, a faint outline of the head where it was.
                        m = tk["region"] * w
                        cur[y0:y1, x0:x1] = _add_change(cur[y0:y1, x0:x1], f, tk["frames"][0], m)
            frame = cur.copy()
            for sysm in systems:
                before = frame.copy() if sysm.mask is not None else None
                if isinstance(sysm, (_Light, _Beam)):
                    sysm.draw(frame, t)
                elif occ is not None:
                    behind = [l for l in ("far", "mid") if l in sysm.layers]
                    sysm.draw(frame, t, behind)
                    frame = frame * (1 - occ) + cur * occ        # the figures stand in front of what is behind them
                    sysm.draw(frame, t, ["near"])
                else:
                    sysm.draw(frame, t, LAYERS)
                if before is not None:
                    frame = before + (frame - before) * sysm.mask
            for rgb, a, breathe, period in lays:
                k = 1 - breathe * 0.5 * (1 + math.sin(2 * math.pi * t / period)) if breathe else 1.0
                frame = frame * (1 - a * k) + rgb * a * k
            if backdrop is not None:
                full = backdrop.copy()
                full[py:py + PH, px:px + PW] = frame
                frame = full
            g = _smooth(t / fade_in) if fade_in > 0 else 1.0
            g *= _smooth((total - t) / fade_out) if fade_out > 0 else 1.0
            if g < 1.0:
                frame = frame * g
            buf = io.BytesIO()
            Image.fromarray((np.clip(frame, 0, 1) * 255 + 0.5).astype(np.uint8)).save(buf, "BMP")
            proc.stdin.write(buf.getvalue())
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed (exit {rc})")
    return {"path": out, "seconds": round(seconds, 2), "frames": n, "fps": fps, "size": [W, H],
            "picture": [PW, PH, px, py], "effects": [s.get("kind") for s in effects or []], "idles": len(takes),
            "render_s": round(time.time() - t0, 1), "mb": round(os.path.getsize(out) / 1e6, 1)}




def _add_change(still: np.ndarray, f: np.ndarray, f0: np.ndarray, m: np.ndarray) -> np.ndarray:
    """A take's frame `f` laid over the still inside its box, with no ghost (see the idle loop in render): where the
    take moves since its first frame `f0`, the take's own pixels; elsewhere the still plus the take's small change."""
    d = np.abs(f - f0).max(axis=2)
    mot = np.clip((d - 0.04) / 0.08, 0, 1)                    # 10-30 levels of 255: LTX's flicker is under 10
    im = Image.fromarray((mot * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(2))
    mot = (np.asarray(im, np.float32) / 255.0)[..., None]
    inside = f + (still - f0) * (1 - mot)
    return np.clip(still * (1 - m) + inside * m, 0, 1)

def _unfeather_edges(region: np.ndarray, box, psize) -> np.ndarray:
    """Where a box touches the picture's own edge, drop the feather on that side (nothing lies beyond it)."""
    x0, y0, x1, y1 = box
    PW, PH = psize
    h, w = region.shape[:2]
    r = region[..., 0].copy()
    if x0 <= 0:
        r = np.maximum(r, r.max(axis=1, keepdims=True) * (np.arange(w)[None, :] < w // 2))
    if x1 >= PW:
        r = np.maximum(r, r.max(axis=1, keepdims=True) * (np.arange(w)[None, :] >= w // 2))
    if y0 <= 0:
        r = np.maximum(r, r.max(axis=0, keepdims=True) * (np.arange(h)[:, None] < h // 2))
    if y1 >= PH:
        r = np.maximum(r, r.max(axis=0, keepdims=True) * (np.arange(h)[:, None] >= h // 2))
    return r[..., None]
