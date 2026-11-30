# Viewer maths

**Change Style:** Vibe

## Intent

The map viewer renders maths written the way GitHub reads it: a `math` fence as a displayed equation, `$$…$$` likewise, and `$…$` within a line as inline maths, so a node reads in the viewer as it does on GitHub. Maths inside inline code or a code fence stays literal.

## Bounds

Maths is typeset by KaTeX, fetched from a CDN only for a node holding maths; with no network it shows as its TeX source. Everything else in the viewer still runs offline.

## Context

Asked for 2026-11-30, with a sample node: a displayed `math` fence followed by a numbered list using inline `$…$`. The viewer's markdown renderer is hand-rolled, so it runs anywhere with no network (`method/util/map_viewer.py`, `render_markdown`).

## Log

- 2026-11-30: plan approved; Build Lock taken. Claims 3.13.0-dev (minor); map viewer 0.9.0 → 0.10.0.
- First cut, 3.13.0-dev.1: the renderer marks maths as TeX source in `.math` elements: a `math` fence or `$$…$$` block displayed, `$…$` and `$$…$$` within a line, with code taken out first so its maths stays literal, and dollars with a space just inside or a word just outside, such as prices, left as text. The page script fetches KaTeX 0.16.11 from jsDelivr, pinned by integrity hash, only when a page holds maths, and typesets on load and after each move. Rendering checks extended with maths cases; all server and browser checks pass. User's sample typeset in Chromium, 8 of 8. Surprise: this sandbox's TLS proxy made Chromium refuse the CDN, which showed the offline fallback working — maths left as source, page otherwise unaffected; the BrokenPipe traceback in the browser run is the one first logged in Withdraw requests.
- Open: the project map's *Map Viewer* doesn't yet mention maths; a map edit to follow once the prototype settles.
- Open item resolved: the *Map Viewer* map edit parked as 130 Viewer maths in map, the user choosing to update the map later.

## Conclude

Built as a proof of concept, to 3.13.0-dev.1. Beyond the plan: `$$…$$` also works within a line; a dollar with a space just inside it or a word just outside stays text, so prices do; KaTeX is pinned by integrity hash; TeX that KaTeX cannot read stays as source. Also touched: the demo map's *Rendering* node and its checks. The project map is not updated yet; that is parked as 130.
