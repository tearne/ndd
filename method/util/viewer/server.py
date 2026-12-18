# The HTTP server: host and origin guards, routes, and what holds a port already taken.

import json
import re
import secrets
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import console, maps
from .console import error, run, success, warn
from .diffs import STORE
from .maps import Refused, node_url, read_map, request_signoffs, root_node, sign_off
from .pages import TOKEN, VIEWS, page, tree_html, view

# KaTeX 0.16.11, shipped beside the viewer so maths is typeset with nothing fetched from
# outside, and served only by these names; its stylesheet asks for each font as woff2 first,
# so only those ship. If the folder is missing, maths stays as its TeX source.
KATEX_DIR = Path(__file__).resolve().parent / "katex"
KATEX_FILES = {"/katex/katex.min.js": "text/javascript", "/katex/katex.min.css": "text/css"} | {
    f"/katex/fonts/{font.name}": "font/woff2" for font in sorted((KATEX_DIR / "fonts").glob("*.woff2"))}

# The header a send must carry: a browser can't add it without a preflight this server never
# answers, so no web page can send a diff.
SEND_HEADER = "X-NDD-Send"


# A request that fails unexpectedly is reported as one output line, so it can't draw over the
# TUI; without the TUI, its traceback is printed as usual.
class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        if console.SINK:
            error(f"A request failed: {sys.exc_info()[1]!r}")
        else:
            super().handle_error(request, client_address)


def local_host(host: str) -> bool:
    name, _, port = host.rpartition(":") if host.count(":") == 1 else (host, "", "")
    return name in ("127.0.0.1", "localhost") and (port == "" or port.isdigit())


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
        maps.new_request()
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
            self.redirect(node_url(maps.ENTRY, root_node(read_map(maps.ENTRY))))
        elif url.path in VIEWS:
            title, body = view(url.path, query)
            self.send_page(page(title, body, tree_html((query.get("file", ""), query.get("name", "")))))
        elif url.path == "/diffs/state":
            self.send_json(200, STORE.summary())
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
        if action == "/diffs/send":
            return self.post_send()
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

    # A diff from the agent, by the send command, never a web page: it must carry the send
    # header and no Origin.
    def post_send(self) -> None:
        if self.headers.get(SEND_HEADER) != "1" or self.headers.get("Origin"):
            self.send_json(403, {"error": "refused"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > 4 * 1024 * 1024:
            self.send_json(413, {"error": "diff too large"})
            return
        try:
            msg = json.loads(self.rfile.read(length))
            title, new, old = msg["title"], msg["new"], msg.get("old")
            if not all(isinstance(v, str) for v in (title, new)) or not isinstance(old, (str, type(None))):
                raise TypeError("title, old and new must be text")
            key = msg.get("key") or title
            drafts = STORE.send(key, title, old, new)
        except (KeyError, ValueError, TypeError) as e:
            self.send_json(400, {"error": str(e)})
            return
        success(f"Diff received: {title}" + (f", draft {drafts}" if drafts > 1 else ""))
        self.send_json(200, {"ok": True, "drafts": drafts})

    def send_json(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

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


