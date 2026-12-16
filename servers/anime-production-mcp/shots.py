"""
shots.py — the shot library.

A "shot" is one animated take of one illustration. Auditioning produces many
takes of the same shot (the seed hunt lands roughly 1 in 3), so ids carry a
timestamp and nothing overwrites anything.

Per-project namespacing from day one — the background server had to retrofit it
and ARCHITECTURE.md §8b.1 flags "don't repeat that" explicitly.

    output/<project>/<shot_id>/
        <shot_id>.webp          the take, as ComfyUI wrote it (24fps)
        <shot_id>_12fps.webp    retimed for viewing — ALWAYS judge this one
        <shot_id>.json          the recipe, enough to reproduce the take

    shots.json                  the manifest, one entry per take

A project can sort its folder instead (an episode series does). Its takes/
folder is the switch: when output/<project>/takes/ exists, every take goes in
it, and a FINAL whose name starts with an episode (ep05_p10) is published in
that episode's folder, output/<project>/ep05/, made if it is new. Projects
without takes/ keep the flat layout above.

Nothing here touches ComfyUI or the GPU — pure bookkeeping, safe to call when
ComfyUI is down.
"""

from __future__ import annotations

import json
import os
import re
import functools
import shutil
import threading
import time

BASE = os.path.dirname(os.path.abspath(__file__))
# requirements.txt ships with the repo but not in the package, so its presence
# tells a cloned server from an installed one. Installed, the package folder is
# inside the Python environment, which an upgrade replaces, so the shot library
# goes to ~/anime-production-mcp/output instead.
IN_REPO = os.path.isfile(os.path.join(BASE, "requirements.txt"))
HOME = BASE if IN_REPO else os.path.join(os.path.expanduser("~"), "anime-production-mcp")
OUTPUT_ROOT = os.environ.get("WEBCOMIC_ANIME_OUTPUT", os.path.join(HOME, "output"))
MANIFEST = os.path.join(OUTPUT_ROOT, "shots.json")


def slugify(text: str, fallback: str = "shot") -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "").strip().lower()).strip("_")
    return (s[:40] or fallback)


def _load() -> dict:
    if not os.path.isfile(MANIFEST):
        return {"schema": 1, "shots": []}
    with open(MANIFEST, "r", encoding="utf-8") as f:
        return json.load(f)


def _save(data: dict) -> None:
    os.makedirs(OUTPUT_ROOT, exist_ok=True)
    # A temp name of its OWN per writer. With one shared ".tmp", two processes saving at once (a Higgsfield
    # script and the episode's LTX runner, 2026-12-16) wrote into the same file and left a manifest with a
    # second document's tail after the first: every later take failed to load the library.
    tmp = f"{MANIFEST}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    for attempt in range(20):   # Windows refuses the replace while another process holds the manifest open
        try:
            os.replace(tmp, MANIFEST)   # atomic — a half-written manifest loses the library
            return
        except PermissionError:
            time.sleep(0.25)
    os.replace(tmp, MANIFEST)


class _ManifestLock:
    """Cross-process lock around a load-modify-save of the manifest, so two writers cannot each load the old
    library and the second save drop the first one's take. A lock FILE, created exclusively; a stale one (its
    holder died) is broken after 60 s."""

    path = MANIFEST + ".lock"

    def __enter__(self):
        os.makedirs(OUTPUT_ROOT, exist_ok=True)
        t0 = time.time()
        while True:
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > 60:
                        os.remove(self.path)
                        continue
                except OSError:
                    pass
                if time.time() - t0 > 120:
                    raise TimeoutError(f"shot library locked: {self.path}")
                time.sleep(0.1)

    def __exit__(self, *exc):
        try:
            os.remove(self.path)
        except OSError:
            pass


_HELD = threading.local()


def _locked(fn):
    """Run a load-modify-save of the manifest under _ManifestLock (re-entrant within one thread)."""
    @functools.wraps(fn)
    def wrap(*a, **kw):
        if getattr(_HELD, "n", 0):
            return fn(*a, **kw)
        with _ManifestLock():
            _HELD.n = 1
            try:
                return fn(*a, **kw)
            finally:
                _HELD.n = 0
    return wrap


def new_shot_id(name: str, seed: int) -> str:
    """Stable, collision-free, and it carries the seed.

    The seed is in the NAME because seeds do not transfer across configs: a seed
    that moved at len 17 can freeze at len 25, so "which seed was that?" is a
    question asked constantly during a hunt and should not require opening JSON.
    """
    return f"{slugify(name)}_s{seed}_{time.strftime('%Y%m%d_%H%M%S')}"


def project_dir(project: str) -> str:
    return os.path.join(OUTPUT_ROOT, slugify(project, "default"))


def shot_dir(project: str, shot_id: str) -> str:
    """A take's folder: in the project's takes/ when it has one, else at its top."""
    base = project_dir(project)
    takes = os.path.join(base, "takes")
    return os.path.join(takes if os.path.isdir(takes) else base, shot_id)


def final_dir(project: str, name: str) -> str:
    """Where a FINAL is published: in a sorted project (one with takes/), its episode's folder (ep05_p10 -> ep05/,
    made if new); otherwise the project's top. Added 2026-12-03 for an episode series whose author could no longer
    find the finished videos among the takes."""
    base = project_dir(project)
    m = re.match(r"(ep\d+)_", name)
    if m and os.path.isdir(os.path.join(base, "takes")):
        return os.path.join(base, m.group(1))
    return base


@_locked
def record(project: str, shot_id: str, name: str, recipe: dict,
           files: dict[str, str], metrics: dict | None = None) -> dict:
    entry = {
        "id": shot_id,
        "project": project,
        "name": name,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "files": files,
        "recipe": recipe,
        "metrics": metrics or {},
    }
    data = _load()
    data["shots"] = [s for s in data["shots"] if s["id"] != shot_id]
    data["shots"].append(entry)
    _save(data)

    d = shot_dir(project, shot_id)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, f"{shot_id}.json"), "w", encoding="utf-8") as f:
        json.dump(entry, f, indent=2, ensure_ascii=False)
    return entry


def get(shot_id: str) -> dict | None:
    for s in _load()["shots"]:
        if s["id"] == shot_id:
            return s
    return None


def listing(project: str | None = None, name: str | None = None) -> list[dict]:
    """Terse rows only.

    Returning full recipes here would put every parameter of every take into
    context on a plain "what have I got" call — the §8a golden rule (narrow
    excerpts, never the whole store). A seed hunt generates a lot of takes.
    """
    out = []
    for s in _load()["shots"]:
        if project and s["project"] != project:
            continue
        if name and s["name"] != name:
            continue
        out.append({
            "id": s["id"],
            "project": s["project"],
            "name": s["name"],
            "created": s["created"],
            "seed": s["recipe"].get("seed"),
            "maxdev": s.get("metrics", {}).get("maxdev"),
            "approved": s.get("approved", False),
            "view": s["files"].get("retimed") or s["files"].get("webp"),
        })
    return sorted(out, key=lambda r: r["created"], reverse=True)


def projects() -> list[str]:
    return sorted({s["project"] for s in _load()["shots"]})


@_locked
def approve(shot_id: str, slug: str | None = None) -> dict:
    """Lock a take as this shot's canon and publish it under a STABLE name.

    Shot ids carry a timestamp so auditioning cannot overwrite a good take — but
    that makes them useless as a handle for the assembler, which should not have
    to know that `rooftop_s412_20260101_004333` is "the rooftop shot".
    Copies the approved take to `FINAL_<slug>.webp` in final_dir() (the project
    root, or its episode folder).

    The `FINAL_` prefix is the ecosystem convention: attempts under output/ may
    be bulk-deleted freely, an approved FINAL_ never is. Naming it this way makes
    that protection automatic.

    Approval is per NAME, not per project — approving a second take of the same
    shot name unapproves the first, but leaves other shots alone. A teaser has
    eight approved shots at once.
    """
    data = _load()
    entry = next((s for s in data["shots"] if s["id"] == shot_id), None)
    if entry is None:
        raise ValueError(f"No such shot: {shot_id}")

    slug = slugify(slug or entry["name"], "final")
    dest_dir = final_dir(entry["project"], slug)
    os.makedirs(dest_dir, exist_ok=True)

    published: dict[str, str] = {}
    src = entry["files"].get("retimed") or entry["files"].get("webp")
    if src and os.path.isfile(src):
        dst = os.path.join(dest_dir, f"FINAL_{slug}.webp")
        shutil.copy2(src, dst)
        published["webp"] = dst

    for s in data["shots"]:
        if s["project"] == entry["project"] and s["name"] == entry["name"]:
            s["approved"] = (s["id"] == shot_id)
    entry["published"] = published
    _save(data)

    d = shot_dir(entry["project"], shot_id)
    with open(os.path.join(d, f"{shot_id}.json"), "w", encoding="utf-8") as f:
        json.dump(entry, f, indent=2, ensure_ascii=False)
    return entry


@_locked
def forget(shot_id: str) -> bool:
    """Delete a take's folder and its manifest entry. Refuses an approved one."""
    data = _load()
    entry = next((s for s in data["shots"] if s["id"] == shot_id), None)
    if entry is None:
        return False
    if entry.get("approved"):
        raise ValueError(
            f"{shot_id} is the approved take for '{entry['name']}'. Approve a "
            f"different take first if you really mean to remove this one."
        )
    d = shot_dir(entry["project"], shot_id)
    if os.path.isdir(d):
        shutil.rmtree(d)
    data["shots"] = [s for s in data["shots"] if s["id"] != shot_id]
    _save(data)
    return True


@_locked
def forget_rejected(project: str, name: str | None = None) -> dict:
    """Bulk-delete every unapproved take, keeping the canon.

    A hunt for eight shots at three seeds each leaves ~16 dead takes at a few MB
    apiece. Clearing them one id at a time is the kind of chore that never gets
    done, so the library grows until someone deletes the whole folder by hand —
    and takes the approved shots with it.
    """
    data = _load()
    doomed = [s for s in data["shots"]
              if s["project"] == project and not s.get("approved")
              and (name is None or s["name"] == name)]
    freed = 0
    for s in doomed:
        d = shot_dir(project, s["id"])
        if os.path.isdir(d):
            for root, _, fs in os.walk(d):
                freed += sum(os.path.getsize(os.path.join(root, f)) for f in fs)
            shutil.rmtree(d)
    kept = {s["id"] for s in doomed}
    data["shots"] = [s for s in data["shots"] if s["id"] not in kept]
    _save(data)
    return {"forgotten": len(doomed), "freed_mb": round(freed / 1e6, 1),
            "ids": [s["id"] for s in doomed]}


@_locked
def attach(shot_id: str, key: str, path: str) -> dict | None:
    """Attach a derived artifact (a retimed copy, a composite) to a take."""
    data = _load()
    for s in data["shots"]:
        if s["id"] == shot_id:
            s["files"][key] = path
            _save(data)
            return s
    return None


@_locked
def set_metrics(shot_id: str, metrics: dict) -> dict | None:
    data = _load()
    for s in data["shots"]:
        if s["id"] == shot_id:
            s["metrics"] = {**s.get("metrics", {}), **metrics}
            _save(data)
            return s
    return None
