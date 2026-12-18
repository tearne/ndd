# Diffs: changes marked within the line, and the store of diffs the agent sends.

import difflib
import html
import re
import threading
import time

CONTEXT = 3  # unchanged lines kept either side of a change; longer runs fold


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


# --- Sent diffs: line rows, each changed line marked within ---

TOKEN = re.compile(r"\s+|\w+|[^\w\s]")


def tokens(s: str) -> list[str]:
    return TOKEN.findall(s)


def matcher(a, b) -> difflib.SequenceMatcher:
    return difflib.SequenceMatcher(None, a, b, autojunk=False)


# Rows of (kind, segments): kind is eq, del, add or chg; segments are (op, text) with op eq,
# del or add. A changed line is paired with its successor when most tokens survive.
def line_ops(old: str, new: str):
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


def word_ops(old: str, new: str):
    a, b = tokens(old), tokens(new)
    for op, i1, i2, j1, j2 in matcher(a, b).get_opcodes():
        if op == "equal":
            yield "eq", "".join(a[i1:i2])
            continue
        if i2 > i1:
            yield "del", "".join(a[i1:i2])
        if j2 > j1:
            yield "add", "".join(b[j1:j2])


# Long unchanged runs replaced by ("fold", n), keeping CONTEXT lines beside each change.
def fold(rows) -> list:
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


def html_render(old: str, new: str) -> str:
    rows = []
    for kind, segs in fold(line_ops(old, new)):
        if kind == "fold":
            rows.append(f'<div class="fold">⋯ {segs} unchanged line{"s" if segs != 1 else ""}</div>')
            continue
        mark = {"eq": " ", "del": "−", "add": "+", "chg": "~"}[kind]
        body = ""
        for op, text in segs:
            t = html.escape(text)
            if kind == "chg" and op != "eq":
                tag = "del" if op == "del" else "ins"
                body += f"<{tag}>{t}</{tag}>"
            else:
                body += t
        rows.append(f'<div class="{kind}"><i>{mark}</i>{body or "&nbsp;"}</div>')
    return "".join(rows)


TITLE_MAX = 40  # characters: a title names the diff in the picker, a tab and the TUI's header


# Each diff is a key with its versions: the original, then each draft sent. Held in memory
# only, so a restart begins empty.
class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.entries: dict[str, dict] = {}  # key -> {"title", "versions", "at", "sent"}
        self.seq = 0
        self.current: str | None = None
        self.on_send = None  # called after each send, outside the lock, as by the TUI

    def send(self, key: str, title: str, old: str | None, new: str) -> int:
        if len(title) > TITLE_MAX:
            raise ValueError(f"title is {len(title)} characters, over the limit of {TITLE_MAX}")
        with self.lock:
            entry = self.entries.get(key)
            if entry is None:
                if old is None:
                    old = ""  # a title not seen before, with no text before it: wholly new
                entry = self.entries[key] = {"title": title, "versions": [old], "at": 0, "sent": []}
            elif old is not None and old not in (entry["versions"][-1], entry["versions"][0]):
                entry["versions"], entry["sent"] = [old], []  # a different starting point: begin afresh
            entry["versions"].append(new)
            entry["sent"].append(time.time())
            entry["title"] = title
            self.seq += 1
            entry["at"] = self.seq
            self.current = key
            drafts = len(entry["versions"]) - 1
        if self.on_send:
            self.on_send()
        return drafts

    # The (old, new, label) to show for a diff's newest draft, against the original or, with
    # base "last" and more than one draft, the previous draft.
    def pair(self, key: str, base: str) -> tuple[str, str, str]:
        with self.lock:
            versions = self.entries[key]["versions"]
            n = len(versions) - 1
            if base == "last" and n > 1:
                return versions[n - 1], versions[n], f"draft {n} of {n}, vs draft {n - 1}"
            label = f"draft {n} of {n}, vs original" if n > 1 else "vs original"
            return versions[0], versions[n], label

    # When a diff's newest draft arrived, as a local clock time: HH:MM, the date too if not today.
    def sent_at(self, key: str) -> str:
        with self.lock:
            return clock(self.entries[key]["sent"][-1])

    def drafts(self, key: str) -> int:
        with self.lock:
            return len(self.entries[key]["versions"]) - 1

    def summary(self) -> dict:
        with self.lock:
            items = sorted(self.entries.items(), key=lambda kv: -kv[1]["at"])
            return {
                "seq": self.seq,
                "current": self.current,
                "entries": [{"key": k, "title": e["title"], "drafts": len(e["versions"]) - 1,
                             "sent": clock(e["sent"][-1])} for k, e in items],
            }


def clock(at: float) -> str:
    when = time.localtime(at)
    today = time.localtime()[:3] == when[:3]
    return time.strftime("%H:%M" if today else "%d %b %H:%M", when)


STORE = Store()
