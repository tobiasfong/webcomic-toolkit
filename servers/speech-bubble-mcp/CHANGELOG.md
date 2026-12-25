# Changelog — speech-bubble-mcp

## Unreleased

### Added

- **An off-screen bubble** (`"kind": "offscreen"`): a hexagon, for a voice whose speaker is out of the picture
  or on the other end of a phone. In an episode script, a speaker labeled `(off-screen)` gets one. Its tail is
  optional.

- **A picture joined from one clip per speaker** (`lettering.json` `"parts": {"<no>": [seconds, ...]}`, where
  each next clip begins). Each speaker's bubble comes in as they start talking, even while the line before is
  still being read; the shot is held at its end until both are read.
- An italic line that Word split into runs (`_The boss_ _is here_`) is one thought again; the space between
  the runs used to be lost.
- **Italics in a bubble.** Text the script sets between `_underscores_` (a book title) is drawn in the
  lettering font's italic sibling (Comic Sans Bold Italic for Comic Sans Bold), and the underscores are no
  longer printed. Each word of the span is marked on its own, so wrapping can never split a pair.
- **A bubble at an exact time** (`"start_exact"`, seconds into the shot). It comes in then even while the
  bubble before it is still being read: a second speaker who talks before the first line could be read
  through, such as a two-clip picture whose second clip is the other speaker. The shot lasts until every
  bubble has been read. `build_lettering_layout` keeps it on a rebuild, as it keeps `start`.

- **Whole-episode lettering as tools** (`episode_letter.py`): `build_plain_shots`
  (each approved animation as a plain 1920x1080, 24 fps video, every WebP frame
  held for its own duration so trims and speed changes play as approved),
  `episode_tail_sheets` (gridded hold-frame sheets labeled with the speakers, to
  read the tails off), `build_lettering_layout` (the layout page's file, the
  author's placements kept on a rebuild) and `letter_episode` (every shot
  lettered as placed, then joined). They were per-episode scripts; a new
  episode now needs only its files: `tails.json` and `lettering.json` beside
  the episode.
- **The double-layered balloon**: one line said by two characters at once. A
  bubble with `"double": {"tail": [x, y]}` gets a second outline behind and
  offset from it, empty, with its own tail to the second speaker. It is one
  sprite, so the layout page drags it as one balloon.
- **An "after" clip** (`lettering.json` `"after": {"<no>": "<webp>"}`): a clip
  played straight after a picture's lettered shot, unlettered. For a picture
  made of two clips whose line belongs to the first: the picture's FINAL is
  the first clip, so its bubbles sit on that clip's last frame, and the second
  clip follows. `build_plain_shots` builds its plain video beside the shot's.

### Fixed

- **A speaker label longer than 60 characters was read as dialogue.** A label
  that carries a description of an unnamed speaker ("Classmate 6 (the one with
  the ponytail ...)") ran past the parser's 60-character limit, so the whole
  line, label included, went into the bubble and the picture had no speaker.
  The limit is now 160.

- **Lettering hung on its first shot when run as a tool.** Every ffmpeg the
  server started without its own input inherited the server's stdin, which is
  the MCP message pipe; the frame decoder sat waiting on it and the server
  waited on the decoder, both idle, with no file ever written. Every ffmpeg and
  ffprobe call now gets `stdin=DEVNULL`, and ffmpeg also gets `-nostdin`. After
  the fix a whole 48-shot episode lettered and joined in about a minute.
- **The layout page now shows exactly what the video will.** It lettered its
  preview on a half-size frame, and lettering does not scale exactly (type
  sizes round, the padding stays fixed), so a first line the page showed 10 px
  inside the top edge was drawn 27 px above it in the video and lost. The
  preview is now lettered at the 1920x1080 encode size and only then shrunk
  for the page.

### Changed

- **An episode series' lettering follows its sorted folder.** In a project
  whose animation output has a `takes/` folder, an episode's plain and lettered
  shot videos go in `<project>/<episode>/plain/` and `.../lettered/`, beside
  its FINALs, and the finished episode video and its timeline go in
  `<project>/videos/` (`store.episode_home`, `Episode.home` / `.videos`). The
  anime-production server publishes FINALs by the same rule.
- **The layout page's `/state` reports the file it is serving** (`path`), as
  the character server's review page already does. Webcomic Studio uses it to
  find a page already open on an episode's layout rather than starting a
  second one.

## v0.2.0 — 2026-11-29

Lettering a whole episode: 87 shots, 127 bubbles.

### Packaging

- **On PyPI as `speech-bubble-mcp`**, and listed in the MCP Registry as
  `io.github.tobiasfong/speech-bubble`. `uvx speech-bubble-mcp` runs it with
  nothing to clone; `speech-bubble-layout` opens the layout page. Installed
  this way it keeps state and output in `~/speech-bubble-mcp/`; a clone keeps
  writing where it always has. Released by tag through
  `.github/workflows/publish-speech-bubble.yml`.

### Added

- **The layout page** (`layout_server.py`, `layout_page.html`). Every shot on
  one local page, on the frame its bubbles are held on, lettered by the
  encode's own code. Drag to move, drag the right-edge bar to resize (the text
  re-wraps), drag the dot to aim the tail; each drop re-renders and saves. Made
  because the first preview put a bubble over a speaker's face: auto-placement
  looks for calm art, and a face can be calm art. One shot renders in about
  0.35 s at preview size.
- **Flash thought balloons.** `set_project_style(thought_style="flash")` draws a
  thought as the manga inner-monologue balloon: a white body with no outline,
  ringed with thin tapered lines of uneven length radiating outward, and no
  tail. The cloud with a trail of dots stays the default.

### Changed

- **One bubble can mix scripts.** An English bubble carrying a Japanese phrase
  ("Good job! お疲れ様です。") drew the kana as empty boxes, because the English
  lettering font has none. Bubbles in non-CJK languages now fall back per
  character: kana, kanji and CJK punctuation are measured and drawn in the
  CJK font, the rest in the bubble's own. Lines with no CJK in them measure
  exactly as before (a test caught the first version making every bubble a
  little taller, by measuring the line-height probe's 国 with the CJK font).
- **Faster reading time.** A bubble is up for its characters at 24 a second
  (English) or 7 a second (CJK), never under 1.2 s, with no upper clamp, so a
  long caption gets its full time. Shots lead in 0.4 s (was 0.5), end 0.6 s
  after the last bubble (was 0.8), and bubbles fade in over 0.3 s (was 0.45).
  The old rule, 3 English words a second plus a 0.9 s beat, made a
  127-bubble episode 10:41, and the author found it slow. The new one makes it
  7:00.

### Learned

- **A held last frame shows what motion hides.** Lettering holds each shot's
  last frame for the rest of its reading time, often several seconds. On one
  episode, thirteen shots' final frames from the video model were torn (faces and
  hands smeared) and none had been noticed in motion. The author found them on
  the layout page, a shot at a time as stills, faster than in the video or on
  a frame sheet. A pixel-difference check could not tell a tear from ordinary
  movement.
- **Running `letter_video` as a script is fast; one call through the MCP
  connection stalled for 23 minutes** on a preview the same function renders
  in 2.5 s directly. For a batch, import `server` and call it in Python.

## v0.1.0 — 2026-11-27

First build. Letters stills and video shots; no GPU, no network.

### What it does

- **Five bubble kinds**, all drawn in code: `speech` (ellipse, curved tapering
  tail), `thought` (cloud, trail of shrinking circles), `caption` (box for
  narration), `shout` (spiky burst, straight tail, type 15% larger), `whisper`
  (dashed outline). Every shape is a union of primitives drawn twice -- grown
  by the stroke in the outline color, then at size in the fill -- so the tail
  and the body share one seamless outline. Drawn at 3x and downsampled.
- **The bubble follows the text.** One type size per project (a fraction of
  the frame's short side, 0.034 by default: 37 px at 1080p). Line breaks try
  every line count and keep the one whose smallest enclosing ellipse is
  smallest, aimed at 1.7 wide with a small charge per line. On sample lines
  that gives "Is that / really him?" and "Wait. You think / I came here / for
  the money?" rather than one word per line.
- **Vertical Japanese** (tategaki): right-to-left columns, brackets, dashes
  and ー turned 90 degrees, 、。 in the upper right of their cell, small kana
  nudged. When the author breaks the columns himself they are kept whole: the
  first test split 吹き出し across two columns.
- **Kinsoku** for CJK line breaks: closing punctuation and small kana never
  start a line, opening brackets never end one.
- **Auto-placement** when a bubble has no position: a grid search on a map of
  local detail (calm art first), near and above the speaker, off the
  speaker, in reading order, and with no tail or thought trail crossing
  another bubble. The trail rule came from the first demo, where a thought's
  circles ran across the speech bubble beside it.
- **Video**: bubbles fade, slide or pop in one after another, each after the
  one before has had its reading time (about 3 English words or 7 CJK
  characters a second, plus a beat, clamped to 1.5-6 s), and stay until the
  shot ends. When the lines need longer than the motion, the last frame is
  held. A still image works as a source too. Encoding a 14.7 s 1080p shot
  took 17-19 s.
- **The preview is the encode.** `compose()` builds the frame at time t for
  both, so an approved preview is the render.
- **Specs are saved** (`state/lettering/<project>/<name>.json`), so a page is
  re-lettered in another language by name, with each language's own geometry.

### Why the video path composites in Python

The first version drew the animation with ffmpeg's `overlay` and `fade`
filters. The ffmpeg this toolkit runs on is a reduced build: 50 filters, none
of `overlay`, `fade`, `pad`, `tpad` or the test-pattern sources. So ffmpeg now
only decodes (raw RGB out over `image2pipe`) and encodes (PNG in over
`image2pipe`, the route anime-production's assembly already uses), and works
with any build.

### Not decided yet -- starting values only

No font, outline weight, tail style or reading speed has been chosen by the
author. The English default is Comic Sans Bold only because it ships with
Windows; no lettering font is licensed on record. Fonts are a per-project
setting.

### Setup note

On build day PyPI was unreachable from this machine (pip and curl both got
empty replies), so the venv was seeded from anime-production's, which runs
the same Python 3.12.10 and already holds every package this server needs.
`pip install -r requirements.txt` replaces it whenever PyPI is reachable.
