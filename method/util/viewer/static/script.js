// A branch's button folds it and everything below it when any of that is open, and opens it all
// only once all of it is folded.
function toggleAll(event) {
  event.preventDefault();
  event.stopPropagation();
  const branch = branchOf(event.target.closest("details"));
  const open = !branch.some(d => d.open);
  branch.forEach(d => d.open = open);
  labelButtons();  // now, not on the toggle events, which arrive after the click
}
function branchOf(details) {
  return [details, ...details.querySelectorAll("details")];
}
// Each button shows what it would do, kept up to date however the tree was opened or folded.
function labelButtons() {
  document.querySelectorAll("aside > ul details").forEach(d => {
    const button = d.querySelector(":scope > summary .below button");
    const anyOpen = branchOf(d).some(x => x.open);
    button.textContent = anyOpen ? "−" : "+";
    button.title = anyOpen ? "Fold this and everything below" : "Open this and everything below";
  });
}
function bindTree() {
  document.querySelectorAll("aside > ul details").forEach(d => d.addEventListener("toggle", labelButtons));
  labelButtons();
}

// Moving between pages swaps only the page content, so the tree keeps whatever was folded.
// The destination's branches are opened, and nothing else. The URL holds the node on the
// left and, once split, the side pane's link as its side parameter, empty until one is followed.
function panes(url) {
  const u = new URL(url, location.href);
  const side = u.searchParams.get("side");
  u.searchParams.delete("side");
  return {left: u.pathname + u.search, side};
}

function urlOf(left, side) {
  const u = new URL(left, location.href);
  if (side !== null) u.searchParams.set("side", side);
  return u;
}

// Each pane's history, a list of the views it has shown and where it is in that list, kept
// in the browser's history entry so pane steps, browser steps and reloads agree.
let state = history.state || {left: start(panes(location.href).left),
                               side: panes(location.href).side === null ? null : start(panes(location.href).side)};
history.replaceState(state, "");

function start(url) { return {stack: [url], at: 0}; }

// A pane's history after it moves to url: anything forward of here is dropped. An empty
// side pane's place is taken by the first link followed into it.
function moved(pane, url) {
  if (!pane) return start(url);
  const stack = pane.stack.slice(0, pane.at + 1);
  if (stack[pane.at] === "") stack[pane.at] = url; else stack.push(url);
  return {stack, at: stack.length - 1};
}

function stepped(pane, by) {
  return {stack: pane.stack, at: pane.at + by};
}

function urlFor(next) {
  return urlOf(next.left.stack[next.left.at], next.side ? next.side.stack[next.side.at] : null);
}

function go(next, changed) {
  show(urlFor(next), changed, next);
}

// Tree links load on the left. Links in the side pane load there, and so do the node's own
// links once the page is split.
document.addEventListener("click", event => {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const button = event.target.closest("button");
  if (button?.matches(".split")) return go({left: state.left, side: start("")}, "side");
  if (button?.matches(".close")) return go({left: state.left, side: null}, "side");
  if (button?.matches(".swap") && state.side && state.side.stack[state.side.at])
    return go({left: state.side, side: state.left}, "both");
  if (button?.matches(".back, .forward")) {
    const pane = button.dataset.pane, by = button.matches(".back") ? -1 : 1;
    return go({...state, [pane]: stepped(state[pane], by)}, pane);
  }
  const link = event.target.closest("a[href]");
  if (!link) return;
  const url = new URL(link.href, location.href);
  if (url.origin !== location.origin || !["/node", "/approval"].includes(url.pathname)) return;
  event.preventDefault();
  const target = url.pathname + url.search;
  const inSide = link.closest("#side") || (link.closest("main") && state.side);
  if (inSide) go({...state, side: moved(state.side, target)}, "side");
  else go({...state, left: moved(state.left, target)}, "left");
});
window.addEventListener("popstate", event => {
  show(new URL(location.href), "both", event.state || state, false);
});

async function show(url, changed, next, addToHistory = true) {
  let response;
  try {
    response = await fetch(url);
  } catch {
    location.href = url;  // let the browser report it
    return;
  }
  if (!response.ok) {
    location.href = url;  // the server's error page, loaded whole
    return;
  }
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  state = next;
  if (addToHistory) history.pushState(state, "", url);
  document.title = page.title;
  document.body.className = page.body.className;
  if (changed !== "side") {
    document.querySelector("main").replaceWith(page.querySelector("main"));
    window.scrollTo(0, 0);
    updateTree(page.querySelector("aside"));
  }
  if (changed !== "left") showSide(page.querySelector("#side"));
  enableSteps();
  fillSignoffs();
  markDue();
  typesetMaths();
}

// Maths is sent as its TeX source and typeset by KaTeX, served by the viewer itself the first
// time a page holds any; if KaTeX is missing or can't read it, it stays as its source.
let katexLoad = null;
function loadKatex() {
  katexLoad ??= new Promise((resolve, reject) => {
    const css = Object.assign(document.createElement("link"), {rel: "stylesheet", href: "/katex/katex.min.css"});
    const js = Object.assign(document.createElement("script"), {src: "/katex/katex.min.js"});
    js.onload = resolve;
    js.onerror = () => { katexLoad = null; js.remove(); css.remove(); reject(); };
    document.head.append(css, js);
  });
  return katexLoad;
}
async function typesetMaths() {
  if (!document.querySelector(".math:not(.typeset)")) return;
  try { await loadKatex(); } catch { return; }
  document.querySelectorAll(".math:not(.typeset)").forEach(el => {
    try {
      katex.render(el.textContent, el, {displayMode: el.classList.contains("math-display"), throwOnError: true});
      el.classList.add("typeset");
    } catch {}
  });
}

function enableSteps() {
  document.querySelectorAll("button.back, button.forward").forEach(button => {
    const pane = state[button.dataset.pane];
    button.disabled = !pane || (button.matches(".back") ? pane.at === 0 : pane.at === pane.stack.length - 1);
  });
}

function showSide(nextSide) {
  const side = document.querySelector("#side");
  if (side && nextSide) side.replaceWith(nextSide);
  else if (nextSide) document.querySelector("main").after(nextSide);
  else side?.remove();
}

// The tree is redrawn only if the map's shape changed; otherwise the current node's mark moves
// and its branches open.
function updateTree(nextAside) {
  const aside = document.querySelector("aside");
  if (!aside || !nextAside) return;
  if (treeShape(aside) !== treeShape(nextAside)) {
    const picking = aside.classList.contains("picking");
    aside.replaceWith(nextAside);
    bindTree();
    restoreDueFor();
    if (picking) setPicking(true);
  } else {
    // Sign-offs and requests change who has each node due, and may add a signer.
    const due = new Map([...nextAside.querySelectorAll("a[data-due]")].map(a => [a.getAttribute("href"), a.dataset.due]));
    aside.querySelectorAll("a[data-due]").forEach(a => a.dataset.due = due.get(a.getAttribute("href")) ?? "[]");
    const names = aside.querySelector(".due-names"), nextNames = nextAside.querySelector(".due-names");
    if (names && nextNames && names.innerHTML !== nextNames.innerHTML) {
      names.innerHTML = nextNames.innerHTML;
      restoreDueFor();
    }
    const panel = aside.querySelector(".request-panel"), nextPanel = nextAside.querySelector(".request-panel");
    if (panel && nextPanel && panel.dataset.handles !== nextPanel.dataset.handles) {
      panel.dataset.handles = nextPanel.dataset.handles;
      if (!panel.hidden) fillRequest();
    }
    const href = nextAside.querySelector("a.here")?.getAttribute("href");
    aside.querySelectorAll("a.here").forEach(a => a.classList.remove("here"));
    const here = href && [...aside.querySelectorAll("a")].find(a => a.getAttribute("href") === href);
    if (here) {
      here.classList.add("here");
      for (let d = here.parentElement.closest("details"); d; d = d.parentElement.closest("details")) {
        if (here.closest("summary")?.parentElement !== d) d.open = true;
      }
    }
  }
  document.querySelector("aside a.here")?.scrollIntoView({block: "nearest"});
}

// The tree's links in order, with their nesting, ignoring which is marked current or folded.
function treeShape(aside) {
  return [...aside.querySelectorAll("a")].map(a => {
    let depth = 0;
    for (let li = a.closest("li"); li; li = li.parentElement.closest("li")) depth++;
    return depth + " " + a.getAttribute("href");
  }).join("\n");
}

// Sign off. The drop-down lists the map's handles and the names added in this browser, kept
// there until removed; only added names can be removed. The names ticked last are ticked again.
const ADDED = "signoff-added", TICKED = "signoff-ticked";
function stored(key) {
  try { return JSON.parse(localStorage.getItem(key)) || []; } catch { return []; }
}
function store(key, names) { localStorage.setItem(key, JSON.stringify(names)); }

function fillSignoffs() {
  document.querySelectorAll(".signoff").forEach(fillSignoff);
}
function fillSignoff(box) {
  fillNames(box);
  enableSign(box);
}
// The names to tick in a box: the map's handles, then those added in this browser.
function fillNames(box) {
  const handles = JSON.parse(box.dataset.handles), added = stored(ADDED).filter(n => !handles.includes(n));
  const ticked = new Set(stored(TICKED));
  const list = box.querySelector("ul");
  list.replaceChildren(...[...handles, ...added].map(name => {
    const li = document.createElement("li"), label = document.createElement("label"), tick = document.createElement("input");
    tick.type = "checkbox";
    tick.value = name;
    tick.checked = ticked.has(name);
    label.append(tick, " " + name);
    li.append(label);
    if (added.includes(name)) {
      const remove = document.createElement("button");
      remove.className = "remove";
      remove.title = "Remove this name";
      remove.textContent = "×";
      li.append(remove);
    }
    return li;
  }));
}
function tickedIn(box) {
  return [...box.querySelectorAll("ul input:checked")].map(tick => tick.value);
}
function enableSign(box) {
  const none = tickedIn(box).length === 0;
  box.querySelector("button.sign").disabled = none;
}

document.addEventListener("change", event => {
  const box = event.target.closest(".signoff");
  if (box) enableSign(box);
});
document.addEventListener("keydown", event => {
  if (event.key === "Enter" && event.target.matches(".signoff .new-name, .request-panel .new-name")) {
    event.preventDefault();
    addName(event.target.closest(".signoff, .request-panel"));
  }
});
document.addEventListener("click", event => {
  const box = event.target.closest(".signoff");
  const button = event.target.closest("button");
  if (!box || !button) return;
  event.preventDefault();
  if (button.matches(".add-name")) addName(box);
  else if (button.matches(".remove")) {
    const name = button.closest("li").querySelector("input").value;
    store(ADDED, stored(ADDED).filter(n => n !== name));
    store(TICKED, stored(TICKED).filter(n => n !== name));
    fillSignoffs();
    fillRequest();
  } else if (button.matches(".sign")) signOff(box, button, box.querySelector(".mode input:checked").value);
});

// The Sign off drop-down opens set to sign off, so a request or withdrawal is never left chosen.
document.addEventListener("click", event => {
  const box = event.target.closest(".signoff");
  if (box && !box.open && event.target.closest("summary")) box.querySelector(".mode input[value='']").checked = true;
});

// An open Sign off drop-down closes on a click anywhere outside it.
document.addEventListener("click", event => {
  if (!event.target.isConnected) return;  // a row just removed from inside it, such as an added name
  document.querySelectorAll(".signoff[open]").forEach(box => { if (!box.contains(event.target)) box.open = false; });
});

function addName(box) {
  const input = box.querySelector(".new-name"), name = input.value.trim();
  if (!name) return;
  if (!stored(ADDED).includes(name) && !JSON.parse(box.dataset.handles).includes(name))
    store(ADDED, [...stored(ADDED), name]);
  const ticks = new Set(tickedIn(box));
  ticks.add(name);
  input.value = "";
  fillNames(box);
  box.querySelectorAll("ul input").forEach(tick => tick.checked = ticks.has(tick.value));
  if (box.matches(".signoff")) enableSign(box);
  else enableRequest();
}

// A sign-off, or a request for one sent to /request, or its withdrawal sent to /withdraw; the
// page is redrawn in place to show it.
const REFUSED = {"": "Not signed off: ", "/request": "Not requested: ", "/withdraw": "Not withdrawn: "};
async function signOff(box, button, action) {
  const names = tickedIn(box);
  if (!names.length) return;
  button.disabled = true;
  const {token, file, name, fingerprint} = box.dataset;
  const response = await fetch(action || "/signoff", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(action ? {token, nodes: [{file, name}], names} : {token, file, name, fingerprint, names}),
  });
  if (!response.ok) {
    alert(REFUSED[action] + await response.text());
    enableSign(box);
    return;
  }
  store(TICKED, names);
  show(urlFor(state), "both", state, false);
}

// Due for…: its bar marks the nodes due for any person ticked, and counts them. The people
// ticked, and whether the bar is open, are kept in this browser; closed, nothing is marked.
const DUE_FOR = "due-for", DUE_OPEN = "due-open";
function duePanel() { return document.querySelector("aside .due-panel"); }
function dueFor() {
  return [...document.querySelectorAll("aside .due-names input:checked")].map(tick => tick.value);
}
function markDue() {
  const panel = duePanel(), open = panel && !panel.hidden, who = open ? dueFor() : [];
  const due = [...document.querySelectorAll("aside a[data-due]")].filter(a => JSON.parse(a.dataset.due).some(n => who.includes(n)));
  document.querySelectorAll("aside a[data-due]").forEach(a => a.classList.toggle("due", due.includes(a)));
  const count = document.querySelector("aside .due-count");
  if (count) count.textContent = who.length ? `${due.length} due` : "";
  const ticked = panel?.querySelector(".ticked");
  if (ticked) ticked.textContent = dueFor().length ? dueFor().join(", ") : "Names";
}
function restoreDueFor() {
  const kept = new Set(stored(DUE_FOR));
  document.querySelectorAll("aside .due-names input").forEach(tick => tick.checked = kept.has(tick.value));
  setDue(localStorage.getItem(DUE_OPEN) === "true");
}
function setDue(on) {
  const aside = document.querySelector("aside"), panel = duePanel();
  if (!aside || !panel) return;
  if (on && aside.classList.contains("picking")) setPicking(false);
  panel.hidden = !on;
  aside.classList.toggle("due-marking", on);
  if (!on) panel.querySelector(".names-pick").open = false;
  localStorage.setItem(DUE_OPEN, on);
  markDue();
}
// The button is outside the panes, so moves leave it be, and the choice is kept for good.
document.addEventListener("click", event => {
  if (!event.target.closest(".theme-toggle")) return;
  localStorage.setItem(DARK_MODE, document.documentElement.classList.toggle("dark"));
});
document.addEventListener("change", event => {
  if (!event.target.matches("aside .due-names input")) return;
  store(DUE_FOR, dueFor());
  markDue();
});
document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button?.matches("aside .due-open")) setDue(duePanel().hidden);
  // An open names drop-down closes on a click anywhere outside it.
  if (!event.target.isConnected) return;  // a row just removed from inside it, such as an added name
  document.querySelectorAll("aside .names-pick[open]").forEach(d => { if (!d.contains(event.target)) d.open = false; });
});

// Request…: while picking, each node in the tree has a box to pick it by; with Select children
// ticked, picking a node picks everything below it too, each then unpickable singly. The panel
// above the tree sends one request for every node picked, from each name ticked; on success
// the picks clear and the tree's due marks are redrawn. Select children is kept in this browser.
const PICK_CHILDREN = "pick-children";
function requestPanel() { return document.querySelector("aside .request-panel"); }
function picked() {
  const seen = new Set();
  return [...document.querySelectorAll("aside .pick:checked")].map(box => {
    const url = new URL(box.previousElementSibling.href);
    return {file: url.searchParams.get("file"), name: url.searchParams.get("name")};
  }).filter(n => !seen.has(n.file + "\n" + n.name) && seen.add(n.file + "\n" + n.name));
}
function fillRequest() {
  const panel = requestPanel();
  if (!panel) return;
  fillNames(panel);
  enableRequest();
}
function enableRequest() {
  const panel = requestPanel();
  if (!panel) return;
  const nodes = picked().length, names = tickedIn(panel);
  panel.querySelector(".request-names .ticked").textContent = names.length ? names.join(", ") : "Names";
  panel.querySelector(".request-send").disabled = !nodes || !names.length;
}
function setPicking(on) {
  const aside = document.querySelector("aside"), panel = requestPanel();
  if (!aside || !panel) return;
  if (on && !duePanel()?.hidden) setDue(false);
  aside.classList.toggle("picking", on);
  panel.hidden = !on;
  if (!on) {
    aside.querySelectorAll(".pick").forEach(box => box.checked = false);
    panel.querySelector(".request-names").open = false;
  }
  else {
    aside.querySelector(".pick-children").checked = localStorage.getItem(PICK_CHILDREN) === "true";
    panel.querySelector("input[name=request-mode][value='/request']").checked = true;
    fillRequest();
  }
}
async function sendRequest(button, action) {
  const panel = requestPanel(), names = tickedIn(panel), nodes = picked();
  if (!names.length || !nodes.length) return;
  button.disabled = true;
  const response = await fetch(action, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({token: panel.dataset.token, nodes, names}),
  });
  if (!response.ok) {
    alert(REFUSED[action] + await response.text());
    enableRequest();
    return;
  }
  // The request or withdrawal done, the Due for bar opens on the names, marking what awaits them.
  store(TICKED, names);
  store(DUE_FOR, names);
  setPicking(false);
  localStorage.setItem(DUE_OPEN, true);
  await show(urlFor(state), "both", state, false);
  restoreDueFor();
}
document.addEventListener("change", event => {
  if (event.target.matches("aside .pick")) {
    if (document.querySelector("aside .pick-children")?.checked)
      event.target.closest("li").querySelectorAll(".pick").forEach(box => box.checked = event.target.checked);
    enableRequest();
  } else if (event.target.matches("aside .pick-children")) {
    localStorage.setItem(PICK_CHILDREN, event.target.checked);
  } else if (event.target.closest("aside .request-panel")) enableRequest();
});
document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button || !button.closest("aside .due-bar, aside .request-panel")) return;
  if (button.matches(".request-open")) setPicking(!document.querySelector("aside").classList.contains("picking"));
  else if (button.matches(".request-send"))
    sendRequest(button, requestPanel().querySelector("input[name=request-mode]:checked").value);
  else if (button.closest(".request-panel")) {
    event.preventDefault();
    if (button.matches(".add-name")) addName(requestPanel());
    else if (button.matches(".remove")) {
      const name = button.closest("li").querySelector("input").value;
      store(ADDED, stored(ADDED).filter(n => n !== name));
      store(TICKED, stored(TICKED).filter(n => n !== name));
      fillSignoffs();
      fillRequest();
    }
  }
});

bindTree();
enableSteps();
fillSignoffs();
restoreDueFor();
typesetMaths();
document.querySelector("aside a.here")?.scrollIntoView({block: "center"});
