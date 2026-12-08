#!/usr/bin/env -S uv run --script --
# /// script
# requires-python = "==3.12.*"
# ///

# The NDD viewer: serves a map in the browser so it can be read node by node, with who has
# signed off each node and, for a stale sign-off, what has changed since it. It also records
# sign-offs and requests for them, writing nothing but stamp lines; edits go through the agent,
# and committing is left to the user. Listens on 127.0.0.1 only, since there is no login; reach
# it from elsewhere by port forwarding (e.g. ssh -L 8080:127.0.0.1:8080 host), as 127.0.0.1 or
# localhost, since requests naming any other host are refused. Its parts are in viewer/ beside it.
#
# Shipped with the method, so in a project NDD is installed in, from the project root:
#
#   ndd/method/util/ndd_view.py                 # the map.md in the current directory
#   ndd/method/util/ndd_view.py path/to/map.md  # a given map
#   ndd/method/util/ndd_view.py --port 9000
#
# It needs uv (https://docs.astral.sh/uv/), which fetches Python 3.12 if it is missing,
# and git for what changed since a sign-off. In the NDD repository, it is method/util/ndd_view.py.

import argparse
import errno
import os
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

from viewer import maps
from viewer.console import error, success, warn
from viewer.server import Handler, port_taken

VERSION = "0.14.0"


def main():
    args = parse_args()
    entry = find_map(Path(args.map))
    maps.ROOT, maps.ENTRY = entry.parent, entry.name
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        port_taken(args.port)
        sys.exit(1)
    print(f"Serving {entry}")
    success(f"Open http://127.0.0.1:{args.port}/ (forward the port to view it from another machine)")
    server.serve_forever()


def find_map(path: Path) -> Path:
    if path.is_dir():
        path = path / "map.md"
    if not path.is_file():
        error(f"No map at {path}. Pass a map file, or run beside a map.md.")
        sys.exit(1)
    return path.resolve()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve a map for reading and review, recording sign-offs.")
    parser.add_argument("map", nargs="?", default=".", help="a map file, or a directory holding map.md (default: here)")
    parser.add_argument("--port", type=int, default=8080, help="port to listen on, on 127.0.0.1 (default: 8080)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return parser.parse_args()


if __name__ == "__main__":
    if not os.environ.get("VIRTUAL_ENV"):
        error("No virtual environment detected. Run this script via './ndd_view.py' (requires uv), or activate a virtual environment first.")
        sys.exit(100)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
        warn("Aborted.")
        sys.exit(130)
