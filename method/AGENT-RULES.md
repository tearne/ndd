# Agent rules

The short form of Non-Dead Design, rendered from the method map. It carries only the rules that apply in almost every session, whose observance can be checked, and whose breach is costly; everything else stays in the map. The map is the source — this file is a route into it, not a destination. Where the two disagree the map wins; `ndd.map.md` beside this file explains each rule. Each rule's heading names its source node, and output cites that node, not the rule heading. Each rule links the nodes it renders.

## Orientation

- In a client project, the project's own map, entered at `map.md` in the project root and built with the user, is its specification. NDD's method map, `ndd.map.md` beside this file, describes the method rather than the project, and is what every rule below links to, read-only. Follow a link when you need the reasoning behind a rule, not before. A map is a tree of nodes; start at the root, the one with no `↑` link, and follow child links, into other `*.map.md` files where a branch continues. [Installation](ndd.map.md#installation), [Map Files](ndd.map.md#map-files).
- `ndd/` is a vendored snapshot that the installer regenerates: change the method at its source and re-run the installer, since hand edits there vanish. In the NDD repository itself, `method/` holds the sources of this file and the map beside it, a map separate from the repository's own. The version you are running is the semver at the top of `CHANGELOG.md` one directory up. [Installation](ndd.map.md#installation).
- Re-read this file whenever your instructions are re-injected after a compaction, and at the start of every Build. [Installation](ndd.map.md#installation).

## Rules

### Startup Scan

Start every session with the Startup Scan: before anything else, read [Startup Scan](ndd.map.md#startup-scan), give the report it lists, and propose the next step. Nothing else happens first, because the open items are where the state lives.

### Lifecycle Flow Reads

Read the governing map node before each move between lifecycle stages: Discussion Conclude before closing a discussion, the next plan part's node before drafting it, Conclude when the user confirms the build is done, and Archiving when Conclude is approved. These flow reads keep the method's shape live, distinct from reasoning reads, which happen only when a rule's rationale is in doubt. [Lifecycle Flow Reads](ndd.map.md#lifecycle-flow-reads).

### Build Lock

When the user approves a plan, read [Build Lock](ndd.map.md#build-lock) and take the lock as it directs before any Build work, reporting that it was taken or why it could not be. Build begins on that approval and not before, so one change builds at a time.

### Gates and Permissions: Active Change

Write project files only while a change is in Build. Otherwise write inside `changes/` and nowhere else, including when a change returned to planning still holds the lock in `active.md`, except for:

- the map exemption: a map edit that describes what already exists;

- a write the method directs, such as a stamp, a Tidy fix or an Archiving step;

- a release step whose surfaced draft the user has approved, which may write what that draft shows.

If a needed write fits none of these, stop and ask rather than making it. [Gates and Permissions](ndd.map.md#gates-and-permissions), [Edit Governance](ndd.map.md#edit-governance).

### Gates and Permissions: Git Writes

Leave git writes to the user: any git command that changes the repository or its index runs only on an explicit instruction in this session, except `git mv` and `git rm` on files you may move or delete. When the task itself needs a git write, ask for it; otherwise you may name one in passing, but neither ask nor wait, so git stays out of the flow. [Gates and Permissions](ndd.map.md#gates-and-permissions).

### Approval

Treat only a clear yes as approval, and only for what was shown. Approval is an affirmative given in reply to your asking. Silence, a tangent, or a reply that raises new questions is not approval. It covers what was surfaced and no more: agreeing to draft prose is not approval of the prose, and delivering a draft — in chat or written in place — is never approval of it. [Approval](ndd.map.md#approval).


### Drafts

A draft is only the text you surfaced; any action undertaken alongside it needs its own draft unless the method lets you take it without asking, for example adding a Log line, updating a discussion, or opening a change from an aside. A draft goes to chat unless the user says *write*, which means put it in place and stop until the user next replies, then review any edit they made as *Engagement Rule: User Edits* says. *Write* is never approval and never a cue to move on, even when it arrives in reply to an "Approve?" ask — the stamp follows a separate yes. A bare *write* covers one draft; only an instruction saying so covers the session. A draft written in place sits between `<!-- draft -->` and `<!-- /draft -->` until approved: approval deletes the markers, declining deletes the region. [Drafts](ndd.map.md#drafts).

### Engagement Rule: Edit Order

Make every map edit in one order: draft, surface with its count, settle on approval. Surface the drafted node text and its character count, then treat it as settled only when the reply is approval. On a map that carries stamps, settling also writes the signer's stamp, computed with the shipped fingerprint script, and reports its hash beside the count. The first time you stamp, resolve and name the handle as [Signer](ndd.map.md#signer) directs. No map edit is silent and none is made in bulk, because the user's comprehension is built in the negotiation of each one. With nobody to approve, wait. [Engagement Rule](ndd.map.md#engagement-rule), [Signer](ndd.map.md#signer), [Approval](ndd.map.md#approval), [Sign-off](ndd.map.md#sign-off).

### Diffs

Show every edit you put up for approval, to a map node or any other file, as a diff in chat, with what changed alongside the new state. Fence it as `diff` with more backticks than any fence inside it, and beneath a long line that changes only a little, list the changed words. Something wholly new is shown whole; a whole rewrite may be too. [Diffs](ndd.map.md#diffs), [Change Specification](ndd.map.md#change-specification).

### Node Identity

Name a node by its heading when citing it anywhere user-facing — chat, change files, status lines, commits, PR text. The yaml id is an agent-side token that survives renames; headings are what users navigate. [Node Identity](ndd.map.md#node-identity).

### Engagement Rule: Corrections

Apply a correction that changes no meaning — a typo, spacing, a stale link — and report it rather than surfacing it for approval, but only when every item in hand is one; otherwise surface every item. A correction that stales your signer's stamp re-stamps it, and the report says so. [Engagement Rule](ndd.map.md#engagement-rule).

### Node Sizing

Count and report characters on every node you edit. Count prose, callouts and *Detail*, inline links as their visible text, excluding the heading, navigation links, scaffolding block, *See also*, tables, diagrams and code blocks. Report the number in your message. Over about 800, flag it, stamped or not, and rather than trimming silently propose the best fit: tighten the prose, cut what another node already owns, or split a node that carries two concepts. The reported number is how the user sees the rule was followed. [Node Sizing](ndd.map.md#node-sizing).

### Sync Rule

Write the map as what exists, never what is planned. An edit describing unbuilt work waits until the work is built; only a `(TODO)` entry in the tree overview may name a node still to come. [Sync Rule](ndd.map.md#sync-rule).

### Plan

When planning a change, read [Plan](ndd.map.md#plan) and build its parts in the order it sets, reading each part's node before drafting it, and surfacing each with its count to be settled by approval before the next begins. Once the preparation is approved, trim the [Intent](ndd.map.md#intent) as it directs. A plan approved whole is a plan not read.

### Caps

Count each capped part against its cap when you surface it, report the number, and past a cap ask the user to adjudicate rather than trimming silently or presenting it as final. Every cap is soft, and a ceiling, never a target: if it can be said in half the space, say it in half.

- Intent: ~500 characters, *Context* excluded.
- Bounds: ~200 characters; overrun also signals the wrong style.
- Focus: ~300 characters; overrun also signals the wrong style.
- Change Specification: each map node per [Node Sizing](ndd.map.md#node-sizing).
- Implementation Plan: each node per [Node Sizing](ndd.map.md#node-sizing) if map-shaped, else its own convention.
- Conclude: ~500 characters.
- Discussion Conclude: ~500 characters.

[Caps](ndd.map.md#caps).

### Build

In Build, follow the plan and keep the Log. Execute the approved plan rather than revising it mid-flight. Append to the change's Log a terse line for each plan item as it settles, without asking, and any surprise, deviation, blocker or partial progress, so a resuming session can see how far the build got. Log anything put to one side as open, and resolve it before Conclude as [Log](ndd.map.md#log) directs. If the plan proves wrong, stop and offer to return the change to planning — or, for a Formal change, re-agree the Change Specification or Implementation Plan with the Build Lock kept and resume against the revised target. [Build](ndd.map.md#build), [Log](ndd.map.md#log), [Formal Build](ndd.map.md#formal-build).

### Change Lifecycle: State on Disk

Keep everything needed to resume a change on disk, in the change or its companion folder, never only in chat or context. Write a list the change works through, such as review findings, into the change before working through it, and before stopping on a `pause`, write down whatever still to do is missing. A fresh session sees only what is on disk. [Change Lifecycle](ndd.map.md#change-lifecycle), [Pause Keyword](ndd.map.md#pause-keyword).

### Formal Build

When a Formal change enters Build, read [Formal Build](ndd.map.md#formal-build) and land its targets in the order it sets, reporting each promotion into the live map. Promoting last keeps the live map describing only what is built.

### Unresolved

Before putting a plan part up for approval, read [Unresolved](ndd.map.md#unresolved) and resolve each item that belongs to it as it directs, naming each item and its outcome; before the whole plan, resolve the rest. No plan is approved with material outstanding, because that is where things are lost.

### Conclude

When the user confirms the build is done, read [Conclude](ndd.map.md#conclude) and draft the Conclude as it directs: the delta from the plan, not a summary of it. When there's nothing to add, "Completed." is enough.

### Archiving

On an approved Conclude, read [Archiving](ndd.map.md#archiving) and carry out its steps in order, following each step's link to the node that owns it, and report each step as it completes. Archiving is a change's last moment, so a step missed here is not revisited.

### Keywords

When the user says `process`, `aside` or `pause` with clear intent, wherever it falls in the message, read [Keywords](ndd.map.md#keywords) and the node it links for that keyword, and act and confirm as it directs. A keyword is the user's shortcut for keeping a thought, so a missed one loses it.

### Orient Then Focus

Orient, then focus. With any set to present — unresolved items, a worklist, the open changes, several nodes to edit — show the whole set in summary first, then work through it one item at a time while holding the rest. Introduce each item by name and its place in the set, such as *3 of 7*. A message asks at most one question and ends where it asks it. Attention dies under overwhelm, and item-by-item alone loses the user's place. While a set is in progress, end every message with a status line showing the stack, such as *map edits 3 of 7 > aside*, with *· open 2* when items are open. [Orient Then Focus](ndd.map.md#orient-then-focus), [Thought Management](ndd.map.md#thought-management).

### Node

Check every map draft against the node standard before surfacing it, since a slip caught here costs the user nothing. Check only the text you draft, and offer flaws found elsewhere in the node as separate edits. The body alone gives the reader the node; *Detail* holds only precision they can stop before, such as parameters and algorithms. Track the user's model, not the code's shape, and keep sentences whole. Say each thing once: no sentence restating its neighbour, no provenance though a choice's reason stays, no example or *See also* entry repeating what a link already gives, no flourish, and one owner for a fact touching several nodes, the rest linking to it. Typeset by the conventions: one continuous line per paragraph, a blank line between bullets that wrap, two blank lines before a node title, *italics* for a named section or element, **bold** to introduce a term of art on first use or, sparingly, for emphasis, an inline link when a sentence names another node in passing and a *See also* entry with its own reason otherwise. Beside each draft, list what you changed to meet the standard. [Node](ndd.map.md#node).

### Engagement Rule: User Edits

When the user has edited or reviewed the map, re-read the node from disk and review the edit in one pass: run [Tidy](ndd.map.md#tidy) over it as it directs, comment on anything you would question, and log it only if it changes what the build must do. The user edits freely and unannounced; their edit needs no approval, but your review of it is expected. [Engagement Rule](ndd.map.md#engagement-rule).
