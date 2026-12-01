# Callout form

**Change Style:** Trivial

## Intent

Callouts render: *Callouts* says the `> [!IMPORTANT]` marker stands alone on its line with the text on the next quoted line, and the method map's one callout follows that form.

## Context

Agents were writing the callout text on the marker's line, which neither GitHub nor the map viewer renders as a callout.

## Log

- 2026-12-01: plan approved; Build Lock taken. Claims 3.14.1-dev (patch).
- Callouts: Detail now shows the two-line form by example; stamped c998c34d.
- Navigation Links: its callout put in the two-line form; stamped 75f42109.

## Conclude

Completed. The test fixtures keep their one-line callouts, since they test fingerprinting rather than rendering.
