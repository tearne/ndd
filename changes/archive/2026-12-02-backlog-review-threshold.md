# Backlog review threshold

**Change Style:** Vibe

## Intent

Offer a Backlog Review at the Startup Scan only when more than a handful of changes and discussions are open, so a short backlog isn't put to the user every session.

## Bounds

The offer needs more than four open changes and discussions, as well as no work in progress; the review still runs on request. Backlog Review, the Startup Scan report and Maintenance agree.

## Context

Raised 2026-12-02 during 010, at M6, which had just trimmed *Backlog Review*'s opening to "offered at the Startup Scan".

## Log

- 2026-12-02: plan approved; Build Lock taken. Claims 3.17.0-dev (minor).
- *Backlog Review* owns the offer's condition: no work in progress and more than four open items, else on request (642 → 752); stamped.
- *Startup Scan* report defers the offer's condition to *Backlog Review* (689 → 678); stamped.
- *Maintenance*: any review runs on request; table's Backlog Review moment names the threshold; stamped. All Bounds items built.
- Archiving: changelog entry 3.17.0-dev added; Tidy clean, nothing new over the bound.

## Conclude

*Maintenance*'s prose now says any review runs on request, not just Sign-off, since Backlog Review does below its threshold.
