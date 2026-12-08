# Discussion: how surfaced edits are shown

A fresh look at how the agent shows an edit put up for approval, taken apart from parked change 110 (inline word diffs) so its framing doesn't constrain the options.

## Starting point

- *Diffs* today: a `diff`-fenced block in chat, with more backticks than any inner fence, and the changed words listed beneath a long line that changes little.

- 110 tried inline marking in chat (italics for removed, bold for added) and hit clashes with formatting already in the node, so the fenced diff stayed the fallback.

- New since 110: the *Map Viewer* serves the map in a browser and already shows, for a stale stamp, what changed since. A browser renders far more than the terminal can, which may change where an edit is best read.

## Agreed

- The root problem is the chat surface: the agent can't control how it renders text, so a within-line change can't be shown the way established diff tools show it (word-level highlighting). Workarounds in chat are half-baked; look beyond chat.

## Leading idea: a diff tool (user, 2026-12-08)

A new tool the user starts, which serves each diff two ways: (a) rendered in its own terminal, pushing earlier content off the top, and (b) on a web page it hosts on its own localhost port, for nicer rendering. The user picks which to look at.

- When the tool is running, the agent sends diffs to it instead of to chat, says briefly that it did, and keeps the rest of its message in chat as normal.

- When it isn't, the agent hints once that it's not running, then carries on with in-chat diffs.

- Successive drafts must not need commits: the tool shouldn't lean on git.

Agent's sketch, not yet discussed:

- **Sending carries both texts.** The agent passes before and after (or the path and the proposed text), and the tool computes the word diff itself, e.g. with Python's difflib. That removes git, and lets a later draft be shown against the previous draft as well as the original.

- **One script, two roles.** `diff_tool.py` serves; `diff_tool.py send …` posts to it. A failed send is the "not running" signal, so detection needs no separate check.

- **Baseline varies (user):** sometimes the user wants the latest draft against the original, sometimes against the previous draft. Perhaps brief keywords for each. Agent's suggestion: the original is the default, since that's what approval covers. The tool keeps each draft, so the web page can toggle between the two baselines, and a keyword only switches the terminal view. Names not yet chosen.

- PoC scope agreed: the original as default baseline, a toggle on the web page, and a keyword for the terminal only.

- **From grit** (user's PoC review TUI, github.com/tearne/grit, dev branch; Rust/ratatui): candidates to take are **difftastic** (`difft old new`, which diffs two files with no git and gives word-level highlighting), the autumn palette (added `#99BE70`, deleted `#F05E48`) with diff colours remapped to the theme, and the `↑`/`↓` scroll strips. Not needed: its TUI loop, worktrees and checklist, since our terminal side only prints and scrolls. Language mismatch: NDD's utils are Python uv scripts, so take the ideas, not the code.

- **Web page defaults to dark mode (user):** it's a dev tool, not for stakeholders, and one palette keeps colours consistent with the terminal.

- **Engine undecided:** the user wants to compare renderings first. Samples (scratch, not in repo): `/tmp/diffdemo/demo.py` with five before/after pairs in `/tmp/diffdemo/ex/` (word tweaks in a long line, markup-heavy line, sentence cut and added, paragraph to bullets, yaml stamp). Styles: A difftastic, B difflib paired −/+ lines, C difflib merged single line, D as C in proportional font (web only). Note: difft treats `.md` as plain text, so it gives no structural advantage here.

- Could share code with the Map Viewer (rendering, the localhost-only guard), while keeping its own port.

## Earlier options

1. **Viewer renders the pending edit.** The draft is put somewhere the viewer can read (in place between draft markers, or in a proposal file in the change), and the viewer shows it with word-level highlighting against the current text, reusing what it already does for stale stamps. Chat keeps a short pointer and the ask.

2. **User runs a word diff in the terminal.** With the draft written in place, `! git diff --word-diff=color` (or a shipped helper) puts real coloured intraline output in the session. No new surface, but it depends on the draft being on disk.

3. **Editor diff view.** Open the change in the IDE's side-by-side diff. Strong rendering, but ties NDD to a tool.

4. **Reshape the diff, not the renderer.** In chat, split the changed paragraph one sentence per line before diffing, so a line diff becomes a sentence diff. Stays in chat and is cheap, but only narrows the problem.

## Open questions

- Where should the user read an edit: browser, terminal, editor, or chat with a better shape?

- What does the user need to see to approve with comprehension: the change, the new state, or both?

## Related

- 110 Inline word diffs, parked; its fate depends on where this lands.
