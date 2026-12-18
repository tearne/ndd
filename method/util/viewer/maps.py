class Refused(Exception):
    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code, self.reason = code, reason


# The map being served: reading its files, nodes, stamps, fingerprints and sign-off writes.

import hashlib
import os
import re
import shlex
import subprocess
import threading
from datetime import date
from pathlib import Path
from urllib.parse import quote

FENCE = re.compile(r"^```")
LINK_ONLY_LINE = re.compile(r"^\[[^\]]+\]\([^)]+\)\s*\\?\s*$")
# A stamp key may hold spaces; one with a colon or leading punctuation is quoted. A requested
# stamp's hash is null.
STAMP = re.compile(r"^\s+(?:\"([^\"]+)\"|'([^']+)'|([^\s\"'][^:]*?))\s*:\s*\{.*?\bhash:\s*([0-9a-f]{8}|null)\b")


# The map being served: its directory, which bounds every file read, and its entry file.
ROOT: Path
ENTRY: str


# Writes go one at a time, so two at once can't interleave in a file.
WRITE_LOCK = threading.Lock()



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


# Every map file is read through here, from under the map's directory only. Files are read
# often while drawing the tree, so each is kept until it changes on disk.
_read_cache: dict[str, tuple[int, list[str]]] = {}
# Keyed by the text's id; the entry holds the text itself, so the id can't be reused.
_index_cache: dict[int, tuple[list[str], dict[str, tuple[int, int]]]] = {}


# Within one request, each file is checked and read once, since drawing a page reads its files
# hundreds of times; the memo holds anything else worked out once per request, such as the
# map's handles. Kept per thread, as requests are answered in parallel.
_request = threading.local()


def new_request() -> None:
    _request.files, _request.memo = {}, {}


def request_memo() -> dict:
    if not hasattr(_request, "memo"):
        new_request()
    return _request.memo


def read_map(file: str) -> list[str]:
    if not hasattr(_request, "files"):
        new_request()
    if file in _request.files:
        return _request.files[file]
    _request.files[file] = lines = read_map_fresh(file)
    return lines


def read_map_fresh(file: str) -> list[str]:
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


def node_url(file: str, name: str) -> str:
    return f"/node?file={quote(file)}&name={quote(name)}"


def slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


