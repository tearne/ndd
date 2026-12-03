# Viewer port conflict

**Change Style:** Vibe

## Intent

When the map viewer starts and its port is already in use, it should find the process holding the port, name it, and give the user the command to stop it, rather than stopping it itself. Each command it runs to find the process should be echoed as [POS](../../method/standards/POS.md) directs.

## Bounds

Suggest a plain kill, never kill -9. If no holder can be found, say the port is taken and exit; either way, no traceback.

## Log

- 2026-12-03: Plan approved; Build Lock taken.
- 2026-12-03: `map_viewer.py` catches EADDRINUSE at bind, finds the listener by `lsof`, else `ss`, through a POS `run()`/`echo_command()` (the viewer had neither), prints name, pid and `kill <pid>`, exits 1. Other bind errors still raise.
- 2026-12-03: Test `taken_port_named` added to `map_viewer_test.py`; suite passes (`ss` path exercised here; `lsof` path untested, no `lsof` on this machine).
- 2026-12-03: Surprise: an ad-hoc run holding a port with `http.server` and `kill` was refused by the session's permission classifier; checked through the test instead.
- 2026-12-03: Claims 3.18.0-dev (minor, user agreed; should have been at Build start). Viewer `VERSION` 0.12.0 → 0.13.0.
- 2026-12-03: Beyond the plan, at the user's direction: each holder's user, uptime and command line by `ps`, and working directory by `/proc` (else `lsof`), each echoed; test extended; suite passes.
- 2026-12-03: Working directory line labelled `working directory:` (was `in`), after the user missed it in a real run.
- 2026-12-03: *Taken Port* node added under *Map Viewer* (306 characters, kept out of *Map Viewer* at 787), with tree and navigation links; approved and stamped fe5e71df. *Map Viewer*'s stamp unaffected (890d7283). Nothing open.
- 2026-12-03: Reopened during Archiving, user approved: `lsof`-first was arbitrary, so `ss` is now tried first (Linux default), `lsof` where it is missing (macOS). Before the swap, with `lsof` installed, the user's run and the suite verified the `lsof` holder lookup on Linux. *Taken Port* gains a *Detail* listing the commands for manual use (365 characters); re-stamped b7a144e4. Suite passes.

## Conclude

Built to 3.18.0-dev. Beyond the plan, at the user's direction: each holder's user, uptime, command line and working directory are shown, each lookup echoed. The version was claimed late, not at Build start. Touched `map.md`: new *Taken Port* node under *Map Viewer*. The macOS (`lsof`) path is untested here.
