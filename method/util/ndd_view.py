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
# In a terminal, it shows the diffs the agent sends full-screen (? lists the keys, q quits);
# --no-tui leaves the terminal to plain output lines.
#
# Shipped with the method, so in a project NDD is installed in, from the project root:
#
#   ndd/method/util/ndd_view.py                 # the map.md in the current directory
#   ndd/method/util/ndd_view.py path/to/map.md  # a given map
#   ndd/method/util/ndd_view.py --port 9000
#
# The agent sends it each edit it surfaces for approval, shown with changes marked within the
# line on the diff page, /diffs. A repeat send under the same title is the next draft, viewable
# against the original or the previous one. A send exits 3 when the viewer isn't running, so
# the agent can fall back to chat:
#
#   ndd/method/util/ndd_view.py send --title T --old A --new B   # A, B are files; - reads stdin
#   ndd/method/util/ndd_view.py send --title T --new B           # the next draft of T
#
# It needs uv (https://docs.astral.sh/uv/), which fetches Python 3.12 if it is missing,
# and git for what changed since a sign-off. In the NDD repository, it is method/util/ndd_view.py.

import argparse
import errno
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from viewer import maps
from viewer.console import error, say, success, warn
from viewer.diffs import STORE
from viewer.server import SEND_HEADER, Handler, Server, port_taken
from viewer.tui import Tui

VERSION = "0.14.0"
DEFAULT_PORT = 8080
NOT_RUNNING = 3


def send(args: argparse.Namespace) -> None:
    msg = {"title": args.title, "key": args.key, "new": read(args.new)}
    if args.old is not None:
        msg["old"] = read(args.old)
    req = urllib.request.Request(f"http://127.0.0.1:{args.port}/diffs/send", data=json.dumps(msg).encode(),
                                 headers={"Content-Type": "application/json", SEND_HEADER: "1"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            drafts = json.loads(r.read())["drafts"]
    except urllib.error.HTTPError as e:
        try:
            reason = json.loads(e.read()).get("error")
        except ValueError:
            reason = e.reason  # something other than the viewer holds the port
        error(f"The viewer refused the diff: {reason}")
        sys.exit(1)
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        error(f"The viewer isn't running on port {args.port}.")
        sys.exit(NOT_RUNNING)
    success(f"Sent {args.title!r}" + (f", draft {drafts}" if drafts > 1 else ""))


def read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    if sys.argv[1:2] == ["send"]:
        send(parse_send_args())
        return
    args = parse_args()
    entry = find_map(Path(args.map))
    maps.ROOT, maps.ENTRY = entry.parent, entry.name
    try:
        server = Server(("127.0.0.1", args.port), Handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        port_taken(args.port)
        sys.exit(1)
    intro = [f"Serving {entry}",
             f"Map:   http://127.0.0.1:{args.port}/",
             f"Diffs: http://127.0.0.1:{args.port}/diffs",
             "Forward the port to view them from another machine."]
    for line in intro:
        say(line)  # printed first, so they stay in the scrollback once the TUI closes
    # The TUI needs a terminal to draw in and read keys from; without one, the viewer serves
    # as with --no-tui.
    if args.no_tui or not (sys.stdin.isatty() and sys.stdout.isatty()):
        server.serve_forever()
        return
    Tui(STORE, entry.parent.name, intro).run(server)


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
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"port to listen on, on 127.0.0.1 (default: {DEFAULT_PORT})")
    parser.add_argument("--no-tui", action="store_true",
                        help="print output lines rather than showing sent diffs full-screen in this terminal")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.epilog = "To send a diff to a running viewer: %(prog)s send --help"
    return parser.parse_args()


# Read apart from the serving arguments, since a map path and a subcommand would share the
# first positional.
def parse_send_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=f"{Path(sys.argv[0]).name} send",
                                     description="Send a diff to the running viewer, shown in its Diffs tab and terminal view.")
    parser.add_argument("--title", required=True, help="what the diff is of, such as a node heading; at most 40 characters")
    parser.add_argument("--key", help="identity for successive drafts (default: the title)")
    parser.add_argument("--old", help="file holding the text before (- for stdin); omit for a further draft, or for new text under a new title")
    parser.add_argument("--new", required=True, help="file holding the text after (- for stdin)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"the viewer's port (default: {DEFAULT_PORT})")
    args = parser.parse_args(sys.argv[2:])
    if args.old == "-" and args.new == "-":
        parser.error("only one of --old and --new can read stdin")
    return args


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
