# Viewer review

**Change Style:** Vibe

## Intent

The map viewer fetches nothing from outside: maths is typeset by a copy of KaTeX shipped with NDD. The dark-mode button sits at the top left of the main pane. The project and testing maps describe the viewer as built, with maths, dark mode and the uncommitted light each in a node of its own, the maths node carrying maths of its own.

## Bounds

KaTeX stays at 0.16.11 and is installed with the viewer; where it is missing, maths shows as its TeX source. Apart from the button's place, the page looks as it does now.

## Context

Parked 2026-11-30 from Viewer maths, which was concluded as a proof of concept: its build left the project map's *Map Viewer* not mentioning maths, and the user chose to update the map later. Broadened 2026-12-01, after Viewer dark mode and Callout form were archived, into a review of the recent vibe changes; P8 moved in from 010.

## Findings

Taken one at a time; 1 first, since 2 hangs on it.

1. **Maths not in the map.** *Map Viewer* doesn't mention it. Decide first: keep KaTeX fetched from a CDN (jsDelivr) or ship it with the viewer, fully offline. Still a proof of concept. The user wants "CDN script" explained when this comes up.
2. **Third-party script and the write token.** *Request Guards* says the token is carried only in the viewer's own pages, which other sites cannot read; but KaTeX, fetched from jsDelivr, runs inside those pages. Its pinned integrity hash means only that exact file runs; the map doesn't say so or rely on it.
3. **Dark mode not in the map.** *Map Viewer* is at 894, so likely a child node rather than another bullet.
4. **The top-right corner has no one home.** The red uncommitted light is described in *Sign-off Button* (010's P8: it is page-wide and belongs in *Map Viewer*), and now sits beside the dark-mode button.
5. **Testing map behind.** *Map Viewer Check* and *Map Viewer Browser Check* don't list the maths rendering cases or the `dark_mode` browser check.
6. **Code nits.** The `"dark-mode"` localStorage key is inline (`map_viewer.py`, the theme-toggle click handler) where every other key is a named constant; the toggle has a `title` but no `aria-label`.
7. **Callouts.** Nothing further; the test fixtures keep the one-line form deliberately.

## Log

- 2026-12-01: finding 1 decided: ship KaTeX with NDD and serve it from the viewer, local only; no CDN.
- Finding 2 settled by finding 1: with no third-party script, the token stays in the viewer's own code. The map may say the viewer fetches nothing from outside, for *Request Guards* to rest on.
- Findings 3 and 4 decided: the dark-mode button moves to the page's top left and the red light stays top right, each described in its own child node of *Map Viewer* (e.g. *Dark Mode*, *Uncommitted Light*), and *Sign-off Button* drops the light. Corrected by the user: top left of the main pane, just right of the tree panel, not over the tree; show by screenshot.
- The project map's node on the viewer's maths carries some maths itself, so the viewer demonstrates it on its own map.
- Finding 5 decided: *Map Viewer Check* and *Map Viewer Browser Check* updated in the build, once local KaTeX and the moved button exist.
- Finding 6 decided: both nits fixed in the build.
- Finding 7: nothing to do. All findings settled; next, plan the change.
- 2026-12-01: plan approved; Build Lock taken. Claims 3.15.0-dev (minor); map viewer 0.11.0 → 0.12.0.
- First cut, 3.15.0-dev.1: KaTeX 0.16.11 from the npm registry, both files matching the hashes formerly pinned, copied to `method/util/katex/` (script, stylesheet, the 20 woff2 fonts, LICENSE; 604K), so it installs with `method/`. The viewer serves those by a fixed list of names under `/katex/` and the page script loads them from there; jsDelivr is gone. Dark-mode button moved to the main pane's top left, just right of the tree, with an `aria-label`; its storage key named `DARK_MODE`; the red light back at the very top right. Checks added: KaTeX served by name only and no page fetching from outside (server); all maths typeset in Chromium, and the button beside the tree (browser). All server and browser checks pass; light, dark and split screenshots fine.
- Maths node added to the project map; stamped.
- Dark Mode node added; stamped.
- Uncommitted Light node added; stamped.
- Sign-off Button: the light's sentence cut, now *Uncommitted Light*'s; stamped.
- Map Viewer: child links to the three new nodes, "fetches nothing from outside", maths in *Node*, the three sign-off bullets merged (894 → 769); stamped.
- Contents: the three new nodes added to the tree overview.
- Map Viewer Check: maths rendering and KaTeX served locally; stamped.
- Map Viewer Browser Check: uncommitted light, dark mode and maths linked as checked; stamped. At 816, still over ~800; left for 010 P3.
- All 8 map edits settled. Tidy clean; nothing due for tearne; server checks pass; the *Maths* node typesets its own maths in Chromium, 2 of 2.
- Second cut, 3.15.0-dev.2, from user feedback, beyond Bounds as the user directed: the current node's highlight, and the due mark's, no longer push its name right; a negative margin offsets the padding, so it lines up with its siblings (measured: same left edge). All server and browser checks pass.

## Conclude

Built to 3.15.0-dev.2. Beyond the plan, at the user's direction: the tree's current-node highlight and due mark no longer indent the name. Also: *Map Viewer*'s three sign-off bullets merged into one, bringing it and *Sign-off Button* under ~800, and checks added for KaTeX served locally, maths typeset and the button's place. *Map Viewer Browser Check* stays at 816, left for 010's P3.
