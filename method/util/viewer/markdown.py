# Markdown as maps use it, rendered to HTML.

import html
import os
import re
from pathlib import Path

from .maps import node_url, nodes_of, read_map, slug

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


