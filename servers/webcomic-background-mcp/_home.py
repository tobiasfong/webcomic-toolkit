"""Where this server keeps its own data: next to the code in a clone, in the home folder when installed.

requirements.txt ships with the repo but not in the package, so its presence tells a cloned server from one
installed by pip or uvx. An installed copy lives inside the Python environment, which an upgrade replaces, so
the world bible and the output go to ~/webcomic-background-mcp/ instead.
"""
import os

BASE = os.path.dirname(os.path.abspath(__file__))
IN_REPO = os.path.isfile(os.path.join(BASE, "requirements.txt"))
HOME = BASE if IN_REPO else os.path.join(os.path.expanduser("~"), "webcomic-background-mcp")
