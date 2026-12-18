# The terminal view: full-screen, one sent diff at a time, scrolled by keys. The store keeps
# every diff, so earlier ones are reached with n/p rather than the terminal's scrollback.
# While it runs, the viewer's output lines come here: the newest shows above the diff, all of
# them on the waiting screen, and on quitting they are printed to the normal screen.

import os
import re
import shutil
import signal
import sys
import termios
import threading
import time
import tty

from . import console
from .diffs import fold, line_ops

ADD, DEL, DIM, HEAD = (0x99, 0xBE, 0x70), (0xF0, 0x5E, 0x48), (0x8A, 0x8D, 0x93), (0xE6, 0xB4, 0x50)
ADD_BG, DEL_BG = (0x2E, 0x45, 0x1F), (0x5A, 0x22, 0x1B)
FLASH, FADE_TO, FLASH_SECS = (0x6B, 0x55, 0x2A), (0x16, 0x18, 0x1C), 1.2  # soft amber to the page dark
RESET, BOLD, STRIKE = "\x1b[0m", "\x1b[1m", "\x1b[9m"
SGR = re.compile(r"\x1b\[[0-9;]*m")


def fg(c) -> str:
    return "\x1b[38;2;%d;%d;%dm" % c


def bg(c) -> str:
    return "\x1b[48;2;%d;%d;%dm" % c


def term_lines(old: str, new: str) -> list[str]:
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


# A styled line split into rows of at most width visible characters, the style carried across
# each break. Characters are taken as one column wide.
def wrap(line: str, width: int) -> list[str]:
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
    "  q, Ctrl-C           quit the viewer",
]


# A bar down the right edge of the content rows: a thumb sized and placed by the visible share,
# and arrows at either end while there is more above or below.
def scrollbar(top: int, view: int, total: int, width: int) -> str:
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


# The header row: text at the left, cut to fit, and the help hint at the right.
def header(text: str, width: int) -> str:
    hint = "? help"
    room = max(0, width - len(hint) - 1)
    left = wrap(text, room)[0] if room else ""
    gap = max(1, width - len(SGR.sub("", left)) - len(hint))
    return left + " " * gap + f"{fg(DIM)}{hint}{RESET}"


def message_line(text: str, code: str) -> str:
    return f"\x1b[{code}m{text}{RESET}" if code else text


class Tui:
    def __init__(self, store, title: str, intro: list[str]):
        self.store, self.title, self.intro = store, title, intro
        self.base, self.key, self.top = "orig", None, 0
        self.lock = threading.Lock()
        self.help = False
        self.flash_at = -FLASH_SECS
        self.messages: list[tuple[str, str]] = []
        self.on_quit = None

    # Take the screen, keys and output, and serve until stopped; on return, the terminal is as
    # it was, with the output lines printed to it.
    def run(self, server) -> None:
        saved = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin)  # keys act at once and aren't echoed; Ctrl-C still stops
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        console.SINK = self.message
        self.store.on_send = self.arrived
        self.on_quit = lambda: threading.Thread(target=server.shutdown, daemon=True).start()
        # A resize only wakes the redraw thread: redrawing inside the handler could re-enter
        # itself mid-draw during a burst of resizes and wait forever on its own lock.
        wake_r, wake_w = os.pipe()
        signal.signal(signal.SIGWINCH, lambda *_: os.write(wake_w, b"."))
        threading.Thread(target=self.redraws, args=(wake_r,), daemon=True).start()
        threading.Thread(target=self.read_keys, daemon=True).start()
        self.redraw()
        try:
            server.serve_forever()
        finally:
            signal.signal(signal.SIGWINCH, signal.SIG_DFL)
            console.SINK = None
            self.store.on_send = None
            sys.stdout.write("\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, saved)
            for text, code in self.messages:
                console.emit(text, code, sys.stdout)

    def redraws(self, wake_r: int) -> None:
        while os.read(wake_r, 64):
            self.redraw()

    def redraw(self) -> None:
        self.draw() if self.key else self.waiting()

    def message(self, text: str, code: str) -> None:
        with self.lock:
            self.messages.append((text, code))
        self.redraw()

    def arrived(self) -> None:
        with self.lock:
            self.key, self.top, self.help = self.store.current, 0, False
            if self.store.drafts(self.key) < 2:
                self.base = "orig"  # no previous draft to compare against
        self.draw()

    def order(self) -> list[str]:
        return [e["key"] for e in reversed(self.store.summary()["entries"])]  # oldest first

    def body(self, width: int) -> tuple[str, list[str]]:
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
        head = f"{fg(HEAD)}{BOLD}{self.store.entries[self.key]['title']}{RESET}  {fg(DIM)}{draft}{vs} · {self.store.sent_at(self.key)} · {where}{RESET}"
        rows = [r for line in term_lines(old, new) for r in wrap(line, width)]
        return head, rows

    # Redraw through the fade, stopping early if another switch has begun its own.
    def fade(self, started: float) -> None:
        steps = 12
        for _ in range(steps):
            time.sleep(FLASH_SECS / steps)
            if self.flash_at != started:
                return
            self.draw()

    # Before the first diff: the title, then how to reach the pages, and the output so far.
    def waiting(self) -> None:
        size = shutil.get_terminal_size()
        with self.lock:
            if self.help:
                body = [fg(HEAD) + BOLD + HELP[0] + RESET] + HELP[1:]
            else:
                lines = self.intro + [""] + [message_line(t, c) for t, c in self.messages]
                body = [r for line in lines for r in wrap(line, size.columns)][-(size.lines - 2):]
            head = f"{fg(HEAD)}{BOLD}{self.title}{RESET}  {fg(DIM)}waiting for a diff{RESET}"
            sys.stdout.write("\x1b[H\x1b[2J" + header(head, size.columns) + "\r\n\r\n" + "\r\n".join(body))
            sys.stdout.flush()

    # A diff: its heading, the newest output line beneath, the rows, a scrollbar, and the
    # position at the foot.
    def draw(self) -> None:
        if self.key is None:
            return
        size = shutil.get_terminal_size()
        with self.lock:
            head, rows = self.body(size.columns - 1)  # the last column holds the scrollbar
            if self.help:
                rows = [fg(HEAD) + BOLD + HELP[0] + RESET] + HELP[1:]
            view = max(1, size.lines - 3)
            self.top = max(0, min(self.top, len(rows) - view))
            shown = rows[self.top:self.top + view]
            last = min(len(rows), self.top + view)
            pos = "" if self.help else f"lines {self.top + 1}–{last} of {len(rows)}" if len(rows) > view else "all lines"
            if pos and len(rows) > view:
                pos += f" · {round(100 * last / len(rows))}%"
            news = wrap(message_line(*self.messages[-1]), size.columns)[0] if self.messages else ""
            out = "\x1b[H\x1b[2J" + header(head, size.columns) + "\r\n" + news + "\r\n" + "\r\n".join(shown)
            out += scrollbar(self.top, view, len(rows), size.columns)
            out += f"\x1b[{size.lines};1H{fg(DIM)}{pos}{RESET}"
            sys.stdout.write(out)
            sys.stdout.flush()

    def act(self, action: str) -> None:
        if action == "quit":
            if self.on_quit:
                self.on_quit()
            return
        if action in ("help", "esc"):
            if action == "esc" and not self.help:
                return
            self.help = not self.help
            return self.redraw()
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

    def read_keys(self) -> None:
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
