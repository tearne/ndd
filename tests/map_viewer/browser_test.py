#!/usr/bin/env -S uv run --script --
# /// script
# requires-python = "==3.12.*"
# dependencies = ["playwright==1.65.0"]  # matches the Chromium build installed (1254)
# ///

# Drives the viewer's page script in headless Chromium, on the demo map that
# map_viewer_test.py serves: the tree keeping its folds across moves, the fold button, the
# tabs and their groups, each scrolling on its own, each tab's history, and the Diffs view's times
# and keys, and, on a copy, the Sign off
# button, due nodes, requesting on one node and on several picked in the tree, and the light shown while the repository has uncommitted
# changes. Optional, since it needs Playwright and its
# Chromium: with the browser missing it says so and passes, and map_viewer_test.py, which
# needs neither, still checks the pages themselves.
#
# Setting up, once per machine:
#   1. Install uv (https://docs.astral.sh/uv/). It installs Playwright itself on the first
#      run, at the version pinned above.
#   2. Download the Chromium that version drives, into ~/.cache/ms-playwright:
#        uv run --with playwright==1.65.0 playwright install chromium
#   3. On a Linux machine that has never run Chromium, add the system libraries it needs
#      (uses sudo):
#        uv run --with playwright==1.65.0 playwright install-deps chromium
# Then run ./browser_test.py from this directory. On moving the pin to a newer Playwright,
# repeat step 2 with the new version, as each drives its own Chromium build.

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    from playwright.sync_api import Error, sync_playwright
    suite = load_suite()
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as playwright:
        demo = Path(scratch) / "demo"
        suite.build_demo(demo)
        base = suite.serve(demo)
        # Sign-offs write to the map, so they are tried on a copy served on its own.
        global COPY, SIGNING
        COPY = Path(scratch) / "copy"
        shutil.copytree(demo, COPY)
        SIGNING = suite.serve(COPY)
        try:
            browser = playwright.chromium.launch()
        except Error as error:
            print("skip browser checks: no Chromium for this Playwright; "
                  "install it with: uv run --with playwright==1.65.0 playwright install chromium")
            return
        failures = 0
        for check in [folds_survive_moves, tree_never_redrawn, approval_diff_swapped, fold_button,
                      tabs_open, groups_split, diffs_keys, tab_history, tree_resized, signoff_button, due_nodes,
                      request_signoff, bulk_request, withdraw_requests, uncommitted_light, dark_mode, maths_typeset]:
            page = browser.new_page()
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            try:
                failures += check(page, base, suite)
            except Error as error:  # a step that never happened, such as a pane that never filled
                failures += suite.expect(check.__name__, False, " ".join(error.message.split()))
            failures += suite.expect(check.__name__, not errors, f"no script errors, saw {errors}")
            page.close()
        browser.close()
    if failures:
        print(f"{failures} check(s) failed")
        sys.exit(1)
    print("OK")


# map_viewer_test.py, for its demo, server and helpers.
def load_suite():
    spec = importlib.util.spec_from_file_location("map_viewer_test", HERE / "map_viewer_test.py")
    suite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(suite)
    return suite


# --- Checks, each returning its number of failures ---

# A fold made in the tree survives following a tree link, a body link and browser back, with
# no page load; only the destination's branches open.
def folds_survive_moves(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Demo"))
    mark_page(page)
    fold(page, "Approval States")
    fold(page, "Changes")
    tree_link(page, "Branch Leaf").click()
    wait_for_title(page, "Branch Leaf")
    failures = suite.expect("tree link", is_folded(page, "Approval States"), "a folded branch stays folded")
    tree_link(page, "Rendering").click()
    wait_for_title(page, "Rendering")
    page.locator("main a:text-is('Current')").click()
    wait_for_title(page, "Current")
    failures += suite.expect("body link", is_open(page, "Approval States"), "the destination's branch opens")
    failures += suite.expect("body link", is_folded(page, "Changes"), "other folds kept")
    page.go_back()
    wait_for_title(page, "Rendering")
    failures += suite.expect("browser back", is_folded(page, "Changes"), "folds kept going back")
    page.go_forward()
    wait_for_title(page, "Current")
    return failures + suite.expect("moves", same_page(page), "no page was loaded whole")


# Every linked map is in the tree from the start, so moving into one and back never redraws it.
def tree_never_redrawn(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Demo"))
    page.evaluate("document.querySelector('aside').dataset.drawn = 'first'")
    page.locator("main a", has_text="further map").click()
    wait_for_title(page, "Linked Map")
    tree_link(page, "Demo").click()
    wait_for_title(page, "Demo")
    return suite.expect("linked map", page.evaluate("document.querySelector('aside').dataset.drawn") == "first",
                        "the tree is the one first drawn")


# A stale stamp's fingerprint link swaps in the approval diff, with no page load.
def approval_diff_swapped(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Stale"))
    mark_page(page)
    page.locator("main .stale-row a").first.click()
    page.wait_for_selector("main .diff-head")
    return suite.expect("approval diff", same_page(page), "the diff swapped in, no page load")


# A branch's button folds everything below while any of it is open, and opens it all only once
# all is folded; its label says which it would do.
def fold_button(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Demo"))
    button = branch(page, "Linked Map").locator(":scope > summary .below button")
    below = branch(page, "Linked Map").locator("details")
    failures = suite.expect("fold button", button.text_content() == "−", "− while anything is open")
    below.first.evaluate("d => d.open = false")
    button.click(force=True)
    failures += suite.expect("fold button", below.evaluate_all("ds => ds.every(d => !d.open)"),
                             "with one part folded, folds all below")
    failures += suite.expect("fold button", button.text_content() == "+", "+ once all is folded")
    button.click(force=True)
    return failures + suite.expect("fold button", below.evaluate_all("ds => ds.every(d => d.open)"),
                                   "with all folded, opens all below")


# A body link opens in its own tab, and with Ctrl in a new tab beside it; a tree link opens in
# the focused tab. The layout is kept in the browser tab, so a reload keeps it; × closes a tab.
def tabs_open(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Rendering"))
    page.locator("main a", has_text="Current").first.click(modifiers=["Control"])
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Current')")
    failures = suite.expect("tabs", tab_labels(page) == ["Rendering", "Current"], f"a new tab beside, saw {tab_labels(page)}")
    page.locator("main .tab", has_text="Rendering").click()
    failures += suite.expect("tabs", shown(page) == "Rendering", "a tab clicked shows its view")
    tree_link(page, "Stale").click()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Stale')")
    failures += suite.expect("tabs", tab_labels(page) == ["Stale", "Current"], "a tree link loads in the focused tab")
    page.reload()
    page.wait_for_selector("main .view:not([hidden]) h1")
    failures += suite.expect("reload", (tab_labels(page), shown(page)) == (["Stale", "Current"], "Stale"),
                             f"the tabs kept, saw {tab_labels(page)}")
    page.locator("main .tab", has_text="Current").locator(".tab-close").click(force=True)
    failures += suite.expect("close", tab_labels(page) == ["Stale"], "× closes the tab")
    page.locator("main .tab-new").click()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Stale')")
    failures += suite.expect("new tab", tab_labels(page) == ["Stale", "Stale"], "+ opens a tab showing the active view")
    failures += suite.expect("tab strip", page.evaluate("(s => s.scrollWidth <= s.clientWidth && s.scrollHeight <= s.clientHeight)"
                                                        "(document.querySelector('main .tabs'))"),
                             "no scrolling while the tabs fit")
    return failures + suite.expect("close", "side=" not in page.url and "Stale" in page.url, "the URL names the focused tab")


# A tab dragged to a view's right edge splits off a new group; each group scrolls on its own,
# the focused one takes tree links, and the header's ⛶ fills the window with it until Esc, and its
# Diffs opens the sent diffs in a tab there.
def groups_split(page, base, suite) -> int:
    page.set_viewport_size({"width": 1400, "height": 300})
    page.goto(base + suite.node_path("map.md", "Rendering"))
    page.locator("main a", has_text="Current").first.click(modifiers=["Control"])
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Current')")
    body = page.locator("main .group-body")
    box = body.bounding_box()
    page.locator("main .tab", has_text="Current").drag_to(body, target_position={"x": box["width"] - 20, "y": box["height"] / 2})
    page.wait_for_selector("main section.group:nth-of-type(2)")
    failures = suite.expect("split", (shown(page, 1), shown(page, 2)) == ("Rendering", "Current"),
                            "the dragged tab in a new group on the right")
    left, right = "main section.group:nth-of-type(1) .view", "main section.group:nth-of-type(2) .view"
    page.evaluate(f"document.querySelector('{left}').scrollTop = 200")
    failures += suite.expect("own scroll", page.evaluate(f"document.querySelector('{left}').scrollTop") > 0,
                             "the left group scrolls in its own box")
    failures += suite.expect("own scroll", page.evaluate(f"[window.scrollY, document.querySelector('{right}').scrollTop]") == [0, 0],
                             "neither the window nor the other group moved")
    tree_link(page, "Edited").click()
    page.wait_for_selector("main section.group:nth-of-type(2) .view:not([hidden]) h1:has-text('Edited')")
    failures += suite.expect("split", shown(page, 1) == "Rendering", "a tree link loads in the focused group")
    page.reload()
    page.wait_for_selector("main section.group:nth-of-type(2) .view:not([hidden]) h1")
    failures += suite.expect("reload", (shown(page, 1), shown(page, 2)) == ("Rendering", "Edited"), "both groups kept")
    page.locator("main section.group:nth-of-type(2) .tab").first.click()
    page.locator("header button.full").click()
    failures += suite.expect("fullscreen", page.locator("aside").is_hidden()
                             and page.locator("main section.group:nth-of-type(1)").is_hidden(), "only the focused group shown")
    page.keyboard.press("Escape")
    failures += suite.expect("fullscreen", page.locator("main section.group:nth-of-type(1)").is_visible(), "Esc restores")
    page.locator("main section.group:nth-of-type(1) .tab").first.click()
    page.locator("header button.diffs").click()
    page.wait_for_selector("main section.group:nth-of-type(1) .view:not([hidden]) h1:has-text('Diffs')")
    return failures + suite.expect("diffs", tab_labels(page, 1) == ["Rendering", "Diffs"], "Diffs opens a tab in the focused group")


# A sent diff shows when it arrived; in a focused Diffs tab, the terminal view's keys work:
# n and p move to the newer and older diff, o and d switch its baseline.
def diffs_keys(page, base, suite) -> int:
    import json, re, urllib.request
    def send(msg):
        req = urllib.request.Request(base + "/diffs/send", data=json.dumps(msg).encode(),
                                     headers={"Content-Type": "application/json", "X-NDD-Send": "1"})
        urllib.request.urlopen(req, timeout=5).read()
    send({"title": "Older", "old": "a", "new": "b"})
    send({"title": "Keys", "old": "one\ntwo", "new": "one\n2"})
    send({"title": "Keys", "new": "one\n2\nthree"})
    page.goto(base + "/diffs")
    view = "main .view:not([hidden])"
    page.wait_for_selector(f"{view} h1:has-text('Keys')")
    failures = suite.expect("arrival time", re.search(r"draft 2 of 2 · \d\d:\d\d$", page.locator(f"{view} .draft").inner_text()) is not None,
                            f"the shown draft's time beside it, saw {page.locator(f'{view} .draft').inner_text()!r}")
    page.locator(view).click(position={"x": 5, "y": 5})
    page.keyboard.press("d")
    page.wait_for_selector(f"{view} .baseline.on:has-text('previous')")
    failures += suite.expect("d", page.locator(f"{view} .sent .add").count() == 1, "d compares with the previous draft")
    page.keyboard.press("o")
    page.wait_for_selector(f"{view} .baseline.on:has-text('original')")
    page.keyboard.press("p")
    page.wait_for_selector(f"{view} h1:has-text('Older')")
    page.keyboard.press("p")
    page.wait_for_timeout(200)
    failures += suite.expect("p", page.locator(f"{view} h1").inner_text() == "Older", "p stops at the oldest")
    page.keyboard.press("n")
    page.wait_for_selector(f"{view} h1:has-text('Keys')")
    return failures + suite.expect("n", page.locator(f"{view} select.diff-pick").input_value() != "", "n holds the diff it moves to")


# Each tab steps through its own history with the header's ◀ ▶, which follow the focused tab, disabled at either end, and a
# tab's step is a browser step too.
def tab_history(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Rendering"))
    page.locator("main a", has_text="Current").first.click()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Current')")
    tree_link(page, "Branch Leaf").click()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Branch Leaf')")
    back, forward = page.locator("header button.back"), page.locator("header button.forward")
    failures = suite.expect("tab steps", forward.is_disabled(), "▶ disabled at the newest")
    back.click()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Current')")
    back.click()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Rendering')")
    failures += suite.expect("tab steps", back.is_disabled(), "◀ disabled at the first")
    page.locator("main a", has_text="Current").first.click(modifiers=["Control"])
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Current')")
    failures += suite.expect("tab steps", back.is_disabled(), "a new tab has a history of its own")
    page.locator("main .tab", has_text="Rendering").click()
    forward.click()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Current')")
    page.go_back()
    page.wait_for_selector("main .view:not([hidden]) h1:has-text('Rendering')")
    return failures + suite.expect("browser back", forward.is_enabled() and tab_labels(page) == ["Rendering", "Current"],
                                   "browser back is a tab's step, the buttons agree and the tabs stay")


# The tree's sash widens it, the width kept across a reload, and a double-click restores it.
def tree_resized(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Demo"))
    width = lambda: page.locator("aside").bounding_box()["width"]
    before, sash = width(), page.locator(".tree-sash").bounding_box()
    page.mouse.move(sash["x"] + 2, sash["y"] + 100)
    page.mouse.down()
    page.mouse.move(sash["x"] + 102, sash["y"] + 100, steps=5)
    page.mouse.up()
    failures = suite.expect("tree width", abs(width() - before - 100) < 3, f"dragged 100px wider, {before} → {width()}")
    page.reload()
    failures += suite.expect("tree width", abs(width() - before - 100) < 3, "kept across a reload")
    page.locator(".tree-sash").dblclick()
    return failures + suite.expect("tree width", width() == before, "a double-click restores it")


# The Sign off button: the drop-down lists the map's handles, a name added there can be
# removed, pressing stamps the node for the names ticked, which are ticked again on the next
# node, and an approval diff has no button.
def signoff_button(page, base, suite) -> int:
    page.goto(SIGNING + suite.node_path("map.md", "Unstamped"))
    mark_page(page)
    box = page.locator("main .signoff")
    box.locator("summary").click()
    failures = suite.expect("names", names_listed(box) == ["alice", "bob", "carol: qa"], f"the map's handles, saw {names_listed(box)}")
    failures += suite.expect("names", box.locator("button.sign").is_disabled(), "Sign off disabled with none ticked")
    box.locator(".new-name").fill("dave")
    box.locator("button.add-name").click()
    failures += suite.expect("add", names_listed(box)[-1] == "dave" and box.locator("li", has_text="dave").locator(".remove").count() == 1,
                             "an added name listed, removable")
    failures += suite.expect("add", box.locator("li", has_text="bob").locator(".remove").count() == 0, "a map handle not removable")
    box.locator("li", has_text="dave").locator(".remove").click()
    failures += suite.expect("remove", "dave" not in names_listed(box), "a removed name gone")
    failures += suite.expect("remove", box.evaluate("d => d.open"), "the drop-down stays open")
    page.locator("main h1").click()
    failures += suite.expect("click away", not box.evaluate("d => d.open"), "the drop-down closes on a click elsewhere")
    box.locator("summary").click()
    box.locator(".mode input[value='/withdraw']").check()
    page.locator("main h1").click()
    box.locator("summary").click()
    failures += suite.expect("mode", box.locator(".mode input[value='']").is_checked(), "it reopens set to sign off")
    box.locator("li", has_text="alice").locator("input").check()
    box.locator("li", has_text="bob").locator("input").check()
    box.locator("button.sign").click()
    page.wait_for_selector("main .meta td:text-is('alice')")
    failures += suite.expect("sign off", page.locator("main .meta .ok").count() == 2, "both stamps shown current")
    failures += suite.expect("sign off", same_page(page), "the node redrawn in place, no page load")
    tree_link(page, "Mixed").click()
    wait_for_title(page, "Mixed")
    box = page.locator("main .signoff")
    ticked = box.locator("ul input:checked").evaluate_all("ts => ts.map(t => t.value)")
    failures += suite.expect("ticked again", ticked == ["alice", "bob"], f"the last names ticked, saw {ticked}")
    page.locator("main .stale-row a").first.click()
    page.wait_for_selector("main .diff-head")
    return failures + suite.expect("approval diff", page.locator("main .signoff").count() == 0, "no button on an approval diff")


# Due for…: ticking alice marks her due nodes, stale or requested, and counts them; ticking bob
# too marks those due for either; the drop-down closes on a click elsewhere; a sign-off clears
# the mark in place.
def due_nodes(page, base, suite) -> int:
    page.goto(SIGNING + suite.node_path("map.md", "Stale"))
    mark_page(page)
    tick_due(page, "alice")
    failures = suite.expect("due for", marked(page) == ["Stale", "Renamed", "Edited"], f"alice's stale nodes marked, saw {marked(page)}")
    failures += suite.expect("due for", due_count(page) == "3 due", f"the count, saw {due_count(page)!r}")
    page.locator("aside .due-names li", has_text="bob").locator("input").check()
    failures += suite.expect("due for", marked(page) == ["Stale", "Mixed", "Requested", "Renamed", "Lost Approval", "Edited"],
                             f"nodes due for either marked, bob's stale and requested, saw {marked(page)}")
    page.locator("aside .due-names li", has_text="bob").locator("input").uncheck()
    page.locator("main h1").click()
    failures += suite.expect("due for", page.locator("aside .due-names").is_hidden(), "the drop-down closes on a click elsewhere")
    box = page.locator("main .signoff")
    box.locator("summary").click()
    box.locator("li", has_text="alice").locator("input").check()
    box.locator("button.sign").click()
    page.wait_for_selector("main .meta td.ok")
    failures += suite.expect("sign off", shown(page) == "Stale", "the page stays on the node signed off")
    failures += suite.expect("sign off", marked(page) == ["Renamed", "Edited"] and due_count(page) == "2 due",
                             f"Stale no longer due, saw {marked(page)}, {due_count(page)!r}")
    return failures + suite.expect("due for", same_page(page), "no page was loaded whole")


# Request sign-off writes a requested stamp for a ticked name with no stamp, so the node is due
# for them, and nothing for a name already stamped.
def request_signoff(page, base, suite) -> int:
    page.goto(SIGNING + suite.node_path("map.md", "Renamed"))
    before = (COPY / "map.md").read_text(encoding="utf-8")
    box = page.locator("main .signoff")
    box.locator("summary").click()
    box.locator("li", has_text="alice").locator("input").check()
    box.locator("li", has_text="bob").locator("input").check()
    box.locator(".mode input[value='/request']").check()
    box.locator("button.sign").click()
    page.wait_for_selector("main .meta td.requested")
    after = (COPY / "map.md").read_text(encoding="utf-8")
    added = [l for l in after.splitlines() if l not in before.splitlines()]
    removed = [l for l in before.splitlines() if l not in after.splitlines()]
    failures = suite.expect("request", added == [f"  bob: {{at: {suite.date.today().isoformat()}, hash: null}}"] and not removed,
                            f"bob's request written, alice's stale stamp untouched, saw +{added} -{removed}")
    tick_due(page, "bob")
    return failures + suite.expect("request", "Renamed" in marked(page), f"the node due for bob, saw {marked(page)}")


# Request… gives each node in the tree a box: picking a branch picks it alone, or with Select
# children ticked what is below it too, without folding it. The bar above the tree sends
# one request for every node picked, across files, from a name added there; then the picks
# clear, the bar closes, and the Due for bar opens on that name, marking the nodes; closing it
# again from its button clears the marks.
def bulk_request(page, base, suite) -> int:
    page.goto(SIGNING + suite.node_path("map.md", "Demo"))
    mark_page(page)
    today = suite.date.today().isoformat()
    files = ["map.md", "branch.map.md", "linked.map.md"]
    before = {f: (COPY / f).read_text(encoding="utf-8") for f in files}
    failures = suite.expect("bulk request", page.locator("aside .pick").first.is_hidden(), "no boxes until Request… is pressed")
    page.locator("aside .request-open").click()
    pick = lambda name: page.locator(f"aside a:text-is('{name}')").locator("xpath=following-sibling::input[1]")
    failures += suite.expect("bulk request", page.locator("aside a:text-is('Contents')").count() == 0
                             or pick("Contents").count() == 0, "Contents has no box")
    pick("Changes").check()
    failures += suite.expect("bulk request", not pick("Edited").is_checked(), "picking Changes alone leaves Edited")
    page.locator("aside .pick-children").check()
    pick("Branch").check()
    failures += suite.expect("bulk request", pick("Branch Leaf").is_checked(), "picking Branch picks Branch Leaf")
    failures += suite.expect("bulk request", pick("Branch Leaf").is_visible(), "the branch left open")
    pick("Linked Leaf").check()
    panel = page.locator("aside .request-panel")
    send = panel.locator(".request-send")
    failures += suite.expect("bulk request", send.is_disabled(), "Request disabled with no name ticked")
    panel.locator(".request-names summary").click()
    panel.locator(".new-name").fill("hana")
    panel.locator(".add-name").click()
    failures += suite.expect("bulk request", panel.locator(".request-names .ticked").text_content() == "hana",
                             f"the names ticked shown on the drop-down, saw {panel.locator('.request-names summary').text_content()!r}")
    send.click()
    panel.wait_for(state="hidden")
    after = {f: (COPY / f).read_text(encoding="utf-8") for f in files}
    added = {f: [l for l in after[f].splitlines() if l not in before[f].splitlines()] for f in files}
    hana = f"  hana: {{at: {today}, hash: null}}"
    failures += suite.expect("bulk request", added["map.md"].count(hana) == 1 and added["branch.map.md"].count(hana) == 2
                             and added["linked.map.md"].count(hana) == 1,
                             f"hana's request on Changes, Branch, Branch Leaf and Linked Leaf, saw {added}")
    failures += suite.expect("bulk request", page.locator("aside .pick:checked").count() == 0, "the picks cleared")
    page.wait_for_function("document.querySelectorAll('aside a.due').length === 4")
    failures += suite.expect("bulk request", page.locator("aside .due-panel").is_visible()
                             and page.locator("aside .due-panel .ticked").text_content() == "hana",
                             "the Due for bar opened on hana")
    failures += suite.expect("bulk request", sorted(marked(page)) == ["Branch", "Branch Leaf", "Changes", "Linked Leaf"],
                             f"the four due for hana marked, saw {marked(page)}")
    page.locator("aside .due-open").click()
    failures += suite.expect("bulk request", not marked(page), f"closing the Due for bar clears the marks, saw {marked(page)}")
    return failures + suite.expect("bulk request", same_page(page), "no page was loaded whole")


# Withdraw, in a node's Sign off drop-down, removes a ticked name's request there and keeps
# a sign-off; in the request bar, which opens set to request, Apply set to withdraw removes the
# requests bulk_request wrote, on every node picked across files, and only those lines.
def withdraw_requests(page, base, suite) -> int:
    page.goto(SIGNING + suite.node_path("map.md", "Renamed"))
    mark_page(page)
    before = (COPY / "map.md").read_text(encoding="utf-8")
    box = page.locator("main .signoff")
    box.locator("summary").click()
    for tick in box.locator("ul input").all():
        tick.uncheck()
    box.locator("li", has_text="bob").locator("input").check()
    box.locator("li", has_text="alice").locator("input").check()
    box.locator(".mode input[value='/withdraw']").check()
    box.locator("button.sign").click()
    page.wait_for_function("!document.querySelector('main .meta td.requested')")
    after = (COPY / "map.md").read_text(encoding="utf-8")
    removed = [l for l in before.splitlines() if l not in after.splitlines()]
    failures = suite.expect("withdraw", len(removed) == 1 and removed[0].startswith("  bob:") and "hash: null" in removed[0]
                            and len(after.splitlines()) == len(before.splitlines()) - 1,
                            f"bob's request removed, alice's stale stamp kept, saw -{removed}")
    files = ["map.md", "branch.map.md", "linked.map.md"]
    before = {f: (COPY / f).read_text(encoding="utf-8") for f in files}
    page.locator("aside .request-open").click()
    pick = lambda name: page.locator(f"aside a:text-is('{name}')").locator("xpath=following-sibling::input[1]")
    page.locator("aside .pick-children").check()
    for name in ["Changes", "Branch", "Linked Leaf"]:
        pick(name).check()
    panel = page.locator("aside .request-panel")
    mode = panel.locator("input[name=request-mode][value='/request']")
    failures += suite.expect("bulk withdraw", mode.is_checked(), "the bar opens set to request")
    panel.locator("input[name=request-mode][value='/withdraw']").check()
    panel.locator(".request-names summary").click()
    for tick in panel.locator(".request-names ul input").all():
        tick.uncheck()
    panel.locator(".request-names li", has_text="hana").locator("input").check()
    panel.locator(".request-send").click()
    panel.wait_for(state="hidden")
    after = {f: (COPY / f).read_text(encoding="utf-8") for f in files}
    removed = {f: [l for l in before[f].splitlines() if l not in after[f].splitlines()] for f in files}
    failures += suite.expect("bulk withdraw", all("hana" not in after[f] for f in files)
                             and sum(len(r) for r in removed.values()) == 4
                             and sum(len(before[f].splitlines()) - len(after[f].splitlines()) for f in files) == 4,
                             f"hana's four requests removed and nothing else, saw {removed}")
    return failures + suite.expect("withdraw", same_page(page), "no page was loaded whole")


# The red light shows, with its tooltip, while the repository has uncommitted changes, and is
# gone once they are committed.
def uncommitted_light(page, base, suite) -> int:
    page.goto(SIGNING + suite.node_path("map.md", "Demo"))
    light = page.locator("header #uncommitted")
    failures = suite.expect("light", light.is_visible() and "uncommitted" in light.get_attribute("title"),
                            "shown with its tooltip while there are uncommitted changes")
    subprocess.run("git add -A && git -c user.name=demo -c user.email=demo@example.com commit -qm signed",
                   shell=True, cwd=COPY, check=True)
    page.reload()
    return failures + suite.expect("light", page.locator("#uncommitted").is_hidden(), "gone once committed")


# Dark mode starts from the browser's setting, then the button switches it, the choice kept
# across moves and reloads and over the browser's setting.
def dark_mode(page, base, suite) -> int:
    page.emulate_media(color_scheme="dark")
    page.goto(base + suite.node_path("map.md", "Demo"))
    failures = suite.expect("dark mode", is_dark(page), "on at first in a browser set to dark")
    button, header = page.locator(".theme-toggle").bounding_box(), page.locator("header").bounding_box()
    failures += suite.expect("dark mode", button["x"] + button["width"] > header["width"] - 30
                             and button["y"] + button["height"] <= header["y"] + header["height"], "its button at the header's right end")
    page.emulate_media(color_scheme="light")
    page.reload()
    failures += suite.expect("dark mode", not is_dark(page), "off at first in a browser set to light")
    background = page.evaluate("getComputedStyle(document.body).backgroundColor")
    page.click(".theme-toggle")
    failures += suite.expect("dark mode", is_dark(page) and page.evaluate("getComputedStyle(document.body).backgroundColor") != background,
                             "switched on by the button, the page darkening")
    tree_link(page, "Rendering").click()
    wait_for_title(page, "Rendering")
    failures += suite.expect("dark mode", is_dark(page), "kept on following a link")
    page.reload()
    failures += suite.expect("dark mode", is_dark(page), "kept on over the browser's light setting after a reload")
    page.click(".theme-toggle")
    page.emulate_media(color_scheme="dark")
    page.reload()
    return failures + suite.expect("dark mode", not is_dark(page), "kept off over the browser's dark setting")


# Maths is typeset by the KaTeX the viewer serves, after a move as on first load.
def maths_typeset(page, base, suite) -> int:
    page.goto(base + suite.node_path("map.md", "Demo"))
    tree_link(page, "Rendering").click()
    wait_for_title(page, "Rendering")
    page.wait_for_selector(".math.typeset .katex")
    typeset = page.locator(".math.typeset").count()
    return suite.expect("maths", typeset == page.locator(".math").count() == 3, f"all 3 typeset, got {typeset}")


def is_dark(page) -> bool:
    return page.evaluate("document.documentElement.classList.contains('dark')")


# --- Helpers ---

def names_listed(box) -> list[str]:
    return box.locator("ul input").evaluate_all("ts => ts.map(t => t.value)")


def tick_due(page, name: str) -> None:
    if page.locator("aside .due-panel").is_hidden():
        page.locator("aside .due-open").click()
    if page.locator("aside .due-names").is_hidden():
        page.locator("aside .due-panel summary").click()
    page.locator("aside .due-names li", has_text=name).locator("input").check()


def marked(page) -> list[str]:
    return page.locator("aside a.due").evaluate_all("as => as.map(a => a.textContent)")


def due_count(page) -> str:
    return page.locator("aside .due-count").text_content()


def mark_page(page) -> None:
    page.evaluate("window.loadedOnce = true")


def same_page(page) -> bool:
    return page.evaluate("window.loadedOnce === true")


def tree_link(page, name: str):
    return page.locator(f"aside a:text-is('{name}')").first


def branch(page, name: str):
    return page.locator("aside details", has=page.locator(f":scope > summary a:text-is('{name}')")).first


def fold(page, name: str) -> None:
    branch(page, name).evaluate("d => d.open = false")


def is_folded(page, name: str) -> bool:
    return not branch(page, name).evaluate("d => d.open")


def is_open(page, name: str) -> bool:
    return branch(page, name).evaluate("d => d.open")


# The heading of the view shown in group g, counted from 1.
def shown(page, g: int = 1) -> str:
    return page.locator(f"main section.group:nth-of-type({g}) .view:not([hidden]) h1").first.text_content()


def tab_labels(page, g: int = 1) -> list[str]:
    return page.locator(f"main section.group:nth-of-type({g}) .tab .label").all_text_contents()


def wait_for_title(page, name: str) -> None:
    page.wait_for_selector(f"main .view:not([hidden]) h1:text-is('{name}')")


if __name__ == "__main__":
    if not os.environ.get("VIRTUAL_ENV"):
        print("No virtual environment detected. Run this script via './browser_test.py' (requires uv), or activate a virtual environment first.", file=sys.stderr)
        sys.exit(100)
    main()
