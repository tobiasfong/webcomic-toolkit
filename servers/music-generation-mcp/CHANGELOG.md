# Changelog — music-generation-mcp

## Unreleased

### `restyle_track`: re-orchestrate a recording, keeping its notes and rhythm

Audio-to-audio. The source, VAE-encoded, becomes the sampler's starting latent and `denoise` < 1 decides
how much of it survives; the audio-code LLM is off. Built for cues that must sound like a known piece, which
text prompts cannot reach: five text takes each came back as a new piece, while a rough piano sketch in the
reference's rhythm, restyled at denoise 0.45, worked first time. At 0.65 the rhythm was gone (envelope
correlation with the sketch 0.12, against 0.79 at 0.45).

- `ace_workflow.build_restyle_graph()` wraps `build_graph()`, so every existing check still applies, and
  swaps the empty latent for `LoadAudio` -> `VAEEncodeAudio`. It refuses denoise outside (0, 1), the 1.0
  variant, and a timbre reference alongside the source.
- `seconds` defaults to the source's own length and refuses a mismatch: the encoder conditions on it while
  the latent's length now comes from the file, the same coupling `build_graph` guards for a text graph.
- The recipe stores the source path and denoise, and `generate_variations` re-runs a restyle as a restyle.
  Before this it would have rebuilt the recipe as a plain text graph and dropped the source silently.

Live check 2026-12-05: the tool rerun on the prototype's sketch, seed and settings matched the prototype's
take at waveform correlation 1.0000 (largest sample difference 0.0064), 35.000 s each, in 42 s with
ComfyUI auto-started.

## v0.4.0 — 2026-10-25

### Packaging

- **On PyPI as `music-generation-mcp`**, and listed in the MCP Registry as
  `io.github.tobiasfong/music-generation`. `uvx music-generation-mcp` runs it
  with nothing to clone; ComfyUI and the ACE-Step files are still yours to
  install, and `music-generation-install-nodes` copies the extend add-on into
  ComfyUI. Installed this way it keeps the track library in
  `~/music-generation-mcp/output`; a clone keeps writing where it always has.
  Released by tag through `.github/workflows/publish-music-generation.yml`.

### `extend_track`: lengthen a song without re-composing it

ACE-Step 1.5's repaint inputs (`src_latents`, `chunk_masks`) wired up through a ComfyUI add-on
(`comfy_nodes/ace_extend`, installed by `tools/install_comfy_nodes.py`), because ComfyUI's port sets them to
fixed values. The new section is written with the source in view; the kept stretch is the original recording,
spliced back in. `check_status` reports whether the add-on is loaded. Live check on a 110 s turbo track
extended to 130 s: kept stretch 1.0 correlation with the source after splicing (0.979 through the VAE alone),
new stretch at 1.25x the kept stretch's level.

## v0.3.1 — 2026-08-10

### `extract_beats` no longer trusts either tempo source alone

Both obvious rules have now failed in production, in opposite directions:

| case | measured | requested | which was right |
|---|---|---|---|
| model ignored the request | 117.45 | 120 | **measured** — a 120 grid drifts 0.78 s by 30 s |
| detector picked a harmonic | 161.50 | 120 | **requested** — 161.5 is 120 x 4/3 |

The second one was caught one command before it shipped: a 31 s track measured
161.50 BPM, but envelope autocorrelation put the strongest peak at exactly
120.00 — the requested value. Autocorrelation peaks at *every* harmonic of the
true period, so half-time, double-time and 3-against-4 are all real peaks and
choosing among them is a guess.

`_reconcile_bpm` now decides by RATIO: ~1 means agreement; a simple harmonic
(2, 3, 1/2, 1/3, 3/2, 2/3, 4/3, 3/4) means the detector picked the wrong peak
and the request wins; anything else means the model did not honor the request
and the measurement wins. The result gains `bpm_basis` naming the source used.

`bpm` is consequently no longer an override — detection always runs and the two
are reconciled. This is a behavior change for callers that passed `bpm` to
force a grid.

⚠ Knock-on: the "half-time feel" finding in CLAUDE.md (four of six seeds
measuring 73.8-76 against a requested 150) matches this pattern exactly — 73.8
is half of 152. It is probably a detection artifact rather than a rendering.
Not re-verified; those tracks were deleted. Flagged in place, not deleted.

### Docs

`requirements.txt` and the README still told a fresh installer that
`extract_beats` needs Node and an ffmpeg binary, and documented a
`WEBCOMIC_MUSIC_FFMPEG` variable that no code reads — stale since the
pure-Python port. Both corrected; the env var is gone.

## v0.1.0 — 2026-08-06

First cut. Implements `ARCHITECTURE.md` §7a, which had been sitting as
"planned, not built" with three questions marked *undecided — resolve before
building*. All three are now resolved:

### §7a's open questions, answered

**"Model. ACE-Step is the obvious candidate."** Confirmed, and better than
expected: ComfyUI has shipped ACE-Step natively since ~0.25, so **no custom
nodes are needed at all**. `comfy_extras/nodes_ace.py` provides both
generations. This is a materially easier install than the LTX video path, which
needed city96's third-party GGUF loaders.

**"Whether 6 GB is enough. Untested. Assume quantization will be needed, as
with LTX-2.3 and FLUX Kontext."** No quantization is available or needed —
Comfy-Org publishes bf16 split files and ComfyUI streams weights. **Verified
later the same day: yes, comfortably** — ~5.9 GB peak for a 120 s track, no
OOM, and faster than real time. `--lowvram` turned out to make no measurable
difference. See "Verified live" below.

**"Language. Vocal quality in Japanese specifically must be auditioned."**
It drove the variant choice: **1.5 is the default because it has an explicit
`language` input including `ja`**; 1.0 has no way to declare a language and
infers it from the lyric script. **Auditioned the same day** across six rounds
of author feedback — see v0.2.0.

### Built

- `ace_workflow.py` — graph construction for both variants behind one
  `variant=` switch, the same shape `ltx_run.py` uses. Ships a fallback path,
  not a rewrite, if 1.5 disappoints.
- `comfy.py` — ComfyUI plumbing. A near-copy of `character-panel-mcp`'s, kept
  duplicated so this folder stays independently installable. Diverges where
  audio does: outputs arrive as an `audio` list rather than `images`, one graph
  emits several files, and the default timeout is 1800 s rather than 300 —
  sampling two minutes of audio on a small card is nothing like an image.
- `tracks.py` — per-project track library. Namespaced from day one; the
  background server had to retrofit that at v1.2.0 and §8b.1 says explicitly not
  to repeat it. Track ids carry a timestamp so auditioning cannot silently
  overwrite a good take with a worse one.
- `server.py` — six tools: `generate_track`, `generate_variations`,
  `list_tracks`, `get_track`, `extract_beats`, `check_status`.
- `tools/ace_run.py` — standalone CLI driver for sweeping settings without MCP
  in the way, mirroring `ltx_run.py`.
- `tools/extract-beats.mjs` — duplicated from the anime-production skill at the
  author's direction, so both pipelines own a copy. Analysis code identical; the
  one divergence is a `--ffmpeg` flag, since the skill's copy resolves ffmpeg
  inside Remotion's bundled compositor package and this server has no Remotion.
- `test_graph.py` — 28 offline checks, no GPU required. All pass.

### Decisions worth keeping

- **1.5 is the bigger download, not the smaller one** — 10.0 GB against 1.0's
  7.7 GB. It needs *two* text encoders: `comfy/text_encoders/ace15.py` always
  builds a qwen3_06b for the base/lyrics embedding, and the larger Qwen is a
  separate autoregressive audio-code LLM. So it is `DualCLIPLoader(type="ace")`,
  never `CLIPLoader` — a single-file load silently lands on 1.0's T5 path
  instead (`comfy/sd.py:1527` vs `:1692`). Chosen anyway, for `language`/`bpm`.
- **`memory_usage_factor` 4.7 vs 0.5 is not an OOM signal.** The factors
  multiply different latent shapes. For 120 seconds: 1.0 is `[1,8,16,1292]` →
  ~207 MB attention working set, 1.5 is `[1,64,3000]` → ~282 MB. Comparable.
- **`duration` and `seconds` must agree.** `TextEncodeAceStepAudio1.5` takes a
  `duration` used for conditioning while `EmptyAceStep1.5LatentAudio` takes a
  `seconds` that sets the real latent length. Nothing checks that they match, and
  a mismatch conditions the model for one length while sampling another. Both are
  derived from one argument, and `test_graph.py` asserts it.
- **The negative conditioning must not re-run the audio-code LLM.**
  `generate_audio_codes` defaults to True; leaving it on for the negative pays
  for a second autoregressive pass that is then discarded — and at cfg 1.0 the
  negative is not even used. Forced off.
- **FLAC and MP3 come out of one sampling pass.** The extra encode is free next
  to sampling, and the pipeline wants both: lossless to keep, mp3 for Remotion.

### Verified live, same day

Four real generations ran end to end, through both the CLI driver and the MCP
`generate_track` path:

| run | duration | wall time | peak VRAM |
|---|---|---|---|
| lo-fi instrumental smoke test | 20 s | 21 s | ~5.65 GB |
| the theme song, male vocal, ja | 120 s | 105 s | — |
| the theme song, female vocal, ja | 120 s | 93 s | — |
| A/B re-run, male, `--lowvram` | 120 s | 87 s | 5972 MiB |
| A/B re-run, male, plain launcher | 120 s | 91 s | 5904 MiB |

- **6 GB is enough.** No OOM at any point, no quantization available or needed.
- **It runs faster than real time**, which inverts §7a's assumption that
  auditioning would be costly. `generate_variations` at n=5 is ~9 minutes.
- **`--lowvram` is not needed.** 87 s/5972 MiB with it vs 91 s/5904 MiB without,
  same graph and seed — inside run-to-run noise, and neither OOMs. Use the plain
  `run_nvidia_gpu.bat`, which is what `comfy.py` already defaults to. The flag was
  inherited from an already-running ComfyUI process and assumed deliberate; it
  was not.
- **Output is structurally sound**: exactly 120.00 s at 48 kHz stereo 16-bit,
  confirming the `duration`/`seconds` coupling holds live. Compression ratios of
  27% (sparse lo-fi) and ~60% (full band with vocals) sit where real music sits —
  a silence/noise sanity check, not a quality judgement.
- `tools/inspect_audio.py` added for that check: parses FLAC STREAMINFO, needs no
  ffmpeg.

### Fixed during the build

- **`mcp` pinned to `<2`.** mcp 2.0.0 removed `mcp.server.fastmcp`, which every
  Python server in this repo imports; the unbounded `mcp>=1.2.0` here resolved
  straight to it and died at import. The same latent break existed in all three
  sibling servers' requirements (their venvs predate 2.0, so only fresh installs
  were affected) — bounded in all four at the author's direction and verified:
  bounded resolves to 1.29.0, unbounded to 2.0.0.

### Open at v0.1.0 — see v0.2.0 below for what has since been resolved

- Sampling defaults (`steps=12`, `cfg=1.0`, `euler`/`simple`) were never swept.
  Still true.
- Whether the Japanese vocals are any good — **resolved by audition**: six
  rounds of author feedback converged on a settled recipe. See v0.2.0.
- `ReferenceTimbreAudio` wired but never run. Still true.

### v0.2.0 — same session

- **`extract_beats` ported to pure Python and RUN.** `tools/beats.py` reimplements
  the skill's `extract-beats.mjs` on the `numpy`/`soundfile` path, dropping both
  Node and ffmpeg — the author declined to install ffmpeg, and `soundfile`
  bundles libsndfile so nothing new was needed. Same output schema, so it stays
  a Remotion drop-in. The `.mjs` duplicate added earlier this session is removed
  here; the skill keeps its own copy, which finds ffmpeg inside Remotion.
  Verified on the winning track: 268 beats, 67 downbeats, bar 1.600 s — and
  **67 bars is exactly the budget predicted for a 107 s track**, an independent
  confirmation of the density arithmetic in CLAUDE.md.
- When a track was generated here, `extract_beats` now takes bpm from the recipe
  instead of detecting it. Tempo was an input; detection can only be worse.
- `tools/analyze_reference.py` added: measures bpm and key of any mp3/flac/wav so
  those parameters come from measurement, not guesswork. Validated against known
  inputs (152.0 measured vs 150 requested). It cannot separate relative
  major/minor pairs — nothing chroma-based can — and says so when it sees one.
  That limitation is itself what proved requesting `B minor` returns D major's
  pitch collection.
- **`generate_variations` run live**: 5 takes in 380 s. Combined with the
  original, a 6-seed sweep at one config showed 4 half-time / 2 full-tempo,
  the only distribution-backed claim in this work.
- **Near-miss fixed before the first push:** `.gitignore` had `!output/tracks.json`
  to preserve the library manifest — but recipes embed lyrics, and this repo is
  public, so that would have published the author's unreleased song text. `output/`
  is now ignored wholesale and the reason is recorded in the file. A real lyric
  line used as a test fixture in `test_validate_live.py` was replaced too.

- **`approve_track` / `forget_track` added.** Track ids carry a timestamp so
  auditioning cannot clobber a good take, which makes them a bad handle for
  downstream tools. `approve_track` publishes the winner as
  `FINAL_<slug>.{mp3,flac}` + `_beats.json` at the project root — the same
  `FINAL_` convention the panel pipeline uses, so the repo's "never delete an
  approved FINAL_" rule covers it automatically. `forget_track` enforces that in
  code too, refusing an approved take; the guard was tested before being relied
  on, which matters because 22 tracks were script-deleted in this same session.
- **The theme song is settled**: seed 9242, published as
  `FINAL_theme.*`. 107 s, 150 BPM, B minor, 4/4, `ja`, sectioned lyrics
  with a blank line between every sung line. Beat grid: bar 1.600 s, 67
  downbeats, offset 0.355 s.

### Open — still not verified

- **Sampling defaults are starting points, not swept settings.** `steps=12`,
  `cfg=1.0`, `euler`/`simple` produce usable audio, but nothing has been compared
  against them. The LTX experience says defaults are often the trap
  (`strength=1.0` froze every clip for six experiments). Sweep with
  `tools/ace_run.py`.
- `ReferenceTimbreAudio` is marked `is_experimental=True` in ComfyUI. Wired and
  unit-tested; never run. It is the next lever if a vocal is close but wrong —
  vocal register turned out not to be controllable by tag wording.
