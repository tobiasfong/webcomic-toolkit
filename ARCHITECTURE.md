# Webcomic Studio — Architecture & Build Plan

> **Rendering since 2026-10-17: FLUX 3 Image Klein only.** The SD1.5, SDXL and
> FLUX.1 machinery this plan describes (consistency tiers, IP-Adapter, LoRAs,
> ControlNet, Kontext, the 3D mannequin) is retired in both image servers. Read
> it as history; each server's CHANGELOG records what replaced each part.
>
> **Status:** Mixed. The core visual pipeline (`webcomic-background-mcp`,
> `character-panel-mcp`, all 3 consistency tiers, Concept Genesis, the 3D
> mannequin, FLUX/Stage 5) is built and shipping — see each server's own
> CHANGELOG.md for what actually landed vs. what's described here as a plan.
> Translation/publication/orchestration pieces below are still in varying
> states of planned-vs-built; check each section rather than assuming.
> Originally lived at `Documents/webcomic-studio-plan/`, outside the repo;
> moved into `webcomic-toolkit/ARCHITECTURE.md` (2026-07-26) since every
> server's CHANGELOG/docstrings already reference it by relative section
> number as if it were a tracked, shared doc.
> **Author of this plan:** Claude (Fable 5), with Tobias Fong (Tanaka Tomoyuki), July 2026.
> **Intended reader:** the AI agent that will build this, plus future-Tobias.
> **Working name:** "Webcomic Studio" — rename freely.
>
> **The Studio sections were revised 2026-11-29** (§1's table, §2 except §2.5,
> §3–§6, §8 and §9–§12) against the servers as they are actually built. The
> July plan was written when two servers existed; seven do now, they install
> from one Python package, and three of them already serve a local page of
> their own. **Nothing of the Studio itself is built yet.** Section numbers are
> unchanged, because server code and READMEs cite them.

---

## 1. What this is

A **single local interface** that unifies Tobias's webcomic/animation ecosystem:

| Piece | Kind | Status | Repo |
|---|---|---|---|
| Webcomic Background Generator (World Builder, city districts, prop scenes, plate grading) | MCP server (GPU, ComfyUI) | ✅ Shipped, v3.1.0 (Klein only since v3.0.0) | `tobiasfong/webcomic-toolkit` (`servers/webcomic-background-mcp`) |
| Anime Production Skill (Remotion teaser/MV renderer) | Agent skill (markdown + engine) | ✅ Shipped | `tobiasfong/webcomic-toolkit` (`servers/anime-production-skill`) |
| Anime Production server (LTX image-to-video, frame surgery, VFX overlays, clip assembly) | MCP server (GPU, ComfyUI) | ✅ Shipped, v3.6.0 | `tobiasfong/webcomic-toolkit` (`servers/anime-production-mcp`) |
| Novel Translation server (EN⇄JP novel translation, glossary, register bible) | MCP server (CPU) | ✅ Shipped (§8a) | `tobiasfong/webcomic-toolkit` (`servers/novel-translation-mcp`) |
| Visual Novel server (scene database, branch-graph validation parsed from the scripts, sprite manifest) | MCP server (CPU) | ✅ Shipped | `tobiasfong/webcomic-toolkit` (`servers/visual-novel-mcp`) |
| Speech Bubble/lettering server (stills + animated bubbles over video, vertical JP, per-language specs, a drag-and-drop layout page; translation stays with the harness) | MCP server (CPU) | ✅ Shipped, v0.2.0 (built 2026-11-27) | `tobiasfong/webcomic-toolkit` (`servers/speech-bubble-mcp`) |
| Publication server (EPUB/CBZ/PDF/webtoon-strip export) | MCP server (CPU) | 🔜 Planned here (§7) | — |
| Character & Panel server (character bible, characters held on-model from references, poses, expressions, turnaround sheets, scenes, still repairs, and the episode review page) | MCP server (GPU, ComfyUI) | ✅ Shipped, v2.3.0 (Klein only since v2.0.0; §8b is its SD and FLUX.1 history) | `tobiasfong/webcomic-toolkit` (`servers/character-panel-mcp`) |
| Prose → Storyboard adaptation (bridges novel-translation-mcp chapters to panel generation) | Agent skill or new server | 🔜 Planned, not built (§8a.1) | — |
| Music generation server (BGM / theme songs for teasers & MVs, local) | MCP server (GPU, ComfyUI) | ✅ Shipped, v0.4.0 (§7a) | `tobiasfong/webcomic-toolkit` (`servers/music-generation-mcp`) |
| The bundle (`pip install webcomic-toolkit`: all seven servers, plus a command that registers them with a client) | Python package | ✅ Shipped, v0.1.0 | `tobiasfong/webcomic-toolkit` (`bundle`) |
| Orchestration skill ("make a promo short" etc.) | Agent skill | 🔜 Planned (§8) | — |
| **The Studio itself** (this document's subject) | Local web app | 🔜 Planned, not started (§9) | — |

**Background Generator — next step, 3D props via OBJ import (not yet built):** v1.8.0
shipped `generate_prop_scene` with exactly one parametric mesh (a bicycle), hand-coded the
same way `citygen.py` hand-codes buildings — geometry in 3D, rendered headless to a Canny
sketch, SD only paints over it, never invents it. That fixes diffusion's repeated-object-geometry
failure (fused wheels, cloned "bicycle trains") the same way Metropolis mode fixed it for
skylines. Hand-coding geometry primitive-by-primitive doesn't scale to something as complex
as a mecha or kaiju, though — the next step is an **OBJ import path**: generate an original
mesh externally, then feed that OBJ into the same rasterizer → sketch → paint pipeline
instead of a procedurally-built mesh. Same consistency win, IP-safe (the mesh is
original/AI-generated, not traced from a copyrighted design), and far less work than writing
mecha geometry by hand. This unlocks consistent mecha/kaiju props for Starry Knight, which
was the original motivating case.

**Mesh source: default to TripoSR, not Meshy — this project stays free-to-run.** Meshy
(meshy.ai) is a paid cloud service, same category as Suno/Kling — every other piece of this
stack (background gen, parallax, panel/character gen) runs entirely local on the user's own
GPU with no recurring cost, and this repo is public/free for anyone to clone. Adding a
paid-API dependency for props would break that promise for every downstream user, not just
Tobias. **TripoSR** (Stability AI/Tripo, open-source image-to-3D) is the default path instead
— installed the same way Depth-Anything V2 was for the parallax tool: a downloaded model run
locally via ComfyUI or a standalone script, zero per-call cost. Expect TripoSR mesh quality to
be rougher than Meshy's (may need cleanup before it's rasterizer-ready — retopology, hole
filling); budget time to validate that in the build session rather than assuming parity.
Meshy stays noted only as a manual fallback path (paste in an OBJ you generated yourself) if
TripoSR's output turns out unusable — never the wired-in default, and never something the
server calls automatically on the user's behalf. Not started — flagging here so it doesn't
get lost before the next background-generator build session.

The interface is a **client layer on top of these tools**. It is explicitly **NOT a merge**:
every MCP server remains separate, focused, and independently installable. One broken
dependency must never take down the suite. (This principle is settled — do not revisit it.)

### What it is NOT
- Not a hosted web service. Everything runs on the user's machine (their GPU, their files, their harness subscription).
- Not a replacement chat client. Complex/novel work still belongs in the harness's own UI; this interface covers the visual 80%.
- Not a new AI. It has **zero AI of its own** — all intelligence comes from the user's connected harness.

---

## 2. The core architectural decisions (build to these)

> Revised 2026-11-29. What changed from the July plan, and why, is marked in
> each subsection. §2.5 is untouched.

### 2.1 Delivery: localhost web app
A small local server plus a browser page, bound to `127.0.0.1` ONLY — never
`0.0.0.0`. One project is open at a time, and every server's work for that
project is reachable from the one page.

**Changed: it launches from the bundle, not from `npx`.** The seven servers
already install with `pip install webcomic-toolkit`, and that package already
has a command (`webcomic-toolkit list | setup | json`). The Studio becomes one
more subcommand:

```bash
webcomic-toolkit studio
```

Why not the alternatives:
- **Hosted browser app:** impossible — needs the user's local GPU, ComfyUI, files and harness.
- **Electron:** heavyweight (~200 MB), slower to iterate. Not needed.
- **Tauri desktop app:** was "the right eventual packaging" in July. With a
  Python back end (§4) it means shipping a Python runtime inside the app, which
  is real packaging work for little gain. Reassess only if somebody asks for a
  double-click installer.
- Precedent users already understand: **ComfyUI itself is a localhost web app.**

**Precedent inside this repo, which the July plan did not have.** Three local
pages already exist and are used daily. The Studio grows out of them; it does
not replace them (§2.4):

| page | server | what it does |
|---|---|---|
| episode review page (`tools/review_server.py`, port 8765) | character-panel | every still of an episode on one page: approve, reroll, note, "needs a fix"; its own one-at-a-time render worker |
| bubble layout page (`layout_server.py`, port 8766) | speech-bubble | drag, resize and re-aim each bubble on the frame it is held on; every drop re-renders and saves |
| web build preview (`tools/serve_web.py`, port 8124) | visual-novel | serves the game's browser build; detached, with a pid file, `--status` and `--stop` |

What they already prove, and what the Studio inherits from them: a page served
by plain Python on 127.0.0.1, started detached and windowless so it outlives
the process that launched it and never puts a console over the author's work;
images served from the project's own folder and nowhere else; state saved on
every action.

### 2.2 Harness integration: one protocol first, a per-harness adapter only as a fallback
The interface drives the user's **existing, subscribed harness** as a
background subprocess. It never talks to a model API directly: no API keys
stored, no per-token billing, the user's own subscription pays.

**Changed: the July plan specified a hand-written adapter per harness, Claude
Code first and the rest "later". A shared protocol now covers them all.** The
Agent Client Protocol (ACP, agentclientprotocol.com) is JSON-RPC over stdio
between a client (the Studio) and a coding agent run as a subprocess. Checked
against its documentation on 2026-11-29, it defines every message the chat
panel needs:

| the Studio needs | ACP message |
|---|---|
| start a conversation in a project folder, with the toolkit's servers attached | `session/new` (takes `cwd` and `mcpServers`) |
| send what the user typed | `session/prompt` |
| stream the reply and each tool call into the page | `session/update` |
| ask the user before a tool runs | `session/request_permission` (allow once, allow always, reject once, reject always) |
| reopen yesterday's conversation | `session/load`, where the agent advertises `loadSession` |

Who speaks it, as documented on that date:

| harness | how it starts in ACP mode |
|---|---|
| Claude Code | an adapter, `@agentclientprotocol/claude-agent-acp` (wraps the Claude Agent SDK) |
| Codex | an adapter, `@agentclientprotocol/codex-acp` |
| Gemini CLI | built in: `gemini --acp` |
| Antigravity | built in: `agy acp` |
| others | Cursor, GitHub Copilot, Goose, Kimi, Qwen Code, OpenCode and more are listed |

There is an official Python client library (`agent-client-protocol`), which
suits §4.

So the order is:

1. **Build the chat connector as an ACP client.** One connector, every
   harness on that list, and the permission pop-up comes with the protocol
   instead of being invented per harness.
2. **Keep the `HarnessAdapter` interface (§5.3) as the fallback** for a
   harness whose ACP route turns out unusable. Each of the four has a
   documented non-interactive mode with streamed JSON and a resume flag
   (`claude -p`, `codex exec`, `gemini -p`, `agy -p`), recorded in §5.3.
3. **Claude Code takes the fallback route from the start** (Tobias's
   decision, 2026-11-29: play it safe and follow Anthropic's rules; §10
   risk 2). Its ACP adapter is built on the Agent SDK, and Anthropic's
   guidance for products built on that SDK is API keys, not a user's plan.
   What the same guidance leaves open to a user is signing in to the
   unmodified Claude Code program themselves. So for Claude the Studio runs
   that program, `claude -p`, exactly as the user installed it, only after
   the user has clicked yes (§5.3), and does not use the adapter unless
   Anthropic's published rules come to allow it.

**Not yet tested on this machine — all of it is from documentation.** Verify
before building on it: that each agent really supports `session/load`; that the
two adapters (both Node packages, so they need Node installed) behave on
Windows. The login rules each harness publishes are a separate check, in §10
risk 2.

### 2.3 Hybrid execution: Direct mode vs Agent mode (the efficiency thesis)
Every action in the UI is classified:

- **Direct mode** (no AI, no tokens, instant): the interface itself acts as an
  MCP client and calls tools deterministically. Examples from the servers as
  built: `list_world`, `list_characters`, `get_character`, `list_shots`,
  `list_tracks`, `list_lettering`, `get_story_state`, `check_story`,
  `episode_status`, each server's `check_status`; and the approvals, which are
  the author's click and nothing else: `approve_frame`, `approve_shot`,
  `approve_track`.
- **Agent mode** (harness subprocess, costs the user's subscription usage):
  anything requiring judgment or language. "Generate a rainy alley matching my
  canon", "animate this frame", translating a chapter, fixing a failed render.

This hybrid is the answer to "why not just use the harness's own window?" — the
interface saves tokens on the mechanical 80% and adds what a chat window
cannot: galleries, side-by-side versions, audio and video players, a story map.
If a feature is neither cheaper nor visually better than plain harness chat, it
does not belong in this interface.

**Added: a third kind, which the review page invented and which works —
a page action LEFT FOR the agent.** On the review page, a note typed under a
picture, or "needs a fix", calls no AI. It is saved to the episode file, and
the agent picks it up the next time it reads that file through the server's
tools (`episode_status`, `take_author_edit`); a reroll asked for while a note
is still unapplied is held until the agent has applied it. The page and the
agent talk through state on disk, with no subprocess and no relay.

This matters for the chat panel's place in the design: **the chat is one of two
bridges between the page and the AI, and the cheaper one already exists.**
Every panel should offer the note-on-the-thing route before it offers "type a
message about the thing".

Agent mode is also the answer to "can the Studio have a real chat panel without
Tobias paying for API calls?" — yes: the chat IS Agent mode with a persistent
front end, backed by the harness's own stored session rather than by the
interface replaying history. Full spec, including the token-burn trap, in §5.5.

### 2.4 Extensibility: new tools must cost config, not code
Hard requirement from Tobias: the ecosystem WILL grow. It went from two servers
to seven between July and November, which is the argument made in practice.

- **Server registry is data, not code.** Connected MCP servers come from the
  same place the harness reads them. `webcomic-toolkit json` already prints
  that block. Adding a server = adding a config entry, zero Studio code.
- **Generic tool panel.** Any connected server the Studio has no bespoke panel
  for gets an auto-generated one: its tool list, forms rendered from the MCP
  tool schemas, and a generic output gallery. Bespoke panels are
  *enhancements* over this baseline, never prerequisites.
- **Added: a server's own page is adopted, not rewritten.** The review page
  and the layout page each took days of real use to get right, and each lives
  with the server whose files it edits. The Studio links to them and frames
  them inside the project view; it starts them the way the server's own tool
  does. A server stays fully usable without the Studio, page included.
- **Skills registry.** Agent-mode recipes are listed from config so new ones
  appear in the command bar without UI changes.
- **Studio state is namespaced by server** (§6), so a new server claims its
  own key without touching another's.

Rule of thumb for the builder: if adding a hypothetical eighth MCP server
requires editing Studio source code (rather than config), the design is wrong —
fix the abstraction.

### 2.5 Repository strategy: everything lives in one monorepo (`webcomic-toolkit`)
Important distinction, still true: **where code lives in git is independent of runtime
server architecture.** A monorepo can hold N separate, independently-installable MCP
server processes (each its own folder, own manifest, own README) without becoming the
"single overarching MCP server" anti-pattern rejected elsewhere in this doc — that
rejection was about merging *function* into one process (GPU/CPU conflict, one failure
takes down everything); repo layout is a different axis. A monorepo does NOT make the
Studio technically easier to build — it connects to servers via config regardless of which
repo they came from. The benefits are for Tobias as maintainer: shared code, one clone for
the whole ecosystem, less per-repo upkeep, mirroring the multi-server repo pattern from his
work (AKQA MCP servers repo: DBS, corporate banking, Wiki, Artist Colony, etc.).

**Status: DONE (2026-07, decision reversed from the original plan).** This section
originally argued for leaving the two already-shipped repos (`webcomic-background-mcp`,
`anime-production-skill`) standalone, on the grounds that migrating them cost broken links
for a purely organizational win. Tobias weighed that cost explicitly and asked for the
merge anyway, prioritizing "one place to find, add, and edit everything" over the
portfolio-optics argument for separate repos — a legitimate call once made with the
trade-off in view, not a mistake to talk him out of. It has been executed:

- **Both repos merged into `webcomic-toolkit` via `git subtree add`**, preserving full
  commit history (messages, authors, dates — the "10 commits in one day" story survives,
  even though the commits get new SHAs since their file paths changed under
  `servers/<name>/`). Layout:
  ```
  webcomic-toolkit/
    servers/
      webcomic-background-mcp/    # merged in, full history preserved
      anime-production-skill/     # merged in, full history preserved
      novel-translation-mcp/      # built directly in the monorepo
    README.md                     # lists all three
  ```
- **Scoped tags** created for the current state of each merged server
  (`webcomic-background-mcp@v1.6.0`, `anime-production-skill@v1.0.0`,
  `novel-translation-mcp@v1.0.0`). Historical per-version tags (v1.0.0…v1.5.1 for the
  background generator) were NOT individually replayed as scoped tags — they remain visible
  in the archived original repo's history for anyone who wants to dig; the monorepo carries
  the scoped convention forward from here.
  ⚠️ **Gotcha hit during the merge:** `git fetch <source-repo-remote>` pulls the source
  repo's OWN tags into the local tag namespace too. Pushing `--tags` at that point
  re-publishes those bare, unscoped tags into the monorepo — recreating the exact ambiguity
  this convention exists to prevent. Caught and deleted (`git tag -d` + `git push origin
  --delete`) after the fact. **When merging a future repo in, delete or rename any
  fetched-but-unwanted tags from that remote before running `git push --tags`.**
- **Old repos: archived first, then deleted at Tobias's explicit request.** Each got a
  "this repo has moved" notice prepended to its README before archiving, pointing at the
  new `servers/<name>/` location. Archiving alone would have been fully reversible and cost
  nothing (no storage/hygiene benefit to deleting on top of it — flagged this trade-off
  explicitly before acting); Tobias weighed it and asked for deletion anyway "for hygiene
  purposes." Both `webcomic-background-mcp` and `anime-production-skill` are now gone from
  GitHub entirely — no undelete, any external link/star/clone to the old URLs now 404s.
  Deleting required the `delete_repo` OAuth scope, which `gh`'s stored auth didn't have by
  default; Tobias granted it via `gh auth refresh -h github.com -s delete_repo` (or the
  GitHub Settings → Danger Zone UI) before the CLI could complete it.
- **Every reference updated**: the site's three project pages (`mcp-background.html`,
  `anime-production.html`, `novel-translation.html`) now link to
  `github.com/tobiasfong/webcomic-toolkit/tree/master/servers/<name>` instead of the old
  standalone URLs; each server's own README install instructions repointed at cloning the
  monorepo + `cd`-ing into the right subfolder (this also fixed a **stale link found during
  the merge**: `webcomic-background-mcp`'s README Step 4 still referenced the pre-rename
  `Warhammer40000-background-mcp` clone URL from before an earlier rename — never caught
  until this pass).
- **Publishing status:** none of the three servers had been submitted to any MCP
  marketplace/registry as of this merge, so there was no external listing to also update.
  If that changes before a future repo consolidation, add "update marketplace listing" to
  this checklist.

**Convention going forward:** any new server or skill goes straight into
`webcomic-toolkit/servers/<name>/`, independently runnable, own manifest, own README.
No more standalone repos for new ecosystem pieces — the "existing repos stay put" carve-out
that motivated this section originally no longer applies to anything currently in the
ecosystem.

### 2.6 Data contract: a project is a NAME, not a folder

**Changed. The July plan put everything for a comic in one folder
(`MyComic/art`, `MyComic/backgrounds`, ...) described by a `project.json`. No
server was built that way, and none should be moved to fit it.**

What exists: every server takes a `project` argument, and keeps that project's
data in its own home.

- **In a clone**, a server's data sits next to its code:
  `servers/<server>/output/<project>/`, plus the bibles
  (`characters/<project>/`, `world/<project>/`).
- **Installed by pip or uvx**, it sits in the user's home folder
  (`~/character-panel-mcp/`, `~/speech-bubble-mcp/`, ...), because an upgrade
  replaces the installed package.
- Each has an environment variable that moves it (`WEBCOMIC_CHAR_OUTPUT`,
  `WEBCOMIC_BG_OUTPUT`, `WEBCOMIC_ANIME_OUTPUT`, `WEBCOMIC_MUSIC_OUTPUT`,
  `SPEECH_BUBBLE_STATE`).
- Two servers (visual novel, novel translation) register a project by pointing
  at a folder the author owns: the game's folder, the manuscript.

So a Studio project is **the same name looked up in every server**, through
each server's own listing tool (`list_projects`, `list_characters`,
`list_world`, `list_shots`, `list_tracks`, `list_lettering`,
`get_story_state`). The Studio never reads a server's folder layout itself and
never asks a server to move its files. No server reads another server's folder
either: a file crosses between tools as an explicit path, passed by the harness
or by the interface.

Two things this needs, both small, both to settle when building:

1. **Each server must be able to say where its data root is** (one line in its
   `check_status`, say). The Studio serves images, video and audio to the page,
   and may only serve files under roots a connected server has declared. Today
   no tool reports the root; the Studio would have to copy each server's
   clone-or-home rule, which is exactly the shared definition that goes stale.
2. **An alias table in Studio state** (§6) for a project that is named
   differently in two servers. Check first whether the servers reduce a name to
   a slug the same way; if they do, this is rarely needed.

---

## 3. System diagram

```
┌──────────────────────────────  Browser (127.0.0.1)  ─────────────────────────────┐
│  Studio page — one project open                                                  │
│  ┌────────┐ ┌──────────┐ ┌───────────┐ ┌─────────┐ ┌───────┐ ┌─────────┐ ┌─────┐ │
│  │Project │ │Characters│ │Backgrounds│ │Animation│ │ Music │ │ Visual  │ │ ... │ │
│  │ home   │ │ & stills │ │ & world   │ │ (shots) │ │       │ │ novel   │ │     │ │
│  └────────┘ └──────────┘ └───────────┘ └─────────┘ └───────┘ └─────────┘ └─────┘ │
│  framed, served by their own servers:  stills review page · bubble layout page   │
│  ┌────────────────────────────────────────────────────────────────────────────┐  │
│  │  Chat panel (optional) — typed message out, streamed reply and tool        │  │
│  │  calls back, permission pop-ups                                            │  │
│  └────────────────────────────────────────────────────────────────────────────┘  │
└───────────────────────────────────┬──────────────────────────────────────────────┘
                                    │ HTTP + server-sent events
┌───────────────────────────────────▼──────────────────────────────────────────────┐
│  Studio server (Python, started by `webcomic-toolkit studio`)                    │
│  ├─ project view (joins the servers' own listings by project name)               │
│  ├─ file routes (only under roots the servers declare)                           │
│  ├─ MCP client pool ───────────────► Direct mode                                 │
│  └─ ACP client ────────────────────► Agent mode (the chat)                       │
└──────┬───────────────────────────────────────────────────┬───────────────────────┘
       │ stdio (MCP), one client per server                │ stdio (ACP)
┌──────▼───────────────────────────────────────┐   ┌───────▼──────────────────────┐
│ character-panel   webcomic-background  (GPU) │   │ the user's own harness       │
│ anime-production  music-generation     (GPU) │◄──┤ Claude Code · Codex ·        │
│ speech-bubble  visual-novel            (CPU) │   │ Gemini CLI · Antigravity     │
│ novel-translation                      (CPU) │   │ (its own copies of the same  │
└──────┬───────────────────────────────────────┘   │  servers, over MCP)          │
       │ HTTP                                      └──────────────────────────────┘
┌──────▼───────────────────────────────────────┐
│ ComfyUI x2: main (8188) · Klein (8189)       │
│ one GPU, one job at a time                   │
└──────────────────────────────────────────────┘
```

Key: Direct mode and Agent mode are two doors into the same tool layer. They
are also two PROCESSES per server — the Studio's copy and the harness's copy —
meeting only through what each server keeps on disk. See §10 risk 7.

---

## 4. Tech stack

**Changed from Node + React to Python, 2026-11-29, and confirmed by Tobias
the same day.** The July heading read "chosen — don't relitigate without
cause". The cause:

- Every server is Python and the whole toolkit installs with one `pip`
  command. A Node back end makes Node a second thing to install before the
  Studio opens. (The Remotion skill needs Node, but the bundle does not.)
- The three pages in §2.1 are Python. Their solved problems carry over as
  code, not as a rewrite: the detached windowless start, the pid file with
  `--status` and `--stop`, the folder guard on served files, the
  one-at-a-time render worker.
- Both client libraries the Studio needs exist for Python: the MCP client in
  the official `mcp` package, and `agent-client-protocol` for the chat.

What follows from that:

- **Server:** Python 3.10+, asyncio (both client libraries are async). A small
  ASGI server; the builder picks it and keeps it light. Server-sent events for
  streaming to the page.
- **Page:** plain HTML, CSS and JavaScript modules with **no build step**, as
  the review and layout pages are. A wheel then needs nothing compiled, and a
  page edit needs no restart. If a panel genuinely outgrows that, a bundled
  framework can come in for that panel — with its built files committed to the
  package, so users still need no Node.
- **MCP client:** one client per configured server, connected on first use.
  ⚠ The servers pin `mcp<2` because mcp 2.0 removed the module they import.
  Check what the client side of the package needs before pinning the Studio.
- **Media in the page:** plain `<img>`, `<video>`, `<audio>`.
- **No database.** The servers' own files are the state. The Studio keeps one
  small state file of its own (§6).
- **License:** MIT, same as the rest.

---

## 5. Component specs

### 5.1 Studio server
- `GET /api/projects` — the union of project names across connected servers, with what each server holds for each.
- `POST /api/jobs` — enqueue `{type: direct|agent, tool|prompt, params, project}`; returns a job id.
- `GET /api/jobs/:id/events` — event stream: `queued → running → (progress|harness-event)* → done|failed`.
- `GET /files/...` — read-only. **Path guard mandatory**: resolve the path, then verify it sits under a root a connected server declared (§2.6).
- Refuse any request whose `Host` or `Origin` is not this machine, so another site open in the same browser cannot drive the Studio.

**The GPU queue is ComfyUI's, not the Studio's.** The July plan had the Studio
own a single-GPU-job queue. It cannot: the harness starts renders too, through
its own copies of the servers, and the Studio never sees those. So:

- Show ComfyUI's real queue (both instances) rather than a private one.
- Send one direct GPU job at a time and hold the rest in the Studio. A job
  stacked on ComfyUI spends its client timeout waiting in line, and the
  client gives up on a render that then finishes with nobody listening
  (AGENTS.md, "ComfyUI runs prompts serially").
- The review page's worker is the model: one render at a time, and a reroll
  the author just clicked goes to the FRONT, because the author is waiting on
  that card and nobody is waiting on the rest.
- Cancel means stop queuing. A render already running is left to finish.
- One agent conversation per project at a time: two agents editing one
  project is how files get corrupted.

### 5.2 MCP client pool (Direct mode)
- Reads the same server definitions the harness uses, so the user configures servers ONCE.
- Connects on first use; reads tool schemas so the page can render a form for any tool.
- If a server is not installed or not reachable, its panel shows an install card linking its README. The interface degrades per tool, never as a whole.

### 5.3 The chat connector (Agent mode)
```python
class Harness(Protocol):
    id: str                                   # "claude-code", "codex", "gemini", "antigravity"
    async def available(self) -> bool: ...    # installed and signed in?
    async def start(self, cwd, mcp_servers) -> str: ...        # returns a session id
    async def load(self, session_id, cwd, mcp_servers): ...    # reopen an earlier one
    def send(self, session_id, text) -> AsyncIterator[Event]: ...
    async def answer_permission(self, request_id, option_id): ...
    async def cancel(self, session_id): ...
```
Events are normalized (`text | tool_call | permission_request | result |
error`) so the page never knows which harness ran.

- **First implementation: one ACP client** (§2.2), which maps onto this
  one-to-one and serves every harness that speaks ACP.
- **Claude Code: the direct route, by decision** (§2.2 item 3). The Studio
  runs the user's own `claude` program with the first row of the table below.
  Permission requests go to a small approval tool the Studio itself provides,
  named with `--permission-prompt-tool`, and that tool is what raises the
  prompt in the page.
- **Fallback, per harness, only if its ACP route fails.** Non-interactive
  modes as documented 2026-11-29 — verify against the installed version's own
  `--help` before writing a line, because these flags move:

  | harness | run | streamed output | resume |
  |---|---|---|---|
  | Claude Code | `claude -p` | `--output-format stream-json` (needs `--verbose`) | `--resume <session-id>`; `--session-id <uuid>` to choose one |
  | Codex | `codex exec` | `--json` | `codex exec resume <session-id>` |
  | Gemini CLI | `gemini -p` | `--output-format stream-json` | `--resume <id>` (not confirmed together with `-p`) |
  | Antigravity | `agy -p` | `--output-format stream-json` | `--conversation <id>` |

  The fallback's hard part is permissions. A background run has nobody to ask,
  so a tool call that needs approval is simply DENIED (Claude Code and
  Antigravity both document this). Claude Code can route each request to a
  tool the host supplies (`--permission-prompt-tool`); the others need their
  approvals set ahead of time. ACP's `session/request_permission` is why ACP
  comes first.
- **Project preamble:** none needed where the harness reads the repo's
  `AGENTS.md` (or `CLAUDE.md`) from the working folder, which is how the rules
  reach it today. Add only the open project's name and the panel in view —
  two lines, not a prompt.
- **The user starts the harness; the Studio never does it for them**
  (Tobias's rule, 2026-11-29). Opening the page starts nothing. The chat
  panel shows which harness it found and a button to connect; the harness
  runs only after the user clicks yes, and the prompt says in plain words
  what will run (their own installed program, as they signed in to it) and
  that its usage counts against their own plan. No yes, no harness — and the
  rest of the Studio works without it.
- **Permissions:** every request is shown in the page with the choices the
  harness offered. Never approved silently.
- **Onboarding check:** is a harness installed at all? The Claude desktop
  app's Code tab does not put a `claude` command on PATH (checked on the
  author's Windows machine, 2026-11-29); the command-line tool is a separate
  install. The chat panel must say so plainly rather than fail to start.

### 5.4 Panels (first build in bold)
1. **Project home** — pick a project; one row per server with what it holds for that project, and a status light per ComfyUI from each `check_status`.
2. **Generic tool panel** (§2.4) — the baseline every server gets for free.
3. **The two adopted pages**, framed inside the project view: stills review (character-panel) and bubble layout (speech-bubble).
4. **The chatbot (chat panel)** — §5.5. Optional: the Studio must be fully usable with it closed.
5. Characters — the bible as a browser (`list_characters`, `get_character`): references, poses, expressions, sheets.
6. Backgrounds and world — `list_world`, `list_city`, palettes; register a location. The panel a chat window can least replicate.
7. Animation — a grid of shots with a player, the takes of each, approve.
8. Music — tracks with a player, approve, beat grid.
9. Visual novel — the story map, the problems `check_story` reports, start and stop the web preview.
10. Translation — chapters and their status, the glossary. The translating itself is chat.
11. Publish — a stub card until §7 is built.

**What the gallery panels are for.** The working rule since August (AGENTS.md,
"Token economy") is that the author judges every render and the AI does not
look at them, because an image read into a conversation is paid for again on
every later turn. Panels 5–8 put that rule on a page: every take in front of
the author, approve as a click, and a note under a picture as the cheap way to
tell the AI what is wrong with it (§2.3).

### 5.5 The chatbot: a relay to the user's own harness, with no AI of its own

**"The chat", "the chat panel" and "the chatbot" are one thing in this
document:** the box in the Studio page where the user types to their AI and
reads its answers. Its whole purpose is that nobody has to switch windows.
Its form is free — a docked panel, a strip along the bottom, a drawer —
whichever is most convenient in use. It does not have to look like a chatbot
or open as a pop-up.

**The question this answers** (asked again 2026-11-29, in these terms): can I
type "help me animate this frame" into the page, have that line go to Claude
Code, or Codex, or Antigravity, and see the answer in the page, without
switching windows? **Yes. That is this section, and it is the user's own
harness doing the answering.** There is no AI of the Studio's own, no API key
in this system and no bill to Tobias: each user's own subscription pays for its
own usage, exactly as if they had typed into that harness directly. For a free
open-source tool with no revenue this is the only design that can last — a
chatbot with an AI the Studio hosted itself would mean either paying for
strangers' usage or building billing.

**And the chat is not "just talk".** The harness on the other end has the
toolkit's servers attached, so "generate a rainy alley matching my canon" is
answered by calling `list_world` and `generate_background`, not by guessing.

**The relay, concretely** (ACP names, §2.2):

0. Nothing runs until the user has clicked yes to connecting their harness
   (§5.3). The Studio does not start it on their behalf.
1. The first message in a project calls `session/new` with the project's
   working folder and the toolkit's servers. The session id is saved in Studio
   state under that project.
2. Each message is a `session/prompt`. Text, tool calls and results arrive as
   `session/update` and are drawn as they come.
3. A tool that needs approval arrives as `session/request_permission` and
   becomes a pop-up.
4. The agent process stays up for the life of the conversation, so only the
   first message pays the startup.
5. Reopening the project later calls `session/load`, which replays the earlier
   conversation to the page — so the Studio stores a session id and nothing
   else. The harness's own storage IS the chat history.

**The trap, unchanged from July: never re-send the transcript.** The naive
multi-turn chat pastes the whole conversation into each new prompt. Every turn
then re-pays for all the turns before it, and cost grows with the length of
the chat. That is the bug already diagnosed and fixed once in
`novel-translation-mcp` (§8a). Continue the harness's session; never rebuild
it. If a harness cannot reopen a session, start a fresh one and say so in the
page — do not fake continuity by replaying.

**Related, from the same rule:** nothing in the relay may put an image into
the conversation on the user's behalf. "This frame" in a message is a file
PATH. Whether the AI opens the picture is the harness's own decision under the
project's rules.

**"Isn't the harness's own window the same conversation for the project
anyway?"** (asked 2026-11-29.) It can be, with two limits.

- **The same conversation, one place at a time.** A harness keeps each
  conversation on disk under an id, and the chat panel continues a
  conversation by that id. So a conversation begun in the Claude Code window
  can in principle be carried on in the panel, and the reverse. What must not
  happen is both typing into it at once: two programs writing one
  conversation. The panel takes a conversation over; it does not mirror a
  window that is still open on it. Whether the panel can list and reopen
  conversations the window started is for Phase 1a to confirm, per harness.
- **One conversation can carry a project; the sidebar of conversations stays
  anyway** (Tobias, 2026-11-29). Starting a fresh chat per chapter or per
  scene was the habit here while a long conversation cost more on every turn.
  Claude Code now compacts a long conversation by itself, so nobody has to
  start over for that reason. The panel still has a CURRENT conversation for
  the open project, a "New conversation" button, and a sidebar listing
  earlier ones to reopen, the same as the harness's own window: it costs
  little, people expect it, and not every harness may compact. A new
  conversation loses nothing that matters, because what a project remembers
  lives in files — the bibles, the rules, the servers' state — and not in any
  one chat.

**"Or is it better to just open a new session for the project?"** Both, and
they do not compete:

- **A harness that already shows a browser beside its chat needs no relay.**
  The Claude desktop app's Code tab has a browser pane: open the Studio page
  in it and the chat is already next to the page, with the app's own
  permission prompts. This is the author's own setup, and for it the chat
  panel adds nothing.
- **The relay earns its place for everyone else**: a harness that is only a
  terminal, where the alternative really is switching windows.

So the chat panel is built, but it is a panel like any other — closable, and
never the only way to do anything.

**Honest caveats:**
- **Nothing here has been run.** The protocol's shape is from its
  documentation. Whether each harness's ACP mode holds up — on Windows, with
  seven MCP servers attached, across a `session/load` — is the first thing to
  find out, with a twenty-line script, before any page is designed around it.
- **Two of the four routes need Node.** The Claude and Codex adapters are npm
  packages. Gemini's and Antigravity's ACP modes are built in.
- **Whose login** — §10 risk 2: the published rules, and how the design
  keeps to each one. Re-read the rules before each public release.
- **Two copies of every server** while a chat is open — §10 risk 7.

---

## 6. Studio state (replaces the July `project.json`)

The July plan made `project.json` "the single source of truth" for a project,
with each tool's settings inside it. The servers were built to own their own
truth instead — the character bible, the world bible, the shot and track
libraries, the lettering style per project, the story graph parsed from the
scripts. A manifest repeating any of that would be a second definition waiting
to disagree with the first.

So the Studio keeps only what no server knows, in one file in the user's
config folder:

```json
{
  "schema": 1,
  "harness": "claude-code",
  "recent": ["example_comic"],
  "projects": {
    "example_comic": {
      "title": "A Starry Knight",
      "aliases": { "music-generation": "example_comic_ost" },
      "chat": { "harness": "claude-code", "current": "", "earlier": [] },
      "panels": { "open": ["home", "characters"] }
    }
  }
}
```

- `aliases` is the table from §2.6, used only where a server knows the project under another name.
- `chat.current` and `chat.earlier` are conversation ids and nothing more: the whole of the stored chat (§5.5).
- Nothing here is needed to USE a server. Delete the file and every project is still intact; the Studio only forgets which panels were open.

Two fields other files point at this section for, and where they live now:
the music for a video is a track in the music server's library, chosen when
the video is assembled; lettering fonts are set per project in the
speech-bubble server (`set_project_style`).

---

## 7. Publication MCP server (new — must be BUILT before its panel)

**Responsibility:** turn finished pages into deliverables. CPU-only. Python, same skeleton as the other servers (FastMCP, stdio).

Tools:
- `assemble_epub(pages[], metadata, mode)` — `mode: fixed-layout` (comics; each page an image spread) or `reflow` (novels; chapters of text). Use `ebooklib`; validate with `epubcheck` if present (bundle the check as optional).
- `assemble_cbz(pages[], metadata)` — trivial zip, huge value for comic readers.
- `assemble_pdf(pages[], metadata)` — print-ready option via Pillow/reportlab.
- `export_webtoon_strip(pages[], max_height)` — stitch pages into vertical strips for webtoon platforms.
- `validate_deliverable(path)` — sanity checks (page order, dimensions, metadata completeness).

**Format guidance:** target **EPUB (fixed-layout) + CBZ + PDF**. Skip MOBI — Amazon deprecated it; KDP ingests EPUB. (Tobias floated "EPub or Mobi"; EPUB covers Kindle now.)

**Input formats (novel path):** the primary real-world input is a **Microsoft Word `.docx`
manuscript + JPEG illustrations** (this is Tobias's actual novel workflow). Parse with
`python-docx`, map heading styles → chapters, preserve italics/bold, and support illustration
placement markers. Also accept markdown. Target output: technically publish-ready (passes
`epubcheck`, correct metadata/TOC/cover) — with the honest caveat that *editorial*
publish-readiness always needs a human proofing pass; the tool guarantees the container,
not the prose.

**Multi-language editions:** one manuscript → N language editions (e.g. EN + JP) as separate
EPUBs sharing metadata/cover, with language-appropriate typography (vertical-JP support is a
later milestone; ship horizontal first).

**Design principle — assistive, not batch (applies to the translation core everywhere):**
translation tools in this ecosystem are built for a **human-in-the-loop review workflow** —
propose translations with alternatives and notes, maintain an approved glossary
(names/honorifics/terms), and support back-and-forth revision — never a fire-and-forget
batch translate. The intended operator is the author or a professional translator working
*with* the tool. This mirrors the ecosystem's standing philosophy: AI as partner, not
replacement (same stance as the background generator's character-first workflow).

**Scope guard:** if this server starts growing glossary management beyond the translation
core's needs, chapter-level translation memory, or storefront uploads — stop and split.
Packaging only.

---

## 7a. Music generation MCP server — ✅ SHIPPED (built 2026-08-06)

> As of 2026-11-29 the server is at v0.4.0 with ten tools (approving a track,
> extending one and pruning the library came later). What follows is the report
> from the day it was built; its CHANGELOG has the rest.

**Status: shipped and generating.** Lives in `servers/music-generation-mcp/`
(v0.1.0). Six tools (`generate_track`, `generate_variations`, `list_tracks`,
`get_track`, `extract_beats`, `check_status`), 29 offline graph tests passing,
every graph validated against a live ComfyUI `/prompt` schema check, and **five
real generations run end to end** — including two 120-second Japanese vocal
takes of his theme song. The one thing still open is whether those
vocals are any *good*, which is a listening question, not a build one. See that
server's CHANGELOG for the full report.

**It runs faster than real time** — a 120-second track in 87-105 s at ~5.9 GB
peak on the 6 GB card. That inverts this section's assumption that auditioning
would be expensive: `generate_variations` at n=5 costs about nine minutes, so
the intended workflow is to audition a direction properly rather than accept the
first usable take.

The three questions this section flagged as *undecided — resolve before
building* are resolved:

- **Model:** ACE-Step, confirmed — and easier than expected. **ComfyUI has
  shipped it natively since ~0.25** (`comfy_extras/nodes_ace.py`), so unlike the
  LTX video path there are **no custom nodes to install at all**.
- **6 GB:** **yes, comfortably.** No quantization exists or is needed — Comfy-Org
  publishes bf16 split files and ComfyUI streams weights. Peak ~5.9 GB for a
  120-second track, no OOM. `--lowvram` turned out to make no measurable
  difference (87 s/5972 MiB with it, 91 s/5904 MiB without, same seed), so the
  plain `run_nvidia_gpu.bat` is correct.
- **Language:** unauditioned, but it decided the default. **ACE-Step 1.5 is the
  default because it has an explicit `language` input including `ja`**; 1.0 has
  no way to declare one and infers it from the lyric script. 1.5 also exposes
  `bpm`, key/scale and time signature — which matters for this doc's own
  beat-sync goal, since specifying 150 BPM at generation beats detecting it
  afterward. Both variants are built behind one `variant=` switch (the
  `ltx_run.py` pattern), so 1.0 is a fallback rather than a rewrite.

Correction to the assumption written below: **1.5 is the LARGER download**, 10.0
GB against 1.0's 7.7 GB, because it needs two text encoders (a 0.6b base/lyrics
encoder always loaded, plus a larger Qwen acting as a separate audio-code LLM).
Its alarming-looking `memory_usage_factor` of 4.7 vs 1.0's 0.5 is **not** an OOM
signal — the factors multiply different latent shapes, and for a 120-second
track the attention working sets come out comparable (~282 MB vs ~207 MB).

`extract_beats` duplicates the skill's `extract-beats.mjs` rather than moving it,
at Tobias's direction — both pipelines own a copy so each stays independently
installable.

<details>
<summary>Original plan (2026-07, superseded above)</summary>

### 7a-original. Music generation MCP server (planned, not built)

**Why it exists.** The anime-production skill *plays* an mp3; it has never generated one.
Today's teaser music comes from **Suno**, which is exactly the paid-cloud dependency this
ecosystem exists to avoid (same category as Kling for video, meshy.ai for props). Tobias also
dislikes the vocal on the current theme track and wants it redone. Local generation closes the
last outsourced step in the video pipeline.

**Responsibility:** generate BGM and full theme songs locally, on the same 6 GB RTX 3060 as
the other GPU servers, and hand back an mp3/wav the Remotion pipeline can drop straight in.

**Undecided — resolve before building:**
- **Model.** ACE-Step is the obvious candidate: it is the only strong open local model that
  does *songs with vocals*, which is what a theme song needs. MusicGen and Stable Audio Open
  are instrumental-only — fine for BGM, useless for a vocal track.
- **Whether 6 GB is enough.** Untested. Assume quantization will be needed, as with
  LTX-2.3 (GGUF Q4_K_M) and FLUX Kontext (Q3_K_S). If it will not fit, the fallback is
  instrumental-only BGM locally and vocals stay a manual step.
- **Language.** His track is Japanese. Vocal quality in Japanese specifically must be
  auditioned before committing — most open models are trained English-heavy.

**Likely tools (sketch, not a contract):**
- `generate_track(prompt, duration, bpm?, key?, seed)` — the core call.
- `generate_variations(track_id, n)` — songs need auditioning; one take is never enough.
- `extract_beats(path)` — already solved: `assets/tools/extract-beats.mjs` does spectral-flux
  onset detection + autocorrelation tempo, dependency-free, via Remotion's bundled ffmpeg.
  Move it here so cuts and effects can be pinned to downbeats at generation time.

**Integration:** fills the empty `"video": { "music": "" }` field in `project.json` (§6), and
pairs with the anime-production skill's beat-sync — the existing teaser already lands cuts on
downbeats at 0.0 ms error against a 150 BPM track.

**Scope guard:** generation and beat analysis only. Mixing, mastering and stem separation are
a different product — if those appear, stop and split.

</details>

---

## 8. Orchestration skill — not built, and no longer a prerequisite

The July plan: a portable markdown skill teaching any harness the cross-tool
recipes ("make a promo short", "localize a chapter", "publish a chapter"), to
be built after the speech-bubble and publication servers.

**Where it stands, 2026-11-29.** Not built as a packaged skill. Most of its job
is being done another way, which was not planned and has worked:

- **`AGENTS.md` at the repo root** carries the cross-tool working rules, and
  every harness that reads `AGENTS.md` gets them. Each server has a short
  `AGENTS.md` of its own pointing at its manual.
- **Each server sends its own instructions when it connects** (the
  translation loop, the visual novel's per-scene loop), so a recipe arrives
  with the tool it belongs to.
- **The dependency checks** the skill was to carry ("if the speech-bubble
  server is not connected, guide the user to install it") are one command now:
  `webcomic-toolkit list`.

What is still missing is what a root rules file cannot do for someone who
installed from PyPI and never cloned the repo: they have the servers'
instructions but not the cross-tool rules. If the Studio's command bar is to
offer named recipes (§2.4), they need a home that ships in the package. Decide
then whether that is this skill or a `recipes/` folder in the bundle.

"Publish chapter" waits on §7 either way.

The rule that stands: any recipe remains fully usable WITHOUT the Studio.

---

## 8a. Novel Translation MCP — MVP ✅ SHIPPED (2026-07-17)

**Status: live.** Built and shipped in one day (10 commits), grew beyond the original MVP
scope during real use, and is now consolidated into `webcomic-toolkit/servers/
novel-translation-mcp/` (§2.5) with its own portfolio page
(`projects/novel-translation.html`). What actually shipped, vs. what follows was the
original plan below:

- **12 tools**, not the 6 originally scoped — real use surfaced needs the MVP plan didn't
  anticipate: multi-project (`register_project`, `list_projects`), multi-volume with correct
  chapter-numbering restart per volume (`add_manuscript_volume` — volumes restart at
  chapter 1, matching how real published books work; this required reworking chapter
  identity to `(volume, chapter)` pairs, including correct continuity across a volume
  boundary), a one-call context bundle (`get_context`), cross-session note persistence
  (`record_note`), and a deterministic linter (`lint_chapter`).
- **A real regression, caught and fixed:** the obvious "return small excerpts" fix
  initially made throughput *worse* (2-3 chapters/session down to <1), because it was used
  inside one long-running chat where every tool call re-sends full history. Fixed by
  shrinking tool-schema overhead (~45% cut via terser docstrings — schemas ride on every
  message of every connected chat) and by changing the served workflow to explicitly teach
  "one fresh chat per chapter, state lives on disk" as the intended usage pattern.
  **Lesson for every future server in this ecosystem:** schema verbosity has a different
  cost profile than README verbosity — it's paid on every turn, not read once — and *how*
  a tool is meant to be used (fresh session vs. long-running) needs to be taught by the
  server's own `instructions` field, not left to be discovered the hard way.
  See `servers/novel-translation-mcp/README.md` for the full numbers.
- **The workflow ships in the MCP protocol's `instructions` field** (a `WORKFLOW.md`,
  gitignored `WORKFLOW.local.md` override for house rules) — confirming the pattern
  recommended for the orchestration skill in §8: the process travels with the tool,
  independent of which model or session is on the other end.
- **Not yet built:** the EPUB/cover/synopsis pipeline is still correctly deferred to §7's
  Publication server, as originally planned.

<details>
<summary>Original MVP plan (for reference — mostly superseded by what actually shipped above)</summary>

**Why out of order:** Tobias hit a real, dated problem translating his web novel (EN↔JP,
50k+ English words / ~120k JP characters — normal for this novel length) by hand in chat:
every session-resume re-reads/re-explains the full manuscript, burning 20-30% of a 5-hour

**Why out of order:** Tobias hit a real, dated problem translating his web novel (EN↔JP,
50k+ English words / ~120k JP characters — normal for this novel length) by hand in chat:
every session-resume re-reads/re-explains the full manuscript, burning 20-30% of a 5-hour
usage window before real translation work starts. This is the exact shape of problem his own
"Artist Colony" MCP server (AKQA repo) already solved at work — replacing a raw-spreadsheet
re-read with narrow query tools (`find_available_people`, `get_resourcing_snapshot`). Same
fix applies here. Build this narrow MVP NOW; defer the full EPUB/cover/synopsis pipeline
(§7) until after the immediate translation backlog (3 chapters, as of this writing) is done.

**Golden rule for every tool in this server:** return small, targeted excerpts — never the
whole manuscript. A `read_manuscript()` tool with no chapter argument recreates the exact
problem this server exists to solve.

**State file** (JSON, next to the manuscript — same pattern as the background server's
`world.json` canon): tracks per-chapter status (`draft|reviewed|approved`) and the approved
glossary. This is what makes "resuming after sleep" cheap: the tool reports status in a few
dozen tokens instead of the harness re-deriving context from scratch.

**MVP tools:**
- `list_chapters(lang)` — titles + status per chapter. (≈ `get_resourcing_snapshot`)
- `get_chapter(number, lang)` — that chapter's text ONLY. (≈ `find_available_people`)
- `search_manuscript(query, lang)` — grep-like search without loading the whole doc.
- `get_glossary()` — approved names/honorifics/recurring terms.
- `propose_glossary_term(term, translation, note)` — STAGES a term; never auto-commits.
  Approval is a separate, explicit human step — enforces the human-in-the-loop principle
  below at the tool-design level, not just in the prompt.
- `save_translation(chapter, lang, text)` — writes the approved chapter, updates status.

**Input parsing:** manuscript source is a Microsoft Word `.docx` (Tobias's actual workflow)
— parse with `python-docx`, map heading styles → chapters. Markdown also acceptable.

**Deferred to v2 (do not build yet):** EPUB/CBZ/PDF/MOBI-equivalent assembly, cover +
back-cover synopsis generation, illustration placement. These live in §7's Publication
server scope.

</details>

**Design principle — this stays live, applies to ALL translation/localization tooling in
this ecosystem, novel or comic, not just the MVP above:** built for propose → review →
revise → approve, with an approved glossary and alternatives-with-notes — never
fire-and-forget batch translation. The intended operator is the author or a professional
translator working *with* the tool. AI is a partner, not a replacement — same stance as the
background generator's character-first workflow. Tool design must enforce this (e.g.
`propose_glossary_term` vs. an auto-committing alternative), not just rely on prompting.
The shipped server's human-in-the-loop review loop (draft → judgment-call notes → human
edit → re-check → approve, with the model checking the human's own edits as scrutinously as
its own draft) is the concrete implementation of this principle — see
`servers/novel-translation-mcp/WORKFLOW.md`.

### 8a.1 Prose → storyboard adaptation — 🔜 PLANNED, NOT BUILT (flagged 2026-07-26)

Tobias's original intent for this whole ecosystem was a webnovel → webcomic pipeline: write
prose in `novel-translation-mcp`, get panel breakdowns out. That bridge doesn't exist yet —
today the only path from a manuscript chapter to a panel is a human manually deciding panel
count, camera/composition, and beat pacing, same as writing a storyboard from scratch.

**Decision for the first real scene (the crossover scene's lead, 2026-07-26): go panel-by-panel by
hand, not prose-first**, specifically to validate the character-consistency pipeline
(reference-sheet lock → Kontext-edit-from-approved-reference, per §8b) across a real
multi-panel sequence before adding an adaptation layer on top that could introduce its own
mismatches (wrong panel count, camera choices that don't match what the author pictured).

When this is eventually built, it's a new tool/skill that sits between `novel-translation-mcp`
(source of approved chapter text) and `character-panel-mcp`/`webcomic-background-mcp`
(panel + background generation) — not a feature of either existing server. Treat it the same
way §7's Publication server is treated: a separate, later piece, not scope-creep into a
server that already has a focused job.

---

## 8b. Character & Panel Generator MCP — ALL THREE TIERS ✅ SHIPPED 2026-07-18

**Status: Tier 1, 2, and 3 all live**, in `webcomic-toolkit/servers/character-panel-mcp/`.
Tier 1 shipped first (bible + img2img + compositing, ten tools total including
`check_status`); Tier 2 (IP-Adapter identity + OpenPose) and Tier 3 (per-character
LoRA baking) shipped in the same-day follow-up this note now describes.

**Tier 2** extends `generate_character_pose` in place (`identity_mode="plus"`/
`"plus_face"`, `pose_ref_path`) rather than adding new tools — additive on top of
Tier 1's img2img, off by default. Uses `cubiq/ComfyUI_IPAdapter_plus`
(`IPAdapterUnifiedLoader`/`IPAdapter`) + the `OpenposePreprocessor` node from
`comfyui_controlnet_aux` (already required by `webcomic-background-mcp`). Ships
`"plus_face"` instead of true FaceID (avoids an InsightFace/`antelopev2` install) —
a conscious substitution, documented in README.md, not a silent gap.

**Tier 3** adds `bake_character_lora` / `check_lora_training` / `cancel_lora_training`,
backed by a new `training.py` module orchestrating `kohya-ss/sd-scripts` as a
**detached background subprocess** (same pattern `workflow.py` uses to auto-launch
ComfyUI) — necessary because a bake takes 30-90 min and can't block an MCP call.
A finished LoRA is auto-installed into ComfyUI's `models/loras/` and recorded on
the character's bible entry, so `generate_character_pose` uses it automatically
from then on — the concrete implementation of this section's "bootstrap loop"
(curated Tier-1/2 renders fed back via `register_character` become training data
for a re-bake). Captions are a fixed trigger-token + class-word template, not
per-image auto-captioning (e.g. BLIP) — a scope decision, not a gap. Tobias
flagged that Tier 3 was expected to bake in the Niji V5 Style LoRA by default
(not a plain checkpoint) — added via sd-scripts' `--base_weights`/
`--base_weights_multiplier` (a verified flag that merges an existing LoRA into
the checkpoint before training starts), defaulting `style_lora` to
`NijiV5Style.safetensors`, overridable/disableable per bake. This matches the
existing per-project style pool this section already describes for background
plates and Tier-1/2 poses — Tier 3 now shares it by default too, instead of
requiring the writer to remember to reapply it.

**Verification — real, not just unit tests.** ComfyUI happened to be running with
both Tier-2 custom nodes already installed at verification time, so this went
further than Tier 1's report: live `generate_character_pose` calls actually ran
end-to-end for Tier 1 alone, Tier 1+IP-Adapter, and all three mechanisms combined
(img2img + IP-Adapter + OpenPose in one graph) — confirmed via ComfyUI's own
`/prompt` schema validation reaching every node cleanly. **A real bug was caught
this way**: the IP-Adapter node's `weight_type` was written as `"linear"` (not a
valid value) — ComfyUI's live validation error surfaced this immediately; fixed
to the verified enum (`"standard"`/`"prompt is more important"`/`"style transfer"`)
and re-confirmed working. The OpenPose branch's wiring validated cleanly too, but
the actual ControlNet model file wasn't downloaded on this machine, so it wasn't
exercised past graph-validation — an environment gap, not a code one, and exactly
what `setup_models.py` (new this release) exists to fix. Tier 3's async job
lifecycle (bake → training → done, and separately → canceled, plus a double-bake
guard) was verified end-to-end with a stub trainer standing in for kohya-ss/GPU
training — a real kohya-ss install and a real 30-90 min training run were not
exercised (kohya-ss isn't installed in the build environment).

§8b.5a's friend-GPU and Codex-harness questions are still open — unrelated to
this tier work.

**§8b.6 Concept Genesis ✅ SHIPPED 2026-07-19** — see that section below for the
full build report. Three new tools (`generate_character_concept`, `crop_reference`,
`generate_reference_sheet`) plus a behavior-preserving refactor of
`generate_character_pose`. Unit-tested (crop pixel-exactness + error paths, seed-
stepping, view-iteration, unregistered-character guard); live generation not yet
exercised — ComfyUI wasn't running at ship time. The real God/Speed ingestion test
(§8b.6's own verification step 5) is intentionally deferred to a session with
Tobias actually reviewing crop boxes and picking keepers, not run unilaterally.

**Who it's for:** writers who aren't artists. The concrete user is Tobias's writer friends —
they have a story and *existing character concept art* (commissioned artists, or ChatGPT/
Midjourney character sheets), and need consistent panels of those characters without being
able to draw them. Same philosophy as the background generator: **reference-driven, never
generate-from-text-and-pray.** The references are the ground truth for who a character is;
the tool's whole job is making sure they don't drift mid-story.

**Runs on the same stack:** local ComfyUI, SD 1.5 checkpoints, RTX 3060. The Niji V5 Style
LoRA (added to the background server in v1.7.0) is a per-call style option here too —
character style and background style should be pickable from the same LoRA pool so a
project's panels match its plates.

**New server, not a background-server feature.** Characters are a different domain with
different state (a character bible vs. a location bible), different ComfyUI dependencies
(IP-Adapter, OpenPose), and a different failure surface. Sibling folder:
`webcomic-toolkit/servers/character-panel-mcp/` (name open, §12). Python + FastMCP, same
skeleton and README standard as the others.

### 8b.1 The Character Bible (mirror of World Builder)

The background server's proven pattern, re-applied to people:

- `register_character(project, name, ref_images[], notes)` — store the reference set
  (concept art, turnarounds, expression sheets — whatever the writer has), extract the
  palette (reuse the `_extract_palette` approach), record notes (age, build, signature
  costume elements). Storage: `characters/<project>/<name>/` + a `characters.json`
  manifest. Multi-project namespacing from day one (the background server had to retrofit
  it at v1.2.0 — don't repeat that).
- `list_characters(project)` — the bible browser.
- References are **input-format agnostic**: a ChatGPT-generated character sheet is as valid
  as commissioned art. The tool never judges provenance; it consumes pixels.

### 8b.2 Consistency tech — three tiers, ship in order

Character consistency is *the* unsolved-in-general problem of AI comics. Be honest about
that and attack it in tiers:

1. **Tier 1 — img2img from a reference** (weakest, nearly free to build): seed the render
   with the closest reference image, like World Builder's `location_denoise` mode. Good for
   "same character, slightly different angle." Drifts on anything ambitious.
2. **Tier 2 — IP-Adapter identity + ControlNet OpenPose** (the v1 core):
   IP-Adapter (Plus, and FaceID for faces) conditions generation on the reference images'
   *identity*; an OpenPose ControlNet pins the *pose* per panel. Note the history: the
   background server **removed** IP-Adapter in v1.1.0 — but that was for *style* transfer,
   where a style-trained checkpoint was simply better. Identity transfer is what IP-Adapter
   is actually for; the removal there is not an argument against it here.
3. **Tier 3 — per-character LoRA baking** (strongest, the killer feature):
   `bake_character_lora(character)` — train a small SD 1.5 LoRA on the character's
   reference set (kohya-ss backend or ComfyUI trainer nodes). It's a one-time cost per
   character that buys the best consistency available locally.
   ⚠️ **Hardware correction (2026-08-01):** this tier was originally scoped against
   "a 3060 12GB, ~30–60 min per character." That was wrong — `nvidia-smi` confirms the
   actual machine is an **RTX 3060 *Laptop* GPU with 6 GB VRAM** (the desktop 3060 is
   12 GB; the laptop part is half that, same marketing name). SD 1.5 LoRA training on
   6 GB is possible but genuinely tight — expect to lower `resolution`/`network_dim`,
   and treat the 30–60 min figure as unverified. Note also that Tier 3 was only ever
   exercised against a *stub* trainer, never a real kohya-ss run on this GPU, so both
   feasibility and timing on the real hardware remain open. Needs ~10–20 usable reference images
   (augmentable by generating Tier-2 renders, human-curating the good ones, and feeding
   them back as training data — a bootstrap loop the tool should support explicitly).

New ComfyUI dependencies (add to a `setup_models.py`): IP-Adapter models + CLIP-Vision,
OpenPose ControlNet, optionally rembg/SAM weights for matting (§8b.3), optional trainer.

### 8b.3 Panels are composites, not one-shot generations

Do NOT try to generate a finished panel (characters + background + composition) in a
single diffusion pass — that's where consistency dies. A panel is **layers**:

1. **Background plate** — the existing background server (World Builder canon keeps the
   *location* consistent; that problem is already solved).
2. **Character layer(s)** — `generate_character_pose(project, character, pose, prompt,
   ...)`: render the character alone on a clean backdrop, auto-matte (rembg) to RGBA.
3. **Composition** — `compose_panel(background, layers=[{character, x, y, scale}, ...])`:
   deterministic CPU compositing. Zero tokens, Direct-mode friendly, instant to iterate.
   The background server's v1.6.0 **anchor tool already computes the character's on-screen
   pixel height and feet line** for a spot in the 3D city — that output feeds `scale`/`y`
   directly. The two servers were built to meet at exactly this seam.
4. **Optional harmonization pass** — low-denoise img2img over the flattened composite to
   unify lighting/grain, same trick as the background server's hires pass. Keep denoise
   low (≈0.2–0.35) or it will un-consist the character you just fought to keep consistent.
5. Speech bubbles land on top later (speech-bubble MCP, unbuilt) — panels export with and
   without the harmonization flatten so lettering always has a clean layer to sit on.

State: `panels.json` per project — panel id, script beat, layer recipe (which character,
which pose seed, which plate), and status (`draft|approved`). The recipe makes every panel
**reproducible and revisable**: "redo panel 7 with a sadder expression" re-renders one
layer and re-composites, instead of regenerating a whole page.

### 8b.4 The workflow (and the token-burn question, answered)

The loop the writer runs: describe the scene → the harness (Agent mode) breaks it into
panel beats, picks locations/poses, calls the tools → the writer **looks at the gallery**
→ gives targeted feedback ("panel 3: she should be facing away") → re-render that layer →
approve. Same two-gate shape as the translation workflow.

**Will it burn tokens like the translation did? No — if built to these rules, and here's
why the economics differ.** The translation burn came from *text as the artifact*: the
model had to re-read prose to review it, and history replay re-paid for the manuscript
every turn. Here the artifact is **images, and the reviewer is the human's eyes.** The
model never needs to "re-read" a panel — the writer looks at the gallery and says what's
wrong. Iteration cost is GPU-minutes (free, local), not tokens. The token costs that DO
exist, and their controls:

- **Script breakdown** (scene → panel beats): small, once per scene.
- **Vision** (the model actually looking at generated images to self-check): this is the
  one real burn risk. Make it **opt-in per call**, never the default loop. Default: human
  reviews, model acts on text feedback.
- **Tool schemas:** ride on every turn of every connected chat — keep them terse from day
  one (the §8a lesson, learned the hard way: ~45% schema cut was needed retroactively).
- **Session discipline:** fresh chat per scene/chapter; `panels.json` + the character
  bible ARE the state; a `get_context(project)`-style bundle tool restores it in one call.
  Ship the workflow in the server's `instructions` field, like novel-translation does.

### 8b.5a First real-user constraints (2026-07-18)

The friend interested in this is a genuine candidate first user, testing on **his own
hardware, with Codex** (not Claude Code) — two facts that must be verified/handled before
this goes further:

- **His GPU is unconfirmed.** Every tier in §8b.2 assumes local ComfyUI on an NVIDIA GPU;
  Tier 3 (LoRA baking) originally assumed 3060-class 12GB VRAM — corrected 2026-08-01 to
  the real baseline, an **RTX 3060 Laptop GPU / 6 GB** (see §8b.2). Check his hardware before
  building — if he lacks a comparable GPU, "runs on your own GPU, no cloud" (the ecosystem's
  core cost model) doesn't hold for him, and this needs a real conversation, not a silent
  scope-down. Do not assume a fallback (cloud GPU, quantized model, CPU inference) without
  discussing the cost/complexity trade-off with Tobias first.
  **Resolved fallback (2026-07-18):** if the friend lacks a suitable GPU, Tobias runs it for
  him on his own hardware — the friend sends references (zip/Drive folder) of his characters,
  Tobias `register_character`s them under a project namespaced to that friend's comic. This
  needs zero new architecture: it's exactly what per-project namespacing (§2.6, and the
  background server's existing `project` argument) already supports — "operator runs it for
  someone else's story" is just another project, not a new mode.
- **Codex is a real second harness, and it's fine for the server itself.** The MCP server
  (`character-panel-mcp`) is client-agnostic — any MCP harness, Codex included, can call its
  tools with zero server-side changes; this is what MCP is for. What is NOT yet built for
  Codex is the **Studio's `HarnessAdapter`** (§5.3, v1 scoped to Claude Code only) — but that
  doesn't block testing this server directly with Codex, no Studio UI required. If Codex
  becomes the primary harness for real usage (not just this friend's test), promote the
  Codex adapter out of "later" in §5.3/§9 and build it alongside, since a prerequisite
  server's only real user running a harness the Studio can't yet drive would stall Phase 1.

### 8b.5 Honest caveats (set the writer friends' expectations)

- **"Consistent enough for a webtoon with curation," not pixel-perfect.** Even Tier 3
  drifts on extreme angles, complex hand poses, and costume details. The writer curates;
  the tool narrows the drift, it doesn't eliminate it.
- **Multi-character interaction panels** (embraces, fights, physical contact) are the
  weakest spot of the layered approach — layers don't interpenetrate. OpenPose multi-person
  conditioning on a single generation is the fallback for those panels, at a consistency
  cost. Be upfront: these panels need the most retries.
- **SD 1.5 faces/hands** at distance are rough; FaceID + a face-detailer pass mitigates.
- **Style provenance:** references generated by ChatGPT/Midjourney are fine as *identity*
  references; if a friend plans commercial publication, that's their platform-ToS question
  to check, not something this tool can answer — note it in the README, once, neutrally.
- This server does **not** write the story, choose panel flow, or replace a storyboard eye.
  The harness proposes; the writer directs. Partner, not replacement — standing philosophy.

### 8b.6 Concept Genesis — ✅ SHIPPED AND LIVE-TESTED 2026-07-19

**Status: built, then genuinely stress-tested against real art the same day.**
All three tools live in `character-panel-mcp/server.py` (`generate_character_concept`,
`crop_reference`, `generate_reference_sheet`), backed by `workflow.generate_concepts()`
and `tools/crop_reference.py`. `generate_character_pose`'s core rendering was
extracted into a shared `_render_pose()` helper so `generate_reference_sheet`
reuses it rather than duplicating Tier 1/2/3 logic — regression-tested against
the exact pre-refactor output strings to confirm zero behavior change.

**The real test (not the God/Speed one — the author's own project characters instead):**
registered two characters from the author's own project's Volume 1
art and ran `generate_reference_sheet` on both. First pass was a genuine
failure, not a rough draft: every "view" came back as a near-identical re-roll
of the source illustration's own busy composition (magic-circle/ice-crystal VFX
for one, fire for the other), completely ignoring the requested angle and the
clean-backdrop prompt — because `ref_denoise=0.7` still anchored heavily on the
source latent, and `ip_adapter_weight=0.8` conditioned IP-Adapter on the
reference's whole scene, not just the character (the two characters had also
been registered with no `description`, so text had nothing to anchor identity
with either — a self-inflicted part of the problem). Tobias also flagged the
output format itself: separate files instead of one sheet like Avery's.

**Both fixed live, in the same session, with real re-tests after each change:**
1. Populated real `description` text for both characters (visual facts only).
2. Built `tools/compose_sheet.py` — deterministic PIL grid layout, no GPU — and
   wired it into `generate_reference_sheet` as `combine=True` by default. This
   was already anticipated and explicitly deferred in this doc's original v1
   scope ("a nice-to-have... deferred until someone actually wants it") — someone
   did, same day.
3. Parameter sweep (4 then 2 more configs, all against real ComfyUI) found
   `ref_denoise=1.0` + `ip_adapter_weight=0.25` fixes the composition-anchoring
   bug — confirmed by inspecting actual output images, not just checking for
   errors. This surfaced a second artifact (SD1.5 occasionally rendering two
   figures at full denoise), fixed with explicit negative terms plus a `solo`
   tag added to `workflow.py`'s clean-backdrop prompt/negative *globally* (not
   sheet-only, since clean single-subject output is Tier 1's whole promise).
   Also found and fixed in passing: `rembg` alone doesn't pull in a working
   inference backend (`onnxruntime` was missing from `requirements.txt` —
   matting had never actually been exercised live before this session, in any
   prior release).
4. Full 14-view/2-character regeneration re-run after each fix, ending with a
   targeted 2-view re-test that confirmed the `solo`-tag fix. See
   `character-panel-mcp/CHANGELOG.md`'s 1.3.0 entry for the complete before/after.

**What's now solid vs. what remains a real, documented limitation:** backdrop
cleanliness and identity consistency across all 7 views are now good for both
characters. **Genuine back-view turnarounds are NOT solved** — "back view"
reliably renders a different 3/4-ish angle, never an actual view from behind,
even with every fix above applied. This reads as a real SD1.5-checkpoint
limitation for non-front angles, distinct from (and not fixed by) the
composition-anchoring bug — `generate_reference_sheet`'s docstring now points at
`pose_ref_path` (OpenPose, structural control from an actual back-facing photo)
as the principled fix rather than more prompt/weight tuning. Not silently
dropped — documented in the tool's own docstring, the README, and here.

**The gap this fills:** everything in §8b assumes the writer already *has* a full
character reference set. In reality there are **three kinds of users, three on-ramps —
converging on one machine** (`generate_reference_sheet`, below):

1. **No art at all** (writer with a story/novel only): txt2img candidate batches
   (`generate_character_concept`) → human picks the winner → registered as ref #1.
   Currently these users can't enter the pipeline at all — `register_character`
   needs image files.
2. **Composite concept sheets** (the friend's case — ChatGPT/Midjourney sheet
   generators): slice into clean single-view crops (`crop_reference`) → register.
3. **The artist's own drawing** (Tobias's case — Reincarnator X Regressor, Starry
   Knight): he draws ONE good illustration of the character, registers it directly
   as ref #1 — no new tool needed, `register_character` already takes any image.
   The pain this kills is real and specific: the turnaround grunt work ("back view,
   front view, hands…" — the character-concept homework every teacher assigns)
   that stands between a finished character design and actually drawing the comic.
   The tool does the *rotational reasoning* — what the back of the outfit looks
   like, how the silhouette reads in profile — so the artist doesn't redraw the
   character six times before page one.

All three converge: ref #1 in the bible → `generate_reference_sheet` grows the
view checklist from it → curated keepers append → Tier 2/3 consume the set. The
nice irony is worth preserving in the README: the same machinery serves the writer
who can't draw at all and the artist who can but shouldn't have to six times.

**One important asymmetry for on-ramp 3 (artist's own art):** for a no-art user,
whatever SD1.5 renders *becomes* the character's canonical look. For an artist, the
hand-drawn style IS the ground truth, and generated views will render in the
checkpoint/LoRA's style, not theirs. So for this on-ramp the generated turnaround is
primarily **reference material to draw from** (answering the spatial questions), not
final art pasted into panels — which happens to be exactly what the concept-homework
use case needs. Practical corollaries for the builder: (a) the existing `lora` param
already covers "don't force Niji onto my personal-style character" (pass `""` or a
closer-matching LoRA); (b) advise clean input — a full-body drawing on a plain
background conditions far better than a busy illustration (matting via the existing
`workflow.matte()` can help); (c) an artist who curates generated views back into the
bible is also quietly assembling a Tier-3 training set of their OWN character —
mention it, don't push it.

**Decision — a feature of `character-panel-mcp`, NOT a new server, NOT a standalone
skill.** Apply §8b's own new-server test in reverse: same domain (characters), same
state (the output IS the character bible — concepts become `refs[]`), same ComfyUI/SD1.5
stack, same failure surface. A separate server would duplicate `workflow.py` for zero
isolation benefit. A skill alone can't do it either, because one genuine tool primitive
is missing (see below) — but the *conversational* part of the flow (interviewing the
user about their character, distilling prose into generation-ready fields) is harness
work, taught through docstrings/README like the rest of this server. If that guidance
outgrows docstrings, promote it to a portable skill later — not v1.

**Squaring this with "reference-driven, never generate-from-text-and-pray" (§8b's core
philosophy):** no contradiction — genesis is the phase that *creates* the ground truth
the philosophy then protects. The flow is gated exactly like translation approval
(§8a): generate candidates → **human picks the winner** → only the picked image is
registered as canon → every subsequent sheet view is generated *from* that canon
(Tier-2 identity machinery, not fresh txt2img) and **individually curated before being
appended**. The human authors the canon; the tool just renders drafts. Note also: the
friend's own sheets were made exactly this way (frontier-model txt2img + his curation) —
this brings that workflow in-house on the user's own GPU.

**What the friend's actual sheets taught us (46 God/Speed sheets reviewed 2026-07-19).**
Each is ONE composite JPEG: full-body hero view + labeled expressions strip + (often) a
back view + action vignettes + heavy text overlay (bio, stats, quotes, domain
mechanics). Three lessons baked into this design:

1. **The multi-view content is exactly right** — expressions strips, back views, and
   pose vignettes are the identity data Tiers 1–3 feed on. The standard "complete
   sheet" checklist below is modeled on what his sheets naturally contain.
2. **A composite sheet is unusable as a direct reference.** img2img/IP-Adapter would
   condition on the *layout* (text blocks, panel borders), not the person. Sheets must
   be **sliced into clean single-view crops** before registering. That's a real tool
   gap — and the immediate blocker for the God/Speed images sitting in
   `Documents/Stories (Mine)/Burning Spirit High/God Speed/` right now.
3. **Most sheet text is story-flavor, not generation data.** Distillation guidance for
   the harness (this is LLM judgment, not tool code):
   - → `description`: ONLY visually renderable identity facts — build, face, hair,
     costume + signature elements, palette words. ("Gaunt, long-nosed, manic grin,
     purple-and-black uniform, white gloves, gold pocket chain" conditions SD;
     "silver-tongued manipulator" does not.)
   - → `notes`: on-model gems and behavior constraints ("never smiles fully",
     "the satchel is her signature weapon — always present").
   - → `tags`: role/genre labels; domains/powers *adapted to the story's genre* land
     here or in notes.
   - → DROPPED from the bible (stays in the user's own story docs): quotes, birthdays,
     biographies, stat blocks, incident lists. The bible is a *generation* asset, not
     the story bible.

**New tools (three, all in `character-panel-mcp`):**

1. `generate_character_concept(description, style_prompt="", negative="", n=4,
   project=..., model=..., width=640, height=896, seed=None, lora=None, ...)` —
   the missing primitive: batch txt2img candidates for a character that does NOT yet
   exist in the bible (`generate_character_pose` requires a registered character; this
   is the only generation path that must not). Implementation is nearly free:
   `workflow.generate()` already does pure txt2img when `ref_path=None` — this tool
   loops it over `n` seeds (one graph submit per seed is fine; GPU-local, no token
   cost), writes to `output/<project>/_concepts/<slug>/`, returns the paths. Clean
   backdrop suffix applies (matting-ready). The human picks a winner and registers it
   via the existing `register_character` — this tool does NOT auto-register anything
   (§8a's `propose_glossary_term` precedent: staging, never auto-commit).
2. `generate_reference_sheet(character, views=None, project=..., ...)` — grows a
   registered character's reference set toward the standard checklist, one Tier-2
   generation per view, seeded from the primary ref with IP-Adapter identity on:
   default view list `["full body, front view", "full body, back view", "full body,
   side profile", "3/4 view", "face close-up, neutral", "face close-up, smiling",
   "face close-up, angry"]` — overridable, or a single view for redo-one-shot
   iteration. Outputs land in `_concepts/` for curation; the human appends keepers via
   `register_character` (existing append semantics — this IS the §8b.2 bootstrap loop,
   now with a front door). Internally this is a thin loop over the existing
   `generate_character_pose` path with `matte=False` defaults (sheets are for
   reference, not compositing). Honest note in the docstring: back/side views of a
   character who exists in one front-view image WILL drift — curate hard, expect
   retries, and consider Tier-3 baking once ~10+ curated refs accumulate.
3. `crop_reference(image_path, boxes, out_dir=None)` — deterministic PIL cropper:
   `boxes` = list of `[x0, y0, x1, y1]`, saves each crop, returns paths ready for
   `register_character`. Zero GPU, Direct-mode friendly, mirrors
   `tools/compose_panel.py`'s CLI+importable shape (`tools/crop_reference.py`). This is
   the sheet-ingestion path for users who arrive with composite sheets (the friend,
   anyone using ChatGPT/Midjourney sheet generators). Crop boxes come from the human
   eyeballing the sheet, or from the harness *looking at it once* (vision — opt-in,
   once per sheet, consistent with §8b.4's vision-cost rule) and proposing boxes for
   approval.

**Explicit non-goals (v1):** generating composite *designed sheets* (text blocks,
layout, logos — the cosmetic artifact the friend's sheets are). Local SD1.5 cannot
match a frontier model's text rendering and layout, and the bible (JSON + ref folder)
already IS the machine-readable sheet. A cosmetic "export printable sheet" (PIL
typesetting of bible data + refs — deterministic, no GPU) is a nice-to-have for
sharing/portfolio, deferred until someone actually wants it. Also out of scope:
auto-registering anything, BLIP/auto-captioning, and any change to the three-tier
generation core.

**Caveats to carry into the build:**
- **Genesis consistency is bootstrapped, not solved.** Candidate #1 is the only ground
  truth at first; every other view is Tier-2 inference from it. The checklist sheet
  will need multiple retries per view. Set expectations in tool output text, same
  honesty bar as the tier notes.
- **SD1.5 + Niji V5 output will not look like the friend's frontier-model sheets.**
  Different aesthetic ceiling. The comparison to set: "good enough to keep a character
  consistent in YOUR webcomic," not "matches ChatGPT sheet art."
- **WhatsApp-compressed references** (the God/Speed images are WhatsApp re-downloads):
  fine for Tier 1/2 identity conditioning; marginal for Tier-3 LoRA training. Get
  original files from the friend before baking his characters' LoRAs.
- Schema discipline (§8a lesson): three new tools = three more schemas riding every
  turn. Keep docstrings tight; the long-form guidance above belongs in README, not in
  every schema.

**Verification (for the builder, same honesty bar as Tiers 1–3):**
1. `py_compile` everything; smoke-test tool listing via the existing `test_client.py`.
2. `crop_reference`: unit-test with a synthetic composite (paste 3 colored rects into
   one image, crop them back out, assert pixel-exact sizes/contents). No GPU needed.
3. `generate_character_concept`: unit-test the loop logic with `workflow.generate`
   monkeypatched (assert n calls, distinct seeds, correct out_dir); live against
   ComfyUI if it's up (it was for the Tier-2 build — same opportunity likely).
4. `generate_reference_sheet`: unit-test view-list iteration the same way; one live
   view if ComfyUI is up.
5. **The real end-to-end test is the God/Speed ingestion** (on-ramp 2): slice one
   friend sheet with `crop_reference`, register the crops, run one Tier-2 pose — but
   do this WITH Tobias reviewing, not as an automated check, and never commit his art
   (it's `characters/`-gitignored anyway; keep it that way).
5b. **On-ramp 3 test, if Tobias supplies a drawing**: register one of his own character illustrations as ref #1 and run `generate_reference_sheet`
   for a back view — the single most useful view for his concept-homework use case.
   Same rules: he reviews, nothing committed.
6. Report explicitly what was and wasn't live-exercised. Update this section's status
   marker and the §1 table row when shipped.

### 8b.7 SDXL prototype + the back-view campaign — ✅ SHIPPED / 📋 DOCUMENTED 2026-07-19

**Why this exists:** the first real end-to-end use of Concept Genesis (Tobias's
own characters) exposed two failures that survived every tuning attempt on
the SD1.5 stack: distorted full-body anatomy ("spider legs") and no genuine back
views. ⚠ SUPERSEDED 2026-08-21 — the SDXL prototype below was replaced by FLUX; the
server is FLUX-only now and `model="mj_manga_sdxl"` no longer exists. Kept for
the reasoning, not as a live path.

Tobias's call: test SDXL, specifically the Midjourney Manga Art Style
SDXL LoRA (civitai.com/models/185798) — the exact LoRA `webcomic-background-mcp`
v1.7.0 had rejected purely for being SDXL-only. Prototype scoped to
`character-panel-mcp` alone; the background server stays untouched until this
proves out (its upgrade is a separate, later decision).

**What shipped:** `model="mj_manga_sdxl"` as an *additional* model option (no
SD1.5 deletion — reversibility first), `setup_models_sdxl.py` with staged
downloads, automatic trigger-word/clip-skip/resolution handling. **Hardware
reality beat the plan's fear:** the plan warned a 6.94 GB checkpoint on the 6 GB
RTX 3060 Laptop might mean multi-minute offloading-bound generations; measured
reality was ~75s cold / ~30s warm. Anatomy is fixed outright, backdrops clean,
identity strong (validated: ip_adapter_weight≈0.3, ref_denoise=1.0). Staged
verification worked as designed — each stage's failure was diagnosed from
ComfyUI's actual error/history API, including a wrong-local-path bug for the
OpenPose annotator models (the node's `subfolder` logic only applies to the
legacy repo id) and two self-inflicted false download failures (wrong
binary-signature sanity checks — a lesson recorded in CHANGELOG).

**The back-view campaign (the honest core of this section):** ~12 configurations
across both base models — prompt-only, img2img sweeps, IP-Adapter 0.25–0.8, pure
text-to-image, OpenPose ControlNet at strengths 1.0–1.6 with face/hand keypoints
on/off, direction-ambiguous (Bleach reference) and direction-distinctive
(Avery's Barker hands-behind-back) poses, identity on/off. Findings:

- The stack CAN paint back-view bodies — but only ever as extra figures inside
  messy multi-figure/fused compositions (keypoints-ON + no anti-dupe negatives).
- Every configuration that forces a clean single figure (anti-dupe negatives
  and/or body-only skeletons) reverts to front/profile — including with "face,
  profile" in the NEGATIVE prompt at ControlNet strength 1.5.
- Back-ness and cleanliness never co-occurred. This is a checkpoint-level prior,
  not a tuning failure. A hypothesis (face keypoints cause faces) was tested
  both directions and REVERSED by the data — keypoints-on produced the only
  back-body geometry. Recorded because the reversal is the finding.

**⚠ RETRACTED AND CORRECTED 2026-08-21 — this paragraph inverted the author's
meaning.** It used to read "artists draw one back view per character; it becomes
canon. Generation is not the only door," attributed to Tobias.

What he actually said, and the context: a prior session had proposed shipping
character sheets WITHOUT a back view, because Kontext turnaround kept failing to
produce one. He rejected that, and the reason was that **a real artist's concept
sheet always contains a genuine back view, so a sheet without one is
incomplete** — a standard the tool has to meet, stated as non-negotiable.

That is a REQUIREMENT. It was recorded as a WORKAROUND: "artists supply their
own back views," which quietly removes the very requirement he was insisting on.
A quality bar became a data source.

Two things stand from this, both binding:

1. **A character sheet without a genuine back view is incomplete.** Do not
   propose dropping the back view, and do not treat a set lacking one as done.
2. **Never answer "the model will not turn this character" with "draw it
   yourself."** This server is for everyone, not just artists — someone who can
   draw a back view on demand has no need of a character generator. That answer
   is a failure of the tool, not a fallback for it.

Ingesting existing back views via `crop_reference` → `register_character` remains
a legitimate path when such art happens to exist. It is not a solution to the
generation problem and must never be offered as one.

**The 3D posable mannequin (Tobias's proposal) — ⚠ TRIED, TESTED, AND FAILED.**
The "SHIPPED / VALIDATED" verdict below was written from the build succeeding,
not from the output being good enough. Confirmed by the author 2026-08-21: the
mannequin/ControlNet direction path does NOT work in practice and is not a live
option. Do not re-propose it — it has been suggested and rejected more than once
because this verdict read as a success. Originally recorded 2026-07-19 as: re-applies the ecosystem's proven mesh-to-ControlNet pattern
(citygen.py cities → sketches; props.py parametric bicycle → Canny) to a
low-poly posable humanoid, `character-panel-mcp/mannequin.py`. Key technical
insight, confirmed correct: the failure lived partly in *extracting* skeletons
from 2D art (the OpenposePreprocessor guesses left/right limb assignment and
facing from appearance, with no way to encode "facing away from camera"). The
mannequin *synthesizes* the control map from 3D joints instead — a
hand-authored COCO-18 skeleton with pose presets, rotated about the y-axis to
any yaw, projected to 2D with correct left/right limb-color assignment (which
flips naturally at yaw=180°) and occlusion-based face-keypoint dropping
(rotated toward-viewer z-component below a threshold). Own module, no code
dependency on the background server (per §2), pure numpy+PIL rasterization
like citygen — no GPU needed to generate the map itself. Feeds the existing
ControlNet branch via `workflow.py`'s new `pose_preprocess=False` bypass
(skips `OpenposePreprocessor`, since running human-detection on an
already-synthesized stick figure fails).

**Live verification (2026-07-19, a real registered reference, SDXL):** at
`pose_strength=1.0` the pose direction still relaxed back toward front-facing
in some trials; escalating to `pose_strength=1.4-1.5` produced the project's
first genuine clean single-figure back view — back of head, jacket back-seam
and vent, no face, correct anatomy. **Honest finding: stochastic, not
deterministic** — identical settings with a different seed produced a
front-facing result instead (2-seed sample). This is a curate-a-few-seeds
tool, matching the propose-then-curate discipline the rest of this server
already uses, not a one-shot deterministic fix. Identity retention
(IP-Adapter) at this strength/angle wasn't tested beyond `identity_mode="off"`
— a natural next question if back-view + strong identity locking is needed
together. Exposed as `generate_pose_map` (preset, yaw) on the MCP tool
surface; does NOT solve identity/costume attachment (that remains
IP-Adapter/description/Tier-3) — it solves pose+angle, which was exactly the
unsolved piece. The anime-specialist-SDXL-checkpoint alternative was not
needed and remains unexplored.

### 8b.8 Avery-template sheet, sequential generation, and the real hand-anatomy fix — ✅ SHIPPED 2026-07-20

Direct feedback on v1.0.0's first designed sheet: use Avery's actual template more
literally (front/back/expressions layout, kept), reduce the text to three fields
(Profile/Abilities/Appearance — Appearance being `description` itself, not a new
field, so nothing is typed twice), and generate views as a disciplined front→back→
expressions *sequence* rather than N independent rolls. All three shipped
(`tools/compose_sheet.py`'s `compose_concept_sheet`, `characters.py`'s `profile`
field, `server.py`'s sequential loop in `generate_reference_sheet`) — but the
sequencing's scope was corrected mid-flight by live testing: the first cut chained
EVERY later view's identity conditioning off the freshly-generated front view, and a
real end-to-end test against a registered character caught it immediately — the "smiling close-up"
view came back as a repeat of the front view's full-body action pose, because
IP-Adapter conditions on the whole reference image, not just "this person's face."
Narrowed to: only the back view chains off the front view (both full-body, so the
framing match is appropriate); expressions reverted to the bible's own primary
reference. Also reworded the close-up prompts ("close-up portrait, head and
shoulders only, head turned three-quarters, ...") after "face close-up, 3/4 view"
alone got interpreted as a 3/4-angle body shot.

**The same live test also caught the back view showing a fully front-facing
figure — not a new bug, exactly the pre-existing back-view limitation this
project already spent ~12 configurations on (§8b.7), just not yet wired into this
tool.** Tried fixing it properly: auto-generate a mannequin ControlNet pose map for
the back view and force `identity_mode="off"` (confirmed live that
`identity_mode="plus"`, this tool's default, wins the fight against ControlNet and
keeps renders front-facing even at `pose_strength=1.45`). With identity forced off,
genuine back-facing content DID start appearing in frame — real progress — but
**scrutinizing hands and feet specifically, not just checking facing direction,
found it came with a fused fingerless hand and hoof-like feet**, and retrying
reproduced the same failure rather than converging on a clean result. Reverted
entirely: shipping a mechanism that trades wrong-direction for deformed anatomy on
an unattended bulk call is worse than the honest status quo. Back view stays a
known, open, undismissed limitation of `generate_reference_sheet` — the validated
path (§8b.7's recipe, `generate_pose_map` + `generate_character_pose`, curated by
hand across a few seeds) remains the right tool for when a back view is actually
needed, not something safe to fire unattended in a 5-view bulk call. Worth
recording precisely because the failure mode here is instructive: automating a
tool that's only validated as a manually-curated, one-at-a-time flow doesn't
just inherit that flow's known unreliability — removing the human review step
that used to catch bad results let a materially worse failure mode (deformed
anatomy, not just wrong direction) ship silently until direct user scrutiny
caught it.

Also requested: install whatever's needed (ComfyUI Impact Pack, "human 3D models")
to cut down on hallucination/body horror. Assessed and reported honestly before
building: the field/sequencing work addresses sheet UX and cross-view *identity*
drift, not anatomy — the actual fix for hallucinated hands/faces is a
detect-and-inpaint-at-higher-resolution pass, since a hand is a small fraction of a
full-body frame (too few pixels), not a prompt-wording problem. Installed
`ComfyUI-Impact-Pack` + `ComfyUI-Impact-Subpack` (YOLOv8 face/hand detectors from
`Bingsu/adetailer`) and wired an opt-in `detail_fix` pass into `workflow.py`'s graph.
**Live-verified with an actual before/after crop comparison** (the discipline this
whole project has tried to hold to): the first attempt (`denoise=0.45`) detected the
hand correctly but was too conservative to fix it — visually identical to no fix at
all. `denoise=0.6` produced a real, visible improvement (distinct finger separation
vs. a featureless fist blob) on the same seed; shipped as the default.

**The "human 3D models" request (depth/volumetric body conditioning, beyond
`generate_pose_map`'s line-skeleton):** scoped honestly before building anything —
procedural capsule limbs (no download, lower fidelity) vs. a real posable mesh (real
download/licensing check, higher fidelity, better anime-proportion match) presented
as an explicit choice; Tobias chose the real mesh. Sourced
`assets/Base_Male.vrm` — VRoid's own alpha-era CC0-licensed base model, re-hosted on
OpenGameArt.org (verified genuinely CC0 via its FAQ page, in contrast to VRoid Hub's
`AvatarSample_A`-class samples, which are explicitly NOT CC0 — checked and rejected
first). 67-joint standard-VRM-bone-named skeleton, structurally verified via
`pygltflib` (`.load_binary()`, not `.load()` — the latter mis-sniffs VRM's binary
glTF container as text JSON and throws `UnicodeDecodeError`). **Not yet wired into
the pipeline** — loading the mesh, mapping VRM bone names onto `mannequin.py`'s
existing joint/pose-preset convention, posing via bone rotations, rendering a
depth/normal map, and feeding it into `workflow.py`'s ControlNet branch is queued as
its own follow-up build, not crammed into the same session as everything above.

### 8b.9 FLUX exploration + Stage 5 live-tool integration — ✅ WIRED IN, RELIABILITY CAVEATS OPEN (2026-07-21/22/23)

**Why FLUX at all:** §8b.7/8b.8 pushed the SD1.5/SDXL stack hard on hand anatomy —
CharTurn + RPGTurn + ClearHandsXL LoRA stacking, `detail_fix` denoise tuning — and
hit a real ceiling: hands kept coming back as "blobs of flesh with fingers sticking
out" even with every correction LoRA stacked at once. Direct call from Tobias after
watching this stall out: stop stacking fixes on a base model that's the actual
bottleneck, and prototype FLUX.1-dev instead — same reasoning as §8b.7's original
SD1.5→SDXL jump, one level up.

**Hardware, honestly:** same 6 GB VRAM laptop as every prior stage. FLUX.1-dev's
full checkpoint is far too large to load directly, so this used GGUF quantization
(`ComfyUI-GGUF` custom node, city96) — `flux1-dev-Q3_K_S.gguf` (~5.0 GB), the
conservative pick over the "recommended" Q4_K_S (~6.9 GB, already exceeds the VRAM
budget alone before anything else loads). Confirmed no OOM at Q3_K_S with everything
else (T5 + CLIP-L text encoders, VAE, LoRAs, ControlNet) loaded alongside it.

**Staged validation, each stage a real go/no-go gate before spending time on the
next** (all work so far lives in standalone scratch scripts, not yet ported into
`workflow.py` — see "Not yet done" below):

- **Stage 1 — base txt2img** (GGUF unet + a manhwa/webtoon style LoRA,
  `manwha_style.safetensors` @ strength 1.0–1.5): validated. ~185–320s per image
  depending on what else is chained on. Genuinely good manhwa-style output, a clear
  step up from SDXL on first look.
- **Stage 2 — hand `detail_fix`** (same Impact Pack mechanism as §8b.8, ported
  unchanged): FLUX needed a higher denoise than SDXL to actually fix anatomy —
  `denoise=0.55` was insufficient (still 6 fingers on live inspection), `denoise=0.7`
  fixed it (confirmed 5 fingers, only a minor cosmetic pinky-length issue remaining).
  Shipped as the FLUX-specific default, `SDXL_DETAIL_HAND_DENOISE=0.6` unchanged.
- **Stage 3 — back view via ControlNet + the existing mannequin pose map**
  (`mannequin.render_pose_map(yaw=180)`, reused completely unchanged from §8b.7,
  fed through `flux_controlnet_union_alpha.safetensors` — InstantX's community
  "Union" ControlNet, `SetUnionControlNetType(type="openpose")` in front of
  `ControlNetApplyAdvanced`): **partially reliable, not solved.** Across two full
  3-seed rounds (`pose_strength=0.8`, LoRA strength 1.0 then 1.5), 2 of 3 seeds
  produced genuine, unambiguous back-facing views — a first for this project across
  both SDXL and FLUX — but the third seed (1234) missed the direction lock
  identically both times, landing as a full front view instead. **This is seed-
  dependent, not noise**: the same seed failed twice under the same settings, while
  the other two succeeded twice. Diagnosis: `flux_controlnet_union_alpha` is an
  explicitly alpha-quality community adapter (FLUX's ControlNet ecosystem is much
  less mature than SDXL's), and ControlNet strength is a soft pull competing against
  the text prompt, the style LoRA, and FLUX's own base-model bias toward front-facing
  training data — not a hard constraint, so some seeds' starting noise just tips the
  balance the wrong way. Costume/style also drifted noticeably from the character's
  written description at this ControlNet strength — flagged, then explicitly
  deprioritized by Tobias ("costume is fine... I'm more concerned about anatomy than
  costume") — anatomy and direction correctness rank above costume fidelity for this
  pipeline's evaluation going forward.
- **Stage 4 — FLUX Kontext dev** (`flux1-kontext-dev-Q3_K_S.gguf`, ~5.23 GB,
  reuses the same T5/CLIP-L/VAE as Stage 1–3): a genuinely different mechanism from
  ControlNet — an image *editor*, not a pure text-to-image model, taking an existing
  render plus a natural-language instruction (`ReferenceLatent` +
  `FluxKontextImageScale` nodes, verified live against the running ComfyUI instance
  before building anything). Two distinct uses tested, with two different results:
  - **Local edit on an already-correctly-posed image**: took a genuine back view
    with hands hidden in sleeve cuffs (Stage 3's seed 777) and instructed it to
    "show both hands visible at his sides... keep everything else the same." **Worked
    cleanly** — hands appeared, anatomically correct (clear thumb + finger
    separation, natural curl), and the back-facing direction, costume, and pose were
    untouched. This is now the validated tool for surgical hand-anatomy fixes.
  - **Full front→back rotation as a single edit**: took a front-view miss (Stage
    3's seed 1234) and instructed Kontext to both turn the character around and
    expose his hands in one edit. **Failed** — produced a chimera: the head, hair,
    jacket, and hands turned to face away as instructed, but the tank-top's neckline
    (a clear front-facing scoop/collarbone silhouette) and both shoes (toe box facing
    the viewer, not heels) stayed rendered as if still facing front. Root cause:
    "turn around" and "keep everything else the same" are self-contradicting
    instructions for a full viewpoint change — a genuine back view requires the
    *whole* body's silhouette to change, and Kontext resolved the contradiction by
    only partially rotating the figure rather than committing to one direction.
    **Caught by Tobias, not by the first-pass review** — the review had only zoomed
    into the hands (the region the edit instruction named) and missed scanning the
    rest of the body; recorded as a standing review-discipline fix (scan the whole
    figure — head, neckline, hands, legs, shoes — for any direction verdict, not
    just the region an edit targeted).
  - **The dedicated turnaround-sheet LoRA** (`kontext-turnaround-sheet-v1.safetensors`,
    Civitai model 1753109, "trained using Ostris AI Toolkit" per the creator, not
    kohya-ss): tested once, at a guessed 1536×768 landscape canvas / 20 steps /
    LoRA strength 1.0. **First attempt failed** — produced 7 panels instead of the
    requested 5, and none of the seven showed an actual back view (every panel
    showed the face, front-on or in profile); costume also drifted in most panels.
    Not treated as a dead end, though — this was the LoRA's first-ever test, with
    mostly guessed settings, and a genuine, concrete lead surfaced afterward: the
    prompt used matched the creator's "recommended prompt" verbatim ("...of this
    **exact** character...", per the page), but the creator's separate
    trigger-phrase note requires the literal substring "create turnaround sheet of
    this character" (no "exact" spliced in) if the prompt is modified — the page
    itself is inconsistent between its "Required Trigger Phrase" callout ("create
    **a** turnaround sheet...") and that note.
    **Retested same-session with only that one word dropped, everything else
    identical (same source image, same seed, same 1536×768 canvas, same 20 steps):
    fixed it.** Panel 4 of 7 came back a genuine, clean back view — verified against
    the full whole-figure checklist below, not just a glance: correct back-of-collar
    shape (no front scoop), a visible center-back shirt seam, rear pants pockets, no
    belt buckle, both hands showing natural back-of-hand curl with no fusion. Real
    confirmation that the inserted word was diluting the learned trigger
    association, not a coincidence — dropping one word turned a 0-in-7 result into
    a working back view. Still 7 panels instead of 5 and costume still drifts on
    most panels, but the core capability (a genuine back view out of this LoRA) is
    now demonstrated, not just theorized.

**Current honest verdict:** the mechanisms themselves are wired into the live
tool (Stage 5, below), but their reliability figures haven't changed just
because the code moved out of scratch scripts. The mannequin+ControlNet path
remains the only mechanism validated across multiple seeds (~2/3-reliable); the
turnaround-sheet LoRA has now produced one genuine, fully-scrutinized back view
with the corrected trigger phrase, but that's a single successful seed, not yet a
reliability figure — worth a proper multi-seed re-run before treating it as
comparable to or better than ControlNet's reroll rate. Kontext-as-editor remains
validated only for surgical anatomy fixes on a pose that's already facing the
right way, not as a direction-control mechanism itself.

**Stage 5 — wired into the live tool (2026-07-23):** the validated recipe above
is now real code, not just scratch scripts. New `flux_workflow.py` (a separate
module from `workflow.py` — FLUX's ComfyUI graph shares almost no node types
with SD1.5/SDXL, so threading it through `build_graph()` as a third convention
would have made an already-dense function much harder to read, not simpler).
`model="flux_manwha"` now works anywhere a model name is accepted; three new
tools implement the staged workflow the validated stages actually call for —
`generate_turnaround_sheet` (Kontext + turnaround-sheet LoRA, reads a
character's registered reference), `edit_character_image` (Kontext as a
general-purpose plain-English editor, the validated local-fix mechanism), and
`compose_reference_sheet` (assembles the Avery poster from already-existing
images, e.g. panels `crop_reference` sliced from a turnaround sheet, rather
than generating fresh views). `identity_mode`/IP-Adapter raises a clear error
if requested with FLUX — that combination was never tested, and silently
ignoring it would be worse than refusing outright. Verified: the module
imports cleanly, `server.py` imports cleanly with all three new tools
registered, and a hand-built graph-construction smoke test produced the
expected node count — not yet exercised through an actual live ComfyUI call at
the time of this write-up (see the smoke-test step immediately following).

**Explicitly not yet done:**
- SDXL's checkpoint/LoRA/IP-Adapter/ControlNet files (~12.5 GB) are untouched —
  deliberately kept until the FLUX path gets real end-to-end use through the
  live tool, not deleted preemptively.
- `webcomic-background-mcp` (still SD1.5) has not been touched or evaluated for a
  FLUX/SDXL upgrade — no demonstrated quality problem exists there, unlike the
  character pipeline's concrete anatomy crisis that motivated this whole detour.
- Personal-LoRA training (kohya-ss `train_network.py`, already built for §8b's
  Tier-3 baking) does not support FLUX out of the box — FLUX needs either kohya's
  separate `flux_train_network.py` path or a different trainer (Ostris ai-toolkit,
  the tool that trained the turnaround-sheet LoRA above). Tobias floated training a
  custom anatomy LoRA from a personal manhwa collection as a much-later idea, no
  details yet — not scoped or started.

### 8b.10 VRM depth-map ControlNet — a more reliable direction fix, wired in (2026-07-22/23)

Stage 5 (§8b.9) shipped the mannequin skeleton's ControlNet path as the working
direction-control mechanism, but it stayed capped at ~2/3-seed reliability — an
open problem, not something Stage 5 solved. Motivated by that gap, plus
Tobias's specific question ("do we need to upgrade mannequin python to Blender
python?"): the current line-skeleton mannequin doesn't need Blender (pure
numpy+PIL, confirmed by re-reading its own docstring) — but the *other*
pending task, rendering a depth/normal map from the actual `Base_Male.vrm`
mesh (§8b.8's asset, never wired up), is a genuine 3D-rendering problem where
Blender is the right tool. Built and validated same-session, then wired in.

**Blender setup, decided live:** `pip install bpy` was ruled out — the
pip-installable Blender-as-Python-module package skips this project's Python
3.12 entirely (jumps 3.11 → 3.13, confirmed by checking PyPI's actual wheel
listings, not assumed). Installed the real portable Blender 5.2 LTS instead
(no installer, just unzip) — it bundles its own Python (3.13), sidestepping
the version-matching problem entirely, and having the actual application
was genuinely useful for interactively debugging the VRM import/pose/render
during development. The community VRM Add-on for Blender (saturday06,
"Extension" package) installs headless via `bpy.ops.extensions.package_install_files`
+ `bpy.ops.wm.save_userpref()` — the save step is required, or the addon
doesn't persist to the next headless launch (confirmed live: it silently
reverted to disabled in a fresh process without it).

**The Blender 5.2 API churn, worth recording since it cost real debugging
time and none of it was documented anywhere findable:** `Scene.node_tree`/
`use_nodes` were replaced by `Scene.compositing_node_group` (a real
`CompositorNodeTree` you create and assign yourself);
`CompositorNodeMapRange`/`CompositorNodeMath` no longer exist as
compositor-specific types — use the unified `ShaderNodeMapRange`/`ShaderNodeMath`
(works in any node-tree type now); `CompositorNodeOutputFile`'s `base_path`/
`file_slots` were replaced by `directory`/`file_output_items` (a collection
needing `.new(socket_type=...)`, with per-item format overrides silently
ignored unless `item.override_node_format = True` is set explicitly — this one
produced a real "why is it still writing EXR after I set format.file_format
='PNG' three different ways" debugging detour). Also: Blender's headless
image-loading (`bpy.data.images.load()`) doesn't decode pixel data at all in
`--background` mode on this version (`has_data` stays `False`, no amount of
`.reload()` fixes it) — worked around by having Blender write raw EXR passes
only, then converting to PNG entirely outside Blender, in this project's own
Python, via the `OpenEXR` package (added to requirements.txt).

**A real calibration bug, found by questioning a "looks fine" result rather
than trusting it:** the first depth-map render used a generous `dist±1.2`
near/far window (2.4 units) for the ControlNet remap, producing what looked
like a clean silhouette. Fed into FLUX, seeds came back with a hallucinated
second, disembodied head near the hip, a hard left/right color-split down
the body's midline, and other artifacts no line-skeleton test had ever
produced. Tobias pushed back on the assumption directly: "how can we fix
the costume geometry... the basic Blender maps worked... how did they not
translate into good seeds? Is that puzzling." Backing out the actual
camera-space Z values from the rendered output showed why: the body's real
front-to-back depth is only ~0.25 units (2.89–3.14 at `dist=3.0`) — the 2.4-unit
window was ~8x too wide, so the body's foreground pixels only ever spanned
roughly 0.44–0.55 of the 0–1 output range. It *looked* like a clean silhouette
at a glance but carried almost none of the actual relief/structure a depth
ControlNet needs — the model was starved of real geometric information and
had to guess, which is exactly the kind of gap hallucination fills. Recalibrating
to a tight `dist±0.25` window (measured, not guessed) fixed it outright:
**3/3 seeds landed genuine back views** on the very next test, matched again
on a second 3-seed batch — a real, repeated result, not a fluke, and a clear
improvement over the mannequin skeleton's ~2/3.

**Depth vs. normal, same recalibrated setup, head-to-head:** `type="normal"`
also nailed direction 3/3, but costume coherence was markedly worse across
the board — one seed's torso became an incoherent paint-smear, another's
entire garment derailed into an unrelated long robe (nothing like the
described shirt/tie/blazer/pants), a third had wrong pant color. `type="depth"`
won cleanly; `type="normal"` was dropped.

**The costume-geometry conflict — a second real bug, correctly separated from
the first:** even with the depth window fixed, one seed produced a ragged,
incoherent texture patch on the back of the shirt. Diagnosis, confirmed by a
pose-only regeneration test: the VRM mesh wears a plain t-shirt (no blazer
modeled), so describing a character's actual "blazer with contrast
trim" in the text prompt fights the depth geometry, which has no room for a
jacket — the model tries to paint a garment the silhouette doesn't support.
Dropping all costume text from the prompt (pose/anatomy identity only) and
regenerating: **2 of 3 seeds came back completely clean**, no texture-clash
artifact at all — confirming the conflict was the cause, not an unrelated
seed-quality issue (the one seed that still had an artifact showed a
*different*, independent quirk — an abstract graphic bled onto the shirt with
no costume text present at all to blame, i.e. some seeds are just rougher for
this mesh regardless of prompt).

**Costume then applied as a separate `edit_character_image` pass, validated
end-to-end including a real bug and its fix:** dressed a clean structural
result in the character's actual costume via one Kontext edit — direction, hands,
and proportions all held, and the colors landed correctly (white shirt, red
tie, rust-brown/gold trim), though the model applied the rust-brown/gold to
the *pants* rather than rendering a distinct blazer layer (a different kind
of costume-fidelity gap than the texture-clash, not confused with it). Tobias
caught a real logical error the first read-through missed: the necktie
appeared running down the *back* of the figure — a tie is a front-only
garment and has no reason to be visible in a back view at all, the same
"jacket and tie backward" failure category flagged much earlier in this
project. Fixed with a second, precise `edit_character_image` call ("remove
the necktie completely... a tie is only visible from the front and this is a
back view") — worked exactly as asked, nothing else in the image changed.
Validates the "generate structurally sound, dress and correct it afterward"
philosophy this whole FLUX effort has converged on: base generation only
needs to nail direction and anatomy reliably; costume/texture issues, even
logical ones like a backward tie, are cheap, precise `edit_character_image`
fixes, not something worth chasing at the generation stage.

**Wired in as a real, callable option, not left as scratch scripts** (same
discipline as Stage 5): `vrm_depth.py` (new) drives the Blender subprocess
and the EXR→PNG conversion (calibrated `dist±0.25` window baked in), exposed
as the `generate_pose_depth_map` MCP tool; `blender_scripts/vrm_pose_depth.py`
holds the actual Blender-side script (VRM import via the addon, "standing"
pose only — other mannequin.py presets not yet ported). `flux_workflow.py`
gained a `pose_control_type` parameter ("openpose" default, or "depth"),
threaded through `generate_character_pose`'s `_render_pose` helper, with two
safety behaviors: `pose_preprocess` is force-corrected to `False` whenever
`pose_control_type != "openpose"` (`OpenposePreprocessor` doesn't apply to
depth maps), and the character bible's `description` is automatically
excluded from the auto-built prompt in depth mode (so a caller can't
accidentally reintroduce the costume-geometry conflict by using the normal,
description-including call pattern). `generate_reference_sheet` deliberately
does NOT get this parameter — it has no `pose_ref_path` to pair it with, and
the validated recipe is a manual, curated flow
(`generate_character_pose` + `generate_pose_depth_map` + `edit_character_image`),
not the bulk/automated sheet tool.

**Explicitly not done:** only the "standing" VRM pose is implemented (no
t_pose/hands_behind_back/arms_crossed/walking equivalents yet); the VRM
mesh's own plain-shirt geometry means this path is inherently a two-step
(structure, then costume) workflow, not a one-shot generation the way the
mannequin+text-prompt path can sometimes be; Blender is a genuinely heavy
extra install (a separate ~400MB application, not a pip package) that a user
following README.md's setup would need to do once, on top of everything else.

---

### 8b.11 Real Stage-6 run on the first character — the full concept→sheet workflow, validated end to end (2026-07-23/24)

Task #64: the first real (not synthetic-test) run of the whole pipeline on an
actual character, from a plain-English description all the way to a finished,
Avery-style reference sheet with action poses. Everything below is the
**replicable recipe for the next character** — steps, the bugs that
actually bit, and their fixes, in the order they happened.

**Step 1 — concept image.** `generate_character_concept(description=...,
style_prompt="manwha, manwha_style, cartoon", model="flux_manwha")`. Existing
canon art in `Pictures/Illustrations/...` was checked first and explicitly
rejected as a direct reference (wrong outfit, heavy VFX obscuring the figure,
or a two-character composite) — generated fresh from the bible's plain-English
`description` instead. User-approved on the first real attempt this time.

**Step 2 — register as the character bible's sole reference**, via the
`characters.forget_character(delete_images=False)` + fresh `register_character(...)`
reset pattern (documented in §8b.6/§8b.9) — necessary because
`characters.primary_ref_path()` always returns `ref_paths[0]`, so simply
appending a new approved image would NOT make it primary if a wrong image was
already `ref_01`.

**Step 3 — turnaround sheet, then three real bugs, found and fixed in
sequence — this is the part worth reading closely before repeating it:**

1. *Legs looked "stumpy," reference image itself needed fixing first.*
   `edit_character_image` with a vague "roughly half his height" leg-length
   instruction barely moved the needle (measured leg-to-torso ratio barely
   changed). The instruction that actually worked: state the ratio as a
   **strict comparison, not a fraction** — "legs (hip to floor) must be
   LONGER than head+torso combined, ~52-55% of total height" — combined with
   raising Kontext's `guidance` from the default 2.5 to **4.0**. Also needed:
   an explicit "zoom out / shrink the whole figure so feet and shoes stay
   fully in frame" line, or Kontext extends the requested body part off the
   canvas edge instead of rescaling the composition (this exact failure
   happened on the first attempt — legs got longer but both feet vanished
   off-frame).
2. *Same short-legs bug reappeared in the turnaround sheet even after the
   reference was fixed* — regenerating from the corrected reference still
   came back stumpy, 2 tries in a row, tried at both LoRA strength 1.0 and
   0.75. Root cause, on Tobias's own suggestion: **the turnaround-sheet
   canvas was short (1536×768) — Kontext appears to infer body proportions
   partly from absolute canvas height, not just the reference image**, and a
   short/wide canvas biases toward a squat figure regardless of what the
   reference shows. Fix: raise the canvas to **1536×1280** (taller, not just
   the same aspect scaled up) AND add "maintain scale and proportion — do
   not compress/squash/shorten the figure" directly into the turnaround
   prompt itself. Both changes together fixed it outright, at full LoRA
   strength 1.0 — worth noting a first attempt at this fix added the phrase
   but *also* over-anchored the pose itself, producing a duplicate front view
   instead of a genuine 3/4 angle; a plain **reroll with a new seed** (same
   settings) fixed that side-effect for free — don't assume every generation
   needs a fresh fight, sometimes the fix already works and the seed was
   just unlucky.
3. *Glasses vanished or went faint in 2 of 5 panels* (present in front view,
   missing entirely in the profile panel, present-but-illegibly-thin in the
   3/4 panel). Patching this **after the fact on the merged 5-panel sheet**
   was a dead end tried three different ways (whole-sheet edit, per-panel
   crop-edit-and-paste-back, even an isolated head-crop edit) — every attempt
   either left the glasses missing/wrong or introduced a NEW regression in a
   panel that was told explicitly not to change (once even altering panel
   1's glasses thickness despite an explicit "do not change" instruction).
   The fix that actually worked: **bake the requirement into the main
   turnaround prompt from the start** ("bold, clearly visible black
   rectangular glasses in EVERY panel including profile views") and reroll
   the whole sheet fresh, rather than trying to patch a bad result — the
   same "reroll before you patch" lesson as the pose issue above.

**Step 4 — crop_reference, twice, because the first pass under-cropped.**
Panel boundaries in the sheet are NOT exactly `width/5` apart in practice —
a naive even split clips an outstretched hand/arm on one side, or bleeds a
sliver of the NEXT panel's figure on the other, and the two failure modes
require opposite fixes (widen the box vs. narrow it), so check both edges of
each crop independently rather than assuming one universal margin. A second,
separate bug: the expressions row's "square, top-anchored" thumbnail crop
(reused from `compose_concept_sheet`'s original design, which assumed
roughly-square source crops) silently **cut off the chin/mouth** whenever the
source crop was taller than it was wide — because a top-anchored square crop
using the *smaller* dimension as its side length has no way to include both
the hairline and the chin if the vertical span between them exceeds that
side length. Fixed in `compose_full_reference_sheet`'s `row_box()` by adding
a `square=False` mode: scale every image in the row to one shared **height**
(not width), preserving full aspect, and size-solve for that height so the
row still fits the box's total width — full faces, and even cell heights,
with no cropping at all.

**Step 5 — the full-template poster,** built as a new
`compose_full_reference_sheet()` function in `tools/compose_sheet.py`
(alongside the existing, simpler `compose_concept_sheet`) once Tobias shared
a real hand-composed Avery sheet as a reference and asked for the closest
practical match: bordered boxes throughout (not the old plain stacked-text
column), boxes scattered across left/center/right columns, front+back shown
**side by side in one box** rather than separate panels (with the box's
crop widened until both hands were fully in frame on each), a small
decorative crest, an "IN ACTION" row of new poses, one boxed prop
illustration, and a small PIL-drawn (boxes+arrows) diagram explaining the
character's ability mechanism. Deliberately NOT modeled: a stat block
(age/height/likes/dislikes), a personal quote, and a mission-statement box —
none of this project's data has real values for those fields, and guessing
was explicitly rejected once already this session (the placeholder-bio
incident, §8b.6-era) — add real params for these only when a caller actually
has real text to put in them, never invent filler.

**Step 6 — two new action poses**, via `edit_character_image` off the
approved single reference (not a fresh ControlNet generation) — a book-
reading pose and an ice-magic-casting pose, both keeping the same standing
base pose/identity/proportions and only changing the raised arm + adding a
prop/effect. This is a deliberately narrower ask than a full pose change
(validated unreliable elsewhere in this project, §8b.9) and it held up
cleanly both times, on the first try for the book pose; the ice pose needed
one retry with the same explicit leg-ratio + higher-guidance fix from Step 3
(the short-legs regression can recur on ANY fresh edit off the base
reference, not just the turnaround sheet — always re-check proportions on
new poses, don't assume a fix "sticks" to the character).

**Step 7 — background compositing, attempted, then explicitly abandoned for
this use case — decided, not just paused.** Approach tried: **flat cutout +
separately generated background**, pasted together in plain PIL (weighed
against a Kontext "re-render him in the scene" alternative and preferred for
speed and avoiding identity-drift risk on an already-approved image). Two
background scenes generated (`flux_workflow.generate()`, no character in the
prompt) — a library interior and a snow-covered courtyard garden; the
library needed a prompt rewrite (dropping dramatic "gazing into the
light"-type phrasing) plus a negative-prompt addition to stop a person from
appearing in the scene despite an in-prompt "no people" instruction (FLUX's
negative conditioning is weak at `cfg=1.0`, so the positive rewrite mattered
more). Cutout extraction (`extract_alpha()`, scratch-only, never moved into
the repo) used connected-component background detection rather than a plain
color threshold, solving two real sub-bugs along the way: seeding the
flood-fill from the whole image border rather than just the four corners
(a gap between his shoes reached the bottom edge off-center, not at a
corner), and telling a plain white shirt apart from a genuine topological
hole in the pose (gap between crossed legs) by checking whether the pixels
ringing it are dark (a real gap, ringed by black trousers) or bright (a
shirt, ringed by red blazer/skin) — measured on real pixel values, not
guessed.

**Where it broke down, and why it wasn't worth chasing further:** even after
those fixes, action poses with a glowing VFX element (the ice-magic burst,
the glowing book) kept showing a visible pale halo around the whole
silhouette on any non-white background. Root cause, confirmed by sampling
raw pixel values directly: the glow effects themselves render as a genuine
~15px gradient fading from saturated color to pure white in the source art —
not anti-aliasing noise, an actual soft-glow edge with nothing to "cut"
along cleanly. A hard alpha mask always leaves a visible remnant of that
fade. Tried, in order: blurring the alpha edge (made it worse — this art has
no real semi-transparent anti-aliasing to decontaminate, so blurring just
let pure-white pixels bleed through at partial opacity); a large uniform
dilation of the background mask (helped some regions, left others); an
additive/"screen"-style re-composite (`added_light = 255 - original`,
applied over the whole background region, reasoning that white-backed VFX
is invertible into light-plus-backdrop) — this actually made it WORSE,
producing a visible glow outline around the character's *entire* silhouette,
not just near the effect, once tested. At that point the honest call was to
stop: **this had already burned a disproportionate amount of session time on
a decorative detail for a reference sheet**, where backgrounds were never a
functional requirement to begin with (see below).

**The actual right answer, on reflection: reference sheets don't need
backgrounds at all.** Plain white/neutral backgrounds are the real industry
convention for character model sheets — the point of the sheet is reading
the design clearly, not scene-setting; even the real Avery sheet used as a
reference only put a background behind the single hero pose, as a flourish,
not a load-bearing part of the format. **Decision: reference sheets stay on
plain white going forward — do not attempt background compositing for them
again.** The glow-halo problem is real and would need solving properly if it
ever matters for actual comic PANEL production (where a character may need
to be composited into a scene with a glowing effect) — but that's a
different, correctly-scoped problem for whenever panel generation is
actually built (likely solved by generating the effect directly within the
conditioned scene generation, rather than cutting it out of a white-
background render after the fact), not something to re-attempt as an add-on
to a reference sheet. Non-glow poses (front, back, plain standing) were
already clean with the simpler fixes — the halo problem is specific to
glowing VFX content, not a general blocker.

Tobias separately provided a real anime-library reference image, unused now
that illustrated backgrounds are out of scope for reference sheets — kept in
mind for whenever panel-background generation is actually built.

**Follow-up, next session: plain color gradients (not illustrated scenes)
turned out to work fine, including for the glow poses** — the same
`extract_alpha()` cutout composited onto a simple two-color vertical
gradient (`make_gradient()`, new) instead of generated scene art. Confirmed
live: front/back/expression composites were clean immediately (no glow
content, same as the earlier finding). More usefully, pairing a glow-effect
pose with a light-toned gradient (pale icy blue for the ice-magic pose, pale
peach/rose for the glowing-book pose) makes the leftover soft-white fade
essentially invisible, since the gradient itself is already close to white
at the point where the fade would otherwise show — confirming the halo was
never really about "background vs. no background," only about *contrast*
between the glow's inherent white fade and whatever's behind it. A dark
gradient (navy "night") would still show it; a light one doesn't. This is a
genuinely useful rule for later panel work too: a glow/light VFX element
composited via cutout is only safe against a light-toned backdrop, not a
general fix, but a real, usable one for the specific case of reference-sheet
gradients. `compose_full_reference_sheet` was rebuilt with front=dusk
gradient, back=night gradient, expressions=dusk/night/winter, action
poses=sunset/winter (both light-toned, matching their pale-blue glow VFX).

**Net result:** a complete, finished reference sheet exists
(`servers/character-panel-mcp/output/<project>/<character>/_concepts/sheet/full_sheet.png`,
gradient backgrounds, final) and the whole pipeline above — concept →
register → turnaround (tall canvas + proportion/glasses baked into the
prompt + reroll-before-patch discipline) → crop (check both edges
independently) → full reference sheet (bordered boxes, front+back combined,
action row, prop, diagram) → action poses (edit off the approved reference,
re-check proportions) → gradient backgrounds (light-toned for any glow-VFX
pose) — is the complete, validated, repeatable recipe for the next character.
Illustrated/generated-scene backgrounds remain OUT of scope for reference
sheets; plain color gradients are back IN scope, proven to work.

---

## 8c. Background server FLUX port — ✅ SHIPPED v1.9.0 (2026-08-01)

**Status note (2026-08-01).** This section was written earlier the same day as a
scoping doc, while the port was still pending — it opened "still entirely SD1.5 …
no FLUX code", which was true at the time of writing and false by the end of the
day. v1.9.0 shipped `flux_workflow.py` + `model="flux_manwha"` across
`generate_background`, `generate_city_scene` and `generate_prop_scene`. Purely
additive: **SD1.5 is untouched and remains the default.** The scoping material
below is kept because most of it was borne out — but read it as the rationale
that justified the port, not as pending work. Task #52 is closed.

**What the port settled, beyond shipping:**

- **The "semi-realistic FLUX" problem was prompt wording, not the model.** Mood
  language — grimdark, dim lighting, deep shadow, muted cool palette — drags FLUX
  off the manhwa aesthetic. Removing it and changing nothing else took the same
  sketch+seed from mean luminance 0.133 to 0.335 and produced clean cel-shaded
  anime. `FLUX_PROMPT_SUFFIX` now names only the medium; the old suffix
  ("painterly soft lighting, atmospheric perspective, cinematic") was itself
  pulling toward semi-realism. **Generate clean and bright, grade for mood
  afterwards** — which is what `grade_plate` is for.
- **ControlNet's dominant variable on FLUX is `end_percent`, not strength.** FLUX
  keeps injecting the edge map's luminance through the color phase, so releasing
  it early yields solid painted objects instead of glowing outlines on near-black.
  Ships 0.95 strength / 0.40 end for synthetic geometry; SD1.5's 0.6 / 0.75 are
  deliberately not forwarded, as they produce ghosts.
- **`manwha_style` at 1.5, not 1.0** — independently the same number the character
  server landed on (§8b.9). `ManhwaUltimate` is SD1.5 and cannot load on FLUX.
- **`references/` is a styling mechanism**, not just a source of edge maps: img2img
  from an anime reference matched that reference's luminance signature almost
  exactly (0.545/0.310 vs 0.546/0.316), inheriting style, palette and composition
  together.
- Union Pro 2.0 (`type="auto"`) retires the "scribble has no FLUX equivalent"
  question raised further down.
- Post-generation tooling followed from the port: `grade_plate`, `extract_palette`,
  `edit_background` (Kontext editing of an approved plate — the §8b.9 mechanism,
  now available for plates).

**Disk consequence, unchanged:** SD1.5 is still the default here, so the ~11 GB of
SD1.5 weights remains live and NOT deletable. The port made FLUX available, not
mandatory.

**Lesson for this document:** two chats write here concurrently. Check the target
server's own CHANGELOG and `git log -- <path>` before recording its status, and
grep case-insensitively — a case-sensitive search for `FLUX` is what produced the
"no FLUX mention anywhere" claim above.

**Why it had not been done (the original rationale, preserved):** the server
worked, shipped, and wasn't exhibiting the failures that drove the character
server to FLUX (§8b.9). Same reasoning as the SDXL prototype's scope note — don't
migrate a working server to fix a problem it doesn't have. The forcing function
would be *quality*, not breakage — and below is the forcing function that
appeared.

**Sharpened rationale (2026-08-01) — the forcing function has now appeared, and it is
the props/OBJ path.** The "no demonstrated problem" stance above predates two things:
v1.8.0's `props.py`, and a full session of real evidence about *why* it was needed.

The evidence: a bicycle-parking panel took an entire session on SD1.5 and failed four
distinct ways — a photo-edge sketch fused nine bikes into a tangle; img2img from the
photo produced **wheelchairs**; hand-drawn 2D circle sketches produced one-wheeled
half-bikes; sprite-cloning a good bike produced a "bicycle train." `props.py` fixed it
by removing geometry from the model's job entirely.

But two different failures were hiding under one label, and it matters which is which:

- **"Is this a coherent bicycle?"** — base-model quality. SD1.5 is genuinely bad at it;
  the wheelchairs and the half-bikes are this failure. FLUX is markedly better here, and
  the proof is first-party: §8b.9's hand-anatomy crisis survived SD1.5 → SDXL → three
  stacked correction LoRAs, and FLUX fixed it. FLUX would very likely have won those
  rounds outright.
- **"Four bikes, 2.2 units apart, that one occluded by the post, identical in panel 40."**
  — count, placement, occlusion, cross-panel reproducibility. **No base model solves this,
  FLUX included.** The fused row and the bicycle train are this failure. Only geometry
  solves it.

**So the port is not FLUX *instead of* `props.py` — it is FLUX *painting* `props.py`.**
The character server already proves the two compose rather than compete: on adopting
FLUX it kept `mannequin.render_pose_map()` completely unchanged (§8b.9 Stage 3) and then
added *more* 3D conditioning on top (§8b.10's VRM depth maps), not less. Even on FLUX,
geometry was still doing the steering.

**The concrete payoff, and the real reason to prioritize this: rough-mesh tolerance.**
`props.py`'s bicycle needed an explicitly modeled diamond frame, crank, saddle and T-bar
handlebar, because SD1.5 could not infer "bicycle" from anything cruder — every
simplification produced a new deformity. A model with FLUX's priors should paint a much
rougher proxy correctly. That lands directly on the OBJ-import work in §1: TripoSR output
is already flagged as likely rougher than Meshy's and possibly needing retopology/hole
filling. **If FLUX is the painter, mesh roughness matters much less** — which lowers the
cost of every future prop, and specifically de-risks the mecha/kaiju path that motivated
OBJ import in the first place. This is a stronger argument for the port than anything in
the "why it hasn't been done" paragraph above.

**The one thing that could actually sink it:** `props.py` depends on ControlNet holding
composition *hard*, and FLUX's ControlNet ecosystem is the least mature part of that
stack. Test this first, before porting anything else — it is the load-bearing assumption.
Two mitigations already exist: this server feeds clean synthetic edge maps rather than
preprocessed pencil strokes (see question 2 below), and Union Pro 2.0 is downloaded and
rated better than the alpha.

**What's already been learned, from §8b.9 Step 7.** Background plates have
already been generated with `flux_workflow.generate()` (no character in the
prompt) during the character server's work — a library interior and a
snow-covered courtyard garden. So feasibility is not the open question. Two
findings transfer directly:

- **FLUX's negative conditioning is weak at `cfg=1.0`.** A prompt saying "no
  people" still put a person in the library scene; the fix was rewriting the
  POSITIVE prompt (dropping dramatic "gazing into the light"-type phrasing that
  implies a subject), with the negative addition mattering less. Any port must
  re-tune prompts positively rather than porting SD1.5's negative prompts across.
- **Plate quality was usable.** The abandonment in §8b.9 Step 7 was of *character
  compositing into generated scenes* for that specific panel, not of FLUX
  background generation as such.

**What the port would actually cost.** FLUX's ComfyUI graph shares almost no node
types with SD1.5 (GGUF unet loading, dual CLIP encoders, flux-specific sampling,
`cfg=1.0`), which is why the character server put it in a separate
`flux_workflow.py` rather than branching `build_graph()`. Expect the same shape
here: an additive `flux_workflow.py` alongside the existing SD1.5 path, with
`model="flux_manwha"` as a new option, not a replacement.

**Open questions raised at scoping time** (the port has since shipped; these are
kept with their answers where they've been settled):

1. Does World Builder's location consistency survive the model change? Its
   consistency mechanism is prompt/recipe-based, not reference-conditioned, so it
   may transfer cleanly — unverified.
2. ~~Does the scribble ControlNet path have a FLUX equivalent worth using?~~
   **Largely answered (2026-08-01), by the character server's 2026-07-27 sketch-ControlNet
   work.** Two findings resolve it:
   - **Union Pro 2.0 has no per-type embedding at all** (`pose_control_type="canny_auto"`),
     so "scribble isn't a listed union type" stops mattering — you feed the edge map
     directly. Validated settings from `tools/sketch_to_lineart.py`: `pose_preprocess=False`,
     `pose_strength=0.65`, `pose_end_percent=0.80` (0.80 strength reproduces composition
     faithfully but smears/desaturates; 0.40–0.50 renders cleanly but ignores the guide).
   - **This server is structurally immune to the bug that cost the character server six
     tests.** That bug was `CannyEdgePreprocessor` run over a *pencil sketch*: a drawn
     stroke has two sides, so Canny returns two parallel control edges and the model paints
     the doubled hairlines literally. Every sketch source here — `make_sketch.py` (Canny on
     a photo), `citygen.city_sketch()` and `props.prop_sketch()` (Canny on flat-shaded 3D
     renders) — produces *region-boundary* edges, one line per boundary, fed straight into
     `ControlNetApplyAdvanced` with no preprocessor node. Already the "fixed" format.
   ⚠️ **But there is a real latent gap to close, regardless of the FLUX port:**
   `make_sketch.py` accepts *any* image, and `generate_background`'s docs invite "a rough
   perspective sketch." A user who hand-draws a sketch on paper and runs it through
   `make_sketch.py` hits the exact doubling bug — dark strokes on white, two edges each.
   This is on the critical path for the hand-drawn mecha work (§1), so port the character
   server's binarize approach in (a `--binarize` mode on `make_sketch.py`, or a sibling
   script modeled on `tools/sketch_to_lineart.py`, default threshold 215 — hand sketches
   are faint and a conventional 128 drops most of the drawing).
3. Is ~8 min/plate acceptable versus SD1.5's ~20-40 s? For backgrounds — generated
   once per location and reused — probably yes, but that's a real change in feel.

**Downstream consequence worth noting:** if this port lands and SD1.5 is retired
from the background server, roughly 11 GB of SD1.5 checkpoints/LoRAs/ControlNets
become genuinely dead weight and can be deleted. Until then they cannot — the
background server is the only remaining consumer.

---

## 9. Build phases

> Revised 2026-11-29. The July heading read "STRICT order — do not start the
> interface early", because the interface would have been "a shell of stub
> panels" over two servers. That reason has expired: seven servers are built
> and three already have pages.

**Phase 0 — prerequisites: where each one ended up.**

1. ✅ **Novel Translation MCP** (§8a) — shipped 2026-07-17.
2. ✅ **Speech-bubble server** — built 2026-11-27, v0.2.0. It letters; it does
   not translate. The translating stays with the harness, so the "shared
   translation library" this item once asked about was never needed.
3. **Publication server** (§7) — not built. **No longer a prerequisite**: by
   the degrade-per-tool rule (§5.2) its panel is a stub card until it exists.
   Build it when there is a finished book or chapter to publish.
4. **Orchestration skill** (§8) — not built, not a prerequisite.
- Built since July and never on this list: the Character & Panel server (now
  v2.3.0), the Anime Production server, the Music server, the Visual Novel
  server, and the bundle that installs all seven.

**What gates the Studio now is the author's time, not a missing server.** The
chapter-one rule (§10 risk 4) stands: the work in production ships first, and
the Studio is built in the gaps, one independently useful piece at a time.

- **Phase 1a — the test that decides the design (about a day, no page).**
  A short script that (1) opens an ACP session with one harness with all
  seven servers attached, sends one message, prints the stream, answers one
  permission request, then reloads the session in a new process; and (2) runs
  two copies of one server at once against the same project. If either fails,
  §2.2 or §5.2 changes before any page is drawn.
- **Phase 1 — the chatbot, in the smallest page that can hold it** (chat
  first: Tobias's decision, 2026-11-29). `webcomic-toolkit studio` opens a
  page with a project picker and the chat panel, and nothing else. The user
  clicks yes to connect their harness (§5.3); from then on typed lines go to
  it, the answer streams back, permission
  requests show in the page, and there is a current conversation, "New
  conversation" and a list of earlier ones (§5.5). Claude Code first, by its
  direct route (§2.2 item 3); the ACP client for the others next. It must
  beat switching windows, or stop and reassess.
- **Phase 2 — the rest of the frame.** The project home; the generic tool
  panel; the review page and the layout page framed inside the project; each
  server able to report its data root (§2.6).
- **Phase 3 — gallery panels, one at a time, in order of daily use.** Each
  ships on its own.
- **Phase 4 — polish.** First-run checks (ComfyUI reachable? a harness
  installed and signed in? which servers installed?), job history, error
  surfaces, README and a website page. The Publish panel whenever §7 exists.

"The frame" (the July plan and the first draft of this revision said "the
shell") means the page around the chat: the project picker, the tabs, the
panels. Phase 1 builds only as much of it as the chat needs to sit in.

---

## 10. Risks & honest caveats (carry these into build decisions)

1. **Harness drift** — ACP is young, and each harness's command-line flags and
   stream formats change between versions. Mitigate: all harness-specific code
   sits behind §5.3's interface; check versions on startup; fail with a clear
   message, never a hang.
2. **Whose login — decided 2026-11-29: follow the published rules, and the
   design is built so that it does.** Tobias's ruling: the Studio does not
   offer Claude subscription login; it follows Anthropic's rules as they are
   published, playing it safe wherever they are unclear; and nobody is going
   to be written to for a ruling.

   **What the rules say** (Anthropic's Agent SDK overview and its legal and
   compliance page, read 2026-11-29). Developers building products, including
   on the Agent SDK, should use API keys, and may not offer Claude.ai login
   in their own applications or route requests through a user's plan on the
   user's behalf. And: this does not stop an end user from signing in to the
   unmodified Claude Code program with their own subscription.

   **What the Studio does, rule by rule:**

   | the rule | the Studio |
   |---|---|
   | do not offer Claude.ai login in your application | it has no sign-in screen of any kind; signing in happens in Claude Code itself, before the Studio is ever opened |
   | do not collect, store or pass on credentials | it never asks for, reads, stores or passes on a credential or a session token |
   | products built on the Agent SDK use API keys | for Claude it does not use the Agent SDK or the adapter built on it (§2.2 item 3) |
   | a user may sign in to the unmodified Claude Code program themselves | that program, unmodified, is the only thing that runs, and only after the user clicks yes in the page (§5.3) |

   How the user's Claude Code is signed in — a subscription or an API key —
   is the user's own choice inside Claude Code. The Studio cannot see it and
   works the same either way.

   **The standing duty: re-read those two pages before each public release
   that touches the chat.** Rules change. If they ever come to forbid this,
   Claude is taken out of the chat and the page says why; the rest of the
   Studio does not depend on it.

   The same reading is done for each other harness before its connector
   ships — OpenAI's documentation calls plan login in automation an advanced
   path and recommends API keys; nothing was found on Google's side for
   Antigravity either way.

   This document is not legal review. Do NOT ship shared credentials or sign
   in on anyone's behalf under any reading.
3. **GPU contention** — one 6 GB card behind two ComfyUI instances, and
   ComfyUI runs one job at a time. The Studio cannot own that queue, because
   the harness renders too (§5.1). Show the real queue; send one job at a
   time.
4. **Scope creep** — this is a product, and Tobias's time is the scarcest
   resource. The work in production ships first.
5. **Security** — 127.0.0.1 only; file routes limited to declared roots;
   requests from another origin refused; no secrets in the repo.
6. **Windows-first reality** — Tobias develops on Windows; paths, how
   processes are started, and ComfyUI locations are tested there first. The
   lessons already paid for are in AGENTS.md ("Practical"): start a detached
   process with its working folder set, never through a `.bat`; capture its
   output, or a crash leaves no trace.
7. **Two copies of every server.** With a chat open, the harness runs its own
   copy of each server and the Studio's direct mode runs another. They share
   only files. Every server must be checked for what two processes do to it:
   a state file written whole by each, a page it starts on a fixed port (the
   review page's 8765), anything held in memory and assumed current. Where a
   server is not safe, the Studio's copy of it is read-only until it is.
8. **The `mcp` package pin** — the servers require `mcp<2`. The Studio is a
   client of the same package; confirm which versions its side works with
   before release, or a fresh install resolves two incompatible wishes.

---

## 11. Instructions to the builder

1. **Run Phase 1a before anything else**, and show Tobias its output. The
   whole chat design rests on documentation that has not been run here.
2. **Confirm before adding anything not in this plan** — no extra back ends,
   cloud services, databases or third-party accounts without explicit
   sign-off. (Standing rule: Tobias prefers Vercel over Cloudflare and
   Anthropic over OpenAI if a hosted or AI service is ever genuinely needed —
   but this plan needs neither.)
3. **The Studio lives in this repo** (§2.5), as part of the bundle or beside
   it, and ships in the `webcomic-toolkit` package. No new repository.
4. **Do not move, merge or rewrite a server to suit the Studio.** A server
   that needs a small addition (reporting its data root) gets that addition in
   its own folder, with its own CHANGELOG entry and version.
5. **Do not rewrite the review page or the layout page.** Frame them. Read
   them first — most of what the Studio's server must do, they already do.
6. **Read AGENTS.md before touching anything that renders.** The Studio will
   put buttons on generation tools, and every rule there about what to send
   ComfyUI, and when, applies to a button exactly as it applies to a prompt.
7. **Verify current invocation shapes** — each harness's own `--help` and the
   protocol's current documentation — before writing the connector. Do not
   trust the exact names in §2.2 and §5.3.
8. At each phase boundary, stop and demo to Tobias before continuing. A change
   to a page he uses is shown to him before it replaces the one he has.
9. Keep every server independently installable and documented.

---

## 12. Open questions for Tobias

Numbering is kept from July because server code cites it.

1. Name: "Webcomic Studio"? Something with his branding? — **open.**
2. Name for the monorepo — **answered:** `webcomic-toolkit` (§2.5).
3. Speech-bubble server name, and whether translation ships inside it —
   **answered:** `speech-bubble-mcp`; translation stays with the harness.
4. Which fonts he owns or licenses for lettering — **open.** The speech-bubble
   server ships with defaults that are not his decision; real ones are set per
   project with `set_project_style`.
5. Monorepo public from day one? — **answered:** public.
6. Does the Studio get a portfolio page at Phase 1 or Phase 4? — **open.**
7. Name for the Character & Panel server — **answered:** `character-panel-mcp`.

New with the 2026-11-29 revision:

8. **Python instead of Node and React (§4)** — **answered 2026-11-29:**
   Python.
9. **Which comes first, the chat or the rest of the page (§9)?** —
   **answered 2026-11-29:** the chat.
10. **The login question (§10 risk 2)** — **answered 2026-11-29:** no
    subscription login offered; follow Anthropic's published rules and play
    it safe; no ruling will be asked for. The Studio never starts the user's
    Claude Code for them (§5.3), and the rules pages are re-read before each
    public release that touches the chat.
