# webcomic-toolkit

Every MCP server in the [webcomic toolkit](https://github.com/tobiasfong/webcomic-toolkit),
in one install: backgrounds, consistent characters and panels, animation,
music, lettering, novel translation and visual novels, all driven from a single
AI client and running on your own machine.

```bash
pip install webcomic-toolkit
webcomic-toolkit setup
```

The first line installs the seven servers. The second registers them with
Claude Code, because installing an MCP server never registers it with a client
by itself. Restart Claude Code afterward.

| server | what it does | needs beyond Python |
|---|---|---|
| `speech-bubble` | speech bubbles, thought balloons and captions on stills or video | ffmpeg, for video only |
| `novel-translation` | chapter-by-chapter EN⇄JA novel translation | |
| `visual-novel` | branching visual novels in Ren'Py | Ren'Py |
| `character-panel` | characters that stay on-model, poses and panels | ComfyUI and models |
| `webcomic-background` | comic backgrounds in any style | ComfyUI and models |
| `anime-production` | animated shots and music videos | ComfyUI and models |
| `music-generation` | theme songs and background music | ComfyUI and models |

The four GPU servers drive a local ComfyUI. A Python package can't install
ComfyUI or the model weights, so each server's README walks through that part.

## Commands

```bash
webcomic-toolkit list              # what is installed, and the command each server runs
webcomic-toolkit setup             # register them all with Claude Code
webcomic-toolkit setup --dry-run   # print the claude commands instead of running them
webcomic-toolkit setup --only speech-bubble,music-generation
webcomic-toolkit json              # an "mcpServers" block for Claude Desktop, Cursor and
                                   # other clients configured by JSON
```

`setup` never overwrites a server Claude Code already has under the same name,
so running it twice is harmless.

## Just one server

Each server is also its own package, with its own version:

```bash
pip install speech-bubble-mcp
```

or, with [uv](https://docs.astral.sh/uv/), nothing to install at all:
`claude mcp add -s user speech-bubble -- uvx speech-bubble-mcp`.

MIT licensed. Made by Tobias Fong: https://tobiasfong.github.io/
