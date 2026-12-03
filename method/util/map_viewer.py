#!/usr/bin/env -S uv run --script --
# /// script
# requires-python = "==3.12.*"
# ///

# Map viewer, self-contained: serves a map in the browser so it can be read
# node by node, with who has signed off each node and, for a stale sign-off, what has changed
# since it. It also records sign-offs and requests for them, writing nothing but stamp lines; edits go
# through the agent, and committing is left to the user. Listens on 127.0.0.1 only, since there
# is no login; reach it from elsewhere by port forwarding (e.g. ssh -L 8080:127.0.0.1:8080 host),
# as 127.0.0.1 or localhost, since requests naming any other host are refused.
#
# Shipped with the method, so in a project NDD is installed in, from the project root:
#
#   ndd/method/util/map_viewer.py                 # the map.md in the current directory
#   ndd/method/util/map_viewer.py path/to/map.md  # a given map
#   ndd/method/util/map_viewer.py --port 9000
#
# It needs uv (https://docs.astral.sh/uv/), which fetches Python 3.12 if it is missing,
# and git for what changed since a sign-off. In the NDD repository, it is method/util/map_viewer.py.

import argparse
import difflib
import errno
import hashlib
import html
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

VERSION = "0.13.0"

GREEN, YELLOW, RED, CYAN = "32", "33", "31", "36"  # ANSI colour codes

FENCE = re.compile(r"^```")
LINK_ONLY_LINE = re.compile(r"^\[[^\]]+\]\([^)]+\)\s*\\?\s*$")
# A stamp key may hold spaces; one with a colon or leading punctuation is quoted. A requested
# stamp's hash is null.
STAMP = re.compile(r"^\s+(?:\"([^\"]+)\"|'([^']+)'|([^\s\"'][^:]*?))\s*:\s*\{.*?\bhash:\s*([0-9a-f]{8}|null)\b")


def main():
    args = parse_args()
    entry = find_map(Path(args.map))
    global ROOT, ENTRY
    ROOT, ENTRY = entry.parent, entry.name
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


# With the port taken, name what holds it and the command that would stop it, but leave stopping
# it to the user.
def port_taken(port: int) -> None:
    error(f"Port {port} is already in use.")
    holders = port_holders(port)
    if not holders:
        warn("No process holding it could be found; it may belong to another user. Pass --port to use another.")
        return
    for pid, name in holders.items():
        describe(pid, name)
    warn("To stop it, run the command below, or pass --port to use another port.")
    print(f"  kill {' '.join(holders)}")


# A holder's user, uptime, command line and, where it can be read, working directory.
def describe(pid: str, name: str) -> None:
    shown = run(f"ps -o user=,etime=,args= -p {pid}", capture_output=True, text=True).stdout.split(None, 2)
    if len(shown) < 3:
        print(f"Held by {name} (pid {pid}).")
        return
    user, uptime, args = shown
    print(f"Held by pid {pid} (user {user}, up {uptime}), running")
    print(f"  {args.strip()}")
    if Path("/proc").is_dir():
        cwd = run(f"readlink /proc/{pid}/cwd", capture_output=True, text=True).stdout.strip()
    else:
        found = run(f"lsof -a -p {pid} -d cwd -Fn", capture_output=True, text=True).stdout
        cwd = next((line[1:] for line in found.splitlines() if line.startswith("n")), "")
    print(f"  working directory: {cwd}" if cwd else "  working directory: not readable by this user")


# The processes listening on the port, pid to name, by ss where it is installed, as on Linux, else by lsof.
def port_holders(port: int) -> dict[str, str]:
    if shutil.which("ss"):
        found = run(f"ss -Hltnp 'sport = :{port}'", capture_output=True, text=True)
        return {pid: name for name, pid in re.findall(r'\("([^"]+)",pid=(\d+)', found.stdout)}
    if shutil.which("lsof"):
        found = run(f"lsof -nP -iTCP:{port} -sTCP:LISTEN", capture_output=True, text=True)
        rows = (line.split() for line in found.stdout.splitlines()[1:])
        return {row[1]: row[0] for row in rows if len(row) > 1}
    return {}


# The map being served: its directory, which bounds every file read, and its entry file.
ROOT: Path
ENTRY: str

# A random token per run, carried by the viewer's own pages and required on every write.
# Other sites can't read those pages, so can't forge a sign-off or request without it.
TOKEN = secrets.token_urlsafe(18)

# KaTeX 0.16.11, shipped beside the viewer so maths is typeset with nothing fetched from
# outside, and served only by these names; its stylesheet asks for each font as woff2 first,
# so only those ship. If the folder is missing, maths stays as its TeX source.
KATEX_DIR = Path(__file__).resolve().parent / "katex"
KATEX_FILES = {"/katex/katex.min.js": "text/javascript", "/katex/katex.min.css": "text/css"} | {
    f"/katex/fonts/{font.name}": "font/woff2" for font in sorted((KATEX_DIR / "fonts").glob("*.woff2"))}

# Writes go one at a time, so two at once can't interleave in a file.
WRITE_LOCK = threading.Lock()


def local_host(host: str) -> bool:
    name, _, port = host.rpartition(":") if host.count(":") == 1 else (host, "", "")
    return name in ("127.0.0.1", "localhost") and (port == "" or port.isdigit())


class Refused(Exception):
    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code, self.reason = code, reason


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)

    # A bad request gets an error page rather than a dropped connection. A request naming any
    # host but 127.0.0.1 or localhost is refused first, so a page whose name was rebound to
    # 127.0.0.1 can neither read the map nor write to it. Any port is accepted, so a forward
    # to another local port still works.
    def answer(self, handle) -> None:
        if not local_host(self.headers.get("Host") or ""):
            self.send_error(403, "Wrong host")
            return
        try:
            handle()
        except Refused as refused:
            self.send_text(refused.code, refused.reason)
        except PermissionError:
            self.send_error(403, "Outside the map's directory")
        except (KeyError, FileNotFoundError):
            self.send_error(404, "No such map file or node")


    def get(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        if url.path == "/":
            self.redirect(node_url(ENTRY, root_node(read_map(ENTRY))))
        elif url.path in ("/node", "/approval"):
            title, body = view(url.path, query)
            side = side_pane(query["side"]) if "side" in query else None
            self.send_page(page(title, body, tree_html((query["file"], query["name"])), side))
        elif url.path in KATEX_FILES:
            self.send_asset(KATEX_DIR / url.path.removeprefix("/katex/"), KATEX_FILES[url.path])
        elif url.path in ("/signoff", "/request", "/withdraw"):
            self.send_error(405, "Sign-offs, requests and withdrawals are sent by POST")
        else:
            self.send_error(404)

    # A sign-off on one node, carrying the fingerprint the page was rendered with, or a request
    # for sign-off on a list of nodes, or its withdrawal; each from this viewer's own page,
    # carrying the run's token.
    def post(self):
        action = urlparse(self.path).path
        if action not in ("/signoff", "/request", "/withdraw"):
            raise Refused(404, "No such action")
        if self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            raise Refused(403, "Writes are accepted only from the viewer's own pages")
        length = int(self.headers.get("Content-Length") or 0)
        if length > 65536:
            raise Refused(413, "Request too large")
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            raise Refused(400, "Malformed body")
        if not isinstance(body, dict):
            raise Refused(400, "Malformed body")
        token = body.get("token")
        if not isinstance(token, str) or not secrets.compare_digest(token, TOKEN):
            raise Refused(403, "Missing or wrong token; reload the page")
        if action == "/signoff":
            self.post_signoff(body)
        else:
            self.post_request(body, withdraw=action == "/withdraw")

    # A request key is refused rather than ignored, so nothing meant as a request is written
    # as a sign-off.
    def post_signoff(self, body: dict) -> None:
        if "request" in body:
            raise Refused(400, "A request for sign-off is sent to /request")
        try:
            file, name, shown, names = (body[k] for k in ("file", "name", "fingerprint", "names"))
        except KeyError:
            raise Refused(400, "Malformed sign-off")
        if not all(isinstance(v, str) for v in (file, name, shown)) or not isinstance(names, list):
            raise Refused(400, "Malformed sign-off")
        written = sign_off(file, name, shown, names)
        self.send_text(200, f"Signed off for {len(written)}")

    def post_request(self, body: dict, withdraw: bool) -> None:
        nodes, names = body.get("nodes"), body.get("names")
        if not isinstance(nodes, list) or not nodes or not isinstance(names, list) \
                or not all(isinstance(n, dict) and isinstance(n.get("file"), str) and isinstance(n.get("name"), str)
                           for n in nodes):
            raise Refused(400, "Malformed withdrawal" if withdraw else "Malformed request")
        written = request_signoffs([(n["file"], n["name"]) for n in nodes], names, withdraw)
        self.send_text(200, f"{'Withdrew' if withdraw else 'Requested'} {written}")

    def send_text(self, code: int, text: str) -> None:
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_page(self, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # A file shipped with the viewer, cached by the browser, since it changes only with NDD.
    def send_asset(self, path: Path, kind: str) -> None:
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.end_headers()

    def log_message(self, format, *args):
        pass  # quiet: a line per request would bury anything worth reading


# --- Pages ---

# A page's title and content: a node, or what changed in it since someone signed it off.
def view(path: str, query: dict[str, str]) -> tuple[str, str]:
    lines = read_map(query["file"])
    if path == "/node":
        return node_view(query["file"], query["name"], lines)
    at, hash_ = stamp_details(node_lines(lines, query["name"]))[query["who"]]
    history = node_history(query["file"], query["name"])
    return approval_view(query["file"], query["name"], query["who"], at, hash_, lines, history)


# The second pane: the view its link names, such as /node?file=…&name=…, or, when it names
# none yet, a note on how to fill it.
def side_pane(target: str) -> str:
    if not target:
        return "<p class=hint>Links followed in the node on the left open here.</p>"
    url = urlparse(target)
    if url.path not in ("/node", "/approval"):
        raise KeyError(target)
    return view(url.path, {k: v[0] for k, v in parse_qs(url.query).items()})[1]


def node_view(file: str, name: str, lines: list[str]) -> tuple[str, str]:
    node = node_lines(lines, name)
    current = fingerprint(node)
    body = render_markdown(strip_scaffolding(node[1:]), file)
    return name, f"""
<h1>{html.escape(name)}</h1>
{body}
<section class="meta">
<p>Current fingerprint <code>{current}</code></p>
{stamps_html(file, name, lines, current, signoff_html(file, name, current))}
</section>"""


# In the sign-offs table's Status heading, a Sign off button opening a drop-down of names to
# tick, with the buttons that record them at its head: a sign-off, or a request for one from
# each name with no stamp here; its … says pressing it only opens. The page script
# fills the drop-down from the map's handles and the names added in this browser. A sign-off
# diff shows an old version, so it has none; nor does Contents, which is never stamped.
def signoff_html(file: str, name: str, current: str) -> str:
    if name == "Contents":
        return ""
    attrs = " ".join(f'data-{k}="{html.escape(v)}"' for k, v in
                     [("file", file), ("name", name), ("fingerprint", current), ("token", TOKEN),
                      ("handles", json.dumps(map_handles()))])
    group = f"signoff-mode-{secrets.token_hex(4)}"  # each drop-down's own radio group, as two panes may each show one
    return (f'<details class="signoff" {attrs}><summary>Sign off …</summary><div class="names">'
            '<div class="actions"><span class="mode">'
            f'<label title="Sign off for each ticked name"><input type="radio" name="{group}" value="" checked>sign off</label>'
            '<label title="Ask each ticked name with no stamp here for a sign-off">'
            f'<input type="radio" name="{group}" value="/request">request</label>'
            '<label title="Withdraw each ticked name\'s request here; a sign-off is never removed">'
            f'<input type="radio" name="{group}" value="/withdraw">withdraw</label></span>'
            '<button class="sign" disabled title="Sign off, request or withdraw, as chosen, for each ticked name">Apply</button>'
            '</div><ul></ul>'
            '<div class="add"><input class="new-name" placeholder="Add a name" maxlength="64">'
            '<button class="add-name">Add</button></div></div></details>')


# Who has signed off the node, and whether the text has changed since. Contents is a tree
# overview kept in step with the navigation links, so it is never stamped or due.
def stamps_html(file: str, name: str, lines: list[str], current: str, signoff: str = "") -> str:
    if name == "Contents":
        return "<p>Contents is a tree overview of the navigation links, so it is never stamped and never due.</p>"
    rows = "".join(approval_row(file, name, who, at, hash_, current)
                   for who, (at, hash_) in stamp_details(node_lines(lines, name)).items())
    return f"""<table class=signoffs><tr><th>Signer</th><th>At</th><th>Signed-off fingerprint</th><th class=status>Status{signoff}</th></tr>{rows or '<tr><td colspan=4>No stamps</td></tr>'}</table>"""


# A stale sign-off's row is tinted, and its fingerprint links to what changed since. A requested
# one has no fingerprint, so nothing to compare.
def approval_row(file: str, name: str, who: str, at: str, hash_: str | None, current: str) -> str:
    if hash_ is None:
        return f"<tr class=requested-row><td>{html.escape(who)}</td><td>{html.escape(at)}</td><td>—</td><td class=requested>requested</td></tr>"
    if hash_ == current:
        return f"<tr><td>{html.escape(who)}</td><td>{html.escape(at)}</td><td><code>{hash_}</code></td><td class=ok>current</td></tr>"
    diff = f"/approval?file={quote(file)}&name={quote(name)}&who={quote(who)}"
    return (f'<tr class=stale-row><td>{html.escape(who)}</td><td>{html.escape(at)}</td>'
            f'<td><a href="{diff}" title="What changed since"><code>{hash_}</code></a></td><td class=stale>stale</td></tr>')


# What changed since someone signed off a node: the details of both versions, the changed
# passages, the whole node as it stands with the same highlights, then the sign-offs.
def approval_view(file: str, name: str, who: str, at: str, hash_: str | None, lines: list[str],
                  history: list[tuple[str, str, list[str] | None]]) -> tuple[str, str]:
    now = node_lines(lines, name)
    current = fingerprint(now)
    approved = introduced(history, hash_)
    # The current text counts as committed only if the newest commit holds it.
    committed_now = bool(history) and history[0][2] is not None and fingerprint(history[0][2]) == current
    present = introduced(history, current) if committed_now else None
    # A stamp records no commit: each version's is the first commit holding that text.
    approved_commit, approved_date = (f"<code>{approved[0]}</code>", approved[1]) if approved else ("not in this file's git history", "—")
    current_commit, current_date = (f"<code>{present[0]}</code>", present[1]) if present else ("not yet committed", "—")
    # No page title: it opens with two tables, what is being compared on the left and the
    # two versions' details on the right.
    head = f"""<header class="diff-head">
<table class="about"><tr><th colspan="2">Sign-off Diff</th></tr>
<tr><th>Node</th><td><a href="{node_url(file, name)}">{html.escape(name)}</a></td></tr>
<tr><th>Signer</th><td>{html.escape(who)}</td></tr>
<tr><th>File</th><td>{html.escape(file)}</td></tr>
</table>
<table class="compare"><tr><th></th><th class="was">Signed off</th><th class="now">Current</th></tr>
<tr><th>Fingerprint</th><td class="was"><code>{hash_}</code></td><td class="now"><code>{current}</code></td></tr>
<tr><th>Stamp date</th><td class="was">{html.escape(at)}</td><td class="now">—</td></tr>
<tr><th>First committed</th><td class="was">{approved_commit}</td><td class="now">{current_commit}</td></tr>
<tr><th class="sub">on</th><td class="was">{approved_date}</td><td class="now">{current_date}</td></tr>
</table></header>"""
    if approved is None:
        diff = "<p>The signed-off text isn't in this file's git history, so there is nothing to compare against.</p>"
    else:
        old = approved[2]
        delta = changed_passages([old[0]] + strip_scaffolding(old[1:]), [now[0]] + strip_scaffolding(now[1:]))
        diff = f'{delta}<h3 class="section">Current Node</h3><pre class=diff>{word_diff("".join(old), "".join(now))}</pre>'
    footer = f'<section class="meta">{stamps_html(file, name, lines, current)}</section>'
    return f"Sign-off Diff: {name}", head + diff + footer


# The commit where a version of the node was introduced: in the newest run of commits
# holding text with this fingerprint, the oldest. Returns (commit, date, node lines) or None.
def introduced(history: list[tuple[str, str, list[str] | None]], hash_: str | None) -> tuple[str, str, list[str]] | None:
    found = None
    for commit, date, node in history:
        if node is not None and fingerprint(node) == hash_:
            found = (commit, date, node)
        elif found:
            break
    return found


# Only the lines that differ, each run word-diffed, with a line of context either side.
def changed_passages(old: list[str], new: list[str]) -> str:
    runs = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        before = html.escape(old[i1 - 1].rstrip()) if i1 > 0 else ""
        after = html.escape(new[j2].rstrip()) if j2 < len(new) else ""
        body = word_diff("".join(old[i1:i2]), "".join(new[j1:j2]))
        runs.append(f'<pre class=diff><span class=context>{before}</span>\n{body}<span class=context>{after}</span></pre>')
    return "".join(runs) or "<p>No difference in the signed-off text.</p>"


# A pane's back and forward buttons; the page script enables them as its history allows.
def steps(pane: str) -> str:
    return (f'<button class="back" data-pane="{pane}" title="Back in this pane" disabled>◀</button>'
            f'<button class="forward" data-pane="{pane}" title="Forward in this pane" disabled>▶</button>')


# The tree, the node, and, once the page is split, a second pane beside it.
def page(title: str, body: str, sidebar: str, side: str | None = None) -> str:
    split = side is not None
    tools = (f'<div class="pane-tools">{steps("left")}'
             '<button class="split" title="Open a second pane for the links this node holds">Split</button></div>')
    side_html = (f'<section id="side"><div class="pane-tools">{steps("side")}'
                 '<button class="swap" title="Swap the two panes">⇄ Swap</button>'
                 f'<button class="close" title="Close this pane">× Close</button></div>{side}</section>') if split else ""
    # A red light at the top right while the repository has uncommitted changes, such as a
    # sign-off just written; committing is left to the user. Inside <main>, so each move updates it.
    light = ('<span id="uncommitted" title="The repository has uncommitted changes"></span>'
             if uncommitted() else "")
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
            f'<style>{STYLE}</style><script>{THEME}</script></head><body{" class=split" if split else ""}><aside>{sidebar}</aside>'
            f"<main>{light}{tools}{body}</main>{side_html}{THEME_TOGGLE}<script>{SCRIPT}</script></body></html>")


# Outside the panes, so a move never redraws it.
THEME_TOGGLE = ('<button class="theme-toggle" title="Switch dark mode on or off" aria-label="Dark mode">'
                '<svg class="moon" viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>'
                '<svg class="sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4'
                'M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>')


STYLE = r"""
body { font-family: system-ui, sans-serif; margin: 0; line-height: 1.5; display: flex; }
main { max-width: 52rem; padding: 2rem 1.5rem; flex: 1; min-width: 0; }
.math:not(.typeset) { font-family: ui-monospace, monospace; white-space: pre-wrap; }
div.math { margin: 1rem 0; overflow-x: auto; }
pre { background: #f4f4f4; padding: .75rem; overflow-x: auto; white-space: pre-wrap; }
table { border-collapse: collapse; }
td, th { border: 1px solid #ccc; padding: .2rem .5rem; text-align: left; }
blockquote { margin: 1rem 0; padding: 0 1rem; border-left: 4px solid #ddd; color: #555; }
.alert { margin: 1rem 0; padding: .1rem 1rem; border-left: 4px solid; }
.alert-title { font-weight: 600; margin: .5rem 0 0; }
.alert-note { border-color: #4078c0; } .alert-note .alert-title { color: #4078c0; }
.alert-tip { border-color: #2a8a3a; } .alert-tip .alert-title { color: #2a8a3a; }
.alert-important { border-color: #8250df; } .alert-important .alert-title { color: #8250df; }
.alert-warning { border-color: #b8860b; } .alert-warning .alert-title { color: #b8860b; }
.alert-caution { border-color: #c03030; } .alert-caution .alert-title { color: #c03030; }

/* The tree */
aside { width: 18rem; flex: none; height: 100vh; overflow-y: auto; position: sticky; top: 0; box-sizing: border-box;
        border-right: 1px solid #ddd; font-size: .85rem; padding: 1rem .5rem; }
aside ul { list-style: none; padding-left: .9rem; margin: 0; }
aside > ul { padding-left: 0; margin-bottom: .6rem; }
aside a { text-decoration: none; }
aside a.here { font-weight: bold; background: #e3ecff; border-radius: 3px; padding: 0 .25rem; margin-left: -.25rem; }
aside summary { list-style: none; cursor: pointer; }
aside summary::-webkit-details-marker { display: none; }
aside summary::before, aside li.leaf::before { display: inline-block; width: 1em; color: #999; }
aside summary::before { content: "▸"; }
aside details[open] > summary::before { content: "▾"; }
aside li.leaf::before { content: ""; }
/* Each file's part of the tree has its file name always shown, just above its shading at the
   top right, with room made for it */
aside li.branch { position: relative; border-radius: 4px; padding: .1rem 0; margin-top: 1rem; }
aside .branch-file { position: absolute; bottom: 100%; right: .3rem; font-size: .7rem; line-height: 1.3; color: #888; }
aside .below { visibility: hidden; margin-left: .3rem; }
aside summary:hover .below { visibility: visible; }
aside .below button { font-size: .7rem; line-height: 1; padding: 0 .3rem; border: 1px solid #ccc; background: #fff;
                      border-radius: 3px; cursor: pointer; }


/* Due for…: a button opening a drop-down of people to tick, their due nodes marked in the tree */
aside .due-bar { position: relative; display: flex; gap: .5rem; align-items: center; margin: 0 -.5rem .8rem;
                 padding: 0 .5rem .6rem; border-bottom: 1px solid #ddd; }
aside .due-open { font-size: .8rem; padding: .1rem .6rem; border: 1px solid #ccc; background: #fff;
                  border-radius: 3px; cursor: pointer; color: #333; white-space: nowrap; flex: 1; }
aside .review-label { color: #555; }
aside .request-open { font-size: .8rem; padding: .1rem .6rem; border: 1px solid #ccc; background: #fff;
                      border-radius: 3px; cursor: pointer; color: #333; white-space: nowrap; flex: 1; }
aside.picking .request-open { background: #e3ecff; border-color: #2f6fd6; }
/* While picking, each node's box sits in a column at the tree's right edge */
aside .pick { display: none; float: right; margin: .25rem .3rem 0 .3rem; }
aside.picking .pick { display: block; }
aside.picking a.due { width: calc(100% - 2.9em); }
/* A branch's fold button shows on hover at the row's right end, inside any due badge or box,
   so it never moves the label or its highlight */
aside summary { position: relative; }
aside .below { position: absolute; top: .1rem; right: .3rem; margin: 0; }
aside.picking .below { right: 1.7rem; }
/* The Due for and request bars, beneath the Review row and kept in view while the tree scrolls */
aside .review-panel[hidden] { display: none; }
aside .review-panel { position: sticky; top: -1rem; z-index: 4; margin: -.4rem -.5rem .6rem; padding: .45rem .6rem;
                      background: #f8faff; border-bottom: 1px solid #c8d4ee; box-shadow: 0 2px 6px rgba(0,0,0,.06); }
aside .review-panel .row { display: flex; gap: .4rem; align-items: center; }
aside .review-panel .row + .row { margin-top: .35rem; }
aside .review-panel .children { margin-left: auto; font-size: .8rem; color: #555; cursor: pointer;
                                display: flex; align-items: center; gap: .3rem; }
aside .review-panel .children input { margin: 0; }
aside .review-panel .mode { display: flex; gap: .5rem; font-size: .8rem; color: #555; }
aside .review-panel .mode label { display: flex; align-items: center; gap: .2rem; cursor: pointer; }
aside .review-panel .mode input { margin: 0; accent-color: #2f6fd6; }
aside .review-panel button, aside .names-pick summary { font-size: .8rem; padding: .1rem .6rem; border: 1px solid #ccc;
                      background: #fff; border-radius: 3px; cursor: pointer; white-space: nowrap; }
aside .review-panel button:disabled { opacity: .45; cursor: default; }
aside .review-panel .request-send:not(:disabled) { background: #2f6fd6; border-color: #2f6fd6; color: #fff; font-weight: 600; }
aside .names-pick { position: relative; flex: 1; min-width: 0; }
aside .names-pick summary { list-style: none; display: flex; gap: .3rem; align-items: center; }
aside .names-pick .ticked { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
aside .names-pick summary::-webkit-details-marker { display: none; }
aside .names-pick summary::before, aside .names-pick[open] > summary::before { content: none; }
aside .names-pick summary::after { content: "▾"; color: #666; }
aside .names-pick .names-box { position: absolute; left: 0; top: calc(100% + .3rem); z-index: 5; min-width: 12rem;
                      padding: .4rem .6rem; background: #fff; border: 1px solid #ccc; border-radius: 3px;
                      box-shadow: 0 2px 6px rgba(0,0,0,.12); }
aside .names-pick ul { padding: 0; margin: 0; }
aside .request-names ul { margin-bottom: .3rem; }
aside .names-pick li { display: flex; gap: .4rem; align-items: center; justify-content: space-between; }
aside .names-pick .remove { border: none; background: none; color: #b33; padding: 0 .2rem; }
aside .names-pick .add { display: flex; gap: .3rem; }
aside .names-pick .new-name { font-size: .8rem; flex: 1; min-width: 0; }
aside.due-marking .due-open { background: #fff0cc; border-color: #f2b54d; color: #6b4500; }
/* Two colour families: orange for Due for, matching the due highlight, and blue for Request,
   matching the Sign off and Apply buttons */
aside .due-panel { background: #fffaf0; border-bottom-color: #f2d29a; }
aside .due-panel .names-pick summary { border-color: #f2d29a; }
aside .due-panel .names-box { border-color: #f2d29a; }
aside .due-panel input[type=checkbox] { accent-color: #e0962a; }
aside .request-panel { background: #f5f8ff; border-bottom-color: #c8d4ee; }
aside .request-panel .names-pick summary { border-color: #c8d4ee; }
aside .request-panel .names-box { border-color: #c8d4ee; }
aside .request-panel input[type=checkbox], aside .pick { accent-color: #2f6fd6; }
aside .due-count { color: #8a5a00; font-weight: 600; font-size: .8rem; white-space: nowrap; }
aside a.due { display: inline-block; width: calc(100% - 1.4em); box-sizing: border-box; background: #fff0cc;
              border-radius: 3px; padding: 0 .3rem; margin-left: -.3rem; box-shadow: inset 3px 0 #f2b54d; }

/* The second pane, scrolled on its own beside the node */
#side { flex: 1; min-width: 0; max-width: 52rem; box-sizing: border-box; padding: 2rem 1.5rem; height: 100vh;
        overflow-y: auto; position: sticky; top: 0; border-left: 1px solid #ddd; background: #fcfcfc; }
.pane-tools { float: right; display: flex; gap: .3rem; margin-left: 1rem; }
.pane-tools button { font-size: .75rem; padding: .1rem .5rem; border: 1px solid #ccc; background: #fff;
                     border-radius: 3px; cursor: pointer; color: #555; }
body.split main .split { display: none; }
/* Split, each pane scrolls in a box of its own, its scrollbar at its own edge */
body.split { height: 100vh; overflow: hidden; }
body.split main { height: 100vh; overflow-y: auto; box-sizing: border-box; }
.pane-tools button:disabled { opacity: .35; cursor: default; }
.hint { color: #888; font-style: italic; }

/* Footer: fingerprint and sign-offs */
.meta { border-top: 1px solid #ccc; margin-top: 2rem; padding-top: 1rem; color: #888; font-size: .9rem; }
.meta a { color: #779; }
.ok { color: green; }
.stale { color: #b8860b; }
.stale-row { background: #fff1e0; }
.signoffs th { background: #eee; color: #555; font-weight: normal; }
.signoffs td { color: #111; }
.signoffs td a { color: #2f4f9f; }
.signoffs td.ok { color: green; }
.signoffs td.stale { color: #b8860b; }
.signoffs td.requested { color: #2f4f9f; }
.requested-row { background: #eef3ff; }

/* Sign off: a button opening a drop-down of names to tick */
.signoff { position: relative; display: inline-block; margin-left: .6rem; font-weight: normal; }
.signoff summary { list-style: none; cursor: pointer; font-size: .8rem; padding: .1rem .6rem; border: 1px solid #ccc;
                   background: #fff; border-radius: 3px; color: #333; white-space: nowrap; }
.signoff summary::-webkit-details-marker { display: none; }
.signoff[open] summary { border-bottom-left-radius: 0; border-bottom-right-radius: 0; }
.signoff .names { position: absolute; right: 0; top: 100%; z-index: 5; min-width: 11rem; background: #fff;
                  border: 1px solid #ccc; border-radius: 3px; padding: .4rem .6rem; box-shadow: 0 2px 6px rgba(0,0,0,.12); color: #333; }
.signoff button { font-size: .8rem; padding: .1rem .6rem; border: 1px solid #ccc; background: #fff;
                  border-radius: 3px; cursor: pointer; }
.signoff button:disabled { opacity: .45; cursor: default; }
.signoff ul { list-style: none; padding: 0; margin: .4rem 0; }
.signoff li { display: flex; gap: .4rem; align-items: center; justify-content: space-between; }
.signoff .remove { border: none; background: none; color: #b33; padding: 0 .2rem; }
.signoff .add { display: flex; gap: .3rem; }
.signoff .new-name { font-size: .8rem; flex: 1; min-width: 0; }
.signoff .names { min-width: 15rem; }
.signoff .actions { display: flex; gap: .4rem; align-items: center; }
.signoff .mode { display: flex; gap: .5rem; flex: 1; font-size: .8rem; color: #555; }
.signoff .mode label { display: flex; align-items: center; gap: .2rem; cursor: pointer; white-space: nowrap; }
.signoff .mode input { margin: 0; accent-color: #2f6fd6; }
.signoff .sign { white-space: nowrap; }
/* Dimmed with nobody ticked; filled once there are names to stamp */
.signoff .sign:disabled { opacity: .4; }
.signoff .sign:not(:disabled) { background: #2f6fd6; border-color: #2f6fd6; color: #fff; font-weight: 600; }
.signoff .sign:not(:disabled):hover { background: #2559b0; }
#uncommitted { position: fixed; top: .6rem; right: .6rem; width: .8rem; height: .8rem; border-radius: 50%;
               background: #d22; box-shadow: 0 0 4px #d22; z-index: 10; cursor: help; }

/* Sign-off diff */
del { background: #fdd; }
ins { background: #dfd; text-decoration: none; }
.context { color: #999; }
.section { font-size: .85rem; color: #666; margin: 1.5rem 0 .3rem; }
.diff-head { font-size: .85rem; display: flex; justify-content: space-between; gap: 2rem; align-items: flex-start;
             flex-wrap: wrap; border: 1px solid #ddd; border-radius: 4px; padding: .8rem 1rem; background: #fafafa; }
.about th, .about td, .compare th, .compare td { border: none; padding: .1rem .5rem; text-align: left; }
.about th, .compare th { color: #888; font-weight: normal; }
.about td { font-weight: 600; }
.about tr:first-child th, .compare tr:first-child th.was, .compare tr:first-child th.now { color: #555; font-weight: bold; }
.compare th.sub { padding-left: 1.2rem; }
.compare .was { background: #fff1e0; }
.compare .now { background: #e9f6e9; }
/* Dark mode: html.dark, set before the page draws from the choice kept in this browser, or the
   browser's own setting until there is one. It only overrides colours, so light mode is untouched. */
:root { --file-shade-0: #f3f3f3; --file-shade-1: #eaf5ea; }
/* Its button sits at the main pane's top left, just right of the tree: a moon, or in dark mode a sun */
.theme-toggle { position: fixed; top: .35rem; left: calc(18rem + .4rem); z-index: 10; width: 1.6rem; height: 1.6rem; padding: .25rem;
                border: 1px solid #ccc; border-radius: 50%; background: #fff; color: #555; cursor: pointer; line-height: 0; }
.theme-toggle svg { width: 100%; height: 100%; fill: none; stroke: currentColor; stroke-width: 2;
                    stroke-linecap: round; stroke-linejoin: round; }
.theme-toggle .sun, html.dark .theme-toggle .moon { display: none; }
html.dark .theme-toggle .sun { display: inline; }
html.dark { color-scheme: dark; --file-shade-0: #26282d; --file-shade-1: #1f2e24; }
html.dark body { background: #1a1b1e; color: #d8dade; }
html.dark a { color: #8ab4f8; }
html.dark a:visited { color: #b39ddb; }
html.dark pre { background: #25272c; }
html.dark td, html.dark th { border-color: #3a3d44; }
html.dark blockquote { border-left-color: #44474f; color: #a4a9b1; }
html.dark .alert-note { border-color: #6ea0e8; } html.dark .alert-note .alert-title { color: #6ea0e8; }
html.dark .alert-tip { border-color: #4cb860; } html.dark .alert-tip .alert-title { color: #4cb860; }
html.dark .alert-important { border-color: #a585f0; } html.dark .alert-important .alert-title { color: #a585f0; }
html.dark .alert-warning { border-color: #d4a73a; } html.dark .alert-warning .alert-title { color: #d4a73a; }
html.dark .alert-caution { border-color: #e06060; } html.dark .alert-caution .alert-title { color: #e06060; }
html.dark aside { border-right-color: #33363c; }
html.dark aside a.here { background: #2b3a5c; color: #cfe0ff; }
html.dark aside summary::before { color: #777; }
html.dark aside .branch-file { color: #8a8f97; }
html.dark aside .due-bar { border-bottom-color: #33363c; }
html.dark aside .review-label, html.dark aside .review-panel .children, html.dark aside .review-panel .mode { color: #a4a9b1; }
html.dark button, html.dark aside .names-pick summary, html.dark .signoff summary,
html.dark aside .due-open, html.dark aside .request-open, html.dark aside .below button, html.dark .pane-tools button {
  background: #2c2f35; border-color: #464a52; color: #d8dade; }
html.dark input[type=text], html.dark input:not([type]) { background: #1f2125; color: #d8dade; border: 1px solid #464a52; }
html.dark aside.picking .request-open { background: #2b3a5c; border-color: #4f8ff0; }
html.dark aside .review-panel { background: #22252b; border-bottom-color: #3a4560; box-shadow: 0 2px 6px rgba(0,0,0,.4); }
html.dark aside .names-pick summary::after { color: #999; }
html.dark aside .names-pick .names-box, html.dark .signoff .names { background: #25272c; border-color: #464a52; color: #d8dade;
  box-shadow: 0 2px 8px rgba(0,0,0,.5); }
html.dark aside .names-pick .remove, html.dark .signoff .remove { background: none; border: none; color: #f07a7a; }
html.dark aside.due-marking .due-open { background: #4a3410; border-color: #c98a2b; color: #f2c46d; }
html.dark aside .due-panel { background: #272218; border-bottom-color: #6b5020; }
html.dark aside .due-panel .names-pick summary, html.dark aside .due-panel .names-box { border-color: #6b5020; }
html.dark aside .request-panel { background: #1f2533; border-bottom-color: #3a4560; }
html.dark aside .request-panel .names-pick summary, html.dark aside .request-panel .names-box { border-color: #3a4560; }
html.dark aside .due-count { color: #f2c46d; }
html.dark aside a.due { background: #4a3410; color: #f7d999; box-shadow: inset 3px 0 #c98a2b; }
html.dark aside .review-panel .request-send:not(:disabled), html.dark .signoff .sign:not(:disabled) {
  background: #2f6fd6; border-color: #2f6fd6; color: #fff; }
html.dark .signoff .sign:not(:disabled):hover { background: #3d7fe6; }
html.dark #side { background: #1e1f23; border-left-color: #33363c; }
html.dark .hint { color: #8a8f97; }
html.dark .meta { border-top-color: #3a3d44; color: #9aa0a8; }
html.dark .meta a { color: #9fb0d8; }
html.dark .ok, html.dark .signoffs td.ok { color: #5cc46c; }
html.dark .stale, html.dark .signoffs td.stale { color: #d4a73a; }
html.dark .stale-row { background: #3a2c18; }
html.dark .signoffs th { background: #2c2f35; color: #a4a9b1; }
html.dark .signoffs td { color: #d8dade; }
html.dark .signoffs td a, html.dark .signoffs td.requested { color: #8ab4f8; }
html.dark .requested-row { background: #1f2a42; }
html.dark .signoff .mode { color: #a4a9b1; }
html.dark del { background: #5a2a2a; color: #f5d0d0; }
html.dark ins { background: #234a2a; color: #d0f0d4; }
html.dark .context { color: #7d828a; }
html.dark .section { color: #9aa0a8; }
html.dark .diff-head { background: #222429; border-color: #3a3d44; }
html.dark .about th, html.dark .compare th { color: #8a8f97; }
html.dark .about tr:first-child th, html.dark .compare tr:first-child th.was, html.dark .compare tr:first-child th.now { color: #c4c8ce; }
html.dark .compare .was { background: #3a2c18; }
html.dark .compare .now { background: #1f3523; }
"""

# Run in the head, before the page draws, so a dark page never flashes light.
THEME = ('const DARK_MODE = "dark-mode";'
         ' { const kept = localStorage.getItem(DARK_MODE);'
         ' document.documentElement.classList.toggle("dark", kept === null'
         ' ? matchMedia("(prefers-color-scheme: dark)").matches : kept === "true"); }')


SCRIPT = r"""
// A branch's button folds it and everything below it when any of that is open, and opens it all
// only once all of it is folded.
function toggleAll(event) {
  event.preventDefault();
  event.stopPropagation();
  const branch = branchOf(event.target.closest("details"));
  const open = !branch.some(d => d.open);
  branch.forEach(d => d.open = open);
  labelButtons();  // now, not on the toggle events, which arrive after the click
}
function branchOf(details) {
  return [details, ...details.querySelectorAll("details")];
}
// Each button shows what it would do, kept up to date however the tree was opened or folded.
function labelButtons() {
  document.querySelectorAll("aside > ul details").forEach(d => {
    const button = d.querySelector(":scope > summary .below button");
    const anyOpen = branchOf(d).some(x => x.open);
    button.textContent = anyOpen ? "−" : "+";
    button.title = anyOpen ? "Fold this and everything below" : "Open this and everything below";
  });
}
function bindTree() {
  document.querySelectorAll("aside > ul details").forEach(d => d.addEventListener("toggle", labelButtons));
  labelButtons();
}

// Moving between pages swaps only the page content, so the tree keeps whatever was folded.
// The destination's branches are opened, and nothing else. The URL holds the node on the
// left and, once split, the side pane's link as its side parameter, empty until one is followed.
function panes(url) {
  const u = new URL(url, location.href);
  const side = u.searchParams.get("side");
  u.searchParams.delete("side");
  return {left: u.pathname + u.search, side};
}

function urlOf(left, side) {
  const u = new URL(left, location.href);
  if (side !== null) u.searchParams.set("side", side);
  return u;
}

// Each pane's history, a list of the views it has shown and where it is in that list, kept
// in the browser's history entry so pane steps, browser steps and reloads agree.
let state = history.state || {left: start(panes(location.href).left),
                               side: panes(location.href).side === null ? null : start(panes(location.href).side)};
history.replaceState(state, "");

function start(url) { return {stack: [url], at: 0}; }

// A pane's history after it moves to url: anything forward of here is dropped. An empty
// side pane's place is taken by the first link followed into it.
function moved(pane, url) {
  if (!pane) return start(url);
  const stack = pane.stack.slice(0, pane.at + 1);
  if (stack[pane.at] === "") stack[pane.at] = url; else stack.push(url);
  return {stack, at: stack.length - 1};
}

function stepped(pane, by) {
  return {stack: pane.stack, at: pane.at + by};
}

function urlFor(next) {
  return urlOf(next.left.stack[next.left.at], next.side ? next.side.stack[next.side.at] : null);
}

function go(next, changed) {
  show(urlFor(next), changed, next);
}

// Tree links load on the left. Links in the side pane load there, and so do the node's own
// links once the page is split.
document.addEventListener("click", event => {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const button = event.target.closest("button");
  if (button?.matches(".split")) return go({left: state.left, side: start("")}, "side");
  if (button?.matches(".close")) return go({left: state.left, side: null}, "side");
  if (button?.matches(".swap") && state.side && state.side.stack[state.side.at])
    return go({left: state.side, side: state.left}, "both");
  if (button?.matches(".back, .forward")) {
    const pane = button.dataset.pane, by = button.matches(".back") ? -1 : 1;
    return go({...state, [pane]: stepped(state[pane], by)}, pane);
  }
  const link = event.target.closest("a[href]");
  if (!link) return;
  const url = new URL(link.href, location.href);
  if (url.origin !== location.origin || !["/node", "/approval"].includes(url.pathname)) return;
  event.preventDefault();
  const target = url.pathname + url.search;
  const inSide = link.closest("#side") || (link.closest("main") && state.side);
  if (inSide) go({...state, side: moved(state.side, target)}, "side");
  else go({...state, left: moved(state.left, target)}, "left");
});
window.addEventListener("popstate", event => {
  show(new URL(location.href), "both", event.state || state, false);
});

async function show(url, changed, next, addToHistory = true) {
  let response;
  try {
    response = await fetch(url);
  } catch {
    location.href = url;  // let the browser report it
    return;
  }
  if (!response.ok) {
    location.href = url;  // the server's error page, loaded whole
    return;
  }
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  state = next;
  if (addToHistory) history.pushState(state, "", url);
  document.title = page.title;
  document.body.className = page.body.className;
  if (changed !== "side") {
    document.querySelector("main").replaceWith(page.querySelector("main"));
    window.scrollTo(0, 0);
    updateTree(page.querySelector("aside"));
  }
  if (changed !== "left") showSide(page.querySelector("#side"));
  enableSteps();
  fillSignoffs();
  markDue();
  typesetMaths();
}

// Maths is sent as its TeX source and typeset by KaTeX, served by the viewer itself the first
// time a page holds any; if KaTeX is missing or can't read it, it stays as its source.
let katexLoad = null;
function loadKatex() {
  katexLoad ??= new Promise((resolve, reject) => {
    const css = Object.assign(document.createElement("link"), {rel: "stylesheet", href: "/katex/katex.min.css"});
    const js = Object.assign(document.createElement("script"), {src: "/katex/katex.min.js"});
    js.onload = resolve;
    js.onerror = () => { katexLoad = null; js.remove(); css.remove(); reject(); };
    document.head.append(css, js);
  });
  return katexLoad;
}
async function typesetMaths() {
  if (!document.querySelector(".math:not(.typeset)")) return;
  try { await loadKatex(); } catch { return; }
  document.querySelectorAll(".math:not(.typeset)").forEach(el => {
    try {
      katex.render(el.textContent, el, {displayMode: el.classList.contains("math-display"), throwOnError: true});
      el.classList.add("typeset");
    } catch {}
  });
}

function enableSteps() {
  document.querySelectorAll("button.back, button.forward").forEach(button => {
    const pane = state[button.dataset.pane];
    button.disabled = !pane || (button.matches(".back") ? pane.at === 0 : pane.at === pane.stack.length - 1);
  });
}

function showSide(nextSide) {
  const side = document.querySelector("#side");
  if (side && nextSide) side.replaceWith(nextSide);
  else if (nextSide) document.querySelector("main").after(nextSide);
  else side?.remove();
}

// The tree is redrawn only if the map's shape changed; otherwise the current node's mark moves
// and its branches open.
function updateTree(nextAside) {
  const aside = document.querySelector("aside");
  if (!aside || !nextAside) return;
  if (treeShape(aside) !== treeShape(nextAside)) {
    const picking = aside.classList.contains("picking");
    aside.replaceWith(nextAside);
    bindTree();
    restoreDueFor();
    if (picking) setPicking(true);
  } else {
    // Sign-offs and requests change who has each node due, and may add a signer.
    const due = new Map([...nextAside.querySelectorAll("a[data-due]")].map(a => [a.getAttribute("href"), a.dataset.due]));
    aside.querySelectorAll("a[data-due]").forEach(a => a.dataset.due = due.get(a.getAttribute("href")) ?? "[]");
    const names = aside.querySelector(".due-names"), nextNames = nextAside.querySelector(".due-names");
    if (names && nextNames && names.innerHTML !== nextNames.innerHTML) {
      names.innerHTML = nextNames.innerHTML;
      restoreDueFor();
    }
    const panel = aside.querySelector(".request-panel"), nextPanel = nextAside.querySelector(".request-panel");
    if (panel && nextPanel && panel.dataset.handles !== nextPanel.dataset.handles) {
      panel.dataset.handles = nextPanel.dataset.handles;
      if (!panel.hidden) fillRequest();
    }
    const href = nextAside.querySelector("a.here")?.getAttribute("href");
    aside.querySelectorAll("a.here").forEach(a => a.classList.remove("here"));
    const here = href && [...aside.querySelectorAll("a")].find(a => a.getAttribute("href") === href);
    if (here) {
      here.classList.add("here");
      for (let d = here.parentElement.closest("details"); d; d = d.parentElement.closest("details")) {
        if (here.closest("summary")?.parentElement !== d) d.open = true;
      }
    }
  }
  document.querySelector("aside a.here")?.scrollIntoView({block: "nearest"});
}

// The tree's links in order, with their nesting, ignoring which is marked current or folded.
function treeShape(aside) {
  return [...aside.querySelectorAll("a")].map(a => {
    let depth = 0;
    for (let li = a.closest("li"); li; li = li.parentElement.closest("li")) depth++;
    return depth + " " + a.getAttribute("href");
  }).join("\n");
}

// Sign off. The drop-down lists the map's handles and the names added in this browser, kept
// there until removed; only added names can be removed. The names ticked last are ticked again.
const ADDED = "signoff-added", TICKED = "signoff-ticked";
function stored(key) {
  try { return JSON.parse(localStorage.getItem(key)) || []; } catch { return []; }
}
function store(key, names) { localStorage.setItem(key, JSON.stringify(names)); }

function fillSignoffs() {
  document.querySelectorAll(".signoff").forEach(fillSignoff);
}
function fillSignoff(box) {
  fillNames(box);
  enableSign(box);
}
// The names to tick in a box: the map's handles, then those added in this browser.
function fillNames(box) {
  const handles = JSON.parse(box.dataset.handles), added = stored(ADDED).filter(n => !handles.includes(n));
  const ticked = new Set(stored(TICKED));
  const list = box.querySelector("ul");
  list.replaceChildren(...[...handles, ...added].map(name => {
    const li = document.createElement("li"), label = document.createElement("label"), tick = document.createElement("input");
    tick.type = "checkbox";
    tick.value = name;
    tick.checked = ticked.has(name);
    label.append(tick, " " + name);
    li.append(label);
    if (added.includes(name)) {
      const remove = document.createElement("button");
      remove.className = "remove";
      remove.title = "Remove this name";
      remove.textContent = "×";
      li.append(remove);
    }
    return li;
  }));
}
function tickedIn(box) {
  return [...box.querySelectorAll("ul input:checked")].map(tick => tick.value);
}
function enableSign(box) {
  const none = tickedIn(box).length === 0;
  box.querySelector("button.sign").disabled = none;
}

document.addEventListener("change", event => {
  const box = event.target.closest(".signoff");
  if (box) enableSign(box);
});
document.addEventListener("keydown", event => {
  if (event.key === "Enter" && event.target.matches(".signoff .new-name, .request-panel .new-name")) {
    event.preventDefault();
    addName(event.target.closest(".signoff, .request-panel"));
  }
});
document.addEventListener("click", event => {
  const box = event.target.closest(".signoff");
  const button = event.target.closest("button");
  if (!box || !button) return;
  event.preventDefault();
  if (button.matches(".add-name")) addName(box);
  else if (button.matches(".remove")) {
    const name = button.closest("li").querySelector("input").value;
    store(ADDED, stored(ADDED).filter(n => n !== name));
    store(TICKED, stored(TICKED).filter(n => n !== name));
    fillSignoffs();
    fillRequest();
  } else if (button.matches(".sign")) signOff(box, button, box.querySelector(".mode input:checked").value);
});

// The Sign off drop-down opens set to sign off, so a request or withdrawal is never left chosen.
document.addEventListener("click", event => {
  const box = event.target.closest(".signoff");
  if (box && !box.open && event.target.closest("summary")) box.querySelector(".mode input[value='']").checked = true;
});

// An open Sign off drop-down closes on a click anywhere outside it.
document.addEventListener("click", event => {
  if (!event.target.isConnected) return;  // a row just removed from inside it, such as an added name
  document.querySelectorAll(".signoff[open]").forEach(box => { if (!box.contains(event.target)) box.open = false; });
});

function addName(box) {
  const input = box.querySelector(".new-name"), name = input.value.trim();
  if (!name) return;
  if (!stored(ADDED).includes(name) && !JSON.parse(box.dataset.handles).includes(name))
    store(ADDED, [...stored(ADDED), name]);
  const ticks = new Set(tickedIn(box));
  ticks.add(name);
  input.value = "";
  fillNames(box);
  box.querySelectorAll("ul input").forEach(tick => tick.checked = ticks.has(tick.value));
  if (box.matches(".signoff")) enableSign(box);
  else enableRequest();
}

// A sign-off, or a request for one sent to /request, or its withdrawal sent to /withdraw; the
// page is redrawn in place to show it.
const REFUSED = {"": "Not signed off: ", "/request": "Not requested: ", "/withdraw": "Not withdrawn: "};
async function signOff(box, button, action) {
  const names = tickedIn(box);
  if (!names.length) return;
  button.disabled = true;
  const {token, file, name, fingerprint} = box.dataset;
  const response = await fetch(action || "/signoff", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(action ? {token, nodes: [{file, name}], names} : {token, file, name, fingerprint, names}),
  });
  if (!response.ok) {
    alert(REFUSED[action] + await response.text());
    enableSign(box);
    return;
  }
  store(TICKED, names);
  show(urlFor(state), "both", state, false);
}

// Due for…: its bar marks the nodes due for any person ticked, and counts them. The people
// ticked, and whether the bar is open, are kept in this browser; closed, nothing is marked.
const DUE_FOR = "due-for", DUE_OPEN = "due-open";
function duePanel() { return document.querySelector("aside .due-panel"); }
function dueFor() {
  return [...document.querySelectorAll("aside .due-names input:checked")].map(tick => tick.value);
}
function markDue() {
  const panel = duePanel(), open = panel && !panel.hidden, who = open ? dueFor() : [];
  const due = [...document.querySelectorAll("aside a[data-due]")].filter(a => JSON.parse(a.dataset.due).some(n => who.includes(n)));
  document.querySelectorAll("aside a[data-due]").forEach(a => a.classList.toggle("due", due.includes(a)));
  const count = document.querySelector("aside .due-count");
  if (count) count.textContent = who.length ? `${due.length} due` : "";
  const ticked = panel?.querySelector(".ticked");
  if (ticked) ticked.textContent = dueFor().length ? dueFor().join(", ") : "Names";
}
function restoreDueFor() {
  const kept = new Set(stored(DUE_FOR));
  document.querySelectorAll("aside .due-names input").forEach(tick => tick.checked = kept.has(tick.value));
  setDue(localStorage.getItem(DUE_OPEN) === "true");
}
function setDue(on) {
  const aside = document.querySelector("aside"), panel = duePanel();
  if (!aside || !panel) return;
  if (on && aside.classList.contains("picking")) setPicking(false);
  panel.hidden = !on;
  aside.classList.toggle("due-marking", on);
  if (!on) panel.querySelector(".names-pick").open = false;
  localStorage.setItem(DUE_OPEN, on);
  markDue();
}
// The button is outside the panes, so moves leave it be, and the choice is kept for good.
document.addEventListener("click", event => {
  if (!event.target.closest(".theme-toggle")) return;
  localStorage.setItem(DARK_MODE, document.documentElement.classList.toggle("dark"));
});
document.addEventListener("change", event => {
  if (!event.target.matches("aside .due-names input")) return;
  store(DUE_FOR, dueFor());
  markDue();
});
document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button?.matches("aside .due-open")) setDue(duePanel().hidden);
  // An open names drop-down closes on a click anywhere outside it.
  if (!event.target.isConnected) return;  // a row just removed from inside it, such as an added name
  document.querySelectorAll("aside .names-pick[open]").forEach(d => { if (!d.contains(event.target)) d.open = false; });
});

// Request…: while picking, each node in the tree has a box to pick it by; with Select children
// ticked, picking a node picks everything below it too, each then unpickable singly. The panel
// above the tree sends one request for every node picked, from each name ticked; on success
// the picks clear and the tree's due marks are redrawn. Select children is kept in this browser.
const PICK_CHILDREN = "pick-children";
function requestPanel() { return document.querySelector("aside .request-panel"); }
function picked() {
  const seen = new Set();
  return [...document.querySelectorAll("aside .pick:checked")].map(box => {
    const url = new URL(box.previousElementSibling.href);
    return {file: url.searchParams.get("file"), name: url.searchParams.get("name")};
  }).filter(n => !seen.has(n.file + "\n" + n.name) && seen.add(n.file + "\n" + n.name));
}
function fillRequest() {
  const panel = requestPanel();
  if (!panel) return;
  fillNames(panel);
  enableRequest();
}
function enableRequest() {
  const panel = requestPanel();
  if (!panel) return;
  const nodes = picked().length, names = tickedIn(panel);
  panel.querySelector(".request-names .ticked").textContent = names.length ? names.join(", ") : "Names";
  panel.querySelector(".request-send").disabled = !nodes || !names.length;
}
function setPicking(on) {
  const aside = document.querySelector("aside"), panel = requestPanel();
  if (!aside || !panel) return;
  if (on && !duePanel()?.hidden) setDue(false);
  aside.classList.toggle("picking", on);
  panel.hidden = !on;
  if (!on) {
    aside.querySelectorAll(".pick").forEach(box => box.checked = false);
    panel.querySelector(".request-names").open = false;
  }
  else {
    aside.querySelector(".pick-children").checked = localStorage.getItem(PICK_CHILDREN) === "true";
    panel.querySelector("input[name=request-mode][value='/request']").checked = true;
    fillRequest();
  }
}
async function sendRequest(button, action) {
  const panel = requestPanel(), names = tickedIn(panel), nodes = picked();
  if (!names.length || !nodes.length) return;
  button.disabled = true;
  const response = await fetch(action, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({token: panel.dataset.token, nodes, names}),
  });
  if (!response.ok) {
    alert(REFUSED[action] + await response.text());
    enableRequest();
    return;
  }
  // The request or withdrawal done, the Due for bar opens on the names, marking what awaits them.
  store(TICKED, names);
  store(DUE_FOR, names);
  setPicking(false);
  localStorage.setItem(DUE_OPEN, true);
  await show(urlFor(state), "both", state, false);
  restoreDueFor();
}
document.addEventListener("change", event => {
  if (event.target.matches("aside .pick")) {
    if (document.querySelector("aside .pick-children")?.checked)
      event.target.closest("li").querySelectorAll(".pick").forEach(box => box.checked = event.target.checked);
    enableRequest();
  } else if (event.target.matches("aside .pick-children")) {
    localStorage.setItem(PICK_CHILDREN, event.target.checked);
  } else if (event.target.closest("aside .request-panel")) enableRequest();
});
document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button || !button.closest("aside .due-bar, aside .request-panel")) return;
  if (button.matches(".request-open")) setPicking(!document.querySelector("aside").classList.contains("picking"));
  else if (button.matches(".request-send"))
    sendRequest(button, requestPanel().querySelector("input[name=request-mode]:checked").value);
  else if (button.closest(".request-panel")) {
    event.preventDefault();
    if (button.matches(".add-name")) addName(requestPanel());
    else if (button.matches(".remove")) {
      const name = button.closest("li").querySelector("input").value;
      store(ADDED, stored(ADDED).filter(n => n !== name));
      store(TICKED, stored(TICKED).filter(n => n !== name));
      fillSignoffs();
      fillRequest();
    }
  }
});

bindTree();
enableSteps();
fillSignoffs();
restoreDueFor();
typesetMaths();
document.querySelector("aside a.here")?.scrollIntoView({block: "center"});
"""


# --- The map ---

# Node names in file order.
def nodes_of(lines: list[str]) -> list[str]:
    return list(node_index(lines))


def node_lines(lines: list[str], name: str) -> list[str]:
    start, end = node_index(lines)[name]
    return lines[start:end]


# Each node's line range, by name, in file order. A file read through read_map is indexed
# once and kept with its text, so drawing the tree doesn't rescan it per lookup; other
# text, such as an old version from git, is indexed afresh.
def node_index(lines: list[str]) -> dict[str, tuple[int, int]]:
    cached = _index_cache.get(id(lines))
    if cached and cached[0] is lines:
        return cached[1]
    return index_of(lines)


# The first node of each name wins, as a link to a repeated heading reaches the first.
def index_of(lines: list[str]) -> dict[str, tuple[int, int]]:
    index: dict[str, tuple[int, int]] = {}
    for name, span in node_ranges(lines):
        index.setdefault(name, span)
    return index


def node_ranges(lines: list[str]) -> list[tuple[str, tuple[int, int]]]:
    starts, in_fence = [], False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence and line.startswith("# "):
            starts.append((line[2:].strip(), i))
    ends = [i for _, i in starts[1:]] + [len(lines)]
    return [(name, (start, end)) for (name, start), end in zip(starts, ends)]


# The root is the node with no parent link; failing that, the first node.
def root_node(lines: list[str]) -> str:
    for name in nodes_of(lines):
        if not any(line.startswith("[↑") for line in node_lines(lines, name)[1:6]):
            return name
    return nodes_of(lines)[0]


def id_of(node: list[str]) -> str | None:
    for line in scaffolding_block(node[1:]):
        if m := re.match(r"^id:\s*(\S+)", line):
            return m.group(1)
    return None


# Each signer's stamp date and fingerprint, None for a request. Stamps are read from the
# scaffolding block only, so an example quoted later in the node is never taken for one.
def stamp_details(node: list[str]) -> dict[str, tuple[str, str | None]]:
    found = {}
    for line in scaffolding_block(node[1:]):
        m = STAMP.match(line)
        if m:
            at = re.search(r"\bat:\s*([0-9-]+)", line)
            hash_ = None if m.group(4) == "null" else m.group(4)
            found[m.group(1) or m.group(2) or m.group(3)] = (at.group(1) if at else "", hash_)
    return found


# Who has the node due: each signer whose stamp is stale or requested. A node with no stamp
# for someone is never due for them, nor is Contents.
def due_for(file: str, name: str) -> list[str]:
    if name == "Contents":
        return []
    node = node_lines(read_map(file), name)
    current = fingerprint(node)
    return [who for who, (_, hash_) in stamp_details(node).items() if hash_ != current]


# --- Sign-offs ---

# Writes each name's stamp under the node's signers: key, renaming an older approvals: key
# and adding the key if absent, and replacing that name's earlier stamp, and nothing else. Refused if the node's fingerprint
# on disk is not the one its page was rendered with, so no one signs off text they weren't shown.
# Returns the handles written.
def sign_off(file: str, name: str, shown: str, names: list) -> list[str]:
    handles = checked_handles(names)
    if name == "Contents":
        raise Refused(400, "Contents is never signed off")
    with WRITE_LOCK:
        path = map_path(file)
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        start, end = index_of(lines)[name]
        current = fingerprint(lines[start:end])
        if current != shown:
            raise Refused(409, "The node has changed since this page was shown; reload it and read it again")
        if not scaffolding_block(lines[start + 1:end]):
            raise Refused(400, "The node has no scaffolding block to hold a sign-off")
        restamp(lines, start, end, handles, f"{{at: {date.today().isoformat()}, hash: {current}}}")
        replace_file(path, lines)
        return handles


# A request for sign-off from each name on each node, across map files: hash: null, and only
# for a name with no stamp on the node, so no stamp is replaced. Or, withdrawing, each name's
# requested stamp removed, a name with no request on the node passed by, so no sign-off given
# is ever removed; the signers: key stays, even if left empty. Every node is checked before
# anything is written, and if any can't take the write, nothing is and the refusal names each
# such node and why. Each changed file is then written to a temporary and swapped in; a failure
# among the swaps is not rolled back, but each swap is whole. Returns the number of stamps
# written or removed.
def request_signoffs(nodes: list[tuple[str, str]], names: list, withdraw: bool = False) -> int:
    handles = checked_handles(names)
    with WRITE_LOCK:
        files: dict[Path, list[str]] = {}
        targets, problems = [], []
        for file, name in nodes:
            try:
                path = map_path(file)
                if path not in files:
                    files[path] = path.read_text(encoding="utf-8").splitlines(keepends=True)
            except PermissionError:
                problems.append(f"{file}: outside the map's directory")
                continue
            except (FileNotFoundError, IsADirectoryError):
                problems.append(f"{file}: no such map file")
                continue
            span = index_of(files[path]).get(name)
            if name == "Contents":
                problems.append(f"{file} › {name}: Contents is never signed off")
            elif span is None:
                problems.append(f"{file} › {name}: no such node")
            elif not scaffolding_block(files[path][span[0] + 1:span[1]]):
                if not withdraw:
                    problems.append(f"{file} › {name}: no scaffolding block to hold a request")
            else:
                targets.append((path, name))
        if problems:
            raise Refused(400, ("Nothing withdrawn:\n" if withdraw else "Nothing requested:\n") + "\n".join(problems))
        written, changed = 0, []
        value = f"{{at: {date.today().isoformat()}, hash: null}}"
        for path, name in targets:
            lines = files[path]
            start, end = index_of(lines)[name]
            stamped = stamp_details(lines[start:end])
            if withdraw:
                chosen = [h for h in handles if h.strip('"') in stamped and stamped[h.strip('"')][1] is None]
            else:
                chosen = [h for h in handles if h.strip('"') not in stamped]
            if chosen:
                if withdraw:
                    unstamp(lines, start, end, chosen)
                else:
                    restamp(lines, start, end, chosen, value)
                written += len(chosen)
                if path not in changed:
                    changed.append(path)
        temporaries = []
        for path in changed:
            temporary = path.with_name(path.name + ".signing")
            temporary.write_text("".join(files[path]), encoding="utf-8")
            temporaries.append((temporary, path))
        for temporary, path in temporaries:
            os.replace(temporary, path)
        return written


def checked_handles(names: list) -> list[str]:
    handles = [checked_handle(n) for n in names]
    if not handles:
        raise Refused(400, "No names ticked")
    return handles


# Puts the handles' stamps, with the value given, into the scaffolding block of the node
# spanning lines[start:end], in place.
def restamp(lines: list[str], start: int, end: int, handles: list[str], value: str) -> None:
    node = lines[start:end]
    block = scaffolding_block(node[1:])
    first = start + 1 + skip_nav(node[1:])
    lines[first:first + len(block)] = with_stamps(block, handles, value)


# Removes the handles' stamp lines from the scaffolding block of the node spanning
# lines[start:end], in place, leaving the signers: key.
def unstamp(lines: list[str], start: int, end: int, handles: list[str]) -> None:
    node = lines[start:end]
    block = scaffolding_block(node[1:])
    first = start + 1 + skip_nav(node[1:])
    keys = {h.strip('"') for h in handles}
    lines[first:first + len(block)] = [l for l in block
                                       if not ((m := STAMP.match(l)) and (m.group(1) or m.group(2) or m.group(3)) in keys)]


def replace_file(path: Path, lines: list[str]) -> None:
    temporary = path.with_name(path.name + ".signing")
    temporary.write_text("".join(lines), encoding="utf-8")
    os.replace(temporary, path)


def checked_handle(name) -> str:
    if not isinstance(name, str) or not (name := name.strip()) or len(name) > 64 \
            or any(c in name for c in '"\'{}\n\r#'):
        raise Refused(400, f"Not a name a stamp can hold: {name!r}")
    return f'"{name}"' if ":" in name or not (name[0].isalnum() or name[0] == "_") else name


# The scaffolding block with a stamp line per handle: an earlier stamp by the same handle is
# replaced in place, a new one goes at the end of the signers mapping, which is added before
# the closing fence if absent. An older approvals: key is renamed first, as Sign-off Stamp
# (ndd.map.md#sign-off-stamp) directs for every write.
def with_stamps(block: list[str], handles: list[str], value: str) -> list[str]:
    block = [re.sub(r"^approvals:(\s*)$", r"signers:\1", l) for l in block]
    for handle in handles:
        line = f"  {handle}: {value}\n"
        key = handle.strip('"')
        found = [i for i, l in enumerate(block) if (m := STAMP.match(l)) and (m.group(1) or m.group(2) or m.group(3)) == key]
        if found:
            block[found[0]] = line
            continue
        top = [i for i, l in enumerate(block) if re.match(r"^signers:\s*$", l)]
        if not top:
            block[-1:-1] = ["signers:\n"]
            top = [len(block) - 2]
        at = top[0] + 1
        while at < len(block) - 1 and block[at].startswith((" ", "\t")):
            at += 1
        block[at:at] = [line]
    return block


# Every handle stamped anywhere in the map, for the sign-off drop-down.
def map_handles() -> list[str]:
    seen: set = set()
    tree_item(ENTRY, root_node(read_map(ENTRY)), ("", ""), seen)
    files = list(dict.fromkeys(f for f, _ in seen)) + maps_linked_beyond(seen)
    handles = {who for file in files for name in nodes_of(read_map(file))
               for who in stamp_details(node_lines(read_map(file), name))}
    return sorted(handles, key=str.lower)


# Whether the map's git repository has anything uncommitted; False outside a repository.
def uncommitted() -> bool:
    status = subprocess.run("git status --porcelain", shell=True, cwd=ROOT, capture_output=True, text=True)
    return status.returncode == 0 and bool(status.stdout.strip())


# --- Fingerprints, as method/util/fingerprint.py computes them ---
# Carried here so the viewer runs on its own; tests/fingerprint_test.py checks the two agree.

# Heading line to the line before the next heading, scaffolding block and navigation-link
# lines dropped, every whitespace character removed, first eight hex digits of SHA-256.
def fingerprint(node_lines: list[str]) -> str:
    text = re.sub(r"\s+", "", "".join([node_lines[0]] + strip_scaffolding(node_lines[1:])))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def scaffolding_block(body: list[str]) -> list[str]:
    i = skip_nav(body)
    if i < len(body) and body[i].startswith("```yaml"):
        return body[i:end_of_fence(body, i) + 1]
    return []


def strip_scaffolding(body: list[str]) -> list[str]:
    i = skip_nav(body)
    if i < len(body) and body[i].startswith("```yaml"):
        i = end_of_fence(body, i) + 1
    return body[i:]


def skip_nav(body: list[str]) -> int:
    i = 0
    while i < len(body) and (body[i].strip() == "" or LINK_ONLY_LINE.match(body[i])):
        i += 1
    return i


def end_of_fence(lines: list[str], start: int) -> int:
    for i in range(start + 1, len(lines)):
        if FENCE.match(lines[i]):
            return i
    return len(lines) - 1


# The contents tree, followed from the entry map's root through each node's child links.
# Every other map file linked from a map in the tree, such as one the entry links to only
# in prose, gets its own file's tree beneath, so the tree is the same on every page.
def tree_html(current: tuple[str, str]) -> str:
    seen: set = set()
    root = root_node(read_map(ENTRY))
    trees = [tree_item(ENTRY, root, current, seen)]
    for file in maps_linked_beyond(seen) + ([current[0]] if current[0] else []):
        if file not in {f for f, _ in seen}:
            trees.append(tree_item(file, root_node(read_map(file)), current, seen))
    return due_bar() + request_panel() + "".join(f"<ul>{t}</ul>" for t in trees)


# Above the tree, under Review: a Due for… button and a Request… button, each opening its bar
# beneath, one at a time. The Due for bar has a drop-down of the map's signers to tick, the
# count of nodes due for them, its button above closing it again; the page script marks the due nodes,
# from each tree link's data-due, the signers it is due for.
def due_bar() -> str:
    names = "".join(f'<li><label><input type="checkbox" value="{html.escape(h)}"> {html.escape(h)}</label></li>'
                    for h in map_handles())
    return ('<div class="due-bar"><span class="review-label">Review:</span>'
            '<button class="due-open" title="Mark the nodes due for review by the people ticked">Due for …</button>'
            '<button class="request-open" title="Pick nodes in the tree and ask the people ticked to sign them off">'
            'Request …</button></div>'
            '<div class="review-panel due-panel" hidden><div class="row">'
            '<details class="names-pick" title="Whose due nodes to mark"><summary><span class="ticked">Names</span></summary>'
            f'<div class="names-box"><ul class="due-names">{names}</ul></div></details>'
            '<span class="due-count"></span></div></div>')


# Above the tree, kept in view while picking, which Request… toggles: a drop-down of names to
# tick and Apply; beneath them, whether Apply requests or withdraws, and the Select children
# toggle.
def request_panel() -> str:
    attrs = f'data-token="{html.escape(TOKEN)}" data-handles="{html.escape(json.dumps(map_handles()))}"'
    return (f'<div class="review-panel request-panel" hidden {attrs}>'
            '<div class="row"><details class="names-pick request-names" title="Who to ask">'
            '<summary><span class="ticked">Names</span></summary><div class="names-box"><ul></ul>'
            '<div class="add"><input class="new-name" placeholder="Add a name" maxlength="64">'
            '<button class="add-name">Add</button></div></div></details>'
            '<button class="request-send" disabled '
            'title="Request, or withdraw a request, from each ticked name on each picked node">Apply</button></div>'
            '<div class="row">'
            '<span class="mode"><label title="Ask each ticked name with no stamp for a sign-off">'
            '<input type="radio" name="request-mode" value="/request" checked>request</label>'
            '<label title="Withdraw each ticked name\'s request; a sign-off is never removed">'
            '<input type="radio" name="request-mode" value="/withdraw">withdraw</label></span>'
            '<label class="children" '
            'title="Picking a node picks everything below it too"><input type="checkbox" class="pick-children">'
            'children</label></div></div>')


# The map files linked from the maps already in the tree, and from those in turn, in the
# order first found, that the tree's child links don't reach.
def maps_linked_beyond(seen: set) -> list[str]:
    found = list(dict.fromkeys(f for f, _ in seen))
    for file in found:
        found.extend(f for f in linked_maps(file) if f not in found)
    in_tree = {f for f, _ in seen}
    return [f for f in found if f not in in_tree]


def linked_maps(file: str) -> list[str]:
    targets = re.findall(r"\]\(([^)#]+\.md)#", "".join(read_map(file)))
    linked = []
    for target in targets:
        path = os.path.normpath(Path(file).parent / target)
        try:
            map_path(path).stat()
        except (OSError, PermissionError):
            continue
        if path not in linked:
            linked.append(path)
    return linked


# Each file's part of the tree is shaded, its file name always shown just above it at the top
# right. Shades alternate grey and green as the tree crosses from file to file, so neighbours differ;
# the stylesheet sets the FILE_SHADES of them for each mode.
FILE_SHADES = 2


def tree_item(file: str, name: str, current: tuple[str, str], seen: set,
              parent_file: str = "", shade: int = -1) -> str:
    seen.add((file, name))
    kids = [k for k in children(file, name) if k not in seen]
    seen.update(kids)
    mark = ' class="here"' if (file, name) == current else ""
    due = html.escape(json.dumps(due_for(file, name)))
    pick = "" if name == "Contents" else '<input type="checkbox" class="pick" title="Pick for a request">'
    label = f'<a href="{node_url(file, name)}" data-due="{due}"{mark}>{html.escape(name)}</a>{pick}'
    classes, shade_style, file_tag = [] if kids else ["leaf"], "", ""
    if file != parent_file:
        shade += 1
        classes.append("branch")
        shade_style = f' style="background: var(--file-shade-{shade % FILE_SHADES})"'
        file_tag = f'<span class="branch-file">{html.escape(file)}</span>'
    attrs = f' class="{" ".join(classes)}"' if classes else ""
    if not kids:
        return f"<li{attrs}{shade_style}>{file_tag}{label}</li>"
    inner = "".join(tree_item(f, n, current, seen, file, shade) for f, n in kids)
    # Beside the triangle: one button that folds this node and everything below it, or opens it all.
    below = '<span class="below"><button onclick="toggleAll(event)">−</button></span>'
    return f'<li{attrs}{shade_style}>{file_tag}<details open><summary>{label}{below}</summary><ul>{inner}</ul></details></li>'


def children(file: str, name: str) -> list[tuple[str, str]]:
    body = node_lines(read_map(file), name)[1:]
    found = []
    for line in body[:skip_nav(body)]:
        m = re.match(r"^\[([^\]]+)\]\(([^)]+)\)", line)
        if m and not m.group(1).startswith("↑") and (target := resolve(m.group(2), file)):
            found.append(target)
    return found


# --- Rendering ---

# The markdown maps use, rendered block by block: paragraphs, headings, nested and numbered
# lists, blockquotes and GitHub alerts, tables, fenced code, and maths as GitHub reads it.
# Hand-rolled rather than a library so the script still runs anywhere with no network; maths
# is left as its TeX source, for the page script to typeset with the KaTeX shipped beside it.
def render_markdown(lines: list[str], file: str) -> str:
    return "\n".join(blocks_of([line.rstrip("\n") for line in lines], file))


LIST_ITEM = re.compile(r"^( *)([-*+]|\d+[.)]) +(.*)")
HEADING = re.compile(r"^(#{2,6}) +(.*?)\s*#*\s*$")
CODE_FENCE = re.compile(r"^\s*(`{3,})")
ALERT = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$", re.IGNORECASE)


def blocks_of(lines: list[str], file: str) -> list[str]:
    out, i = [], 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        block, i = block_at(lines, i, file)
        out.append(block)
    return out


# The block starting at line i, rendered, and the line after it.
def block_at(lines: list[str], i: int, file: str) -> tuple[str, int]:
    text = lines[i]
    if m := CODE_FENCE.match(text):
        if text.strip()[len(m.group(1)):].strip().lower() == "math":
            return math_fence(lines, i, m.group(1))
        return code_block(lines, i, m.group(1))
    if text.strip().startswith("$$"):
        return math_dollars(lines, i)
    if m := HEADING.match(text):
        return f"<h{len(m.group(1))}>{inline(m.group(2), file)}</h{len(m.group(1))}>", i + 1
    if text.startswith(">"):
        return blockquote(lines, i, file)
    if text.startswith("|"):
        end = run_end(lines, i, lambda line: line.startswith("|"))
        return render_table(lines[i:end], file), end
    if m := LIST_ITEM.match(text):
        return list_block(lines, i, m, file)
    end = run_end(lines, i + 1, lambda line: line.strip() and not starts_block(line))
    return f"<p>{inline(' '.join(line.strip() for line in lines[i:end]), file)}</p>", end


def starts_block(line: str) -> bool:
    return bool(CODE_FENCE.match(line) or HEADING.match(line) or LIST_ITEM.match(line)
                or line.startswith((">", "|")) or line.strip().startswith("$$"))


def run_end(lines: list[str], i: int, belongs) -> int:
    while i < len(lines) and belongs(lines[i]):
        i += 1
    return i


# A fence closes on a line of at least as many backticks, so a fence can quote a shorter one.
def code_block(lines: list[str], i: int, ticks: str) -> tuple[str, int]:
    end = run_end(lines, i + 1, lambda line: not (line.strip().startswith(ticks) and set(line.strip()) == {"`"}))
    code = "".join(html.escape(line) + "\n" for line in lines[i + 1:end])
    return f"<pre><code>{code}</code></pre>", end + 1


# Displayed maths from a fence whose info string is math, closing as a code fence does.
def math_fence(lines: list[str], i: int, ticks: str) -> tuple[str, int]:
    end = run_end(lines, i + 1, lambda line: not (line.strip().startswith(ticks) and set(line.strip()) == {"`"}))
    return math_html("\n".join(lines[i + 1:end]), True), end + 1


# Displayed maths between $$ and the next line ending $$, which may be the same line.
def math_dollars(lines: list[str], i: int) -> tuple[str, int]:
    first = lines[i].strip()[2:]
    if first.rstrip().endswith("$$"):
        return math_html(first.rstrip()[:-2], True), i + 1
    end = run_end(lines, i + 1, lambda line: not line.rstrip().endswith("$$"))
    tex = "\n".join([first] + lines[i + 1:end] + ([lines[end].rstrip()[:-2]] if end < len(lines) else []))
    return math_html(tex, True), end + 1


# TeX left as text in a marked element, displayed or inline; within a line it is a span either way.
def math_html(tex: str, display: bool, tag: str = "div") -> str:
    return f'<{tag} class="math{" math-display" if display else ""}">{html.escape(tex.strip())}</{tag}>'


# A GitHub alert, a blockquote opening with [!IMPORTANT] or the like, gets its kind as a title.
def blockquote(lines: list[str], i: int, file: str) -> tuple[str, int]:
    end = run_end(lines, i, lambda line: line.startswith(">"))
    inner = [re.sub(r"^> ?", "", line) for line in lines[i:end]]
    if inner and (m := ALERT.match(inner[0])):
        kind = m.group(1).lower()
        body = "\n".join(blocks_of(inner[1:], file))
        return f'<div class="alert alert-{kind}"><p class="alert-title">{kind.title()}</p>{body}</div>', end
    return f"<blockquote>{chr(10).join(blocks_of(inner, file))}</blockquote>", end


# A run of items sharing one indent and one kind, bulleted or numbered. An item holds what
# follows it indented deeper, so a nested list or a second paragraph renders inside it.
# Items with no blank line between them are tight: their text is not wrapped in paragraphs.
def list_block(lines: list[str], i: int, first: re.Match, file: str) -> tuple[str, int]:
    indent, ordered = len(first.group(1)), first.group(2)[0].isdigit()
    items, loose, item = [], False, first
    while True:
        body, i = list_item(lines, i, item, indent)
        items.append(body)
        loose = loose or "" in body
        after = run_end(lines, i, lambda line: not line.strip())
        item = LIST_ITEM.match(lines[after]) if after < len(lines) else None
        if not (item and len(item.group(1)) == indent and item.group(2)[0].isdigit() == ordered):
            break
        loose = loose or after > i
        i = after
    rendered = "".join(f"<li>{item_html(body, loose, file)}</li>" for body in items)
    if not ordered:
        return f"<ul>{rendered}</ul>", i
    start = int(first.group(2)[:-1])
    return f'<ol{f" start={start}" if start != 1 else ""}>{rendered}</ol>', i


# One item's lines with its marker removed and its continuation de-indented, and the line after it.
def list_item(lines: list[str], i: int, item: re.Match, indent: int) -> tuple[list[str], int]:
    content_indent = item.start(3)
    body, i = [item.group(3)], i + 1
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            after = run_end(lines, i, lambda line: not line.strip())
            if after == len(lines) or indentation(lines[after]) <= indent:
                break
            body.extend([""] * (after - i))
            i = after
        elif indentation(line) > indent:
            body.append(line[min(content_indent, indentation(line)):])
            i += 1
        else:
            break
    return body, i


def item_html(body: list[str], loose: bool, file: str) -> str:
    blocks = blocks_of(body, file)
    if not loose and blocks and blocks[0].startswith("<p>"):
        blocks[0] = blocks[0][3:-4]
    return "\n".join(blocks)


def indentation(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def render_table(rows: list[str], file: str) -> str:
    cells = [[c.strip() for c in row.strip("|").split("|")] for row in rows if not re.match(r"^\|[-\s|]+\|$", row)]
    head, *body = cells
    return ("<table><tr>" + "".join(f"<th>{inline(c, file)}</th>" for c in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{inline(c, file)}</td>" for c in r) + "</tr>" for r in body) + "</table>")


# Inline maths is $$…$$, displayed, or $…$ with no space just inside either dollar and no word
# or digit just outside, so prices such as $5 and $10 stay text. Code is taken out first, so
# maths in it stays literal, and maths before the rest, so emphasis never reaches its TeX.
INLINE_MATH = re.compile(r"\$\$(.+?)\$\$|(?<![\\$\w])\$(?![\s$])((?:\\.|[^$\\])+?)(?<![\s\\])\$(?![\w$])")


def inline(text: str, file: str) -> str:
    codes, maths = [], []
    text = re.sub(r"`([^`]+)`", lambda m: codes.append(m.group(1)) or f"\x00{len(codes) - 1}\x00", text)
    text = INLINE_MATH.sub(lambda m: maths.append(m) or f"\x01{len(maths) - 1}\x01", text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: link(m.group(1), html.unescape(m.group(2)), file), text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\w)\*(.+?)\*(?!\w)", r"<em>\1</em>", text)
    text = re.sub(r"\x01(\d+)\x01", lambda m: inline_math(maths[int(m.group(1))]), text)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{html.escape(codes[int(m.group(1))])}</code>", text)


def inline_math(m: re.Match) -> str:
    return math_html(m.group(2), False, "span") if m.group(1) is None else math_html(m.group(1), True, "span")


# A link to a node, here or in another map file, opens in the viewer; anything else is shown as text.
def link(text: str, target: str, file: str) -> str:
    found = resolve(target, file)
    return f'<a href="{node_url(*found)}">{text}</a>' if found else text


# The (file, node name) a link points at, or None if it isn't a node.
def resolve(target: str, file: str) -> tuple[str, str] | None:
    path, _, anchor = target.partition("#")
    target_file = os.path.normpath(Path(file).parent / path) if path else file
    if not (anchor and target_file.endswith(".md")):
        return None
    try:
        lines = read_map(target_file)
    except (OSError, PermissionError):
        return None
    name = next((n for n in nodes_of(lines) if slug(n) == anchor), None)
    return (target_file, name) if name else None


# Every map file is read through here, from under the map's directory only. Files are read
# often while drawing the tree, so each is kept until it changes on disk.
_read_cache: dict[str, tuple[int, list[str]]] = {}
# Keyed by the text's id; the entry holds the text itself, so the id can't be reused.
_index_cache: dict[int, tuple[list[str], dict[str, tuple[int, int]]]] = {}


def read_map(file: str) -> list[str]:
    path = map_path(file)
    mtime = path.stat().st_mtime_ns
    if file not in _read_cache or _read_cache[file][0] != mtime:
        if file in _read_cache:
            _index_cache.pop(id(_read_cache[file][1]), None)
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        _read_cache[file] = (mtime, lines)
        _index_cache[id(lines)] = (lines, index_of(lines))
    return _read_cache[file][1]


def map_path(file: str) -> Path:
    path = (ROOT / file).resolve()
    if not path.is_relative_to(ROOT.resolve()):
        raise PermissionError(file)
    return path


# The node in each commit of its file, newest first, found by id or else by name: a list
# of (commit, date, node lines), the lines None where the node is absent. Every version of
# the file comes from one git process, so a long history still answers quickly. Run per
# request, so not echoed.
def node_history(file: str, name: str) -> list[tuple[str, str, list[str] | None]]:
    path = map_path(file)
    node_id = id_of(node_lines(read_map(file), name))
    log = subprocess.run(f"git log --format='%h %as' -n 500 -- {shlex.quote(path.name)}", shell=True,
                         cwd=path.parent, capture_output=True, text=True)
    commits = [entry.split() for entry in log.stdout.splitlines()]
    versions = file_versions([commit for commit, _ in commits], path)
    return [(commit, date, node_in(old, node_id, name)) for (commit, date), old in zip(commits, versions)]


# The file's text at each commit, read through a single git cat-file --batch.
def file_versions(commits: list[str], path: Path) -> list[list[str]]:
    if not commits:
        return []
    request = "".join(f"{commit}:./{path.name}\n" for commit in commits)
    shown = subprocess.run("git cat-file --batch", shell=True, cwd=path.parent, input=request.encode("utf-8"),
                           capture_output=True).stdout
    versions, at = [], 0
    for _ in commits:
        header_end = shown.index(b"\n", at)
        header = shown[at:header_end].split()
        if header[-1] == b"missing":
            versions.append([])
            at = header_end + 1
            continue
        size = int(header[2])
        versions.append(shown[header_end + 1:header_end + 1 + size].decode("utf-8").splitlines(keepends=True))
        at = header_end + 1 + size + 1  # each object is followed by a newline
    return versions


# The node with this id in an old version of the file, or else the one with this name.
def node_in(old: list[str], node_id: str | None, name: str) -> list[str] | None:
    ranges = node_ranges(old)
    by_id = [old[start:end] for _, (start, end) in ranges if node_id and id_of(old[start:end]) == node_id]
    by_name = [old[start:end] for node, (start, end) in ranges if node == name]
    return (by_id or by_name or [None])[0]


def word_diff(before: str, after: str) -> str:
    a, b = re.split(r"(\s+)", before), re.split(r"(\s+)", after)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("delete", "replace"):
            out.append(f"<del>{html.escape(''.join(a[i1:i2]))}</del>")
        if op in ("insert", "replace"):
            out.append(f"<ins>{html.escape(''.join(b[j1:j2]))}</ins>")
        if op == "equal":
            out.append(html.escape("".join(a[i1:i2])))
    return "".join(out)


def node_url(file: str, name: str) -> str:
    return f"/node?file={quote(file)}&name={quote(name)}"


def slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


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


def run(cmd: str, **kwargs) -> subprocess.CompletedProcess:
    echo_command(cmd)
    return subprocess.run(f"set -o pipefail && {cmd}", shell=True, executable="/bin/bash", **kwargs)


def echo_command(cmd: str) -> None:
    print(styled(f"$ {cmd}", CYAN, sys.stdout))


def success(text: str) -> None:
    print(styled(f"✓ {text}", GREEN, sys.stdout))


def warn(text: str) -> None:
    print(styled(f"⚠ {text}", YELLOW, sys.stdout))


def error(text: str) -> None:
    print(styled(f"✗ {text}", RED, sys.stderr), file=sys.stderr)


def styled(text: str, code: str, stream) -> str:
    if stream.isatty() and "NO_COLOR" not in os.environ:
        return f"\033[{code}m{text}\033[0m"
    return text


if __name__ == "__main__":
    if not os.environ.get("VIRTUAL_ENV"):
        error("No virtual environment detected. Run this script via './map_viewer.py' (requires uv), or activate a virtual environment first.")
        sys.exit(100)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
        warn("Aborted.")
        sys.exit(130)
