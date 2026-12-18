# The viewer's pages: a node, a sign-off diff, the contents tree, and the page around them.

import difflib
import html
import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import quote

from . import maps
from .diffs import STORE, html_render, word_diff
from .maps import (
    due_for,
    fingerprint,
    node_history,
    node_lines,
    node_url,
    nodes_of,
    read_map,
    request_memo,
    root_node,
    skip_nav,
    stamp_details,
    strip_scaffolding,
    uncommitted,
)
from .markdown import render_markdown, resolve

# A random token per run, carried by the viewer's own pages and required on every write.
# Other sites can't read those pages, so can't forge a sign-off or request without it.
TOKEN = secrets.token_urlsafe(18)


# --- Pages ---

VIEWS = ("/node", "/approval", "/diffs")


# A page's title and content: a node, what changed in it since someone signed it off, or the
# diffs the agent has sent.
def view(path: str, query: dict[str, str]) -> tuple[str, str]:
    if path == "/diffs":
        return diffs_view(query.get("key", ""), query.get("base", "orig"))
    lines = read_map(query["file"])
    if path == "/node":
        return node_view(query["file"], query["name"], lines)
    at, hash_ = stamp_details(node_lines(lines, query["name"]))[query["who"]]
    history = node_history(query["file"], query["name"])
    return approval_view(query["file"], query["name"], query["who"], at, hash_, lines, history)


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


# The diffs the agent has sent: a picker of them, newest first, the baseline to compare the
# shown one's newest draft against, and the diff. With no key it follows the newest, so the
# page script refreshes it as each arrives; picking one holds it.
def diffs_view(key: str, base: str) -> tuple[str, str]:
    summary = STORE.summary()
    if not summary["entries"]:
        return "Diffs", ('<h1>Diffs</h1><p class=hint>No diffs yet. Each edit the agent sends for approval '
                         'shows here, with what changed marked within the line.</p>')
    if key not in STORE.entries:
        key = ""
    shown = key or summary["current"]
    old, new, label = STORE.pair(shown, base)
    drafts = STORE.drafts(shown)
    base = "last" if base == "last" and drafts > 1 else "orig"
    options = [f'<option value=""{"" if key else " selected"}>Newest</option>']
    for e in summary["entries"]:
        count = (f' ({e["drafts"]} drafts)' if e["drafts"] > 1 else "") + f' · {e["sent"]}'
        chosen = " selected" if e["key"] == key else ""
        options.append(f'<option value="{html.escape(e["key"])}"{chosen}>{html.escape(e["title"])}{count}</option>')
    def baseline(value: str, text: str) -> str:
        on = " on" if base == value else ""
        if value == "last" and drafts < 2:
            return f'<span class="baseline off" title="Only one draft so far">{text}</span>'
        return f'<a class="baseline stay{on}" href="{diffs_url(key, value)}">{text}</a>'
    draft = (label.split(", vs")[0] + " · " if label.startswith("draft") else "") + STORE.sent_at(shown)
    title = STORE.entries[shown]["title"]
    return f"Diffs: {title}", f"""<div class="sent-diffs" data-key="{html.escape(key)}" data-base="{base}">
<h1>{html.escape(title)}</h1>
<div class="diff-bar"><select class="diff-pick" title="Which diff: Newest follows each as it arrives">{"".join(options)}</select>
{baseline("orig", "vs original")}{baseline("last", "vs previous draft")}<span class="draft" title="When it arrived">{draft}</span></div>
<div class="sent">{html_render(old, new)}</div></div>"""


def diffs_url(key: str, base: str) -> str:
    params = ([f"key={quote(key)}"] if key else []) + ([f"base={base}"] if base != "orig" else [])
    return "/diffs" + ("?" + "&".join(params) if params else "")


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
    group = f"signoff-mode-{secrets.token_hex(4)}"  # each drop-down's own radio group, as two tabs may each show one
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


# The tree down the left; beside it the header, and one view beneath. The page script turns the view into the
# first tab of its layout, and fetches each further tab's view as a page of its own.
def page(title: str, body: str, sidebar: str) -> str:
    # A red light while the repository has uncommitted changes, such as a sign-off just
    # written; committing is left to the user. Each page fetched carries it, lit or hidden, so
    # the page script keeps the header's up to date.
    light = f'<span id="uncommitted" title="The repository has uncommitted changes"{"" if uncommitted() else " hidden"}></span>'
    header = f'<header>{TAB_TOOLS}<span class="spacer"></span>{light}{THEME_TOGGLE}</header>'
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
            f'<style>{STYLE}</style><script>{THEME}</script></head><body><aside>{sidebar}</aside>{TREE_SASH}'
            f'<div class="work">{header}<main><div class="view">{body}</div></main></div>'
            f'<script>{SCRIPT}</script></body></html>')


# In the header, acting on the focused group's active tab: back and forward in its history,
# Diffs, and fullscreen. The page script enables them as that tab allows.
TAB_TOOLS = ('<div class="tab-tools"><button class="back" title="Back in this tab" disabled>◀</button>'
             '<button class="forward" title="Forward in this tab" disabled>▶</button>'
             '<button class="diffs" title="Show the diffs the agent sends, in this group">Diffs<span class="badge" hidden></span></button>'
             '<button class="full" title="Fill the window with this group; Esc restores">⛶</button></div>')


# Beside the tree, so redrawing the tree leaves it be.
TREE_SASH = '<div class="tree-sash" title="Drag to resize the tree; double-click to reset"></div>'

# In the header, so a move never redraws it.
THEME_TOGGLE = ('<button class="theme-toggle" title="Switch dark mode on or off" aria-label="Dark mode">'
                '<svg class="moon" viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>'
                '<svg class="sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4'
                'M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>')


STATIC = Path(__file__).resolve().parent / "static"
STYLE = (STATIC / "style.css").read_text(encoding="utf-8")

# Run in the head, before the page draws, so a dark page never flashes light and the tree
# opens at its kept width.
THEME = ('const DARK_MODE = "dark-mode", TREE_WIDTH = "tree-width";'
         ' { const w = localStorage.getItem(TREE_WIDTH);'
         ' if (w) document.documentElement.style.setProperty("--tree", w + "px"); }'
         ' { const kept = localStorage.getItem(DARK_MODE);'
         ' document.documentElement.classList.toggle("dark", kept === null'
         ' ? matchMedia("(prefers-color-scheme: dark)").matches : kept === "true"); }')


# The tabs first, since the rest calls into them as it starts.
SCRIPT = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in ("tabs.js", "script.js"))


# The contents tree, followed from the entry map's root through each node's child links.
# Every other map file linked from a map in the tree, such as one the entry links to only
# in prose, gets its own file's tree beneath, so the tree is the same on every page.
def tree_html(current: tuple[str, str]) -> str:
    seen: set = set()
    root = root_node(read_map(maps.ENTRY))
    trees = [tree_item(maps.ENTRY, root, current, seen)]
    for file in maps_linked_beyond(seen) + ([current[0]] if current[0] else []):
        if file not in {f for f, _ in seen}:
            trees.append(tree_item(file, root_node(read_map(file)), current, seen))
    # The Review bar and its panels stay at the top while the contents beneath scroll alone.
    return (f'<div class="tree-head">{due_bar()}{request_panel()}</div>'
            f'<div class="tree-body">{"".join(f"<ul>{t}</ul>" for t in trees)}</div>')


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
            read_map(path)  # read in any case once it joins the tree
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


# Every handle stamped anywhere in the map, for the sign-off drop-down.
def map_handles() -> list[str]:
    memo = request_memo()
    if "handles" not in memo:
        memo["handles"] = find_handles()
    return memo["handles"]


def find_handles() -> list[str]:
    seen: set = set()
    tree_item(maps.ENTRY, root_node(read_map(maps.ENTRY)), ("", ""), seen)
    files = list(dict.fromkeys(f for f, _ in seen)) + maps_linked_beyond(seen)
    handles = {who for file in files for name in nodes_of(read_map(file))
               for who in stamp_details(node_lines(read_map(file), name))}
    return sorted(handles, key=str.lower)
