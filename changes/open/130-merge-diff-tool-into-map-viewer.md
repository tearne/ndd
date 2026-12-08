# Merge the diff tool into the map viewer

**Change Style:** Emergent

## Intent

Merge the diff tool into the map viewer as one renamed tool. A single process should serve the map pages, the diff pages and the agent's endpoint for sending diffs, on one port, with the terminal diff view as its default face and an option to run without it. The map should describe the tool and how the agent sends diffs to it, falling back to chat when it isn't running; until it does, the tree may carry a `(TODO)` placeholder.

## Context

Raised at the Conclude of 120 Diff tool (2026-12-08), which built the tool as a proof of concept in its companion folder with no map or rule changes. Adopting it means a map node, a move to `method/util/`, and changes to *Diffs* and *Drafts* and their rule renderings.

Widened in session (2026-12-08) to merging the tool into the Map Viewer, so there is one tool to start: the send endpoint needs a server whenever the tool runs, so the web side stays on and the terminal view is optional by flag rather than toggled at runtime.

## Focus

Prototype the merged tool until it can replace both the map viewer and the diff tool in use, with its source split into files by concern; then map it and revise *Diffs* and *Drafts* to match. Name, port and node layout are settled as the work goes.

## Log

- 2026-12-08: plan approved; Build Lock taken. Retitled from "Map the diff tool" (file renamed to match). Claims 3.19.0-dev (minor); map viewer 0.13.0 → 0.14.0.
- Worklist (Emergent, order may shift): (1) name and file layout; (2) split `map_viewer.py` into modules, behaviour unchanged, tests passing; (3) diff store, send endpoint and diff web page in the viewer; (4) TUI as default face, `--no-tui`, terminal output routed; (5) one diff rendering shared with the since-sign-off diff; (6) hand back for trial; (7) rename references (tests, install test, README.ndd, `map.md`, `testing.map.md`); (8) map it: method nodes (*Map Viewer*, *Map Viewer Access*, *Diffs*, *Drafts*), rule renderings, project map nodes.
- POS standard prefers one source file "unless it compromises readability"; the split rests on that exception.
- Decision (user): the POS standard no longer governs the tool's internals; it stays a uv script and keeps POS output colouring (✓ ⚠ ✗ $, green/yellow/red/cyan, off without a tty or with NO_COLOR). `map.md`'s "is a POS script" to be revised at step 8.
- Step 1 settled: entry `method/util/ndd_view.py`, package `method/util/viewer/` (server, maps, pages, diffs, tui, katex/); *Map Viewer* node to become *Viewer*.
- Step 2 done: `map_viewer.py` → `ndd_view.py` (git mv; entry: args, startup) and `viewer/` — `console.py` (POS output), `maps.py` (files, nodes, stamps, sign-off writes, `Refused`), `markdown.py`, `diffs.py` (`word_diff` for now), `pages.py` (views, tree, `TOKEN`, `map_handles`, which walks the tree), `server.py` (handler, guards, port holders); page CSS and script moved to `viewer/static/style.css` and `script.js`, read at start; KaTeX moved to `viewer/katex/`. `ROOT`/`ENTRY` live in `maps` and are read as `maps.ENTRY` elsewhere, since main sets them. Behaviour unchanged; server, browser and install suites pass.
- Tests moved to the new paths now rather than at step 7: `map_viewer_test.py` and `build_demo_map.py` import `viewer.maps`/`viewer.server`; `install_test.py` checks only files with a shebang are executable, since modules aren't scripts (consistent with "scripts still executable" in `map.md` and `testing.map.md`).
- Paused before step 3, awaiting the user's go-ahead; still to do is the worklist's steps 3–8. Carry forward: the diff tool's source is `changes/archive/2026-12-08-diff-tool/diff_tool.py`; the TUI must not start without a tty (the install test runs the viewer with output to /dev/null).
