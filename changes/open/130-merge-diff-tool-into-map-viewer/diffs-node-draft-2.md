# Diffs

[↑ Approval](#approval)

```yaml
id: d7f
signers:
  tearne: {at: 2026-10-26, hash: da360f8c}
```

The agent shows every edit it puts up for approval as a diff, so the user sees what changed alongside the new state. This holds for any file, not only the map. Something wholly new is shown whole, and a whole rewrite may be.

With the [viewer](#viewer) running, the diff goes there, one per ask, and chat carries only what it cannot show: the context, anything subtle, and the ask. Otherwise the diff goes in chat.

**Detail**

The agent sends with `ndd_view.py send`, as its `--help` describes; a send exiting 3 means the viewer isn't running.

In chat, the diff sits in a `diff`-fenced block whose fence has more backticks than any fence inside it, so a quoted yaml block or code fence cannot close it early and strip its colouring. When a long line changes by only a word or two, the changed words are listed beneath the diff, since a line-level diff otherwise reads as a repeat.
