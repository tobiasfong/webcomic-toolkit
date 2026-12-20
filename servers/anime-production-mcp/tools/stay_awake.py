"""Hold Windows awake while an episode's animation line has work (AGENTS.md: a watcher alone does not keep the
laptop awake). Calls SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) every minute until the line is
empty and the runner idle, then releases and exits.

    python stay_awake.py <episode.json>
"""
import ctypes
import json
import os
import sys
import time

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def busy(ep_dir: str) -> bool:
    try:
        q = json.load(open(os.path.join(ep_dir, "anim_queue.json"), encoding="utf-8"))
    except (OSError, ValueError):
        q = []
    try:
        r = json.load(open(os.path.join(ep_dir, "anim_runner.json"), encoding="utf-8"))
    except (OSError, ValueError):
        r = {}
    return bool(q) or bool(r.get("current"))


def main(episode: str) -> None:
    ep_dir = os.path.dirname(os.path.abspath(episode))
    k = ctypes.windll.kernel32
    idle = 0
    while idle < 2:                      # two quiet checks in a row, so a take handing over does not end it
        k.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        idle = 0 if busy(ep_dir) else idle + 1
        time.sleep(60)
    k.SetThreadExecutionState(ES_CONTINUOUS)
    print(time.strftime("%H:%M"), "line empty, released", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
