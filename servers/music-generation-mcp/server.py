"""
Music Generation — MCP Server
=============================
Local BGM and vocal theme-song generation for the webcomic/anime pipeline, via
ComfyUI's native ACE-Step support. Closes the last outsourced step in the video
pipeline: the anime-production skill has always *played* an mp3 but never made
one, and the mp3 came from Suno — a paid cloud service, the exact dependency
this ecosystem exists to avoid (ARCHITECTURE.md §7a).

Runs on the same 6 GB RTX 3060 Laptop as the other GPU servers. Generation needs
no custom ComfyUI nodes: ACE-Step 1.0 and 1.5 are both in ComfyUI core as of
0.25. Only extend_track needs one, this repo's own comfy_nodes/ace_extend, because
ComfyUI's port never connects ACE 1.5's repaint inputs.

Scope guard (§7a): generation and beat analysis ONLY. Mixing, mastering and stem
separation are a different product — if those appear, stop and split.

Exposes: generate_track, generate_variations, extend_track, restyle_track,
list_tracks, get_track, extract_beats, check_status.

Usage discipline, taught here because the §8a lesson says the server must teach
it rather than let it be discovered the hard way:

  * ComfyUI runs prompts SERIALLY. Submit one generation at a time; a stacked
    job just burns its timeout waiting in the queue.
  * Songs need AUDITIONING — one take is never enough. Generate, listen, then
    generate_variations on the take that was closest. The reviewer is the
    author's ears; the model does not need to "listen back", so iteration costs
    GPU-minutes (free, local) rather than tokens.
  * A track is reproducible from its recipe. Keep the id, not the parameters.
"""

import os
import sys

from mcp.server.fastmcp import FastMCP

# The sibling modules import each other by plain name. Run from the repo, that
# works because this folder is the script's folder; installed from PyPI, this
# file lives inside the music_generation_mcp package, so its folder has to be
# put on the path for the same imports (and `tools`) to resolve.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ace_workflow as aw  # noqa: E402
import comfy  # noqa: E402
import tracks as tk  # noqa: E402
from tools import beats  # noqa: E402


BASE = os.path.dirname(os.path.abspath(__file__))

mcp = FastMCP("music-generator")


def _fetch_outputs(outs: dict, project: str, track_id: str) -> dict[str, str]:
    """Pull the FLAC and MP3 that one graph produced into the track folder."""
    d = tk.track_dir(project, track_id)
    os.makedirs(d, exist_ok=True)
    files: dict[str, str] = {}
    for refs in outs.values():
        for ref in refs:
            ext = os.path.splitext(ref["filename"])[1].lower().lstrip(".")
            if ext not in ("flac", "mp3", "opus", "wav"):
                continue
            dest = os.path.join(d, f"{track_id}.{ext}")
            comfy.fetch(ref, dest)
            files[ext] = dest
    if not files:
        raise comfy.ComfyUIError("ComfyUI returned outputs but none were audio files.")
    return files


def _generate(project: str, title: str, params: dict) -> dict:
    track_id = tk.new_track_id(project, title)
    graph = aw.build_graph(filename_prefix=f"audio/{track_id}", **params)
    outs = comfy.submit_and_wait(graph)
    files = _fetch_outputs(outs, project, track_id)
    return tk.record(project, track_id, title, aw.recipe(**params), files)


@mcp.tool()
def generate_track(
    project: str,
    title: str,
    tags: str,
    lyrics: str = "",
    duration: float = 120.0,
    language: str = "en",
    bpm: int = 120,
    keyscale: str = "C major",
    timesignature: str = "4",
    seed: int = 0,
    variant: str = "1.5",
    steps: int | None = None,
    cfg: float | None = None,
    reference_audio_path: str | None = None,
    temperature: float = 0.85,
    lm_cfg_scale: float = 2.0,
    generate_audio_codes: bool = True,
) -> dict:
    """Generate one track. Blocking; minutes on a 6 GB card.

    tags: comma-separated style/instrumentation, e.g.
      "j-pop, anime opening, female vocal, piano, strings, driving drums".
    lyrics: leave empty for instrumental BGM. Section markers ([verse],
      [chorus]) help structure. Set `language` to match ("ja" for Japanese).
    bpm/keyscale/timesignature/language apply to variant "1.5" only; "1.0" takes
      tags and lyrics alone.
    reference_audio_path: local audio whose timbre/voice to steer toward (1.5,
      experimental). Supplying one disables the audio-code LLM, per ComfyUI.

    Returns the track record, including paths to a lossless .flac and a .mp3
    ready for the Remotion pipeline.
    """
    params = dict(
        tags=tags, lyrics=lyrics, duration=duration, seed=seed, variant=variant,
        bpm=bpm, language=language, keyscale=keyscale, timesignature=timesignature,
        steps=steps, cfg=cfg, temperature=temperature, lm_cfg_scale=lm_cfg_scale,
        generate_audio_codes=generate_audio_codes,
    )
    if reference_audio_path:
        if not os.path.isfile(reference_audio_path):
            raise FileNotFoundError(f"reference_audio_path not found: {reference_audio_path}")
        params["reference_audio"] = comfy.upload_audio(reference_audio_path)
    return _generate(project, title, params)


@mcp.tool()
def generate_variations(track_id: str, n: int = 3, seed_step: int = 1000) -> list[dict]:
    """Re-run an existing track's recipe under new seeds — the audition loop.

    Runs SEQUENTIALLY (ComfyUI is serial anyway, and batching long audio on a
    6 GB card invites an OOM). n=3 at 120s is roughly 15-30 minutes; keep n
    small and duration short while hunting for a direction.
    """
    rec = tk.get(track_id)
    if rec is None:
        raise ValueError(f"No such track: {track_id}. Use list_tracks.")
    if not 1 <= n <= 8:
        raise ValueError("n must be 1-8; audition a few takes at a time.")

    base = dict(rec["recipe"])
    base_seed = int(base.get("seed", 0))
    # A restyle's recipe carries its source; rebuilding it as a text graph would drop the source silently
    # and return unrelated music under the same title.
    run = _restyle if base.get("mode") == "restyle" else _generate
    out = []
    for i in range(1, n + 1):
        params = dict(base, seed=base_seed + i * seed_step)
        out.append(run(rec["project"], rec["title"], params))
    return out


_RESTYLE_ONLY = ("mode", "source_audio_path", "generate_audio_codes")


def _restyle(project: str, title: str, params: dict) -> dict:
    src = params["source_audio_path"]
    if not os.path.isfile(src):
        raise FileNotFoundError(f"restyle source not found: {src}")
    comfy.ensure_comfy_running()
    track_id = tk.new_track_id(project, title)
    build = {k: v for k, v in params.items() if k not in _RESTYLE_ONLY}
    graph = aw.build_restyle_graph(source_audio=comfy.upload_audio(src),
                                   filename_prefix=f"audio/{track_id}", **build)
    outs = comfy.submit_and_wait(graph)
    files = _fetch_outputs(outs, project, track_id)
    return tk.record(project, track_id, title, aw.recipe(**params), files)


@mcp.tool()
def restyle_track(
    project: str,
    title: str,
    source_audio_path: str,
    tags: str,
    denoise: float = 0.45,
    seconds: float | None = None,
    bpm: int = 120,
    keyscale: str = "C major",
    timesignature: str = "4",
    seed: int = 0,
    lyrics: str = "",
    language: str = "en",
) -> dict:
    """Re-orchestrate a recording: keep its notes and rhythm, change its sound. Audio-to-audio.

    The way to get a cue that must sound LIKE a known piece. A text prompt cannot do it: the model has
    never heard the tune, so every take comes back a new piece. Write a rough sketch instead (piano is
    fine) in the reference's rhythm and meter with your OWN pitches, then restyle it here; the tags dress
    the sketch, the sketch carries the shape.

    denoise: how far the result may move from the source. 0.45 kept a sketch's rhythm (envelope
      correlation 0.79); 0.65 lost it (0.12). Lower keeps more notes and more of the source's timbre.
    seconds: defaults to the source's own length, which it must equal (the encoder conditions on it;
      the latent's length comes from the file). Trim the source first rather than asking for a
      different length.
    For "deeper, lower": move the SKETCH's melody down an octave and keep the seed and denoise; the
      tags alone will not shift the register.

    Saved to the library like any take, with the source path and denoise in its recipe, so
    generate_variations sweeps seeds on it. 1.5 only; the audio-code LLM is off.
    """
    import soundfile as sf
    if not os.path.isfile(source_audio_path):
        raise FileNotFoundError(f"source_audio_path not found: {source_audio_path}")
    src_len = round(sf.info(source_audio_path).duration, 2)
    if seconds is None:
        seconds = src_len
    elif abs(float(seconds) - src_len) > 0.05:
        raise ValueError(
            f"seconds ({seconds}) must equal the source's length ({src_len} s): the encoder would condition "
            f"on one length while the latent has the other. Trim the source (tools/trim_audio.py) instead.")
    params = dict(
        mode="restyle", source_audio_path=os.path.abspath(source_audio_path), denoise=float(denoise),
        tags=tags, lyrics=lyrics, duration=float(seconds), seed=int(seed), variant="1.5",
        bpm=bpm, language=language, keyscale=keyscale, timesignature=str(timesignature),
        generate_audio_codes=False,
    )
    return _restyle(project, title, params)


def _splice_original(src_path: str, files: dict, keep: float, xfade: float = 0.25) -> bool:
    """Put the ORIGINAL recording back over the kept stretch, crossfading into the new part.

    The model's output holds the kept frames to the source in LATENT space, so they come back through one more
    VAE round trip: measured on a real track, 0.979 correlation with the original, close but not the
    recording. Splicing the source's own samples back in makes the kept stretch exact; the crossfade sits
    where the two already agree, just before the seam."""
    import numpy as np
    import soundfile as sf
    src, sr = sf.read(src_path, always_2d=True)
    new, sr2 = sf.read(files["flac"], always_2d=True)
    if sr != sr2 or src.shape[1] != new.shape[1]:
        return False
    k = min(int(keep * sr), len(src), len(new))
    x = min(int(xfade * sr), k)
    out = new.copy()
    out[:k - x] = src[:k - x]
    t = np.linspace(0.0, 1.0, x)[:, None]
    out[k - x:k] = src[k - x:k] * (1 - t) + new[k - x:k] * t
    sf.write(files["flac"], out, sr, format="FLAC")
    if "mp3" in files:
        sf.write(files["mp3"], out, sr, format="MP3")
    return True


@mcp.tool()
def extend_track(
    track_id: str,
    lyrics: str,
    duration: float = 240.0,
    keep_seconds: float | None = None,
    title: str | None = None,
    seed: int | None = None,
    tags: str | None = None,
    blend_seconds: float = 0.4,
) -> dict:
    """Make a longer version of an existing track: keep its opening, let ACE-Step write the rest.

    Uses ACE-Step 1.5's own repaint/extend inputs (the source as `src_latents`, a mask over the new
    section), so the model continues THIS recording in view of it; a plain longer generation would
    re-plan the whole song from scratch. The kept stretch is the original recording, spliced back in
    with a short crossfade into the new part.

    Needs the comfy_nodes/ace_extend add-on in ComfyUI (tools/install_comfy_nodes.py, then restart
    ComfyUI); check_status reports whether it is loaded. 1.5 tracks only.

    lyrics: the WHOLE song's lyrics, the kept part first as originally sung, then the new sections.
      Same rules as generate_track (section markers, song-length lines).
    duration: total length in seconds (max 240).
    keep_seconds: how much of the source to keep. Defaults to the whole source. Set it earlier (e.g.
      just before the old outro) so the extension carries on from the body of the song instead of
      after an ending.
    seed / tags: default to the source's, so the new part keeps its sound. Changing tags re-rolls it.
    """
    rec = tk.get(track_id)
    if rec is None:
        raise ValueError(f"No such track: {track_id}. Use list_tracks.")
    r = rec["recipe"]
    if str(r.get("variant", "1.5")) != "1.5":
        raise ValueError("extend_track needs a variant 1.5 source; ACE 1.0 has no repaint inputs.")
    comfy.ensure_comfy_running()          # it may be down; the add-on check below needs it up
    if not comfy.has_node("AceStep15ExtendSetup"):
        raise comfy.ComfyUIError(
            "The running ComfyUI lacks the ace_extend add-on. Run tools/install_comfy_nodes.py, "
            "restart ComfyUI, then retry.")
    src = rec["files"].get("flac") or rec["files"].get("mp3")
    source_len = float(r.get("duration", 0)) or None
    keep = float(keep_seconds) if keep_seconds is not None else (source_len or 0.0)
    params = dict(
        mode="extend", parent=track_id, keep_seconds=keep, blend_seconds=blend_seconds,
        tags=tags or r["tags"], lyrics=lyrics, duration=duration,
        seed=int(r.get("seed", 0)) if seed is None else int(seed),
        bpm=r.get("bpm", 120), language=r.get("language", "en"),
        keyscale=r.get("keyscale", "C major"), timesignature=str(r.get("timesignature", "4")),
        variant="1.5",
    )
    title = title or f"{rec['title']} (extended)"
    new_id = tk.new_track_id(rec["project"], title)
    graph = aw.build_extend_graph(
        source_audio=comfy.upload_audio(src), keep_seconds=keep, tags=params["tags"], lyrics=lyrics,
        duration=duration, seed=params["seed"], bpm=params["bpm"], language=params["language"],
        keyscale=params["keyscale"], timesignature=params["timesignature"],
        blend_seconds=blend_seconds, filename_prefix=f"audio/{new_id}")
    outs = comfy.submit_and_wait(graph)
    files = _fetch_outputs(outs, rec["project"], new_id)
    params["spliced_original"] = bool(rec["files"].get("flac")) and _splice_original(rec["files"]["flac"], files, keep)
    return tk.record(rec["project"], new_id, title, aw.recipe(**params), files)


@mcp.tool()
def list_tracks(project: str | None = None) -> dict:
    """Terse listing of generated tracks (id, title, duration, mp3 path).
    Call get_track for one track's full recipe."""
    return {"projects": tk.projects(), "tracks": tk.listing(project)}


@mcp.tool()
def get_track(track_id: str) -> dict:
    """One track's full record: every generation parameter, plus file paths."""
    rec = tk.get(track_id)
    if rec is None:
        raise ValueError(f"No such track: {track_id}. Use list_tracks.")
    return rec


@mcp.tool()
def approve_track(track_id: str, slug: str | None = None) -> dict:
    """Lock a take as the project's canon and publish it under a stable name.

    Copies it to `FINAL_<slug>.mp3` / `.flac` (plus its beat grid) at the project
    root, so downstream tools reference one obvious file instead of a timestamped
    track id. Marks every other take unapproved. `forget_track` then refuses to
    delete this one.
    """
    return tk.approve(track_id, slug)


@mcp.tool()
def forget_track(track_id: str) -> dict:
    """Delete a take's audio and its manifest entry. Refuses an approved one."""
    return {"forgotten": tk.forget(track_id), "track_id": track_id}


@mcp.tool()
def prune_library() -> dict:
    """Drop manifest entries whose audio no longer exists on disk.

    Run after deleting takes outside this server; a manifest pointing at missing
    files makes list_tracks lie. Reports exactly what it removed.
    """
    return tk.prune()


# Ratios a tempo detector confuses a tempo WITH. Autocorrelation peaks at every
# harmonic of the true period, so half-time, double-time and the 3-against-4
# subdivisions are all genuine peaks — picking between them is a guess, and the
# guess is sometimes wrong.
_HARMONICS = (2.0, 3.0, 1 / 2, 1 / 3, 3 / 2, 2 / 3, 4 / 3, 3 / 4)


def _reconcile_bpm(measured: float, requested: float | None,
                   tol: float = 0.03) -> tuple[float, str, str | None]:
    """Decide which tempo to build the grid from, and say why.

    This function exists because BOTH obvious rules have now failed in practice,
    in opposite directions:

      * "trust the requested bpm" — a track asked for 120 rendered at 117.45, and
        a 120 grid drifted 0.78 s by the 30 s mark, close to half a bar.
      * "always measure" — a track asked for 120 rendered AT 120, but the
        detector returned 161.50 (= 120 x 4/3, a real but weaker autocorrelation
        peak) and would have produced a grid that was simply wrong.

    So neither source is authoritative alone. The discriminator is the RATIO: a
    measurement close to a simple harmonic of the request is the detector
    picking the wrong peak, and the request wins. Anything else is the model not
    honoring the request, and the measurement wins.
    """
    if not requested or measured <= 0:
        return measured, "measured", None
    ratio = measured / requested
    if abs(ratio - 1.0) <= tol:
        return measured, "measured", None
    for h in _HARMONICS:
        if abs(ratio - h) <= tol * h:
            return float(requested), "requested", (
                f"Detector reported {measured:.2f} BPM, which is ~{h:.4g}x the "
                f"requested {requested}. That ratio is a harmonic, so this is the "
                f"detector picking the wrong autocorrelation peak rather than the "
                f"model changing tempo. Grid built from the REQUESTED {requested}."
            )
    drift = abs(60.0 / measured - 60.0 / requested)
    return measured, "measured", (
        f"Rendered tempo ({measured:.2f}) differs from the requested {requested} "
        f"and is not a harmonic of it, so the model did not honor the request. "
        f"Grid built from the MEASURED tempo; a {requested} grid would slip "
        f"~{drift:.4f}s per beat. Verify by ear."
    )


@mcp.tool()
def extract_beats(track_id: str | None = None, audio_path: str | None = None,
                  bpm: int | None = None) -> dict:
    """Beat grid + energy envelope, so video cuts land on downbeats.

    Pass a track_id (analyzes its mp3, attaches beats.json to the record) or an
    arbitrary audio_path. `bpm` is the EXPECTED tempo, not an override: detection
    still runs, and the two are reconciled (a measurement that is a harmonic of
    the expectation means the detector picked the wrong peak). For a generated
    track the recipe's bpm is used automatically. `bpm_basis` in the result says
    which source the grid was actually built from.

    Pure Python: no Node, no ffmpeg.
    """
    if not (track_id or audio_path):
        raise ValueError("Pass either track_id or audio_path.")
    rec = None
    if track_id:
        rec = tk.get(track_id)
        if rec is None:
            raise ValueError(f"No such track: {track_id}. Use list_tracks.")
        audio_path = rec["files"].get("mp3") or rec["files"].get("flac")
        out_path = os.path.join(tk.track_dir(rec["project"], track_id), "beats.json")
    else:
        out_path = os.path.splitext(audio_path)[0] + "_beats.json"
    if not os.path.isfile(audio_path):
        raise FileNotFoundError(f"Audio not found: {audio_path}")

    # Measure ALWAYS, then reconcile against what was asked for — see
    # _reconcile_bpm for why neither source can be trusted on its own.
    measured = beats.analyze(audio_path, known_bpm=None)
    requested = bpm if bpm is not None else (rec or {}).get("recipe", {}).get("bpm")
    grid_bpm, basis, note = _reconcile_bpm(measured["bpm"], requested)

    out = beats.write(audio_path, out_path, known_bpm=grid_bpm)
    if rec:
        tk.attach(track_id, "beats", out_path)

    result = {
        "beats_json": out_path,
        "bpm": out["bpm"],
        "bpm_basis": basis,          # which source the grid was built from
        "measured_bpm": measured["bpm"],
        "requested_bpm": requested,
        "beat_count": len(out["beats"]),
        "downbeat_count": len(out["downbeats"]),
        "onset_count": len(out["onsets"]),
    }
    if note:
        result["warning"] = note
    return result


@mcp.tool()
def check_status() -> dict:
    """Is the GPU path usable? Reports ComfyUI reachability, VRAM, and which
    ACE-Step model files each variant is missing. Call this first when a
    generation fails."""
    status: dict = {"comfy_url": comfy.COMFY_URL, "comfy_running": comfy.comfy_is_up()}
    if not status["comfy_running"]:
        status["hint"] = ("Start ComfyUI (it auto-launches on first generate) — "
                          f"{comfy.COMFY_DIR}\\{comfy.COMFY_LAUNCH}")
        return status

    stats = comfy.system_stats()
    dev = (stats.get("devices") or [{}])[0]
    status["device"] = dev.get("name")
    status["vram_total_gb"] = round(dev.get("vram_total", 0) / 1e9, 2)
    status["comfyui_version"] = stats.get("system", {}).get("comfyui_version")

    present = {f: set(comfy.list_models(f))
               for f in ("diffusion_models", "text_encoders", "vae", "checkpoints")}
    v15, v10 = aw.VARIANTS["1.5"], aw.VARIANTS["1.0"]
    missing_15 = [n for n, f in ((v15["unet"], "diffusion_models"),
                                 (v15["clip1"], "text_encoders"),
                                 (v15["clip2"], "text_encoders"),
                                 (v15["vae"], "vae")) if n not in present[f]]
    status["variants"] = {
        "1.5": {"ready": not missing_15, "missing": missing_15},
        "1.0": {"ready": v10["checkpoint"] in present["checkpoints"],
                "missing": [] if v10["checkpoint"] in present["checkpoints"]
                           else [v10["checkpoint"]]},
    }
    status["extend_addon_loaded"] = comfy.has_node("AceStep15ExtendSetup")
    if not status["extend_addon_loaded"]:
        status["extend_hint"] = ("extend_track needs the ace_extend add-on: run "
                                 "tools/install_comfy_nodes.py (installed from PyPI: the "
                                 "music-generation-install-nodes command), then restart ComfyUI.")
    if missing_15:
        status["hint"] = ("Missing model files. NOTE: ComfyUI caches some folder "
                          "listings at startup — if you just downloaded these, "
                          "restart ComfyUI before trusting this list.")
    status["output_root"] = tk.OUTPUT_ROOT
    return status


def main() -> None:
    """Entry point for the installed `music-generation-mcp` command."""
    mcp.run()


if __name__ == "__main__":
    main()
