# Viewer dark mode

**Change Style:** Vibe

## Intent

The map viewer has a dark mode, switched on and off by a button and remembered in the browser, starting from the browser's own light or dark setting. In it every part of the page — tree, node, panes, bars, diffs, stamps and maths — stays as legible and as clearly marked as in light mode.

## Bounds

Light mode looks as it does now. The button sits in the tree's top row, beside *Due for …* and *Request …*. The dark colours are the agent's to choose, for the user to judge at hand-back.

## Context

Asked for 2026-11-30, straight after Viewer maths.

## Log

- 2026-11-30: plan approved; Build Lock taken. Claims 3.14.0-dev (minor); map viewer 0.10.0 → 0.11.0.
- First cut, 3.14.0-dev.1: dark colours added as `html.dark` overrides after the light styles, which are untouched; the tree's file shades moved from inline colours to CSS variables, so each mode sets its own. A *Dark* / *Light* button ends the tree's top row, its label set by CSS from the mode; the choice is kept in localStorage, and a head script applies it, or the browser's setting until there is one, before the page draws, so nothing flashes. A `◐` glyph was tried first and rendered too small to read. Browser check `dark_mode` added (starts from the browser's setting, switched by the button, kept across moves, reloads and over the browser's setting); all server and browser checks pass. Light and dark screenshots of a node, the due marking, the *Sign off* drop-down and a sign-off diff compared: light unchanged.
- Second cut, 3.14.0-dev.2, from user feedback, deviating from Bounds as the user directed: the button moved from the tree's top row to the page's top right corner, a round button showing an inline-SVG moon, or a sun in dark mode, placed outside the panes so moves never redraw it; the uncommitted light moved just left of it. Checked by screenshot in light, dark and split; all server and browser checks pass.

## Conclude

Built to 3.14.0-dev.2. Deviating from Bounds at the user's direction, the button moved from the tree's top row to the page's top right corner, as a moon or sun icon, with the uncommitted light moved beside it. Also touched: the tree's file shades became CSS variables, and a *dark mode* browser check was added. The project map does not yet mention dark mode.
