# Map Review findings

**Change Style:** Vibe

## Intent

Settle each remaining finding of the 2026-11-25 full Map Review: fixed, rejected or deferred to its own change.

## Bounds

Each finding is re-checked against the current map and code before it is put to the user, then taken one at a time in group order. One needing code, or rethinking the method, goes to a change of its own.

## Context

Parked 2026-11-26 from 100 Release preparation, which fixed the most pressing findings so 3.12.0 could ship. Findings other than R1 were not individually verified. Also known and not listed as findings, nodes over ~800 characters. Project map: *Installer*, *Rule Layout*, *Rule Selection*, *Map Viewer* (883), *Sign-off Button*, *Write Checks*; testing map: *Testing*, *Fingerprint Check*, *Map Viewer Browser Check*, *Map Viewer Due Check* (864). Method map: *Contents* (1712), *Conceptual Writing* (1172), *Map Files* (905), *NDD*, *Navigation Links*, *Node Sizing*, *Economy*, *Gates and Permissions*, *Drafts*, *Thought Management*, *Discussion Records*, *Unresolved*, *Sign-off*, *Installation*. Counts are rough.

Nodes taken further over the cap by 100, with a suggested trim: *Gates and Permissions* (862), *Sign-off Button* (892; P8 moves the red light out), project *Map Viewer* (887), *Fingerprint Check* (~885). As of 2026-12-01, after 130 Viewer review, *Map Viewer* (769) and *Sign-off Button* (~785) are under the cap, and *Map Viewer Browser Check* is at 816, left for P3.

## Findings

Overlaps between reviewers are noted with "see". Already fixed in 100, and dropped here: R1, R4, R8, P1, M3. None below is settled.

### Rendering: project map against code (R)

- R2 *Map Viewer* *Tree* bullet omits that map files linked only in prose get their own tree beneath (`map_viewer.py:1275-1285`, `maps_linked_beyond` 1329-1334).
- R3 *Navigation*: the tree is replaced when the map's shape on disk changes, losing folds (`map_viewer.py:686-691`); following a link opens the destination's ancestor branches (709-713). *Map Viewer Browser Check* says "never redrawn".
- R5 *Contents* is special in three places unmentioned except in *Write Checks*: no *Sign off* button (`map_viewer.py:239-240`), no pick box in the request bar (1363), sign-off refused (1077-1078).
- R6 *Write Checks* *Partial write* "nothing is" reads as atomic across files; swaps are per file and not rolled back (`map_viewer.py:1098-1099`, 1152-1153).
- R7 *Write Checks*: "for a request no scaffolding block" — a sign-off is also refused without one (`map_viewer.py:1086-1087`); a withdrawal skips such a node (1122-1124).
- R9 *Rule Layout* "Each rule sits under a short level-3 heading": `AGENT-RULES.md` *Orientation* has three bullet rules under a level-2 heading.
- R10 *Fingerprint Check* *Detail* omits the *Contents*-never-due case (`tests/fingerprint_test.py`, `contents_never_due`).

### Project maps: node standard, shape, consistency (P)

- P2 *Install Check* tests "a run over the flat layout from before 3.0.0", which *Installer* never describes.
- P3 *Map Viewer Due Check* and *Map Viewer Browser Check* are siblings describing the same script `tests/map_viewer/browser_test.py`; merge, or make Due Check a child. Due Check re-covers the *Sign off* drop-down.
- P4 *Rule Selection*: "this map" is ambiguous (project or method map), and "at rendering time" doesn't fit a hand-maintained file.
- P5 *Distribution* "Nothing is rendered on the way" vs *Agent Rules* "`AGENT-RULES.md` is a rendering": two senses of "render".
- P6 *Agent Rules* defers to *Installation* then restates it; "read on demand rather than preemptively at start" sits awkwardly with Startup Scan.
- P7 *Map Viewer* child order: suggest *Navigation*, *Sign-off Button*, *Due Nodes*, *Request Bar*, then *Request Guards*, *Write Checks*. Its bullets don't mention *Split* or *Navigation*.
- P8 moved to 130 Viewer review (2026-12-01), as its finding 4.
- P9 *Sign-off Button*: how a name is added is never said; "which alone are removable" is hard to parse.
- P10 *Due Nodes* and *Request Bar* both state that the bars exclude each other; *Request Bar* leaves "Sign off's" and "the Due for bar" unitalicised.
- P11 *Map Viewer Write Check*: "a `request` key" is defined nowhere in the viewer's nodes.
- P12 *Map Viewer Check* and *Map Viewer Write Check* each say the same "on a copy of the demo map" sentence.
- P13 *Map Viewer Check* / *Test Setup*: "[Node](#test-setup)" for Node.js reads as the map's term; say "Node.js".
- P14 *Test Setup*: uv "fetches … Playwright" on first use vs Playwright "optional … pass with a note when it is missing" — unclear what can be missing.
- P15 *Agent Rules* child order: suggest Selection, Layout, Phrasing, Testing. Also: its *Detail* line only repeats a nav link; *Distribution* "this project map and the testing map stay here" duplicates *Shipped Assets*; *Shipped Assets*' wrapping bullets lack a blank line between.

### Method map: consistency (C)

- C1 *Sync Rule* ("never what is planned") vs *Map Structure* `(TODO)` nodes and *Bootstrapping* seeding a sketch under the map exemption, which *Edit Governance* defines as describing what exists.
- C2 *Gates and Permissions* write gate gives no permission for writes the method makes outside Build: stamps (*Sign-off*), Archiving's changelog and Tidy, Tidy fixes generally, *Formal Conclude* re-engagement.
- C3 "Parked": *Plan* (any degree of formation) vs *Pause Keyword* *Detail* (Intent-only); a change being planned or returned to planning is "not building", so Backlog Review would cover it.
- C4 "Release" and "hand-back for testing" have no home node (*Gates and Permissions*, *Archiving*, *Map Review*, *Versioning*); "the kind agreed then" doesn't say who agrees.
- C5 *Node Sizing*'s signer exemption for reviews rarely applies, since *Signer* resolves the handle only when a stamp is needed; same for *Shape*. Unclear whether Tidy counts as a review.
- C6 Changelog entry: *Caps* treats it as part of Conclude; *Archiving* and *Versioning* as a separate step.
- C7 Tidy corrections and renames change fingerprints, silently staling stamps; nothing says to report or re-stamp.
- C8 *Node Sizing* count leaves open heading, callouts, scaffolding and code blocks; *Caps* inherits.
- C9 *Maintenance* "each opens a list of findings" vs Sign-off's moment "On request" and its due-node worklist.
- C10 *Intent* trim "once the preparation section is approved" is ambiguous for Formal, with Change Specification and optional Implementation Plan.
- C11 *Formal Build* "promotion goes per node" where drifted implies bulk otherwise, against *Engagement Rule* "none in bulk".
- C12 "Due": *Edit Governance* (due for work, Maintenance) vs *Sign-off* (stamp stale or requested).
- C13 The plan-approval gate is stated in *Change Lifecycle*, *Build Lock* and *Gates and Permissions*. Also *Map Viewer* / *Map Viewer Access* 127.0.0.1; *Fingerprint Helper* / *Sign-off* "agent or map viewer writes a stamp" (see M2).
- C14 `AGENT-RULES.md` says what cited nodes don't: Edit Order "With nobody to approve, wait" and "hash beside the count"; Orientation's `method/` sources line and CHANGELOG version line (cites *Versioning*, owned by *Installation*); Approval "delivering a draft … is never approval" beyond *Approval* and *Drafts*.
- C-minor: *Build Lock* "changed code" vs non-code project files; *Change-Management* omits `changes/process-feedback.md`; *Lifecycle Flow Reads* names *Discussion* where *Discussion Conclude* owns promotion.

### Method map: shape and node standard (M)

- M1 *Node* names three standards, but only *Node Sections* is its child; *Node Sizing* and *Writing Style* are siblings under *Map*.
- M2 *Sign-off* (under *Maintenance*) restates *Sign-off Stamp*, *Stamp States*, *Fingerprint Helper*; the concept and its two tools are split across branches (*Tooling* holds only *Map Viewer*).
- M4 *Installation* second paragraph restates *Map Files*.
- M5 *Context* restates *Intent* and *Plan* on what Context holds.
- M6 Offer moment and yes-or-no form stated in *Maintenance* and again in *Map Review* and *Backlog Review*.
- M7 One-line confirm stated in *Keywords*, *Process Keyword* and *Aside Keyword*.
- M8 *Change Specification* opening repeats *Formal*.
- M9 *Emergent* second paragraph restates the first.
- M10 *Enjoyment*: clause after the colon restates the one before; "a binding constraint, not a bonus" repeats *Principles*.
- M11 Only one blank line before the titles *Fingerprint* and *Tooling*.
- M12 Bold for emphasis: *Node* "**one**", *Orient Then Focus* "**Attention dies under overwhelm.**", bolded links in *NDD* and *Change Lifecycle* bullets; *Node Identity* introduces **scaffolding block** in *Detail* after earlier uses.
- M13 *Engagement Rule* breaks one sentence across a numbered list, hard-wrapped.
- M14 *Consistency*: the ambiguity-test bullet should carry the inline link; its *Detail* is interpretation, not stoppable precision.
- M15 *Caps* sits under *Change Lifecycle* but caps discussion and Change Style parts; *Requirement Voice* sits between *Intent* and *Context* under *Plan* though it governs Change Style parts.
- M-minor: *Edit Governance* and *Sign-off Stamp* use *See also* where an inline link fits; *Map Viewer Access* restates 127.0.0.1 (see C13); *Bounds* says "brief" twice; *Discussion Conclude* paragraph order runs backwards; *Formal* "pays back many times over" is a flourish.

## Log

- 2026-12-01: plan approved; Build Lock taken. Claims 3.15.1-dev (patch).
- R2 fixed: *Map Viewer* *Tree* bullet names the trees of other linked maps (792); stamped.
- R3 fixed: *Navigation* says the destination's branch opens and the tree is redrawn when it changed on disk; stamped. *Map Viewer Browser Check* "never redrawn" left, true of what it tests.
- R5 fixed: *Sign-off Button* (808, over; P9 to trim) and *Request Bar* say *Contents* has no button or pick box; stamped.
- R6 rejected: *Partial write* describes refusals, which are all-or-nothing; only an OS failure between file swaps could split a write.
- R7 rejected: a withdrawal's skip is already covered; a sign-off without a scaffolding block is a state Tidy never leaves.
- R9 fixed: *Rule Layout* names the *Orientation* bullets; trimmed a restated clause and an example (827 → 761); stamped.
- R10 fixed: *Fingerprint Check* names the *Contents*-never-due case (895 → 884, overrun accepted by the user: the case list is *Detail*); stamped. R group done.
- P2 fixed: *Installer* names the upgrade from the flat layout before 3.0.0 (→ 875, overrun accepted); stamped.
- P3 fixed: *Map Viewer Due Check* made a child of *Map Viewer Browser Check*; its bullet left *Testing* (819 → under); *Testing* stamped. The drop-down overlap rejected: names vs writes.
- P4 fixed: *Rule Selection* names the method map and drops "at rendering time"; stamped.
- P5 fixed: *Distribution* says files are copied unchanged, leaving "rendering" to the agent rules; stamped.
- P6 fixed: *Agent Rules* drops the restated authority and words the on-demand read as "when the rule fires"; P15's *Detail* line folded in and cut; stamped.
- P7 fixed: *Map Viewer's* children reordered (Navigation, Maths, Dark Mode, Uncommitted Light, Sign-off Button, Due Nodes, Request Bar, Request Guards, Write Checks) in links, *Contents* and file; *Tree* bullet links *Navigation*; stamped. *Split* left to *Navigation*.
- P9 fixed: *Sign-off Button* says how a name is added and which can be removed; trimmed to 779; stamped.
- P10 fixed: the bars' exclusion stated once, in *Due Nodes*; *Request Bar* italics; both stamped.
- P11 fixed: *Map Viewer Write Check* says what the `request` field is; stamped.
- P12 fixed: *Map Viewer Check* leaves "on a copy of the demo map" to its child; stamped.
- P13, P14 fixed: Node.js named; *Test Setup* separates the Playwright package from its Chromium; both stamped.
- P15 fixed: *Agent Rules* children reordered (Selection, Layout, Phrasing, Testing); *Distribution* drops what *Shipped Assets* says; *Shipped Assets* bullet spacing; *Distribution* stamped. P group done.
- C1 fixed: *Sync Rule* allows a `(TODO)` entry to name, not describe, a node to come; *Bootstrapping* sketches only what exists; the agent rule follows; *Bootstrapping* re-stamped, *Sync Rule* stamped for the first time.
- C2 fixed: *Gates and Permissions* lists the write exceptions as bullets, adding writes the method directs (stamp, Tidy fix, Archiving step); git bullet tightened; 866 → 848, overrun accepted; agent rule follows; stamped.
- C3 fixed: *Plan* excludes a change being planned from "parked"; *Pause Keyword* *Detail* no longer narrows park to Intent-only; both stamped.
- C4 fixed: *Versioning* introduces **release** and **hand-back**, and says the user agrees the bump (801); stamped. Agent to put the bump to the user at plan approval from now on.
- C5 fixed: *Signer* resolves the handle for a review too; *Node Sizing* counts Tidy as a review and drops the unknown-signer case; both stamped.
- C6 fixed: *Caps* and its rule drop the changelog exclusion from Conclude; stamped.
- Resumed 2026-12-02. C7 fixed: *Engagement Rule* says a correction staling the signer's stamp re-stamps it and is reported; "surfaced for approval" for clarity; two trims (749 → 814, overrun accepted); agent rule follows; stamped. Others' stamps go stale by *Drift*, left implicit. Still to do: C8–C15 and C-minor, then M1–M15 and M-minor; then Conclude. Release pending: 3.13.0-dev.1 to 3.15.0-dev.2, plus 3.15.1-dev.
- C8 fixed: *Node Sizing* names what the count includes (prose, callouts, *Detail*) and excludes (heading, scaffolding block, code blocks added); *Caps* inherits unchanged; agent rule follows (727 → 780); stamped.
- C9 fixed: *Maintenance* says only Map Review and Backlog Review are offered as a yes-or-no, Sign-off runs on request, and each works through its own list (346 → 408); stamped.
- C10 fixed: *Intent* trim follows the whole preparation, for Formal the Change Specification and any Implementation Plan (681 → 730); agent rule follows; stamped.
- C11 fixed: *Formal Build* promotes nodes one at a time, each reported but not re-approved; a drifted node is re-agreed first (643 → 740); stamped.
- C12 fixed: *Edit Governance* bullet reads "when the map is reviewed", leaving *due* to Sign-off's sense; stamped.
- C13.1 fixed: plan gate owned by *Gates and Permissions*; *Change Lifecycle* links to it, *Build Lock* states approval only as the lock's trigger; both stamped.
- C13.2 fixed: *Map Viewer* says it accepts connections from its own machine only, leaving 127.0.0.1 to *Map Viewer Access* (735 → 755); stamped.
- C13.3 (stamp writer stated in *Fingerprint Helper* and *Sign-off*) folded into M2.
- C14.1 fixed: *Approval* says with nobody to answer the agent waits; Edit Order rule cites it; stamped.
- C14.2 fixed: Edit Order rule cites *Sign-off* for reporting the stamp; no map edit. Note for M2: re-point if the fact moves.
- C14.3 fixed: *Installation* names `method/` in the NDD repository as the source; two trims (818 → 809, overrun accepted); stamped.
- C14.4 fixed: Orientation's version line cites *Installation* only.
- C14.5 fixed: *Approval* says delivering a draft never approves it; stamped. C14 done.
- C-minor 1 fixed: *Build Lock* "changed project files" for "changed code"; stamped.
- C-minor 2 fixed: *Change-Management* names `changes/process-feedback.md`; stamped.
- C-minor 3 fixed: *Lifecycle Flow Reads* reads *Discussion Conclude* when a discussion is to close; agent rule follows; stamped. C group done.
- M1 fixed: *Node Sizing* and *Writing Style* (with children) moved under *Node*, after *Node Sections*; navigation, tree overview and file order updated; no prose changed, stamps stay current.
- M2.1 fixed: *Sign-off* drops what *Sign-off Stamp* and *Stamp States* own, keeps who writes a stamp (825 → 697); structure left as is, each node beside its concept; stamped.
- M2.2 fixed: *Fingerprint Helper* drops who writes stamps, owned by *Sign-off* (settles C13.3); stamped. The Edit Order rule's *Sign-off* citation (C14.2) stands.
- M4 fixed: *Installation* second paragraph defers to *Map Files* (809 → 714); Orientation rule cites *Map Files*; stamped.
- M5 fixed: *Intent* points to *Context* for the why rather than listing it (730 → 671); *Plan*'s gloss left; stamped.
- M6.1 fixed: *Map Review* drops the yes-or-no form, owned by *Maintenance* (786 → 758); stamped.
- M6.2 fixed: *Backlog Review* drops the yes-or-no form (670 → 642); stamped. Aside: offering it only past a handful of items parked as 120 Backlog review threshold.
- M7.1 fixed: *Process Keyword* drops the one-line confirm, owned by *Keywords*; stamped.
- M7.2 fixed: *Aside Keyword* drops the one-line confirm; an overlapping change's *Unresolved* now gains a pointer to the aside, closing the gap where nothing told it (640 → 669); stamped.
- M8 fixed: *Formal* leaves what the Change Specification holds to that node; stamped.
- M9 fixed: *Emergent* drops the sentence restating its first paragraph; stamped.
- M10 fixed: *Enjoyment* drops the restating clause and the "binding constraint" line *Principles* owns; stamped for the first time.
- M11 fixed (correction): two blank lines before *Fingerprint* and *Tooling*; no stamp staled.
- M12.1 fixed: *Node* unbolds "one", links scaffolding block to *Node Identity*; stamped.
- M12.2 fixed: *Orient Then Focus* unbolds its opening line; stamped.
- M12.3 fixed: *NDD* bullets unbold their links; stamped.
- M12 redirected: user chose to permit bold for emphasis. *Formatting* allows it sparingly, terms still bold on first use; *Node* agent rule follows; stamped. M12.1–3 (already applied) to be put back or kept, per user; M12.4 dropped; M12.5 stands as a term fix.
- M12 restore: **one** in *Node* and the bold opening of *Orient Then Focus* put back as emphasis; *NDD* bullets left plain; both re-stamped.
- M12.5 fixed: *Node Identity* bolds **scaffolding block** at its first prose use, not in *Detail*; stamped. M12 done.
- M13 fixed: *Engagement Rule* list hangs off a whole lead sentence, blank line before it, steps as items (814 → 829, overrun flagged); stamped.
- M14 fixed: *Consistency* ambiguity bullet carries the link and the interpretation; *Detail* dropped; stamped.
- M15 fixed: *Caps* moved under *Change-Management*, after *Versioning*; navigation, tree overview and file order updated; no stamp staled. *Requirement Voice* left under *Plan*: Bounds and Focus are plan parts. M group done bar M-minor.
- M-minor 1a fixed: *Edit Governance* links the write gate inline, *See also* dropped; stamped.
- M-minor 1b fixed: *Sign-off Stamp* links both targets inline, *See also* dropped; stamped.
- M-minor 2 fixed: *Bounds* drops the first "brief"; stamped.
- M-minor 3 fixed: *Discussion Conclude* runs in order (note, candidate review, contents, archive); approval stated once; stamped.
- M-minor 4 fixed: *Formal* flourish replaced by its reason; stamped. M-minor done (Map Viewer Access item settled by C13.2). All findings worked; Conclude next.
- Open item resolved: *Engagement Rule* trimmed (829 → 787); stamped.
- Archiving: version bumped to minor, 3.16.0-dev, by user agreement; changelog entry added. User intends to drop this entry when the dev headings are folded at release.
- Archiving Tidy: structure clean; *Formatting* (817) and *NDD* (803) over, trims declined, overruns accepted.

## Conclude

Two findings changed the method beyond a fix: bold is now allowed, sparingly, for emphasis (M12), and an aside overlapping a change leaves a pointer in that change's *Unresolved* (M7). *Node Sizing* and *Writing Style* moved under *Node*, and *Caps* under *Change-Management*. Rejected: R6, R7, M2's restructure, M15's *Requirement Voice* move. Overruns accepted: *Fingerprint Check*, *Installer*, *Gates and Permissions*, *Versioning*. Parked 120 Backlog review threshold.
