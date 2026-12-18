// Tabs. Each view (a node, a sign-off diff, the sent diffs) opens as a tab, and tabs sit in
// groups side by side, as in an editor. A tab is dragged to reorder it, onto another group's
// tabs to move it there, or onto a group's left or right edge to split off a new group; a tree
// link can be dragged in the same way. Each tab keeps its own history. The layout is kept in
// this browser tab, so a reload restores it; the URL names the focused tab's view, so it can
// be shared or bookmarked, and the browser's back and forward step whichever tab moved.

const LAYOUT = "tab-layout", VIEW_PATHS = ["/node", "/approval", "/diffs"];

// layout: {groups: [{tabs: [id], active: id, size}], focus: group index, full: group index or
// null, tabs: {id: {stack: [url], at, title, stale}}, next: id}. The view elements are kept by
// tab id while the tab is open, so a tab switched away from keeps its place.
let layout = null;
const views = new Map();

function urlAt(id) { const t = layout.tabs[id]; return t.stack[t.at]; }
function groupOf(id) { return layout.groups.findIndex(g => g.tabs.includes(id)); }
function focused() { return layout.groups[layout.focus]?.active; }
function save() { sessionStorage.setItem(LAYOUT, JSON.stringify(layout)); }
function isView(url) { return url.origin === location.origin && VIEW_PATHS.includes(url.pathname); }

// Each history entry records where every tab stood in its own history, so stepping back
// restores each tab that moved and leaves the layout as it is.
function entry() {
  return {ats: Object.fromEntries(Object.entries(layout.tabs).map(([id, t]) => [id, t.at]))};
}
function addressFocused(push) {
  const id = focused(), url = id === undefined ? location.pathname + location.search : urlAt(id);
  history[push ? "pushState" : "replaceState"](entry(), "", url);
  if (id !== undefined) document.title = layout.tabs[id].title;
}

function newTab(url, title = "") {
  const id = layout.next++;
  layout.tabs[id] = {stack: [url], at: 0, title, stale: true};
  return id;
}

// The layout as it was in this browser tab, or one tab of the page as loaded. An address
// naming a view other than the focused tab's, as from a pasted link, opens in the focused tab.
function initTabs() {
  const here = location.pathname + location.search, first = document.querySelector("main > .view");
  try { layout = JSON.parse(sessionStorage.getItem(LAYOUT)); } catch { layout = null; }
  if (!layout?.groups?.length) {
    layout = {groups: [{tabs: [], active: undefined, size: 1}], focus: 0, full: null, tabs: {}, next: 1};
  }
  layout.focus = Math.min(layout.focus, layout.groups.length - 1);
  let id = focused();
  if (id === undefined) {
    id = newTab(here);
    const group = layout.groups[layout.focus];
    group.tabs.push(id);
    group.active = id;
  } else if (urlAt(id) !== here) {
    moveTo(id, here);
  }
  if (history.state?.ats) applyEntry(history.state);
  if (urlAt(id) === here) {  // the page as loaded is this tab's view, so needs no fetch
    views.set(id, first);
    layout.tabs[id].title = document.title;
    layout.tabs[id].stale = false;
  }
  for (const t of Object.values(layout.tabs)) if (!views.size || t !== layout.tabs[id]) t.stale = true;
  render();
  addressFocused(false);
}

function applyEntry(state) {
  for (const [id, at] of Object.entries(state.ats || {})) {
    const t = layout.tabs[id];
    if (t && t.at !== at) { t.at = Math.min(at, t.stack.length - 1); t.stale = true; }
  }
}

// A tab's history after it moves to url: anything forward of where it stood is dropped.
function moveTo(id, url) {
  const t = layout.tabs[id];
  t.stack = t.stack.slice(0, t.at + 1);
  t.stack.push(url);
  t.at = t.stack.length - 1;
  t.stale = true;
}

function navigate(id, url) {
  moveTo(id, url);
  setFocus(groupOf(id), false);
  render();
  addressFocused(true);
}

function step(id, by) {
  const t = layout.tabs[id];
  if (!t || t.at + by < 0 || t.at + by >= t.stack.length) return;
  t.at += by;
  t.stale = true;
  render();
  addressFocused(true);
}

// A new tab beside the group's active one, made active and the group focused.
function openTab(g, url, index) {
  const group = layout.groups[g], id = newTab(url);
  const at = index ?? (group.tabs.indexOf(group.active) + 1 || group.tabs.length);
  group.tabs.splice(at, 0, id);
  group.active = id;
  layout.focus = g;
  render();
  addressFocused(true);
  return id;
}

function activate(g, id) {
  layout.groups[g].active = id;
  layout.focus = g;
  render();
  addressFocused(false);
}

// A group left with no tabs closes, unless it is the last.
function closeTab(id) {
  const g = groupOf(id), group = layout.groups[g], i = group.tabs.indexOf(id);
  group.tabs.splice(i, 1);
  delete layout.tabs[id];
  views.delete(id);
  if (group.active === id) group.active = group.tabs[Math.min(i, group.tabs.length - 1)];
  if (!group.tabs.length && layout.groups.length > 1) removeGroup(g);
  render();
  addressFocused(false);
}

function removeGroup(g) {
  layout.groups.splice(g, 1);
  if (layout.full !== null) layout.full = null;
  if (layout.focus >= g) layout.focus = Math.max(0, layout.focus - 1);
}

// A tab moved into group g at index, or, with side "left" or "right", into a new group beside g.
function placeTab(id, g, index, side) {
  const from = groupOf(id), source = layout.groups[from];
  if (side && source.tabs.length === 1 && from === g) return;  // splitting a group's only tab off itself
  source.tabs.splice(source.tabs.indexOf(id), 1);
  if (source.active === id) source.active = source.tabs[0];
  let target;
  if (side) {
    target = {tabs: [], active: undefined, size: layout.groups[g].size};
    layout.groups.splice(side === "left" ? g : g + 1, 0, target);
  } else {
    target = layout.groups[g];
  }
  target.tabs.splice(index ?? target.tabs.length, 0, id);
  target.active = id;
  if (!source.tabs.length) layout.groups.splice(layout.groups.indexOf(source), 1);
  layout.focus = layout.groups.indexOf(target);
  layout.full = null;
  render();
  addressFocused(false);
}

// Focus marks a group's active tab as the one tree links open in; the tree marks its node.
function setFocus(g, address = true) {
  if (g < 0 || g === layout.focus) return;
  layout.focus = g;
  document.querySelectorAll("main .group").forEach((el, i) => el.classList.toggle("focused", i === g));
  markHere();
  enableSteps();
  save();
  if (address) addressFocused(false);
}

// --- Drawing ---

// The groups are redrawn whole from the layout, each tab's view element moved in rather than
// rebuilt, its scroll kept; a view whose tab now stands elsewhere, or marked stale, is fetched.
function render() {
  const main = document.querySelector("main");
  views.forEach(el => { if (el.isConnected) el.dataset.scroll = el.scrollTop; });
  const parts = [];
  layout.groups.forEach((group, g) => {
    if (g) parts.push(Object.assign(document.createElement("div"), {className: "sash", title: "Drag to resize"}));
    parts.push(drawGroup(group, g));
  });
  main.replaceChildren(...parts);
  document.documentElement.classList.toggle("full", layout.full !== null);
  views.forEach(el => { if (el.isConnected && !el.hidden) el.scrollTop = Number(el.dataset.scroll || 0); });
  save();
  enableSteps();
  badgeDiffs();
  markHere();
  return Promise.all(layout.groups.map(group => group.active).filter(id => id !== undefined && layout.tabs[id].stale).map(load));
}

function drawGroup(group, g) {
  const section = document.createElement("section");
  section.className = "group" + (g === layout.focus ? " focused" : "") + (layout.full === g ? " full" : "");
  section.dataset.group = g;
  section.style.flex = `${group.size || 1} 1 0`;
  const bar = document.createElement("div");
  bar.className = "tabbar";
  const strip = document.createElement("div");
  strip.className = "tabs";
  for (const id of group.tabs) strip.append(drawTab(id, id === group.active));
  strip.append(Object.assign(document.createElement("button"),
    {className: "tab-new", textContent: "+", title: "Open a new tab showing this one's view"}));
  bar.append(strip);
  const body = document.createElement("div");
  body.className = "group-body";
  for (const id of group.tabs) {
    let el = views.get(id);
    if (!el) {
      el = Object.assign(document.createElement("div"), {className: "view"});
      views.set(id, el);
    }
    el.dataset.tab = id;
    el.hidden = id !== group.active;
    body.append(el);
  }
  if (!group.tabs.length) body.innerHTML = '<p class="hint empty">Open a node from the tree, or drag one here.</p>';
  section.append(bar, body);
  return section;
}

function drawTab(id, active) {
  const t = layout.tabs[id], tab = document.createElement("div");
  tab.className = "tab" + (active ? " active" : "");
  tab.draggable = true;
  tab.dataset.tab = id;
  tab.title = t.title || urlAt(id);
  const label = Object.assign(document.createElement("span"), {className: "label", textContent: tabLabel(t)});
  const close = Object.assign(document.createElement("button"), {className: "tab-close", textContent: "×", title: "Close this tab"});
  tab.append(label, close);
  return tab;
}

function tabLabel(t) {
  return t.title || "…";
}

// The header's ◀ ▶ follow the focused tab's history.
function enableSteps() {
  const t = layout.tabs[focused()], tools = document.querySelector("header .tab-tools");
  if (!tools) return;
  tools.querySelector(".back").disabled = !t || t.at === 0;
  tools.querySelector(".forward").disabled = !t || t.at === t.stack.length - 1;
}

// A tab's view, fetched as the page its URL names; the tree is updated from the focused tab's.
async function load(id) {
  const url = urlAt(id), el = views.get(id);
  layout.tabs[id].stale = false;
  let response;
  try {
    response = await fetch(url);
  } catch {
    el.innerHTML = '<p class="hint">The viewer could not be reached; is it still running?</p>';
    return;
  }
  if (urlAt(id) !== url) return;  // moved on while this was fetched
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  if (!response.ok) {
    el.innerHTML = `<p class="hint">${response.status}: ${page.title || "this view could not be shown"}</p>`;
    return;
  }
  el.innerHTML = page.querySelector("main > .view")?.innerHTML ?? "";
  el.scrollTop = 0;
  layout.tabs[id].title = page.title;
  const label = document.querySelector(`main .tab[data-tab="${id}"]`);
  if (label) { label.querySelector(".label").textContent = page.title; label.title = page.title; }
  save();
  takeLight(page);
  if (id === focused()) {
    document.title = page.title;
    updateTree(page.querySelector("aside"));
  }
  fillSignoffs();
  markDue();
  typesetMaths();
  markHere();
}

// Every tab's view fetched afresh, as after a sign-off: shown ones now, the rest when shown.
function refreshAll() {
  Object.values(layout.tabs).forEach(t => t.stale = true);
  return render();
}

// The header's uncommitted light, lit as in the page last fetched.
function takeLight(page) {
  const next = page.querySelector("#uncommitted"), light = document.querySelector("header #uncommitted");
  if (light) light.hidden = !next || next.hidden;
}

// The tree marks the focused tab's node, opening the branches above it.
function markHere() {
  const aside = document.querySelector("aside");
  if (!aside || !layout) return;
  const id = focused(), href = id === undefined ? null : urlAt(id);
  aside.querySelectorAll("a.here").forEach(a => a.classList.remove("here"));
  const here = href && [...aside.querySelectorAll("a[href]")].find(a => a.getAttribute("href") === href);
  if (!here) return;
  here.classList.add("here");
  for (let d = here.parentElement.closest("details"); d; d = d.parentElement.closest("details")) {
    if (here.closest("summary")?.parentElement !== d) d.open = true;
  }
  here.scrollIntoView({block: "nearest"});
}

// --- Clicks and keys ---

// A link to a view opens in the tab holding it, or, from the tree, in the focused tab;
// with Ctrl or Cmd, or the middle button, in a new tab beside it. Shift and Alt are left to
// the browser.
function followLink(event, newTab) {
  const link = event.target.closest("a[href]");
  if (!link) return false;
  const url = new URL(link.href, location.href);
  if (!isView(url)) return false;
  event.preventDefault();
  const target = url.pathname + url.search, view = link.closest("main .view");
  const id = view ? Number(view.dataset.tab) : focused();
  if (id === undefined) openTab(layout.focus, target);
  else if (newTab) openTab(groupOf(id), target);
  else navigate(id, target);
  return true;
}

document.addEventListener("click", event => {
  if (event.defaultPrevented || event.button !== 0 || event.shiftKey || event.altKey) return;
  const tab = event.target.closest("main .tab");
  if (tab) {
    const id = Number(tab.dataset.tab);
    if (event.target.closest(".tab-close")) closeTab(id);
    else activate(groupOf(id), id);
    return;
  }
  if (event.target.closest("main .tab-new")) {
    const g = Number(event.target.closest(".group").dataset.group);
    newTabIn(g);
    return;
  }
  const button = event.target.closest("header .tab-tools button");
  if (button) {
    const g = layout.focus, id = layout.groups[g].active;
    if (button.matches(".back")) step(id, -1);
    else if (button.matches(".forward")) step(id, 1);
    else if (button.matches(".diffs")) openDiffs(g);
    else if (button.matches(".full")) { layout.full = layout.full === g ? null : g; render(); }
    return;
  }
  followLink(event, event.metaKey || event.ctrlKey);
});
document.addEventListener("auxclick", event => {
  if (event.button === 1) followLink(event, true);
});
document.addEventListener("pointerdown", event => {
  const group = event.target.closest("main .group");
  if (group) setFocus(Number(group.dataset.group));
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && layout.full !== null) { layout.full = null; render(); }
});
window.addEventListener("popstate", event => {
  applyEntry(event.state || {});
  render();
  const id = focused();
  if (id !== undefined) document.title = layout.tabs[id].title;
});

// + opens a tab showing the group's active view, or, in an empty group, the map's root.
function newTabIn(g) {
  const id = layout.groups[g].active;
  openTab(g, id !== undefined ? urlAt(id) : document.querySelector("aside .tree-body > ul a[href]").getAttribute("href"));
}

// Diffs opens the group's Diffs tab, or a new one.
function openDiffs(g) {
  const id = layout.groups[g].tabs.find(id => urlAt(id).startsWith("/diffs"));
  if (id !== undefined) activate(g, id);
  else openTab(g, "/diffs");
}

// --- Dragging ---

// While a tab or a link is dragged over a group, a marker shows where it would land: between
// tabs on a tab strip; over a view, its left or right third splits off a new group on that
// side and the middle joins the group.
let dragged = null;
document.addEventListener("dragstart", event => {
  const tab = event.target.closest?.("main .tab");
  if (!tab) return;
  dragged = Number(tab.dataset.tab);
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/uri-list", new URL(urlAt(dragged), location.href).href);
  tab.classList.add("dragging");
});
document.addEventListener("dragend", () => { dragged = null; clearDrop(); render(); });

function dropAt(event) {
  const section = event.target.closest?.("main .group");
  if (!section) return null;
  const g = Number(section.dataset.group), strip = event.target.closest(".tabbar");
  if (strip) {
    const tabs = [...strip.querySelectorAll(".tab")];
    let index = tabs.findIndex(t => { const r = t.getBoundingClientRect(); return event.clientX < r.left + r.width / 2; });
    if (index < 0) index = tabs.length;
    return {g, section, index, side: null, marker: tabs[index] || strip};
  }
  const r = section.querySelector(".group-body").getBoundingClientRect(), x = (event.clientX - r.left) / r.width;
  return {g, section, index: null, side: x < 1 / 3 ? "left" : x > 2 / 3 ? "right" : null};
}

function clearDrop() {
  document.querySelectorAll("main .drop-before, main .drop-end").forEach(el => el.classList.remove("drop-before", "drop-end"));
  document.querySelectorAll("main .drop-zone").forEach(el => el.remove());
}

function accepts(event) {
  return dragged !== null || event.dataTransfer.types.includes("text/uri-list");
}

document.addEventListener("dragover", event => {
  const at = accepts(event) && dropAt(event);
  clearDrop();
  if (!at) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = dragged !== null ? "move" : "copy";
  if (at.marker) {
    at.marker.classList.add(at.marker.matches(".tab") ? "drop-before" : "drop-end");
  } else {
    const zone = Object.assign(document.createElement("div"), {className: "drop-zone " + (at.side || "middle")});
    at.section.querySelector(".group-body").append(zone);
  }
});
document.addEventListener("dragleave", event => {
  if (!event.relatedTarget || !event.relatedTarget.closest?.("main")) clearDrop();
});
document.addEventListener("drop", event => {
  const at = accepts(event) && dropAt(event);
  clearDrop();
  if (!at) return;
  event.preventDefault();
  if (dragged !== null) {
    let index = at.index;
    const from = groupOf(dragged), i = layout.groups[from].tabs.indexOf(dragged);
    if (index !== null && from === at.g && i < index) index--;  // its own place closes up first
    placeTab(dragged, at.g, index, at.side);
    return;
  }
  const url = new URL(event.dataTransfer.getData("text/uri-list").split("\n")[0], location.href);
  if (!isView(url)) return;
  const target = url.pathname + url.search;
  if (at.side) {
    layout.groups.splice(at.side === "left" ? at.g : at.g + 1, 0, {tabs: [], active: undefined, size: layout.groups[at.g].size});
    openTab(at.side === "left" ? at.g : at.g + 1, target);
  } else {
    openTab(at.g, target, at.index ?? undefined);
  }
});

// A sash between two groups resizes them, trading width between the two.
document.addEventListener("pointerdown", event => {
  const sash = event.target.closest("main .sash");
  if (!sash) return;
  event.preventDefault();
  const left = sash.previousElementSibling, right = sash.nextElementSibling;
  const gl = Number(left.dataset.group), gr = Number(right.dataset.group);
  const total = left.offsetWidth + right.offsetWidth, sizes = layout.groups[gl].size + layout.groups[gr].size;
  const start = event.clientX, leftStart = left.offsetWidth;
  sash.setPointerCapture(event.pointerId);
  const move = e => {
    const w = Math.min(total - 160, Math.max(160, leftStart + e.clientX - start));
    layout.groups[gl].size = sizes * w / total;
    layout.groups[gr].size = sizes - layout.groups[gl].size;
    left.style.flex = `${layout.groups[gl].size} 1 0`;
    right.style.flex = `${layout.groups[gr].size} 1 0`;
  };
  const up = () => { sash.removeEventListener("pointermove", move); save(); };
  sash.addEventListener("pointermove", move);
  sash.addEventListener("pointerup", up, {once: true});
});

// The tree's sash sets its width, between 160px and leaving 300px for the tabs; a double-click
// restores the default.
document.addEventListener("pointerdown", event => {
  const sash = event.target.closest(".tree-sash");
  if (!sash) return;
  event.preventDefault();
  const left = document.querySelector("aside").getBoundingClientRect().left;
  sash.setPointerCapture(event.pointerId);
  sash.classList.add("dragging");
  let width = null;
  const move = e => {
    width = Math.round(Math.min(innerWidth - 300, Math.max(160, e.clientX - left)));
    document.documentElement.style.setProperty("--tree", width + "px");
  };
  const up = () => {
    sash.removeEventListener("pointermove", move);
    sash.classList.remove("dragging");
    if (width !== null) localStorage.setItem(TREE_WIDTH, width);
  };
  sash.addEventListener("pointermove", move);
  sash.addEventListener("pointerup", up, {once: true});
});
document.addEventListener("dblclick", event => {
  if (!event.target.closest(".tree-sash")) return;
  document.documentElement.style.removeProperty("--tree");
  localStorage.removeItem(TREE_WIDTH);
});

// --- Sent diffs ---

// The state is polled each second. Every Diffs tab is refetched when one arrives, so its picker
// lists it, and one following the newest shows it; the Diffs buttons are badged while a diff
// has arrived that no shown Diffs tab has shown. A count lower than the last seen means the
// viewer restarted.
const DIFFS_SEEN = "diffs-seen";
let diffSeq = null;
function diffTabs() {
  return Object.keys(layout.tabs).map(Number).filter(id => urlAt(id).startsWith("/diffs"));
}
async function pollDiffs() {
  let s;
  try { s = await (await fetch("/diffs/state")).json(); } catch { return; }
  const arrived = diffSeq !== null && s.seq !== diffSeq;
  diffSeq = s.seq;
  if (s.seq < Number(sessionStorage.getItem(DIFFS_SEEN) || 0)) sessionStorage.setItem(DIFFS_SEEN, 0);
  if (arrived && diffTabs().length) {
    diffTabs().forEach(id => layout.tabs[id].stale = true);
    await render();
  }
  badgeDiffs();
}
function badgeDiffs() {
  if (diffSeq === null || !layout) return;
  const shown = layout.groups.some(g => g.active !== undefined && urlAt(g.active).startsWith("/diffs"));
  if (shown) sessionStorage.setItem(DIFFS_SEEN, diffSeq);
  const unseen = diffSeq > Number(sessionStorage.getItem(DIFFS_SEEN) || 0);
  document.querySelectorAll("header .diffs .badge").forEach(b => b.hidden = !unseen);
}
document.addEventListener("change", event => {
  if (!event.target.matches("main select.diff-pick")) return;
  const id = Number(event.target.closest(".view").dataset.tab);
  const base = event.target.closest(".sent-diffs").dataset.base;
  const params = new URLSearchParams();
  if (event.target.value) params.set("key", event.target.value);
  if (base !== "orig") params.set("base", base);
  navigate(id, "/diffs" + (params.size ? "?" + params : ""));
});

// In a focused Diffs tab, the terminal view's keys: n and p move to the next (newer) and
// previous (older) diff, holding it, and o and d compare against the original or the
// previous draft.
document.addEventListener("keydown", event => {
  if (event.ctrlKey || event.metaKey || event.altKey || event.key.length !== 1 || !"npod".includes(event.key)) return;
  if (event.target.closest("input, select, textarea, [contenteditable]")) return;
  const id = focused();
  if (id === undefined || !urlAt(id).startsWith("/diffs")) return;
  const view = document.querySelector(`main .view[data-tab="${id}"]`);
  const pick = view?.querySelector(".sent-diffs select.diff-pick");
  if (!pick) return;
  event.preventDefault();
  if (event.key === "o" || event.key === "d") {
    view.querySelector(event.key === "d" ? 'a.baseline:not(.on)[href*="base=last"]' : 'a.baseline:not(.on):not([href*="base="])')?.click();
    return;
  }
  const keys = [...pick.options].slice(1).map(o => o.value);  // newest first, after Newest
  const at = Math.max(0, keys.indexOf(pick.value));  // following Newest shows the first
  const to = keys[at + (event.key === "n" ? -1 : 1)];
  if (to === undefined) return;
  pick.value = to;
  pick.dispatchEvent(new Event("change", { bubbles: true }));
});
