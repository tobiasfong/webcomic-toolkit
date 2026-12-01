"""
webcomic-toolkit -- install every server in the toolkit at once, then register
them with an AI client.

`pip install webcomic-toolkit` pulls in the seven server packages as ordinary
dependencies; this module is only the command that wires them up afterward,
because installing an MCP server never registers it with a client by itself.

    webcomic-toolkit list               what is installed, and the command each runs
    webcomic-toolkit setup              register them all with Claude Code (claude mcp add)
    webcomic-toolkit setup --dry-run    print the claude commands instead of running them
    webcomic-toolkit setup --only speech-bubble,music-generation
    webcomic-toolkit json               an "mcpServers" block for clients configured by
                                        JSON (Claude Desktop, Cursor, and others)
    webcomic-toolkit studio             open Webcomic Studio, one local app with a tab per
                                        tool page (studio.py; --help for its options)

setup never overwrites: a name Claude Code already has is left alone and
reported, so running it twice is harmless.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import sysconfig

# name to register under, PyPI package, the command that package installs, and
# what it needs beyond Python. The four GPU servers drive a local ComfyUI; the
# package can't install that or its models, so setup says so.
SERVERS = [
    ("speech-bubble", "speech-bubble-mcp", "ffmpeg for video (optional)"),
    ("novel-translation", "novel-translation-mcp", ""),
    ("visual-novel", "visual-novel-mcp", "Ren'Py for the games it builds"),
    ("character-panel", "character-panel-mcp", "ComfyUI and the models in its README"),
    ("webcomic-background", "webcomic-background-mcp", "ComfyUI and the models in its README"),
    ("anime-production", "anime-production-mcp", "ComfyUI and the models in its README"),
    ("music-generation", "music-generation-mcp", "ComfyUI and the models in its README"),
]


def _exe(name: str) -> str:
    return name + (".exe" if os.name == "nt" else "")


def command_for(dist: str) -> list[str] | None:
    """The command that starts one server: the script installed next to this
    one first (same environment), then anything on PATH, then uvx, which
    fetches the package on demand."""
    local = os.path.join(sysconfig.get_path("scripts"), _exe(dist))
    if os.path.isfile(local):
        return [local]
    found = shutil.which(dist)
    if found:
        return [found]
    if shutil.which("uvx"):
        return ["uvx", dist]
    return None


def _pick(only: str | None) -> list[tuple[str, str, str]]:
    if not only:
        return SERVERS
    want = {w.strip() for w in only.split(",") if w.strip()}
    unknown = want - {s[0] for s in SERVERS}
    if unknown:
        sys.exit(f"Unknown server(s): {', '.join(sorted(unknown))}. "
                 f"Choose from: {', '.join(s[0] for s in SERVERS)}")
    return [s for s in SERVERS if s[0] in want]


def cmd_list(args) -> int:
    for name, dist, needs in SERVERS:
        cmd = command_for(dist)
        state = " ".join(cmd) if cmd else "NOT INSTALLED"
        print(f"{name:20} {state}")
        if needs:
            print(f"{'':20} needs: {needs}")
    return 0


def cmd_json(args) -> int:
    block = {}
    for name, dist, _ in _pick(args.only):
        cmd = command_for(dist)
        if cmd:
            block[name] = {"command": cmd[0], "args": cmd[1:]}
    print(json.dumps({"mcpServers": block}, indent=2))
    return 0


def cmd_setup(args) -> int:
    chosen = _pick(args.only)
    claude = shutil.which("claude")
    if not claude and not args.dry_run:
        print("The Claude Code command line (`claude`) isn't on PATH, so nothing was registered.\n"
              "Install Claude Code, or use `webcomic-toolkit json` to configure another client.")
        return 1
    added, skipped, missing = [], [], []
    for name, dist, needs in chosen:
        cmd = command_for(dist)
        if not cmd:
            missing.append(name)
            continue
        if claude and not args.dry_run:
            have = subprocess.run([claude, "mcp", "get", name], capture_output=True, text=True)
            if have.returncode == 0:
                skipped.append(name)
                continue
        line = ["claude", "mcp", "add", "-s", args.scope, name, "--", *cmd]
        if args.dry_run:
            print(subprocess.list2cmdline(line))
            continue
        r = subprocess.run([claude, *line[1:]], capture_output=True, text=True)
        if r.returncode == 0:
            added.append((name, needs))
        else:
            print(f"{name}: claude mcp add failed:\n{(r.stderr or r.stdout).strip()}")
    for name, needs in added:
        print(f"added    {name}" + (f"  (needs {needs})" if needs else ""))
    for name in skipped:
        print(f"skipped  {name}  (Claude Code already has a server by this name)")
    for name in missing:
        print(f"missing  {name}  (not installed; pip install webcomic-toolkit, or install uv)")
    if added and not args.dry_run:
        print("\nRestart Claude Code to load them. Servers that drive ComfyUI need it running.")
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="webcomic-toolkit",
                                description="Install and register the webcomic toolkit's MCP servers.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="what is installed, and the command each server runs")
    s = sub.add_parser("setup", help="register the servers with Claude Code")
    s.add_argument("--scope", default="user", choices=["user", "project", "local"],
                   help="Claude Code scope (default: user, i.e. every project)")
    s.add_argument("--only", help="comma-separated names, e.g. speech-bubble,music-generation")
    s.add_argument("--dry-run", action="store_true", help="print the commands instead of running them")
    j = sub.add_parser("json", help='print an "mcpServers" block for JSON-configured clients')
    j.add_argument("--only", help="comma-separated names")
    sub.add_parser("studio", add_help=False,
                   help="open Webcomic Studio: one local app with a tab per tool page (--help for options)")
    args, rest = p.parse_known_args()
    if args.cmd == "studio":
        from . import studio
        sys.exit(studio.main(rest))
    if rest:
        p.error("unrecognized arguments: " + " ".join(rest))
    sys.exit({"list": cmd_list, "setup": cmd_setup, "json": cmd_json}[args.cmd](args))


if __name__ == "__main__":
    main()
