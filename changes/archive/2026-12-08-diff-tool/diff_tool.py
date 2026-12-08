#!/usr/bin/env -S uv run --script --
# /// script
# requires-python = "==3.12.*"
# ///

# Diff tool, proof of concept for change 120. Shows each edit the agent sends with changes
# marked within the line, both in this terminal and on a dark-mode web page. The agent sends
# both texts, so no git or commits are involved; a repeat send under the same key is the next
# draft, viewable against the original or the previous draft. Listens on 127.0.0.1 only;
# reach it from elsewhere by port forwarding, as 127.0.0.1 or localhost.
#
#   diff_tool.py [--port 8090]                       serve; full-screen, ? lists the keys
#   diff_tool.py send --title T --old A --new B      send a diff (A, B are files; - reads stdin)
#   diff_tool.py send --title T --new B              next draft of the diff titled T
#
# A send exits 3 when the tool isn't running, so the caller can fall back to chat.

import argparse
import difflib
import errno
import html
import json
import os
import re
import shutil
import signal
import sys
import termios
import threading
import time
import tty
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_PORT = 8090
NOT_RUNNING = 3
CONTEXT = 3  # unchanged lines kept either side of a change; longer runs fold

# ---------- diff model ----------

TOKEN = re.compile(r"\s+|\w+|[^\w\s]")


def tokens(s):
    return TOKEN.findall(s)


def matcher(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False)


def line_ops(old, new):
    """Rows of (kind, segments): kind is eq, del, add or chg; segments are (op, text) with op
    eq, del or add. A changed line is paired with its successor when most tokens survive."""
    a, b = old.splitlines(), new.splitlines()
    for op, i1, i2, j1, j2 in matcher(a, b).get_opcodes():
        if op == "equal":
            for line in a[i1:i2]:
                yield "eq", [("eq", line)]
            continue
        olds, news = a[i1:i2], b[j1:j2]
        while olds or news:
            if olds and news and matcher(tokens(olds[0]), tokens(news[0])).ratio() > 0.4:
                yield "chg", list(word_ops(olds.pop(0), news.pop(0)))
            elif olds and (not news or len(olds) >= len(news)):
                yield "del", [("del", olds.pop(0))]
            else:
                yield "add", [("add", news.pop(0))]


def word_ops(old, new):
    a, b = tokens(old), tokens(new)
    for op, i1, i2, j1, j2 in matcher(a, b).get_opcodes():
        if op == "equal":
            yield "eq", "".join(a[i1:i2])
            continue
        if i2 > i1:
            yield "del", "".join(a[i1:i2])
        if j2 > j1:
            yield "add", "".join(b[j1:j2])


def fold(rows):
    """Replace long unchanged runs with ("fold", n), keeping CONTEXT lines beside each change."""
    rows = list(rows)
    keep = [False] * len(rows)
    for i, (kind, _) in enumerate(rows):
        if kind != "eq":
            for k in range(max(0, i - CONTEXT), min(len(rows), i + CONTEXT + 1)):
                keep[k] = True
    out, i = [], 0
    while i < len(rows):
        if keep[i]:
            out.append(rows[i])
            i += 1
            continue
        j = i
        while j < len(rows) and not keep[j]:
            j += 1
        out.append(("fold", j - i))
        i = j
    return out


# ---------- store ----------


class Store:
    """Each diff is a key with its versions: the original, then each draft sent."""

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}  # key -> {"title", "versions", "at"}
        self.seq = 0
        self.current = None

    def send(self, key, title, old, new):
        with self.lock:
            entry = self.entries.get(key)
            if entry is None:
                if old is None:
                    raise ValueError(f"no diff titled {key!r} yet, so --old is needed")
                entry = self.entries[key] = {"title": title, "versions": [old], "at": 0}
            elif old is not None and old != entry["versions"][-1] and old != entry["versions"][0]:
                entry["versions"] = [old]  # a different starting point: begin afresh
            entry["versions"].append(new)
            entry["title"] = title
            self.seq += 1
            entry["at"] = self.seq
            self.current = key
            return entry

    def pair(self, key, base):
        """The (old, new, label) to show for a diff's newest draft."""
        with self.lock:
            versions = self.entries[key]["versions"]
            n = len(versions) - 1
            if base == "last" and n > 1:
                return versions[n - 1], versions[n], f"draft {n} of {len(versions) - 1}, vs draft {n - 1}"
            label = f"draft {n} of {len(versions) - 1}, vs original" if len(versions) > 2 else "vs original"
            return versions[0], versions[n], label

    def summary(self):
        with self.lock:
            items = sorted(self.entries.items(), key=lambda kv: -kv[1]["at"])
            return {
                "seq": self.seq,
                "current": self.current,
                "entries": [{"key": k, "title": e["title"], "drafts": len(e["versions"]) - 1} for k, e in items],
            }


# ---------- terminal ----------

ADD, DEL, DIM, HEAD = (0x99, 0xBE, 0x70), (0xF0, 0x5E, 0x48), (0x8A, 0x8D, 0x93), (0xE6, 0xB4, 0x50)
ADD_BG, DEL_BG = (0x2E, 0x45, 0x1F), (0x5A, 0x22, 0x1B)
FLASH, FADE_TO, FLASH_SECS = (0x6B, 0x55, 0x2A), (0x16, 0x18, 0x1C), 1.2  # soft amber to the page dark
RESET, BOLD, STRIKE = "\x1b[0m", "\x1b[1m", "\x1b[9m"


def fg(c):
    return "\x1b[38;2;%d;%d;%dm" % c


def bg(c):
    return "\x1b[48;2;%d;%d;%dm" % c


def term_lines(old, new):
    lines = []
    old, new = old.expandtabs(4), new.expandtabs(4)  # wrap counts columns, so no tabs
    for kind, segs in fold(line_ops(old, new)):
        if kind == "fold":
            lines.append(f"{fg(DIM)}  ⋯ {segs} unchanged line{'s' if segs != 1 else ''}{RESET}")
            continue
        mark = {"eq": " ", "del": "-", "add": "+", "chg": "~"}[kind]
        out = f"{fg(DIM)}{mark} {RESET}"
        for op, text in segs:
            if kind == "eq" or op == "eq":
                out += text
            elif kind == "del":
                out += f"{fg(DEL)}{STRIKE}{text}{RESET}"
            elif kind == "add":
                out += f"{fg(ADD)}{text}{RESET}"
            elif op == "del":
                out += f"{fg(DEL)}{bg(DEL_BG)}{STRIKE}{text}{RESET}"
            else:
                out += f"{fg(ADD)}{bg(ADD_BG)}{BOLD}{text}{RESET}"
        lines.append(out)
    return lines


SGR = re.compile(r"\x1b\[[0-9;]*m")


def wrap(line, width):
    """Split a styled line into rows of at most width visible characters, carrying the style
    across each break. Characters are taken as one column wide."""
    rows, row, seen, style, pos = [], "", 0, "", 0
    for m in list(SGR.finditer(line)) + [None]:
        text = line[pos:m.start()] if m else line[pos:]
        for ch in text:
            if seen == width:
                rows.append(row + RESET)
                row, seen = style, 0
            row += ch
            seen += 1
        if m:
            code = m.group()
            row += code
            style = "" if code == RESET else style + code
            pos = m.end()
    rows.append(row + RESET)
    return rows


KEYS = {
    "j": "down", "\x1b[B": "down", "k": "up", "\x1b[A": "up",
    " ": "pgdn", "\x1b[6~": "pgdn", "b": "pgup", "\x1b[5~": "pgup",
    "g": "top", "\x1b[H": "top", "\x1b[1~": "top", "G": "bottom", "\x1b[F": "bottom", "\x1b[4~": "bottom",
    "n": "next", "p": "prev", "o": "orig", "d": "last", "\t": "flip", "q": "quit", "?": "help", "\x1b": "esc",
}
KEY_SEQS = sorted(KEYS, key=len, reverse=True)  # longest first, so an arrow isn't read as Esc
HELP = [
    "Keys",
    "",
    "  j / k, ↑ / ↓        scroll a line",
    "  PgUp / PgDn, b / ␣  scroll a page",
    "  g / G, Home / End   top / bottom",
    "  n / p               next / previous diff",
    "  o / d               vs original / previous draft",
    "  Tab                 flip between the two",
    "  ?                   show or hide this; Esc hides",
    "  q, Ctrl-C           quit",
]


def scrollbar(top, view, total, width):
    """A bar down the right edge of the content rows: a thumb sized and placed by the visible
    share, and arrows at either end while there is more above or below."""
    if total <= view:
        return ""
    size = max(1, round(view * view / total))
    start = round(top * (view - size) / max(1, total - view))
    out = ""
    for i in range(view):
        if i == 0 and top > 0:
            ch = f"{fg(HEAD)}▲"
        elif i == view - 1 and top + view < total:
            ch = f"{fg(HEAD)}▼"
        elif start <= i < start + size:
            ch = f"{fg(HEAD)}█"
        else:
            ch = f"{fg(DIM)}│"
        out += f"\x1b[{i + 3};{width}H{ch}{RESET}"
    return out


def header(text, width):
    """The header row: text at the left, cut to fit, and the help hint at the right."""
    hint = "? help"
    room = max(0, width - len(hint) - 1)
    left = wrap(text, room)[0] if room else ""
    gap = max(1, width - len(SGR.sub("", left)) - len(hint))
    return left + " " * gap + f"{fg(DIM)}{hint}{RESET}"


class Terminal:
    """A full-screen view of one diff at a time, scrolled by keys; the tool keeps every diff,
    so earlier ones are reached with n/p rather than the terminal's scrollback."""

    def __init__(self, store, interactive):
        self.store, self.interactive = store, interactive
        self.base, self.key, self.top = "orig", None, 0
        self.lock = threading.Lock()
        self.on_quit = None
        self.help = False
        self.ready = ""
        self.flash_at = -FLASH_SECS

    def arrived(self):
        with self.lock:
            self.key, self.top, self.help = self.store.current, 0, False
            if len(self.store.entries[self.key]["versions"]) < 3:
                self.base = "orig"  # no previous draft to compare against
        self.draw()

    def order(self):
        return [e["key"] for e in reversed(self.store.summary()["entries"])]  # oldest first

    def body(self, width):
        old, new, label = self.store.pair(self.key, self.base)
        keys = self.order()
        where = f"diff {keys.index(self.key) + 1} of {len(keys)}"
        draft, _, vs = label.rpartition("vs ")
        vs = ("vs " + vs).ljust(len("vs original"))  # a switch leaves the rest of the line still
        age = time.monotonic() - self.flash_at
        if age < FLASH_SECS:  # just switched: a soft amber behind the baseline, fading out
            k = (age / FLASH_SECS) ** 2
            shade = tuple(round(a + (b - a) * k) for a, b in zip(FLASH, FADE_TO))
            vs = f"{bg(shade)}{fg(HEAD)}{vs}{RESET}{fg(DIM)}"
        head = f"{fg(HEAD)}{BOLD}{self.store.entries[self.key]['title']}{RESET}  {fg(DIM)}{draft}{vs} · {where}{RESET}"
        rows = [r for line in term_lines(old, new) for r in wrap(line, width)]
        return head, rows

    def fade(self, started):
        """Redraw through the fade, stopping early if another switch has begun its own."""
        steps = 12
        for i in range(1, steps + 1):
            time.sleep(FLASH_SECS / steps)
            if self.flash_at != started:
                return
            self.draw()

    def waiting(self):
        size = shutil.get_terminal_size()
        with self.lock:
            body = [fg(HEAD) + BOLD + HELP[0] + RESET] + HELP[1:] if self.help else []
            sys.stdout.write("\x1b[H\x1b[2J" + header(self.ready, size.columns) + "\r\n\r\n" + "\r\n".join(body))
            sys.stdout.flush()

    def draw(self):
        if self.key is None:
            return
        size = shutil.get_terminal_size()
        with self.lock:
            if not self.interactive:
                head, rows = self.body(size.columns)
                sys.stdout.write("\n" + head + "\n\n" + "\n".join(rows) + "\n")
                sys.stdout.flush()
                return
            head, rows = self.body(size.columns - 1)  # the last column holds the scrollbar
            if self.help:
                rows = [fg(HEAD) + BOLD + HELP[0] + RESET] + HELP[1:]
            view = max(1, size.lines - 3)
            self.top = max(0, min(self.top, len(rows) - view))
            shown = rows[self.top:self.top + view]
            last = min(len(rows), self.top + view)
            pos = "" if self.help else f"lines {self.top + 1}–{last} of {len(rows)}" if len(rows) > view else "all lines"
            out = "\x1b[H\x1b[2J" + header(head, size.columns) + "\r\n\r\n" + "\r\n".join(shown)
            out += scrollbar(self.top, view, len(rows), size.columns)
            if pos and len(rows) > view:
                pos += f" · {round(100 * last / len(rows))}%"
            out += f"\x1b[{size.lines};1H{fg(DIM)}{pos}{RESET}"
            sys.stdout.write(out)
            sys.stdout.flush()

    def act(self, action):
        if action == "quit":
            if self.on_quit:
                self.on_quit()
            return
        if action in ("help", "esc"):
            if action == "esc" and not self.help:
                return
            self.help = not self.help
            if self.key is None:
                return self.waiting()
            return self.draw()
        if self.key is None:
            return
        view = max(1, shutil.get_terminal_size().lines - 3)
        with self.lock:
            if action == "down":
                self.top += 1
            elif action == "up":
                self.top = max(0, self.top - 1)
            elif action == "pgdn":
                self.top += view
            elif action == "pgup":
                self.top = max(0, self.top - view)
            elif action == "top":
                self.top = 0
            elif action == "bottom":
                self.top = 10**9
            elif action in ("orig", "last", "flip"):
                if action == "flip":
                    action = "last" if self.base == "orig" else "orig"
                self.base, self.top = action, 0
                self.flash_at = time.monotonic()
                threading.Thread(target=self.fade, args=(self.flash_at,), daemon=True).start()
            elif action in ("next", "prev"):
                keys = self.order()
                i = keys.index(self.key) + (1 if action == "next" else -1)
                if 0 <= i < len(keys):
                    self.key, self.top = keys[i], 0
        self.draw()

    def read_keys(self):
        fd = sys.stdin.fileno()
        while True:
            data = os.read(fd, 32).decode(errors="ignore")
            if not data:
                return
            while data:
                for seq in KEY_SEQS:
                    if data.startswith(seq):
                        self.act(KEYS[seq])
                        data = data[len(seq):]
                        break
                else:
                    data = data[1:]


# ---------- web ----------


def html_render(old, new):
    rows = []
    for kind, segs in fold(line_ops(old, new)):
        if kind == "fold":
            rows.append(f'<div class="fold">⋯ {segs} unchanged line{"s" if segs != 1 else ""}</div>')
            continue
        mark = {"eq": " ", "del": "−", "add": "+", "chg": "~"}[kind]
        body = ""
        for op, text in segs:
            t = html.escape(text)
            if op == "eq":
                body += t
            elif kind == "chg":
                body += f"<{'del' if op == 'del' else 'ins'}>{t}</{'del' if op == 'del' else 'ins'}>"
            else:
                body += t
        rows.append(f'<div class="{kind}"><i>{mark}</i>{body or "&nbsp;"}</div>')
    return "".join(rows)


PAGE = """<!doctype html><meta charset=utf-8><title>{{PROJECT}} · diffs</title>
<style>
:root{--bg:#16181c;--panel:#1e2126;--fg:#d6d3cc;--dim:#8a8d93;--add:#99BE70;--del:#F05E48;--addbg:#2e451f;--delbg:#5a221b;--hd:#e6b450}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:0}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid #2c2f35;padding:.6rem 1.2rem;display:flex;gap:1rem;align-items:center;flex-wrap:wrap}
h1{font-size:1.05rem;color:var(--hd);margin:0;flex:1} #down{color:var(--del);font-weight:normal;font-size:.85rem}
#pick{width:24rem;max-width:40vw;text-overflow:ellipsis} select,button{background:var(--panel);color:var(--fg);border:1px solid #3a3e45;border-radius:4px;padding:.25rem .6rem;font:inherit;font-size:.9rem}
button.on{border-color:var(--hd);color:var(--hd)} @keyframes flash{from{background:#6b552a}} button.flash{animation:flash 1.2s ease-in} button:disabled{opacity:.4}
#label{color:var(--dim);font-size:.85rem} #help{border-radius:50%;width:1.8rem;height:1.8rem;padding:0} #keys{position:absolute;right:1.2rem;top:3rem;background:var(--panel);border:1px solid #3a3e45;border-radius:6px;padding:.6rem .9rem;font-size:.85rem;line-height:1.7;color:var(--fg);box-shadow:0 4px 16px #0008} #keys b{color:var(--hd)}
main{max-width:1100px;margin:1rem auto;padding:0 1.2rem}
.box{background:var(--panel);border-radius:6px;padding:.6rem .8rem;white-space:pre-wrap;word-break:break-word;font:14px/1.6 ui-monospace,Menlo,monospace}
.box div{padding-left:1.6em;text-indent:-1.6em}
.box i{font-style:normal;display:inline-block;width:1.6em;text-indent:0;color:var(--dim)}
.del{color:var(--del);text-decoration:line-through;text-decoration-color:#f05e4899}
.add{color:var(--add)} .fold{color:var(--dim);font-style:italic}
del{background:var(--delbg);color:#ffb3a8;text-decoration:line-through;text-decoration-color:#f05e4899;border-radius:3px;padding:0 1px}
ins{background:var(--addbg);color:#d4f0b0;text-decoration:none;border-radius:3px;padding:0 1px;font-weight:600}
</style>
<header><h1>{{PROJECT}} <span id=down hidden>· disconnected</span></h1>
<select id=pick><option>[waiting for a diff]</option></select>
<button id=orig class=on>vs original</button><button id=last>vs previous draft</button>
<span id=label></span><button id=help title="Keys (?)">?</button><div id=keys hidden><b>Keys</b><br>j / k — scroll<br>g / G — top / bottom<br>n / p — next / previous diff<br>o / d — vs original / previous draft<br>Tab — flip between the two<br>? — show or hide this · Esc — hide</div></header>
<main><div id=diff class=box hidden></div></main>
<script>
let seq=-1, key=null, base="orig", shown=false;
const $=id=>document.getElementById(id);
async function state(){
  let s;
  try{ s=await (await fetch("/api/state")).json(); $("down").hidden=true; }
  catch{ $("down").hidden=false; return; }
  // a lower count, or a selected diff the tool no longer holds, means it restarted
  if(s.seq<seq||(key&&!s.entries.some(e=>e.key===key))){ seq=-1; key=null; }
  if(!s.entries.length&&shown){  // restarted and empty: back to waiting
    $("pick").innerHTML="<option>[waiting for a diff]</option>"; $("diff").hidden=true;
    $("label").textContent=""; shown=false; return;
  }
  if(s.seq!==seq&&s.entries.length){
    const jump=s.seq>seq; seq=s.seq;
    $("pick").innerHTML="";
    for(const e of s.entries){const o=document.createElement("option");o.value=e.key;
      o.textContent=e.title+(e.drafts>1?` (${e.drafts} drafts)`:"");$("pick").append(o);}
    if(jump||!key) key=s.current;
    if(key){$("pick").value=key; show();}
  }
}
async function show(){
  const d=await (await fetch(`/api/diff?key=${encodeURIComponent(key)}&base=${base}`)).json();
  if(d.drafts<2) base="orig";  // no previous draft to compare against
  $("diff").hidden=false;
  $("label").textContent=d.label; $("diff").innerHTML=d.html;
  $("last").disabled=d.drafts<2;
  for(const [id,b] of [["orig","orig"],["last","last"]]){const el=$(id), on=base===b;
    if(on&&!el.classList.contains("on")&&shown){el.classList.remove("flash");void el.offsetWidth;el.classList.add("flash");}
    el.classList.toggle("on",on);}
  shown=true;
}
$("pick").onchange=e=>{key=e.target.value;show();};
$("orig").onclick=()=>{base="orig";show();};
$("last").onclick=()=>{base="last";show();};
$("help").onclick=()=>{$("keys").hidden=!$("keys").hidden;};
// the terminal's keys, where a browser doesn't already own them; the picker lists newest first
function step(d){const o=[...$("pick").options].map(x=>x.value), i=o.indexOf(key)-d;
  if(i>=0&&i<o.length){key=o[i];$("pick").value=key;show();}}
document.addEventListener("keydown",e=>{
  if(e.ctrlKey||e.metaKey||e.altKey||e.target.tagName==="SELECT") return;
  const act={j:()=>scrollBy(0,40),k:()=>scrollBy(0,-40),g:()=>scrollTo(0,0),
    G:()=>scrollTo(0,document.body.scrollHeight),n:()=>step(1),p:()=>step(-1),
    "?":()=>{$("keys").hidden=!$("keys").hidden;},Escape:()=>{$("keys").hidden=true;},
    o:()=>{base="orig";show();},d:()=>{if(!$("last").disabled){base="last";show();}},
    Tab:()=>{if(!$("last").disabled){base=base==="orig"?"last":"orig";show();}}}[e.key];
  if(act){act();e.preventDefault();}
});
state(); setInterval(state,1000);
</script>"""


def project_name():
    """The folder name of the git repository the tool is started in, else of the folder itself."""
    here = os.path.abspath(os.getcwd())
    probe = here
    while True:
        if os.path.exists(os.path.join(probe, ".git")):
            return os.path.basename(probe)
        parent = os.path.dirname(probe)
        if parent == probe:
            return os.path.basename(here)
        probe = parent


def local_host(host):
    name, _, port = host.rpartition(":") if host.count(":") == 1 else (host, "", "")
    return name in ("127.0.0.1", "localhost") and (port == "" or port.isdigit())


def make_handler(store, terminal):
    project = project_name()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def reply(self, code, body, kind="application/json"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        # A request naming any host but 127.0.0.1 or localhost is refused, so a page whose name
        # was rebound to 127.0.0.1 can't read the diffs.
        def guarded(self):
            if not local_host(self.headers.get("Host") or ""):
                self.reply(403, json.dumps({"error": "wrong host"}))
                return False
            return True

        def do_GET(self):
            if not self.guarded():
                return
            url = urlparse(self.path)
            if url.path == "/":
                return self.reply(200, PAGE.replace("{{PROJECT}}", html.escape(project)), "text/html")
            if url.path == "/api/state":
                return self.reply(200, json.dumps(store.summary()))
            if url.path == "/api/diff":
                q = parse_qs(url.query)
                key = q.get("key", [""])[0]
                if key not in store.entries:
                    return self.reply(404, json.dumps({"error": "no such diff"}))
                old, new, label = store.pair(key, q.get("base", ["orig"])[0])
                drafts = len(store.entries[key]["versions"]) - 1
                # the web page's buttons show the baseline, so its label names only the draft
                label = label.split(", vs")[0] if label.startswith("draft") else ""
                body = {"title": store.entries[key]["title"], "label": label, "drafts": drafts, "html": html_render(old, new)}
                return self.reply(200, json.dumps(body))
            self.reply(404, json.dumps({"error": "not found"}))

        # Sends come from the command line, never a web page: a browser can't add the custom
        # header without a preflight this server never answers, and any Origin is refused.
        def do_POST(self):
            if not self.guarded():
                return
            if self.path != "/api/send" or self.headers.get("X-Diff-Tool") != "1" or self.headers.get("Origin"):
                return self.reply(403, json.dumps({"error": "refused"}))
            try:
                msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                title = msg["title"]
                store.send(msg.get("key") or title, title, msg.get("old"), msg["new"])
            except (KeyError, ValueError, TypeError) as e:
                return self.reply(400, json.dumps({"error": str(e)}))
            terminal.arrived()
            self.reply(200, json.dumps({"ok": True, "drafts": len(store.entries[msg.get("key") or title]["versions"]) - 1}))

    return Handler


def serve(port):
    store = Store()
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    terminal = Terminal(store, interactive)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store, terminal))
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        sys.exit(f"Port {port} is already in use; pass --port to use another.")
    ready = f"diff tool on http://127.0.0.1:{port}/ — waiting for a diff."
    if not interactive:
        print(ready, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()
        return
    saved = termios.tcgetattr(sys.stdin)
    tty.setcbreak(sys.stdin)  # keys act at once and aren't echoed; Ctrl-C still stops
    sys.stdout.write("\x1b[?1049h\x1b[?25l")
    terminal.ready = ready
    terminal.waiting()
    terminal.on_quit = lambda: threading.Thread(target=server.shutdown, daemon=True).start()
    # A resize only wakes the redraw thread: redrawing inside the handler could re-enter itself
    # mid-draw during a burst of resizes and wait forever on its own lock.
    wake_r, wake_w = os.pipe()
    signal.signal(signal.SIGWINCH, lambda *_: os.write(wake_w, b"."))

    def redraw():
        while os.read(wake_r, 64):
            terminal.draw() if terminal.key else terminal.waiting()

    threading.Thread(target=redraw, daemon=True).start()
    threading.Thread(target=terminal.read_keys, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, saved)


# ---------- send ----------


def read(path):
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def send(args):
    msg = {"title": args.title, "key": args.key, "new": read(args.new)}
    if args.old is not None:
        msg["old"] = read(args.old)
    req = urllib.request.Request(
        f"http://127.0.0.1:{args.port}/api/send",
        data=json.dumps(msg).encode(),
        headers={"Content-Type": "application/json", "X-Diff-Tool": "1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            drafts = json.loads(r.read())["drafts"]
    except urllib.error.HTTPError as e:
        sys.exit(f"diff tool refused the diff: {json.loads(e.read()).get('error')}")
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        print(f"diff tool not running on port {args.port}", file=sys.stderr)
        sys.exit(NOT_RUNNING)
    print(f"sent {args.title!r}" + (f", draft {drafts}" if drafts > 1 else ""))


def main():
    p = argparse.ArgumentParser(description="Show diffs within the line, in the terminal and a dark-mode web page.")
    p.add_argument("--port", type=int, default=int(os.environ.get("DIFF_TOOL_PORT", DEFAULT_PORT)))
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("send", help="send a diff to the running tool")
    s.add_argument("--title", required=True, help="what the diff is of, e.g. a node heading")
    s.add_argument("--key", help="identity for successive drafts (default: the title)")
    s.add_argument("--old", help="file holding the text before (- for stdin); omit for a further draft")
    s.add_argument("--new", required=True, help="file holding the text after (- for stdin)")
    s.add_argument("--port", type=int, default=argparse.SUPPRESS)
    args = p.parse_args()
    if args.cmd == "send":
        if args.old == "-" and args.new == "-":
            sys.exit("only one of --old and --new can read stdin")
        send(args)
    else:
        serve(args.port)


if __name__ == "__main__":
    main()
