/* Notified UI: shell, register, dates from updates, the reading pane and Ctrl+K. Sources, Digest and Settings live in
   panels.js, Today in today.js, the client views in clients.js and calendar.js, and notices in work.js. They use window.N (at the end).
   Talks to Python through window.pywebview.api; Python pushes events via RW.emit(). */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ACTION = "Relevant - action needed", NOTED = "Reviewed / noted", IRRELEVANT = "Not relevant";
const STATUS_LABEL = { "To review": "To review", [ACTION]: "Action", [NOTED]: "Noted", [IRRELEVANT]: "Not relevant" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS_LONG = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
/* value: what results() takes as status; count: its key in results().counts */
const TABS = [
  { value: "open", count: "open", label: "Open" },
  { value: ACTION, count: "action", label: "Action" },
  { value: NOTED, count: "noted", label: "Noted" },
  { value: IRRELEVANT, count: "irrelevant", label: "Not relevant" },
  { value: "", count: "all", label: "All" },
  { value: "watch", count: "watch", label: "Watchlist" },
];

window.RW = {
  handlers: {},
  on(name, fn) { (this.handlers[name] ||= []).push(fn); },
  emit(name, payload) { (this.handlers[name] || []).forEach((fn) => fn(payload)); },
};

const S = {
  boot: null, api: null, view: "today", running: false, regulatorsInHistory: [], hasHistory: false,
  rows: [], byUid: new Map(), counts: {}, owners: [], newOpen: 0,
  scope: "run", tab: "open", showNoise: false, stale: false,
  sel: null, cur: null, picks: new Set(), anchor: null,   // cur: the row in the reading pane, even if the list has moved on
  dl: [], dlShown: [], dlByUid: new Map(),
  other: new Map(), todayRows: [],   // entries opened from Today, Clients or Calendar, by uid
};

/* ---------------- helpers ---------------- */
const isDark = () => document.documentElement.dataset.theme === "dark";
function tabColor(reg) {
  const t = S.boot.fileTabs[reg];
  return t ? t[isDark() ? 1 : 0] : "var(--ink-3)";
}
function parseISO(s) { if (!s) return null; const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); }
function iso(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function shortDate(d) { return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`; }
function dayMonth(d) { return d.getFullYear() === parseISO(S.boot.today).getFullYear() ? `${d.getDate()} ${MONTHS[d.getMonth()]}` : shortDate(d); }
function daysUntil(s) { return Math.round((parseISO(s) - parseISO(S.boot.today)) / 86400000); }
function dayHeading(d) {
  const today = parseISO(S.boot.today);
  const diff = Math.round((today - d) / 86400000);
  const label = `${d.getDate()} ${MONTHS_LONG[d.getMonth()]}${d.getFullYear() !== today.getFullYear() ? " " + d.getFullYear() : ""}`;
  if (diff === 0) return `Today, ${label}`;
  if (diff === 1) return `Yesterday, ${label}`;
  return `${DAYS_LONG[d.getDay()]}, ${label}`;
}
function snippetHtml(s) { return esc(s).replace(/«/g, "<mark>").replace(/»/g, "</mark>"); }
function plural(n, one, many) { return `${n.toLocaleString("en-IN")} ${n === 1 ? one : (many || one + "s")}`; }
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
const sameText = (a, b) => a.toLowerCase() === b.toLowerCase();
const entries = (n) => plural(n, "entry", "entries");
const isOpen = (r) => !r.status || r.status === "To review";
const isDone = (r) => r.status === NOTED || r.status === IRRELEVANT;
const countKey = (status) => (TABS.find((t) => t.value && t.value === status) || TABS[0]).count;

/* Leaving a field saves it, and pressing a button leaves the field: a repaint before the release would replace the
   button, and the click would be lost. Repaints asked for in between wait for the release. */
let pressed = false;
const waiting = new Map();
function release() { if (pressed) { pressed = false; setTimeout(() => { const fns = [...waiting.values()]; waiting.clear(); fns.forEach((fn) => fn()); }); } }
function repaint(key, fn) { if (pressed) waiting.set(key, fn); else { waiting.delete(key); fn(); } }
const released = () => new Promise((done) => (pressed ? waiting.set(done, done) : done()));

let toastTimer, toastNo = 0;
const hideToastIn = (ms) => { clearTimeout(toastTimer); toastTimer = setTimeout(() => ($("#toast").hidden = true), ms); };
/** html is trusted: callers escape data. action = {label, fn} adds a button. */
function toast(html, ms = 6000, action = null) {
  const t = $("#toast"), was = !t.hidden;
  toastNo++;
  t.innerHTML = `<span>${html}</span>${action ? `<button class="toast-act" id="toastAct">${esc(action.label)}</button>` : ""}<button class="toast-x" aria-label="Close this message"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15"/></svg></button>`;
  if (action) $("#toastAct").onclick = () => { t.hidden = true; action.fn(); };
  $(".toast-x", t).onclick = () => { t.hidden = true; };
  t.style.setProperty("--ms", `${ms}ms`);
  t.classList.remove("has-act", "is-held", "is-said");
  void t.offsetWidth;  // the line at its foot starts again
  t.classList.toggle("has-act", !!action);
  t.classList.toggle("is-said", was);
  t.hidden = false;
  hideToastIn(ms);
}
/** It waits while someone points at it or has tabbed to it. */
function bindToast() {
  const t = $("#toast");
  const hold = () => { clearTimeout(toastTimer); t.classList.add("is-held"); };
  const free = () => { if (!t.hidden && !t.matches(":hover") && !t.contains(document.activeElement)) hideToastIn(3000); };
  t.addEventListener("pointerenter", hold); t.addEventListener("focusin", hold);
  t.addEventListener("pointerleave", free); t.addEventListener("focusout", () => setTimeout(free));
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; }
  catch {
    const back = document.activeElement, ta = document.createElement("textarea");
    ta.value = text; document.body.append(ta); ta.select();
    const ok = document.execCommand("copy");
    ta.remove(); back?.focus?.({ preventScroll: true });
    return ok;
  }
}

/* ---------------- theme ---------------- */
const mq = window.matchMedia("(prefers-color-scheme: dark)");
function applyTheme(choice) {
  const root = document.documentElement.dataset;
  root.theme = choice === "system" ? (mq.matches ? "dark" : "light") : choice;
  root.palette = S.boot.settings.palette;
  if (S.rows.length) renderList();  // regulator colours differ per theme
  if (S.view === "deadlines") renderDeadlines();
  if (S.cur) $("#drawer").style.setProperty("--tab-text", tabColor(S.cur.regulator));
  window.Panels?.refresh?.();
  window.Today?.refresh?.();
  window.Work?.refresh?.();
}
mq.addEventListener("change", () => S.boot && S.boot.settings.theme === "system" && applyTheme("system"));

/* ---------------- whose work is shown ---------------- */
/* Today, Calendar and Clients show everyone's work or one person's. Python remembers the choice (set_whose), and home() is
   narrowed there; the other two compare owners here, without regard to case. "" is everyone's. */
const Whose = {
  name: "", owners: [],
  same: (a, b) => sameText(String(a || "").trim().replace(/\s+/g, " "), String(b || "").trim().replace(/\s+/g, " ")),
  is(owner) { return !this.name || this.same(owner, this.name); },
  got({ name, owners }) { this.name = name || ""; this.owners = owners || []; },
  async load() { try { this.got(await N.call("whose")); } catch { /* everyone's, as before */ } },
  /** The choice, where there are at least two people to choose from. */
  html(id) {
    return this.owners.length < 2 && !this.name ? "" : `<select id="${id}" class="whose" data-whose aria-label="Whose work"><option value="">Everyone</option>${this.owners.map((o) => `<option value="${esc(o)}"${o === this.name ? " selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  },
  allBtn: (cls = "linkish") => `<button class="${cls}" data-whose-all>Show everyone</button>`,
  async set(name) {
    const was = this.name;
    this.name = name;
    try { await N.call("set_whose", name); } catch (e) { this.name = was; N.toast(`Not changed. ${e.message}`, { bad: true }); }
    N.changed();
  },
};
document.addEventListener("change", (e) => { if (e.target.matches?.("[data-whose]")) Whose.set(e.target.value); });
document.addEventListener("click", (e) => { if (e.target.closest?.("[data-whose-all]")) Whose.set(""); });

/* ---------------- views ---------------- */
/** After a jump the keyboard goes on from the page's title, or from what the page has put the focus on; never from nowhere. */
async function settleFocus(painted) {
  await Promise.resolve(painted).catch(() => {});
  await new Promise((done) => setTimeout(done, 60));
  const at = document.activeElement, view = $(`#view-${S.view}`);
  if ($("dialog[open]") || (at && at !== document.body && at.checkVisibility?.() !== false)) return;
  const el = $("[data-home], h1", view) || view;
  if (!el.hasAttribute("tabindex")) el.tabIndex = -1;
  el.focus({ preventScroll: true });
}
function showView(name, opts) {
  if (window.Questions?.stay?.(() => showView(name, opts))) return;  // answers that are not saved: asked about once
  window.Work?.flush?.();
  if (name !== S.view) {
    window.Filings?.close?.({ focus: false });
    closeDrawer(); select(null);
    if (!$("#toastAct")) hideToastIn(1500);  // what it says was about the page just left
  }
  S.view = name;
  const nav = name === "deadlines" ? "register" : name;
  $$(".nav-item").forEach((b) => {
    b.classList.toggle("is-active", b.dataset.view === nav);
    b.dataset.view === nav ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current");
  });
  $$(".view").forEach((v) => v.classList.toggle("is-active", v.id === `view-${name}`));
  if (name === "register" && opts) {  // {q} searches everything, {tab} shows every entry with that status
    for (const id of ["q", "fReg", "fTopic", "fOwner"]) $(`#${id}`).value = "";
    $("#q").value = opts.q || ""; S.scope = "all"; found.only = false; S.tab = opts.tab || "";
    syncScope(); loadRegister();
  }
  else if (name === "register") { if (S.stale) loadRegister(); }
  else if (name === "deadlines") loadDeadlines();
  let painted;
  if (name === "today") painted = window.Today?.show?.(opts);
  else if (name === "clients") painted = window.Clients?.show?.(opts);
  else if (name === "calendar") painted = window.Calendar?.show?.(opts);
  else if (name === "work") painted = window.Work?.show?.(opts);
  else if (name !== "register" && name !== "deadlines") painted = window.Panels?.show?.(name, opts);
  settleFocus(painted);
}

/* ---------------- period & fetch ---------------- */
function sinceFor(days) {
  const today = parseISO(S.boot.today);
  if (days === -1) return parseISO(S.boot.fyStart);
  const d = new Date(today); d.setDate(d.getDate() - days); return d;
}
function setPeriod(days, save = true) {
  $$(".period button").forEach((b) => b.setAttribute("aria-checked", String(Number(b.dataset.days) === days)));
  if (days !== 0) $("#fromDate").value = iso(sinceFor(days));
  if (save && days !== 0) { S.boot.settings.days = days; S.api.set_setting("days", days); }
  paintFrom();
}
function paintFrom() {
  const el = $("#fromDate"), bad = !el.value || oddDate(el);
  $("#fromText").textContent = bad ? "Pick a start date" : `Looks back to ${dayMonth(parseISO(el.value))}`;
}
function openLookBack(open) {
  $("#lookBack").hidden = !open;
  $("#lookBtn").setAttribute("aria-expanded", String(open));
  $("#lookBtn").textContent = open ? "Close" : "Change";
}
/** The app sits in the tray for days, so "today" from start-up goes stale. */
async function refreshToday() {
  const now = await S.api.today().catch(() => null);
  if (!now || now === S.boot.today) return;
  S.boot.today = now;
  const d = parseISO(now);
  S.boot.fyStart = iso(new Date(d.getFullYear() - (d.getMonth() < 3 ? 1 : 0), 3, 1));
  const preset = $(".period button[aria-checked='true']");
  if (preset) setPeriod(Number(preset.dataset.days), false);  // a hand-picked date stays
  if (S.rows.length) renderList();
  if (S.cur) paintDue();
  loadDeadlines();
  N.changed();
}
function setBusy(on) {
  S.running = on;
  $("#fetchBtn").setAttribute("aria-busy", String(on));
  $("#stopBtn").hidden = !on;
  RW.emit("busy", on);
  if (!on) { $("#fetchFill").style.width = "0"; $("#fetchText").textContent = "Fetch updates"; }
}
function paintLastFetch() {
  const at = S.boot.lastRun?.at;
  if (!at) { $("#fetchMeta").textContent = "Nothing fetched yet"; return; }
  const d = new Date(at);
  $("#fetchMeta").textContent = `Last fetched ${d.getDate()} ${MONTHS[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
const sourcesOn = () => S.boot.groups.flatMap((g) => g.sources).filter((s) => s.on).length;
/** Read out, not shown: the start, each quarter and the end. The button shows every source. */
let quarter = 0;
function sayFetch(text) { quarter = 0; $("#fetchSay").textContent = text; }
async function startFetch() {
  if (S.running) return;
  setBusy(true);  // before the first await, so a double click cannot start two
  await flushDraft();
  await refreshToday();
  fixYear($("#fromDate"));
  const since = $("#fromDate").value;
  if (!since || oddDate($("#fromDate"))) {
    setBusy(false); toast(since ? "Check the year in the From date." : "Pick a start date first."); openLookBack(true); $("#fromDate").focus();
    return;
  }
  $("#fetchText").textContent = `Checking 0 of ${sourcesOn()}`;
  $("#fetchMeta").textContent = `Since ${shortDate(parseISO(since))}`;
  sayFetch(`Checking ${plural(sourcesOn(), "source")}.`);
  const ok = await S.api.fetch(since, false).catch(() => false);
  if (!ok) { setBusy(false); paintLastFetch(); }
}
RW.on("fetch:started", () => { setBusy(true); sayFetch("A scheduled check has started."); $("#fetchText").textContent = "Scheduled check…"; });
RW.on("fetch:progress", (p) => {
  if (!S.running) setBusy(true);
  if (p.phase === "sources") {
    $("#fetchFill").style.width = `${Math.round((p.done / p.total) * 88)}%`;
    $("#fetchText").textContent = `Checking ${p.done} of ${p.total}`;
    const q = Math.floor((p.done / p.total) * 4);
    if (q > quarter && q < 4) { quarter = q; $("#fetchSay").textContent = `${p.done} of ${p.total} sources checked.`; }
  } else {
    $("#fetchFill").style.width = "94%";
    const l = p.line.replace(/\.\.\.$/, "…");
    $("#fetchText").textContent = /PDF/.test(l) ? (/Index/.test(l) ? "Indexing PDFs…" : "Saving PDFs…") : "Writing tracker…";
  }
});
RW.on("fetch:done", async (p) => {
  S.other.clear();
  sayFetch("Check finished.");
  $("#fetchFill").style.width = "100%";
  setTimeout(() => {
    setBusy(false);
    if (p.new) { $("#fetchText").textContent = `${p.new.toLocaleString("en-IN")} new`; setTimeout(() => { if (!S.running) $("#fetchText").textContent = "Fetch updates"; }, 2500); }
  }, 350);
  const boot = await S.api.bootstrap().catch(() => null);
  if (boot) { S.boot.lastRun = boot.lastRun; S.boot.schedule = boot.schedule; }
  paintLastFetch();
  if (p.allFailed) {
    toast("<b>No source could be reached.</b> Nothing was changed. Check the internet connection, then fetch again.", 12000);
    return;
  }
  let msg = p.stopped ? "<b>Stopped.</b> " : "";
  msg += p.new ? `<b>${plural(p.new, "new entry", "new entries")}</b> in the register.` : "No new entries since the last fetch.";
  if (p.newHidden) msg += ` ${plural(p.newHidden, "new event, course or admin announcement", "new events, courses or admin announcements")} hidden.`;
  if (p.watch) msg += ` ${p.watch.toLocaleString("en-IN")} on your watchlist.`;
  if (p.pdfs) msg += ` ${plural(p.pdfs, "PDF")} saved.`;
  if (p.failures.length) msg += ` ${plural(p.failures.length, "source")} couldn't be read: ${esc(p.failures.slice(0, 3).join(", "))}${p.failures.length > 3 ? "…" : ""}.`;
  if (p.trackerCopy) msg += " The tracker was open in Excel, so a copy was saved.";
  if (p.trackerBackup) msg += ` The old Excel tracker couldn't be read. It was kept as ${esc(p.trackerBackup)} and a new one was made.`;
  const show = async () => { S.scope = "run"; S.tab = "open"; S.stale = false; syncScope(); showView("register"); await loadRegister(); };
  loadDeadlinesSoon();
  // Do not pull the page away from someone at work: what they go on typing would run as shortcuts in the register.
  const at = document.activeElement, typing = (/INPUT|TEXTAREA|SELECT/.test(at?.tagName) || at?.isContentEditable) && !at.closest("#drawer");
  if ((p.auto && document.hasFocus()) || S.view !== "register" || typing) { S.stale = true; toast(msg, 15000, p.new ? { label: "Show", fn: show } : null); return; }
  toast(msg, p.trackerBackup ? 20000 : 9000);
  await show();
});
RW.on("fetch:error", (msg) => { setBusy(false); sayFetch(""); paintLastFetch(); toast(`<b>Fetch failed.</b> ${esc(msg)}`, 10000); });

/* ---------------- saving ---------------- */
/* Every write goes through one queue so quick stamps land in the order they were made. */
let queue = Promise.resolve();
let writes = 0;  // bumped by every change: a list asked for before one and answered after it is out of date
function enqueue(fn) { const p = queue.then(fn); queue = p.catch(() => {}); return p; }

/** The row as the page holds it now. Rows are replaced on every load, so a reference kept from earlier may be stale. */
const liveRow = (uid) => activeMap().get(uid) || (S.cur?.uid === uid ? S.cur : null) || S.byUid.get(uid) || S.dlByUid.get(uid) || S.other.get(uid);

/* One list for the whole app, in the order things were done: Undo in the message, U and Ctrl+Z all take from it.
   {uids, run}: run() puts things back, and throws if that could not be saved.
   {said, run, until}: from N.toast(). run() reports by itself; after `until` it is no longer offered. */
const undoStack = [];
let undoing = "";
function remember(step, said) {
  undoStack.push(step);
  if (undoStack.length > 30) undoStack.shift();
  toast(said, 8000, { label: "Undo", fn: undo });
}
const prevOf = (uid, keys) => Object.fromEntries(keys.map((k) => [k, liveRow(uid)?.[k] || ""]));
/** Save changes (a subset of status, owner, due, notes): shown at once, rolled back if the save fails.
    Only what changed is sent. The rest of the row may have been edited in Excel since the page loaded. */
async function commit(uids, changes, said = "") {
  const keys = Object.keys(changes), before = uids.map((uid) => ({ uid, prev: prevOf(uid, keys) }));
  const step = { uids, run: () => revert(before) };
  writes++;
  applyLocal(uids, changes);
  if (said) remember(step, said);
  let joined = false;
  try {
    if ("notes" in changes) joined = await saveNotes(uids[0], changes);
    else await enqueue(() => S.api.save_meta_bulk(uids, changes));
  } catch (e) {
    if (said) {  // text typed in the pane stays there; a stamp goes back
      const i = undoStack.indexOf(step); if (i >= 0) undoStack.splice(i, 1);
      before.forEach((b) => applyLocal([b.uid], b.prev));
    }
    toast(`<b>Not saved.</b> ${esc(e.message)}`, 10000);
    return false;
  }
  if (S.view !== "register") S.stale = true;
  if ("status" in changes || "due" in changes) loadDeadlinesSoon();
  if (syncDue && !draft) syncFromTracker();
  return joined ? "joined" : true;
}

/* A note can be edited in Excel while it is open here. Each save says which text the edit started from, so the engine can
   tell and keep both. The joined text is not put into the field while someone types there; until it is, `join` holds
   their text (mine) inside the stored one (full), and later saves put the new text in its place. */
const noteState = new Map();  // uid -> {base, join, busy}
/** The field shows what is stored: edits start from here. */
function noteShown(r) {
  const st = noteState.get(r.uid);
  if (!st?.busy && (st?.unsaved ?? null) !== r.notes) noteState.set(r.uid, { base: r.notes || "", join: null, busy: 0 });
}
async function saveNotes(uid, { status = null, owner = null, notes, due = null }) {
  const st = noteState.get(uid) || { base: null, join: null, busy: 0 }, mine = notes.trim();
  let both = false;
  noteState.set(uid, st);
  st.busy++;
  st.unsaved = notes;  // stays set if the save fails: text that was never stored is no base to start from
  try {
    await enqueue(async () => {
      let text = mine, base = st.base;
      if (st.join) {
        base = st.join.full;
        text = base.replace(st.join.mine, () => mine);
        if (!mine) text = text.replace(/^ \| | \| $/, "").replace(" |  | ", " | ");
      }
      const res = await S.api.save_meta(uid, status, owner, text, due, base), full = res?.notes ?? text;
      st.unsaved = null;
      both = full !== mine;
      if (full === mine) { st.base = mine; st.join = null; }
      else if (mine && full.includes(mine)) { st.base = full; st.join = { mine, full }; }
      else st.join = null;  // cannot tell the two apart: keep the base, and let the engine join again
      if (full !== mine) for (const row of new Set([S.byUid.get(uid), S.dlByUid.get(uid), S.other.get(uid), S.cur?.uid === uid ? S.cur : null])) if (row) row.notes = full;
    });
  } finally { st.busy--; }
  if (S.cur?.uid === uid) settleFields();
  else if (both) toast("A note was also changed in Excel. Both texts are kept.", 9000);
  return both;
}
/** Bring owner and notes up to date with what is stored, except a field someone is in. */
function settleFields() {
  if (!S.cur || (draft && draft.uid === S.cur.uid)) return;
  for (const [id, k] of [["#dOwner", "owner"], ["#dNotes", "notes"]]) {
    const el = $(id), v = S.cur[k] || "";
    if (el === document.activeElement) continue;
    if (el.value !== v) el.value = v;
    if (k === "notes") noteShown(S.cur);
  }
}
/** Save the earlier values again. Entries already put back leave `before`, so a failed undo can be tried again. */
async function revert(before) {
  const groups = new Map();
  for (const b of before) {
    const k = JSON.stringify(b.prev);
    if (!groups.has(k)) groups.set(k, { prev: b.prev, uids: [] });
    groups.get(k).uids.push(b.uid);
  }
  for (const { uids, prev } of groups.values()) {
    const now = uids.map((uid) => [uid, prevOf(uid, Object.keys(prev))]);
    applyLocal(uids, prev);
    try { await enqueue(() => S.api.save_meta_bulk(uids, prev)); }
    catch (e) { now.forEach(([uid, was]) => applyLocal([uid], was)); throw e; }
    before.splice(0, before.length, ...before.filter((b) => !uids.includes(b.uid)));
  }
}
async function undo() {
  await flushDraft();
  while (undoStack.length && undoStack.at(-1).until < Date.now()) undoStack.pop();
  const step = undoStack.pop();
  if (!step) return;
  if (step.said !== undefined) { await undoSaid(step); return; }
  const map = activeMap(), gone = step.uids.some((uid) => !map.has(uid));
  writes++;
  try { await step.run(); }
  catch (e) {
    undoStack.push(step);
    toast(`<b>Not undone.</b> ${esc(e.message)}`, 10000, { label: "Try again", fn: undo });
    return;
  }
  if (S.view !== "register") S.stale = true;
  loadDeadlinesSoon();
  if (gone && S.view === "deadlines") await loadDeadlines();
  else if (gone && S.view === "register") await loadRegister();
  if (activeMap().has(step.uids[0])) select(step.uids[0], { scroll: true });
  toast("Undone.", 2500);
}
/** A step that came with N.toast(): the message names what was put back. */
async function undoSaid(step) {
  const no = toastNo;
  $("#toast").hidden = true;
  undoing = step.said;
  try { await step.run(); if (no === toastNo) N.toast("Undone.", { ms: 4000 }); }
  catch (e) { N.toast(`Not undone. ${e.message}`, { bad: true }); }
  finally { undoing = ""; }
  [400, 1500].forEach((ms) => settleFocus(new Promise((done) => setTimeout(done, ms))));  // the page is painted again first, and that can take a moment
}
/** Put changes on every copy of these rows (list, deadlines, pane) and repaint just what they touch. */
function applyLocal(uids, changes) {
  if (changes.owner && !S.owners.some((o) => sameText(o, changes.owner))) { S.owners = [...S.owners, changes.owner].sort(); fillOwners(); }
  for (const uid of uids) {
    const r = S.byUid.get(uid);
    if (r && "status" in changes) {
      S.counts[countKey(r.status)]--; S.counts[countKey(changes.status)]++;
      if (r.new) S.newOpen += isOpen({ status: changes.status }) - isOpen(r);
    }
    for (const row of new Set([r, S.dlByUid.get(uid), S.other.get(uid), S.cur?.uid === uid ? S.cur : null])) if (row) Object.assign(row, changes);
    if (r) repaintEntry(r);
  }
  if (S.view === "deadlines") {
    if ("status" in changes || "due" in changes) renderDeadlines();
    else if ("owner" in changes) uids.forEach((uid) => { const el = $(`#dlList .entry[data-uid="${CSS.escape(uid)}"] .sub`); if (el) el.innerHTML = deadlineSub(S.dlByUid.get(uid)); });
  }
  if (S.cur && uids.includes(S.cur.uid)) paintFields(changes);
  paintCounts();
  if ("status" in changes) watchForDone();
  RW.emit("rows", uids);
}

function repaintEntry({ uid }) {
  const thump = pressedNow.has(uid);
  repaint(`entry ${uid}`, () => {
    const el = $(`#list .entry[data-uid="${CSS.escape(uid)}"]`), r = S.byUid.get(uid);
    if (el && r) el.outerHTML = entryHtml(r, thump);
  });
}

/* ---------------- register ---------------- */
/* Words are looked for in everything, whatever the two buttons say. `only`: while searching, the user asked for the latest
   fetch alone. Once the box is empty, the buttons' own choice is back. */
const found = { only: false, all: 0, run: 0 };
const words = () => $("#q").value.trim();
const scopeNow = () => (!words() ? S.scope : found.only ? "run" : "all");
function syncScope() { $$("#scopeSeg button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.scope === scopeNow()))); }
const hasFilters = () => !!($("#q").value.trim() || $("#fReg").value || $("#fTopic").value || $("#fOwner").value);

let loadNo = 0, listed = false;  // listed: the register has been shown once
/** results() for the filters on screen, never older than the last change made here. Null once a later load has started. */
async function askResults(no, status, watch) {
  for (;;) {
    const w = writes;
    await queue;  // read our own writes
    const res = await S.api.results($("#q").value.trim(), $("#fReg").value, $("#fTopic").value, scopeNow(), S.showNoise,
      status, $("#fOwner").value, watch);
    if (words() && no === loadNo) {  // how many of them the other half of the choice holds
      const other = await S.api.results(words(), $("#fReg").value, $("#fTopic").value, found.only ? "all" : "run", S.showNoise, status, $("#fOwner").value, watch);
      const n = other.rows.length;
      Object.assign(found, found.only ? { all: n, run: res.rows.length } : { all: res.rows.length, run: n });
    }
    await released();
    if (no !== loadNo) return null;
    if (w === writes) return res;
  }
}
async function loadRegister() {
  const no = ++loadNo;
  flushDraft();
  if (!words()) found.only = false;
  syncScope();
  if (S.tab === "watch" && !S.boot.settings.watchTerms?.length) S.tab = "open";
  const watch = S.tab === "watch", asked = ["fReg", "fTopic", "fOwner"].map((id) => [id, $(`#${id}`).value]);
  let res;
  $("#list").setAttribute("aria-busy", "true");  // the rows there stay until the new ones are here
  const slow = listed ? 0 : setTimeout(() => { if (no === loadNo) { $("#empty").hidden = true; $("#list").innerHTML = N.ghost(6); } }, 150);
  try { res = await askResults(no, watch ? "" : S.tab, watch); }
  catch (e) {
    if (no === loadNo) { $("#list").removeAttribute("aria-busy"); if (!listed) $("#list").innerHTML = ""; }
    if (no === loadNo) toast(`<b>The register couldn't be read.</b> ${esc(e.message)}`, 12000);
    return;
  } finally { clearTimeout(slow); }
  if (!res) return;  // a later keystroke has already asked again
  listed = true;
  $("#list").removeAttribute("aria-busy");
  S.stale = false;
  S.rows = res.rows;
  S.byUid = new Map(res.rows.map((r) => [r.uid, r]));
  S.hasHistory = res.hasHistory;
  S.regulatorsInHistory = res.regulators;
  S.counts = { all: 0, open: 0, action: 0, noted: 0, irrelevant: 0, watch: 0, ...res.counts };
  S.owners = res.owners || [];
  S.picks = new Set([...S.picks].filter((u) => S.byUid.has(u)));
  fillSelect($("#fReg"), res.regulators, "All regulators");
  fillSelect($("#fTopic"), res.topics, "All topics");
  fillOwners();
  // A filter whose last entry has gone falls back to "All"; these rows were asked for with the old one.
  if (asked.some(([id, v]) => v && !sameText(v, $(`#${id}`).value))) return loadRegister();
  if (!hasFilters() && (S.tab === "open" || S.tab === "")) S.newOpen = res.rows.filter((r) => r.new && isOpen(r)).length;
  if (S.view === "register") {
    if (S.sel && !S.byUid.has(S.sel) && !S.cur) S.sel = null;
    if (S.cur && S.byUid.has(S.cur.uid)) {
      S.cur = S.byUid.get(S.cur.uid);
      paintFields(draft ? {} : S.cur);
      settleFields();
    }
  }
  const note = $("#noiseNote"), linked = res.hidden || S.showNoise;
  note.innerHTML = res.hidden ? `${plural(res.hidden, "event, course, student or admin notice")} hidden. <button class="linkish" id="noiseBtn">Show them</button>`
    : S.showNoise ? `Showing events, courses, student and admin notices. <button class="linkish" id="noiseBtn">Hide them</button>` : "";
  if (linked) $("#noiseBtn").onclick = () => { S.showNoise = !S.showNoise; loadRegister(); };
  renderList();
  paintCounts();
  paintPicks();
}

/** Pick up statuses, owners, dates and notes edited in Excel meanwhile, without reloading: rows keep their place. */
let syncDue = false;  // asked for while something was being typed or saved: commit() runs it afterwards
async function syncFromTracker() {
  syncDue = !!draft;
  if (draft) return;
  if (S.view !== "register") { S.stale = true; loadDeadlines(); return; }
  if (!S.rows.length) { loadRegister(); return; }
  const no = loadNo, w = writes;
  let res;
  try { await queue; res = await S.api.results($("#q").value.trim(), $("#fReg").value, $("#fTopic").value, scopeNow(), S.showNoise, "", $("#fOwner").value, false); }
  catch { return; }
  await released();
  if (no !== loadNo || S.view !== "register") { S.stale ||= S.view !== "register"; return; }  // a full load has seen to it, or will
  if (w !== writes || draft) { if (draft) syncDue = true; else syncFromTracker(); return; }
  let changed = false;
  for (const f of res.rows) {
    const r = S.byUid.get(f.uid), news = r && ["status", "owner", "due", "notes"].filter((k) => (r[k] || "") !== (f[k] || ""));
    if (!news?.length) continue;
    changed = true;
    for (const k of news) r[k] = f[k];
    repaintEntry(r);
    if (S.cur?.uid === r.uid) { Object.assign(S.cur, r); paintFields(Object.fromEntries(news.map((k) => [k, r[k]]))); settleFields(); }
  }
  if (!changed) return;
  S.counts = { ...S.counts, ...res.counts };
  S.owners = res.owners || [];
  fillOwners();
  paintCounts();
  loadDeadlinesSoon();
}

function fillSelect(sel, values, allLabel) {
  const cur = sel.value;
  sel.innerHTML = `<option value="">${allLabel}</option>` + values.map((v) => `<option>${esc(v)}</option>`).join("");
  sel.value = values.find((v) => sameText(v, cur)) ?? "";
}
function fillOwners() {
  fillSelect($("#fOwner"), S.owners, "All owners");
  $("#fOwner").hidden = !S.owners.length;
  $("#ownerList").innerHTML = S.owners.map((o) => `<option value="${esc(o)}"></option>`).join("");
}

function paintCounts() {
  const c = S.counts, box = $("#tabs");
  const tabs = TABS.filter((t) => t.value !== "watch" || S.boot.settings.watchTerms?.length);
  if (box.children.length !== tabs.length) {
    box.innerHTML = tabs.map((t) => `<button role="radio" data-tab="${esc(t.value)}">${t.label}<span></span></button>`).join("");
  }
  [...box.children].forEach((b, i) => {
    b.setAttribute("aria-checked", String(tabs[i].value === S.tab));
    b.lastChild.textContent = S.hasHistory ? (c[tabs[i].count] || 0).toLocaleString("en-IN") : "";
  });
  $("#navRegister").textContent = S.newOpen > 0 ? `${S.newOpen.toLocaleString("en-IN")} new` : "";
  paintProgress(c.all || 0, c.open || 0);
}
/** How much is marked, as a bar that grows with every stamp. It is changed in place, or it could not move. */
function paintProgress(all, open) {
  const box = $("#regSub"), where = scopeNow() === "run" ? "in the latest fetch" : "fetched so far";
  if (S.hasHistory && words()) {  // a search says what it found, and where
    box.innerHTML = found.only ? `<b>${found.run.toLocaleString("en-IN")} found in the latest fetch</b>${found.all > found.run ? `, ${found.all.toLocaleString("en-IN")} in everything. <button class="linkish" data-found="all">Show all ${found.all.toLocaleString("en-IN")}</button>` : "."}`
      : `<b>${found.all.toLocaleString("en-IN")} found</b>${found.all ? found.run === found.all ? ", all in the latest fetch." : found.run ? `, ${found.run.toLocaleString("en-IN")} of them in the latest fetch. <button class="linkish" data-found="run">Show only ${found.run === 1 ? "that one" : `those ${found.run.toLocaleString("en-IN")}`}</button>` : ", none of them in the latest fetch." : ""}`;
    return;
  }
  if (!S.hasHistory || !all) { box.textContent = S.hasHistory ? `No entries ${where}` : "Nothing fetched yet."; return; }
  if (!$(".meter", box)) box.innerHTML = `<span class="meter"><i><b style="width:0"></b></i><span></span></span>`;
  const done = all - open;
  $(".meter b", box).style.width = `${done === all ? 100 : Math.min(99, (done / all) * 100)}%`;
  $(".meter span", box).textContent = `${done.toLocaleString("en-IN")} of ${all.toLocaleString("en-IN")} marked, ${where}`;
}
/** The last open entry is stamped: once the stamp has been seen, the list gives way to what was done. */
let doneTimer;
function watchForDone() {
  clearTimeout(doneTimer);
  const done = () => S.view === "register" && S.tab === "open" && S.rows.length > 0 && !(S.counts.open > 0);
  if (done()) doneTimer = setTimeout(() => { if (done() && !draft) loadRegister(); }, 900);
}

/** Only what a person pressed. fresh: just now, so it lands with the thump. */
function stampsFor(r, fresh = false) {
  const label = STATUS_LABEL[r.status], cls = { Action: "is-action", Noted: "is-noted", "Not relevant": "is-irrelevant" }[label];
  return cls ? `<span class="stamp ${cls}${fresh ? " is-fresh" : ""}">${label}</span>` : "";
}
/** The date to meet and the hint in the title are the same kind of thing, so they look the same. Late is the only red. */
function dueFlag(r) {
  if (!r.due) return r.tags.includes("Deadline / Extension") && !isDone(r) ? `<span class="pill is-warn">Deadline or extension</span>` : "";
  const n = daysUntil(r.due), when = dayMonth(parseISO(r.due));
  if (isDone(r)) return `<span>Due ${when}</span>`;
  if (n < 0) return `<span class="pill is-bad">Overdue since ${when}</span>`;
  return `<span class="pill is-warn">Due ${n === 0 ? "today" : n === 1 ? "tomorrow" : when}</span>`;
}
/** Stamped since the list was loaded: it stays put, greyed, until the list is next loaded. */
function isSettled(r) { return S.tab === "open" ? !isOpen(r) : !!S.tab && S.tab !== "watch" && r.status !== S.tab; }

function entryHtml(r, thump = false) {
  const c = tabColor(r.regulator);
  const topics = r.tags.filter((t) => t !== "Deadline / Extension" && t !== "Key change").slice(0, 2).join(", ");
  const key = r.tags.includes("Key change") ? `<span class="flag-key">Key change</span>` : "";
  const watch = r.watch?.length ? `<span class="flag-watch">Watching ${esc(r.watch.join(", "))}</span>` : "";
  const also = r.also.length ? `<span>Also via ${esc([...new Set(r.also.map((a) => a.regulator || a.source))].join(", "))}</span>` : "";
  const picked = S.picks.has(r.uid);
  const fresh = isOpen(r) && r.new;  // new to you: it goes with the first mark
  return `<article class="entry${S.sel === r.uid ? " is-selected" : ""}${picked ? " is-picked" : ""}${fresh ? " is-new" : ""}${isSettled(r) ? " is-settled" : ""}" role="option"
      aria-selected="${picked}" id="e_${esc(r.uid)}" data-uid="${esc(r.uid)}" style="--tab:${c}">
    <span class="pick" aria-hidden="true"><i></i></span>
    <span class="tab"></span>
    <div class="who"><div class="reg">${esc(r.regulator)}</div><div class="type">${esc(r.type)}</div></div>
    <div class="what">
      <div class="title">${fresh ? `<span class="dot"></span><span class="vh">New. </span>` : ""}${N.whole(r.title)}</div>
      <div class="sub">${r.late && isOpen(r) ? `<span class="pill is-warn">Posted late</span>` : ""}${dueFlag(r)}${r.ref ? `<span class="ref">${esc(r.ref)}</span>` : ""}${key}${watch}${r.owner ? `<span class="owner">${esc(r.owner)}</span>` : ""}${topics ? `<span>${esc(topics)}</span>` : ""}${also}</div>
      ${r.snippet ? `<div class="snip">${snippetHtml(r.snippet)}</div>` : ""}
    </div>
    <div class="mark-col">${stampsFor(r, thump)}</div>
  </article>`;
}

function renderList() {
  const list = $("#list"), empty = $("#empty");
  empty.hidden = S.rows.length > 0;
  if (!S.rows.length) { list.innerHTML = ""; renderEmpty(empty); return; }
  const groups = new Map();
  for (const r of S.rows) {
    const k = r.date || "undated";
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(r);
  }
  let html = "";
  for (const [k, rows] of groups) {
    const head = k === "undated" ? "No date given" : dayHeading(parseISO(k));
    html += `<div class="group-day" role="presentation" style="--n:${rows.length}"><h2 class="day" role="presentation">${esc(head)}<small>${rows.length}</small></h2>${rows.map((r) => entryHtml(r)).join("")}</div>`;
  }
  list.innerHTML = html;
}

function renderEmpty(box) {
  const tab = TABS.find((t) => t.value === S.tab), n = S.counts.all || 0, run = scopeNow() === "run";
  const clear = () => { for (const id of ["q", "fReg", "fTopic", "fOwner"]) $(`#${id}`).value = ""; loadRegister(); };
  const goTab = (t) => { S.tab = t; loadRegister(); };
  const goAll = () => { if (words()) found.only = false; else S.scope = "all"; syncScope(); loadRegister(); };
  const c = S.counts, done = [c.action && `${c.action.toLocaleString("en-IN")} Action`, c.noted && `${c.noted.toLocaleString("en-IN")} Noted`, c.irrelevant && `${c.irrelevant.toLocaleString("en-IN")} Not relevant`].filter(Boolean).join(", ");
  let head, text, act = null, also = null;
  if (!S.hasHistory) {
    [head, text, act] = ["Nothing in the register yet", `Choose how far back to look in the sidebar, then fetch updates from the ${sourcesOn()} sources that are switched on.`, ["Fetch updates", startFetch]];
  } else if (n && S.tab === "open") {
    [head, text, act] = hasFilters()
      ? ["Nothing open here", `${n === 1 ? "The one entry" : `All ${entries(n)}`} matching these filters ${n === 1 ? "has" : "have"} been marked.`, [`Show ${n === 1 ? "it" : `all ${n.toLocaleString("en-IN")}`}`, () => goTab("")]]
      : ["Nothing left to review", `${n.toLocaleString("en-IN")} marked: ${done || "none open"}.`, run ? ["Look at everything", goAll] : ["Show all entries", () => goTab("")]];
    if (c.action) also = [c.action === 1 ? "Show the one marked Action" : `Show the ${c.action.toLocaleString("en-IN")} marked Action`, () => goTab(ACTION)];
  } else if (n && S.tab) {
    [head, text, act] = S.tab === "watch" ? ["No watchlist matches", "None of these entries mention a word on your watchlist.", null]
      : [`Nothing marked ${tab.label}`, `None of the ${entries(n)} ${hasFilters() ? "matching these filters" : run ? "in the latest fetch" : "fetched so far"} ${n === 1 ? "is" : "are"} marked ${tab.label}.`, run ? ["Look at everything", goAll] : null];
  } else if (hasFilters()) {
    [head, text, act] = run ? ["No match in the latest fetch", "Earlier entries may match.", ["Search everything", goAll]]
      : ["No entries match", "Try a different search, regulator or topic.", ["Clear filters", clear]];
  } else [head, text, act] = ["No entries", run ? "The latest fetch brought in nothing for the register." : "Nothing to show.", run ? ["Look at everything", goAll] : null];
  box.innerHTML = `<h3>${esc(head)}</h3><p>${esc(text)}</p><div class="empty-acts">${[also, act].filter(Boolean).map((x) => `<button class="btn${x === also || !S.hasHistory ? "" : " btn-quiet"}">${esc(x[0])}</button>`).join("")}</div>`;
  $$("button", box).forEach((b, i) => (b.onclick = [also, act].filter(Boolean)[i][1]));
}

/* ---------------- selection ---------------- */
const activeRows = () => ({ deadlines: S.dlShown, register: S.rows, today: S.todayRows }[S.view] || []);
const activeMap = () => ({ deadlines: S.dlByUid, register: S.byUid }[S.view] || S.other);
const activeList = () => $({ deadlines: "#dlList", register: "#list" }[S.view] || `#view-${S.view}`);
const drawerOpen = () => $("#drawer").classList.contains("is-open");
const overlay = window.matchMedia("(max-width: 1179px)");  // the pane lies over the page (same width as in app.css)
/** Controls under the pane must not take focus or clicks. Outside the two lists, a click beside the pane closes it. */
function syncOverlay() {
  const on = overlay.matches && drawerOpen(), lists = S.view === "register" || S.view === "deadlines";
  $$(".view").forEach((v) => (v.inert = on && !lists && v.id === `view-${S.view}`));
  $$("#view-register .head-tools, #view-register .filters, #tabs, #bulk, .foot-note").forEach((el) => (el.inert = on));
}
overlay.addEventListener("change", syncOverlay);

/** Move the cursor. The pane follows if it is open, or opens when asked to. */
function select(uid, { open = false, scroll = false } = {}) {
  S.sel = uid;
  $$("[data-uid].is-selected").forEach((e) => e.classList.remove("is-selected"));
  const list = activeList(), el = uid && $(`[data-uid="${CSS.escape(uid)}"]`, list);
  if (uid && (open || drawerOpen())) {
    if (!activeMap().get(uid)) { openUpdate(uid); return; }
    const top = el && !drawerOpen() ? el.getBoundingClientRect().top : null;
    openDrawer(activeMap().get(uid));
    if (top !== null) list.scrollTop += el.getBoundingClientRect().top - top;  // titles re-wrap beside the pane; keep the row under the pointer
  }
  if (!el) { activeList()?.removeAttribute("aria-activedescendant"); return; }
  el.classList.add("is-selected");
  if (el.id) activeList().setAttribute("aria-activedescendant", el.id);
  if (scroll || open) el.scrollIntoView({ block: "nearest" });
}
function moveSel(delta) {
  const uids = activeRows().map((r) => r.uid);
  if (!uids.length) return;
  const i = uids.indexOf(S.sel);
  select(uids[i < 0 ? 0 : Math.min(uids.length - 1, Math.max(0, i + delta))], { scroll: true });
}
const current = () => activeRows().find((r) => r.uid === S.sel) || S.cur;  // only what is on screen can be stamped
/** The cursor must not rest on an entry that has left Deadlines, unless the pane still shows it. */
function dropHiddenSel() { if (S.view === "deadlines" && S.sel && !S.cur && !S.dlShown.some((r) => r.uid === S.sel)) S.sel = null; }

function pick(uid, on = !S.picks.has(uid)) {
  on ? S.picks.add(uid) : S.picks.delete(uid);
  S.anchor = uid;
  paintPicks();
}
function pickRange(uid) {
  const uids = S.rows.map((r) => r.uid), a = uids.indexOf(S.anchor || S.sel), b = uids.indexOf(uid);
  if (a < 0) { pick(uid, true); return; }
  uids.slice(Math.min(a, b), Math.max(a, b) + 1).forEach((u) => S.picks.add(u));  // the anchor stays, so the range can be redrawn
  paintPicks();
}
const clearPicks = () => { S.picks.clear(); S.anchor = null; paintPicks(); };
function paintPicks() {
  const n = S.picks.size, bar = $("#bulk");
  if (n && overlay.matches && drawerOpen()) closeDrawer();  // it would cover the bulk bar
  $$("#list .entry").forEach((e) => {
    const on = S.picks.has(e.dataset.uid);
    e.classList.toggle("is-picked", on);
    e.setAttribute("aria-selected", String(on));
  });
  $("#list").classList.toggle("is-picking", n > 0);
  bar.hidden = !n;
  if (!n) { $("#bulkForm").reset(); syncBulk(); }
  $("#bulkCount").textContent = `${n.toLocaleString("en-IN")} selected`;
  $("#bulkAll").hidden = n >= S.rows.length;
  $("#bulkAll").textContent = `Select all ${S.rows.length.toLocaleString("en-IN")}`;
}
function syncBulk() { $("#bulkSet").disabled = !$("#bulkOwner").value.trim() && !$("#bulkDue").value; }
const pickedRows = () => S.rows.filter((r) => S.picks.has(r.uid));

/* ---------------- triage ---------------- */
let pressedNow = new Set();  // entries whose stamp is landing in this very repaint
async function stamp(rows, status, said) {
  await flushDraft();
  const label = STATUS_LABEL[status], many = rows.length > 1;
  if (status && rows.length <= 8) pressedNow = new Set(rows.map((r) => r.uid));
  const saved = commit(rows.map((r) => r.uid), { status }, said || (status ? `${many ? `${entries(rows.length)} marked` : "Marked"} <b>${esc(label)}</b>.` : "Mark removed."));
  pressedNow = new Set();
  return saved;
}
function stampKey(n) {
  const status = S.boot.statuses[n - 1];
  if (!status) return;
  if (S.view === "register" && S.picks.size) { stamp(pickedRows(), status); clearPicks(); return; }
  const r = current();
  if (!r) return;
  if (r.status !== status) stamp([r], status);
  moveSel(1);
}
function setDue(r, due) { flushDraft(); return commit([r.uid], { due }, `Due date set to <b>${shortDate(parseISO(due))}</b>.`); }
/** The date in the title is not one to meet: stop suggesting it. */
async function dismissTip(r) {
  await flushDraft();
  const { uid, suggestedDue: tip } = r;
  const set = async (on) => {
    const put = (v) => {
      for (const row of new Set([S.byUid.get(uid), S.dlByUid.get(uid), S.other.get(uid), S.cur?.uid === uid ? S.cur : null])) if (row) row.suggestedDue = v;
      if (S.view === "deadlines") renderDeadlines();
      if (S.cur?.uid === uid) paintDue();
    };
    writes++;
    put(on ? "" : tip);
    try { await enqueue(() => S.api.dismiss_suggestion([uid], on)); }
    catch (e) { put(on ? tip : ""); throw e; }
  };
  const step = { uids: [uid], run: () => set(false) };
  remember(step, `${shortDate(parseISO(tip))} is no longer suggested.`);
  try { await set(true); }
  catch (e) {
    const i = undoStack.indexOf(step); if (i >= 0) undoStack.splice(i, 1);
    toast(`<b>Not saved.</b> ${esc(e.message)}`, 10000);
  }
  if (S.view !== "register") S.stale = true;
}
async function copySummary(rows) {
  if (!rows.length) return;
  await flushDraft();
  try {
    await queue;
    const ok = await copyText(await S.api.share_text(rows.map((r) => r.uid)));
    toast(ok ? `Copied ${rows.length > 1 ? `a summary of ${entries(rows.length)}` : "the summary"}, ready to paste.` : "The summary couldn't be copied.");
  } catch (e) { toast(`<b>Not copied.</b> ${esc(e.message)}`); }
}

/* ---------------- deadlines ---------------- */
let dlNo = 0;
/** Fetch deadlines. repaint = false only refreshes the nav count, so a row just marked done stays under the cursor. */
async function loadDeadlines(repaint = true) {
  const no = ++dlNo;
  let res;
  try {
    for (let w = -1; w !== writes;) { w = writes; await queue; res = await S.api.deadlines(); await released(); }  // as in askResults()
  } catch (e) {
    if (repaint && S.view === "deadlines") toast(`<b>Dates from updates couldn't be read.</b> ${esc(e.message)}`, 10000);
    return;
  }
  if (no !== dlNo) return;
  const late = res.rows.filter((r) => daysUntil(r.due) < 0).length;
  $("#navDeadlines").textContent = late ? `${late.toLocaleString("en-IN")} overdue` : "";
  S.lateDates = late;
  window.Today?.paintNav?.();
  if (!repaint && S.view === "deadlines") return;
  S.dl = [...res.rows, ...res.suggested];
  S.dlByUid = new Map(S.dl.map((r) => [r.uid, r]));
  if (S.view !== "deadlines") return;
  if (S.cur && S.dlByUid.has(S.cur.uid)) { S.cur = S.dlByUid.get(S.cur.uid); paintFields(draft ? {} : S.cur); settleFields(); }
  renderDeadlines();
}
const loadDeadlinesSoon = debounce(() => loadDeadlines(false), 400);

function relDay(n) {
  if (n === 0) return "Today";
  if (n === 1) return "Tomorrow";
  return n < 0 ? `${plural(-n, "day")} late` : `In ${n} days`;
}
function deadlineSub(r) {
  return `<span class="reg">${esc(r.regulator)}</span>${r.ref ? `<span class="ref">${esc(r.ref)}</span>` : ""}${r.owner ? `<span class="owner">${esc(r.owner)}</span>` : r.due ? "<span>No owner</span>" : ""}`;
}
function deadlineHtml(r, suggested) {
  const c = tabColor(r.regulator), date = suggested ? r.suggestedDue : r.due, n = daysUntil(date), done = isDone(r);
  const act = done ? stampsFor({ ...r, new: false, late: false })
    : suggested ? `<button class="btn btn-quiet btn-small" data-act="accept" title="Set ${shortDate(parseISO(date))} as the due date">Set due date</button><button class="linkish" data-act="dismiss">Not a deadline</button>`
    : `<button class="btn btn-quiet btn-small" data-act="done" title="Mark as Noted">Mark done</button>`;
  return `<article class="entry is-deadline${S.sel === r.uid ? " is-selected" : ""}${done ? " is-settled" : ""}" role="listitem" id="d_${esc(r.uid)}"
      data-uid="${esc(r.uid)}" style="--tab:${c};--tab-text:${c}">
    <span class="tab"></span>
    <div class="who"><div class="due">${dayMonth(parseISO(date))}</div><div class="type${n < 0 && !done ? " is-late" : ""}">${relDay(n)}</div></div>
    <div class="what">
      <div class="title">${N.whole(r.title)}</div>
      <div class="sub">${deadlineSub(r)}</div>
    </div>
    <div class="mark-col">${act}</div>
  </article>`;
}
function renderDeadlines() { repaint("deadlines", paintDeadlines); }
function paintDeadlines() {
  const byDue = (a, b) => (a.due || a.suggestedDue).localeCompare(b.due || b.suggestedDue);
  const dated = S.dl.filter((r) => r.due).sort(byDue);
  const tips = S.dl.filter((r) => !r.due && r.suggestedDue && daysUntil(r.suggestedDue) >= 0).sort(byDue);
  S.dlShown = [...dated, ...tips];  // S.dl also keeps rows whose date was just cleared, for Undo
  dropHiddenSel();
  const week = parseISO(S.boot.today); week.setDate(week.getDate() + 7);
  const groups = [
    ["Overdue", "", dated.filter((r) => daysUntil(r.due) < 0)],
    ["This week", `to ${week.getDate()} ${MONTHS[week.getMonth()]}`, dated.filter((r) => { const n = daysUntil(r.due); return n >= 0 && n <= 7; })],
    ["Later", "", dated.filter((r) => daysUntil(r.due) > 7)],
    ["Suggested from titles", "check the document before you set one", tips],
  ];
  $("#dlList").innerHTML = groups.filter((g) => g[2].length).map(([head, note, rows]) =>
    `<div class="group-day" role="presentation" style="--n:${rows.length}"><h2 class="day${head === "Overdue" ? " is-late" : ""}" role="presentation"><span>${head}${note ? ` <em>${note}</em>` : ""}</span><small>${rows.length}</small></h2>${
      rows.map((r) => deadlineHtml(r, rows === tips)).join("")}</div>`).join("");
  const live = dated.filter((r) => !isDone(r)), late = live.filter((r) => daysUntil(r.due) < 0).length;
  const soon = live.filter((r) => { const n = daysUntil(r.due); return n >= 0 && n <= 7; }).length;
  $("#dlSub").textContent = live.length ? [late && `${late} overdue`, soon && `${soon} due this week`, live.length - late - soon && `${live.length - late - soon} later`].filter(Boolean).join(", ")
    : "No due dates set yet.";
  $("#dlEmpty").hidden = dated.length + tips.length > 0;
}
/* A double click opens the entry its first click landed on: the pane opening beside the list can move the rows. */
let lastClick = null;
function openClicked() { const r = lastClick && activeMap().get(lastClick); if (r) S.api.open_url(r.url); }

function bindDeadlines() {
  const list = $("#dlList");
  list.addEventListener("click", (e) => {
    const el = e.target.closest(".entry"), b = e.target.closest("[data-act]");
    if (!el) return;
    lastClick = b ? null : e.detail > 1 ? lastClick : el.dataset.uid;
    if (!b) { if (e.detail < 2) select(el.dataset.uid, { open: true }); return; }
    if (e.detail > 1) return;  // the list has moved up; a double click must not hit the next row
    const r = S.dlByUid.get(el.dataset.uid), i = $$("[data-act]", list).indexOf(b);
    if (b.dataset.act === "done") stamp([r], NOTED);
    else if (b.dataset.act === "dismiss") dismissTip(r);
    else setDue(r, r.suggestedDue);
    const next = $$("[data-act]", list);
    (e.detail === 0 && next.length ? next[Math.min(i + (b.dataset.act === "accept"), next.length - 1)] : list).focus({ preventScroll: e.detail !== 0 });
  });
  list.addEventListener("dblclick", openClicked);
}

/* ---------------- reading pane ---------------- */
/* Typed text waits 600 ms, and is tied to its own row: moving on, closing or losing focus saves it at once. */
let draft = null, draftTimer;
let entered = null;  // {uid, prev}: owner and due date as they were when the field was entered, for Undo
function edit(change) {
  if (!S.cur) return;
  const uid = S.cur.uid, keys = Object.keys(change).filter((k) => k !== "notes");
  if (entered?.uid !== uid) entered = { uid, prev: {} };
  for (const k of keys) entered.prev[k] ??= liveRow(uid)?.[k] || "";
  if (draft && draft.uid !== S.cur.uid) flushDraft();
  draft ||= { uid: S.cur.uid, changes: {} };
  Object.assign(draft.changes, change);
  paintSaved("");
  clearTimeout(draftTimer);
  draftTimer = setTimeout(flushDraft, 600);
}
/** The owner or the due date is left: one step for Undo, however long the typing took. Notes have the box's own undo. */
function fieldLeft(k) {
  const uid = entered?.uid, was = entered?.prev[k];
  if (was === undefined) return;
  delete entered.prev[k];
  const now = liveRow(uid)?.[k] || "";
  if (now === was) return;
  const back = [{ uid, prev: { [k]: was } }];
  remember({ uids: [uid], run: () => revert(back) }, k === "due" ? (now ? `Due date set to <b>${shortDate(parseISO(now))}</b>.` : "Due date removed.") : now ? `Owner set to <b>${esc(now)}</b>.` : "Owner removed.");
}
/** Save what is being typed, here and in Work. */
async function flushDraft() {
  const work = window.Work?.flush?.();
  clearTimeout(draftTimer);
  if (!draft) return work;
  const { uid, changes } = draft;
  draft = null;
  if ("owner" in changes) changes.owner = changes.owner.trim();
  const ok = await commit([uid], changes);
  if (S.cur?.uid === uid && !draft) paintSaved(ok === "joined" ? "This note was also changed in Excel. Both texts are kept." : ok ? "Saved. The Excel tracker picks this up next time you open it." : "Not saved. Edit the text to try again.", !ok);
  await work;
}
/** Python calls this before the window closes: answers that are ticked are saved then too. */
async function beforeQuit() { await Promise.all([flushDraft(), window.Questions.flush()]); }
function paintSaved(text, bad = false) { $("#dSaved").textContent = text; $("#dSaved").classList.toggle("is-bad", bad); }

function openDrawer(r) {
  if (!r) return;
  const d = $("#drawer"), same = S.cur?.uid === r.uid;
  if (!same) flushDraft();
  if (!d.classList.contains("is-open")) S.opener = document.activeElement;
  S.cur = r;
  d.style.setProperty("--tab-text", tabColor(r.regulator));
  $("#dMeta").innerHTML = `<b>${esc(r.regulator)}</b><span>${esc(r.type || "Update")}</span><span>${r.date ? shortDate(parseISO(r.date)) : "No date given"}</span>${r.late ? `<span class="pill is-warn">Posted late</span>` : ""}`;
  $("#dTitleTxt").textContent = r.title;
  $("#dRef").textContent = r.ref || "";
  $("#dRefLine").hidden = !r.ref;
  $("#dPdf").disabled = !r.pdf;
  const snip = $("#dSnip");
  snip.hidden = !r.snippet;
  snip.innerHTML = r.snippet ? `Found in the PDF: ${snippetHtml(r.snippet)}` : "";
  if (!same) { paintFields(r, true); noteShown(r); paintSaved(""); $(".drawer-inner").scrollTop = 0; loadMatches(r); noteOpened(r); }
  $("#dTagsBlock").hidden = !r.tags.length;
  $("#dTags").innerHTML = r.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("");
  $("#dAlsoBlock").hidden = !r.also.length;
  $("#dAlso").innerHTML = r.also.map((a, i) => `<li><span>${esc(a.source)}</span>${a.url ? `<button data-i="${i}">Open</button>` : ""}</li>`).join("");
  $$("#dAlso button").forEach((b) => (b.onclick = () => S.api.open_url(r.also[Number(b.dataset.i)].url)));
  $("#dSource").textContent = `Source: ${r.source}`;
  const uids = activeRows().map((x) => x.uid), i = uids.indexOf(r.uid);
  $("#dPrev").disabled = i <= 0;
  $("#dNext").disabled = i < 0 || i >= uids.length - 1;
  $("#dPrev").hidden = $("#dNext").hidden = i < 0;
  d.inert = false;
  d.classList.add("is-open");
  $(".app").classList.add("has-drawer");
  syncOverlay();
}
/** Repaint only the named fields, so a stamp never disturbs text being typed. fresh: the pane now shows another entry. */
function paintFields(f, fresh = false) {
  const r = S.cur;
  if ("status" in f) {
    const box = $("#stamps");
    if (!box.children.length) box.innerHTML = S.boot.statuses.map((s, i) => `<button role="radio" data-s="${esc(s)}" title="Key ${i + 1}" aria-keyshortcuts="${i + 1}">${STATUS_LABEL[s] || esc(s)}<kbd aria-hidden="true">${i + 1}</kbd></button>`).join("");
    [...box.children].forEach((b) => {
      const on = b.dataset.s === r.status;
      b.setAttribute("aria-checked", String(on));
      b.classList.toggle("is-fresh", on && !fresh && pressedNow.has(r.uid));
    });
  }
  const put = (el, v) => {
    const half = el.validity.badInput;  // a half-typed date reads as "" yet still shows
    if (!fresh && el === document.activeElement && (draft || half || el.id !== "dDue")) return;
    if (half) el.value = "2000-01-01";  // setting "" over "" would not clear it
    if (el.value !== v) el.value = v;
  };
  if ("owner" in f && (fresh || $("#dOwner").value.trim() !== r.owner)) put($("#dOwner"), r.owner || "");
  if ("notes" in f) put($("#dNotes"), r.notes || "");
  if ("due" in f) put($("#dDue"), r.due || "");
  if (fresh || "due" in f || "status" in f) paintDue();
}
function paintDue() { repaint("due", () => S.cur && paintDueHint(S.cur)); }
function paintDueHint(r) {
  const hint = $("#dDueHint");
  delete hint.dataset.odd;
  const tip = r.suggestedDue && r.suggestedDue !== r.due;
  const n = r.due ? daysUntil(r.due) : 0, late = r.due && n < 0 && !isDone(r);
  hint.classList.toggle("is-late", !!late);
  hint.innerHTML = tip ? `From the title: <button type="button" class="linkish" id="dUse">Use ${shortDate(parseISO(r.suggestedDue))}</button> <button type="button" class="linkish" id="dNotDue">Not a deadline</button>`
    : r.due && !isDone(r) ? esc(relDay(n)) : "";
  if (tip) {
    $("#dUse").onclick = () => { setDue(r, r.suggestedDue); $("#dDue").focus(); };
    $("#dNotDue").onclick = () => { dismissTip(r); $("#dDue").focus(); };
  }
}
/** "26" typed as the year arrives as 0026. */
function fixYear(el) { if (/^00[1-9]\d-/.test(el.value)) el.value = "20" + el.value.slice(2); }
const oddDate = (el) => el.validity.badInput || (el.value !== "" && (el.value < "2000" || el.value > "2100"));
function closeDrawer() {
  const d = $("#drawer"), had = d.contains(document.activeElement);
  flushDraft();
  S.cur = null;
  d.classList.remove("is-open");
  d.inert = true;
  $(".app").classList.remove("has-drawer");
  syncOverlay();
  dropHiddenSel();
  if (had) (S.view !== "register" && S.view !== "deadlines" && S.opener?.isConnected ? S.opener : activeList()).focus({ preventScroll: true });
}

/* Which clients an update affects. The app only suggests, with the reason; a person confirms. */
const FEW = 5;  // up to here every client is listed at once
let matchNo = 0, answers = 0;  // answers: bumped by each one, so that a list asked for before it is not put in its place
let clUi = { open: false, all: false, order: [] };  // how the list of clients is left while the same entry is open
async function loadMatches(r) {
  const box = $("#dClients"), no = ++matchNo;
  box.hidden = true;
  $("#dMove").hidden = true;
  let res;
  try { res = await N.call("update_clients", r.uid); } catch (e) { console.warn(e); return; }
  if (no !== matchNo || S.cur?.uid !== r.uid) return;
  if (S.match?.uid !== r.uid) { clUi = { open: false, all: false, order: [] }; $("#dClientFind").value = ""; }
  S.match = { uid: r.uid, clients: res.clients || [], others: res.others || [] };
  orderClients();
  paintMatches();
  if (!r.tags.includes("Deadline / Extension") && !r.suggestedDue) return;
  try { res = await N.call("extension_candidates", r.uid); } catch (e) { console.warn(e); return; }
  if (no !== matchNo || S.cur?.uid !== r.uid || !res.filings?.length) return;
  S.ext = res;
  $("#dMoveText").textContent = `${res.newDate ? `This may move a due date to ${N.fmtDate(res.newDate)}.` : "This may move a due date."} ${plural(res.filings.length, "open filing")} may be affected.`;
  $("#dMove").hidden = false;
}
/** Confirmed ones first. Settled when the list is opened: a row must not move away from under the pointer when it is answered. */
function orderClients() { clUi.order = [...S.match.clients].sort((a, b) => (b.state === "yes") - (a.state === "yes")).map((c) => c.id); }
function reasons(clients) {
  const by = new Map();
  for (const c of clients) if (c.why) by.set(c.why, (by.get(c.why) || 0) + 1);
  const all = [...by].sort((a, b) => b[1] - a[1]), say = all.slice(0, 3).map(([why, n]) => (all.length > 1 ? `${why} (${n.toLocaleString("en-IN")})` : why));
  return say.join(", ") + (all.length > 3 ? ` and ${plural(all.length - 3, "other reason")}` : "");
}
function matchHead(clients) {
  const n = (s) => clients.filter((c) => (c.state || "") === s).length, yes = n("yes"), no = n("no"), open = n("");
  if (open === clients.length) return `${plural(open, "client")} may be affected`;
  const said = [yes && `${plural(yes, "client")} affected`, no && `${yes ? no.toLocaleString("en-IN") : plural(no, "client")} not affected`, open && `${open.toLocaleString("en-IN")} without an answer`];
  return said.filter(Boolean).join(", ");
}
function paintMatches() {
  const m = S.match, box = $("#dClients"), n = m.clients.length, many = n > FEW, open = m.clients.filter((c) => !c.state).length;
  const at = document.activeElement, back = box.contains(at) && at.tagName === "BUTTON" ? ["m", "id", "sum", "open"].filter((k) => at.dataset[k] !== undefined).map((k) => `[data-${k}="${CSS.escape(at.dataset[k])}"]`).join("") : "";
  box.hidden = !n && !m.others.length;
  const rest = open < n, hand = m.clients.every((c) => c.byHand), yes = m.clients.filter((c) => c.state === "yes"), told = yes.filter((c) => c.told).length;
  const sum = (act, label, more = "") => `<button type="button" class="btn btn-quiet btn-small" data-sum="${act}"${more}>${label}</button>`;
  $("#dClientSum").innerHTML = !n ? "" : !many ? `<p class="d-sum">${esc(reasons(m.clients))}${hand ? "" : ". Does it affect them?"}</p>`
    : `<p class="d-sum"><b>${matchHead(m.clients)}</b>${esc(reasons(m.clients))}${clUi.open ? ". Does it affect them?" : ""}</p>
       <div class="d-sum-b">${open ? sum("yes", rest ? (open === 1 ? "The other one too" : `Other ${open.toLocaleString("en-IN")} affected`) : "All affected") + sum("no", rest ? (open === 1 ? "Not that one" : "Others not") : "None") : ""}${sum("list", clUi.open ? "Hide the list" : open ? "Choose" : "Show the list", ` aria-expanded="${clUi.open}" aria-controls="dClientRows"`)}</div>`;
  paintClientRows();
  $("#dClientNone").hidden = n > 0;
  $("#dClientAdd").hidden = !m.others.length;
  $("#dClientAdd").textContent = n ? "Add more clients" : "Add clients";
  const write = $("#dClientWrite");
  write.hidden = !yes.length;
  write.textContent = yes.length === 1 ? `Write to ${yes[0].name}` : `Write to these ${yes.length.toLocaleString("en-IN")} clients`;
  $("#dClientTold").textContent = !told ? "" : yes.length === 1 ? `Written to on ${N.fmtDate(yes[0].told, "short")}` : `${told.toLocaleString("en-IN")} of ${yes.length.toLocaleString("en-IN")} written to`;
  if (back) ($(back, box) || $("#dClientSum button:not(:disabled)"))?.focus({ preventScroll: true });
}
function paintClientRows() {
  const m = S.match, n = m.clients.length, many = n > FEW, listed = !many || clUi.open, at = new Map(m.clients.map((c) => [c.id, c]));
  const find = $("#dClientFindBox"), more = $("#dClientMore");
  find.hidden = !listed || n <= 8;
  const q = find.hidden ? "" : $("#dClientFind").value.trim().toLowerCase();
  const rows = [...clUi.order.filter((id) => at.has(id)), ...m.clients.map((c) => c.id).filter((id) => !clUi.order.includes(id))].map((id) => at.get(id)).filter((c) => c.name.toLowerCase().includes(q));
  const shown = !listed ? [] : clUi.all || q || !many ? rows : rows.slice(0, FEW);
  $("#dClientRows").innerHTML = shown.map((c) => `<li class="${c.state === "no" ? "is-no" : ""}">
      ${N.monogram(c)}
      <button type="button" class="cl-name one-line" data-open="${esc(c.id)}" title="${esc(c.name)}${c.why ? `. ${esc(c.why)}` : ""}">${esc(c.name)}</button>
      <div class="seg is-small" role="radiogroup" aria-label="Does it affect ${esc(c.name)}?">${[["yes", "Yes"], ["no", "No"]].map(([k, label]) => `<button type="button" role="radio" data-m="${k}" data-id="${esc(c.id)}" aria-checked="${c.state === k}">${label}</button>`).join("")}</div>
    </li>`).join("") || (listed && q ? `<li class="hint">No client here is called that.</li>` : "");
  more.hidden = !listed || !many || !!q;
  more.textContent = clUi.all ? `Show the first ${FEW}` : `Show all ${n.toLocaleString("en-IN")}`;
}
async function setMatch(id, state) {
  const m = S.match, uid = m.uid, c = m.clients.find((x) => String(x.id) === String(id)), was = c.state || "";
  if (state === was) state = "";  // pressed again: no answer
  c.state = state;
  answers++;
  paintMatches();
  try {
    const { undo: token } = await N.call("match", c.id, uid, state);
    N.toast(state === "yes" ? `Affects ${c.name}.` : state ? `Doesn't affect ${c.name}.` : `No answer for ${c.name}.`, { undo: token });
    N.changed();
  } catch (e) {
    c.state = was;
    if (S.match === m) paintMatches();
    N.toast(`Not saved. ${e.message}`, { bad: true });
  }
}
/** One answer for several clients, saved together, with one Undo. */
async function saveMatches(ids, state, said) {
  const { undo } = await N.call("match_many", ids.map((clientId) => ({ clientId, uid: S.match.uid, state })));
  answers++;
  N.toast(said, { undo, keep: true });
  N.changed();
}
async function matchAll(state) {
  const ask = S.match.clients.filter((c) => !c.state);
  $$("#dClientSum [data-sum=yes], #dClientSum [data-sum=no]").forEach((b) => (b.disabled = true));
  try { await saveMatches(ask.map((c) => c.id), state, `${state === "yes" ? "Affects" : "Doesn't affect"} ${plural(ask.length, "client")}.`); }
  catch (e) { N.toast(`Not saved. ${e.message}`, { bad: true }); paintMatches(); }
}
/** The clients the update was not matched to: tick as many as it affects. */
function addClients() {
  const others = S.match.others, picks = new Set(), uid = S.match.uid;
  const dlg = N.sheet(`<h2 id="shHead">Which clients does it affect?</h2><p>Those already listed are not shown again.</p>
    <input type="search" class="pk-q" placeholder="Find a client" aria-label="Find a client" autocomplete="off"><ul class="pk-list">${others.map((c) => `<li><label><input type="checkbox" value="${esc(c.id)}">${N.monogram(c)}<span class="one-line">${esc(c.name)}</span></label></li>`).join("")}</ul>
    <p class="note" hidden>No client is called that.</p><p class="form-error" role="alert" hidden></p><div class="sheet-actions"><button type="button" class="btn btn-quiet" data-close>Cancel</button><button class="btn" disabled></button></div>`, {
    cls: "pk-sheet",
    submit: async () => { if (S.match.uid !== uid) return dlg.close(); await saveMatches([...picks], "yes", picks.size === 1 ? `Affects ${others.find((c) => picks.has(c.id)).name}.` : `Affects ${plural(picks.size, "more client")}.`); dlg.close(); },
  });
  const find = $(".pk-q", dlg), go = $(".btn:not(.btn-quiet)", dlg), rows = $$("li", dlg);
  const sync = () => { go.disabled = !picks.size; go.textContent = picks.size ? `Add ${plural(picks.size, "client")}` : "Add"; };
  const narrow = () => { const q = find.value.trim().toLowerCase(); rows.forEach((li, i) => (li.hidden = !others[i].name.toLowerCase().includes(q))); $(".note", dlg).hidden = rows.some((li) => !li.hidden); };
  $(".pk-list", dlg).addEventListener("change", (e) => { const id = others[rows.indexOf(e.target.closest("li"))].id; e.target.checked ? picks.add(id) : picks.delete(id); sync(); });
  find.addEventListener("input", narrow);
  find.addEventListener("keydown", (e) => {   // a name typed and Enter ticks it, when only one is left
    if (e.key !== "Enter" || !find.value.trim()) return;
    e.preventDefault();
    const left = rows.filter((li) => !li.hidden), box = left[0] && $("input", left[0]);
    if (left.length === 1 && !box.checked) { box.click(); find.value = ""; narrow(); } else box?.focus();
  });
  sync(); find.focus();
}
const letters = new Map();  // texts changed by hand, by update and client, as long as the app is open
let writing = null;  // brings the open "Write to" sheet up to date
/** A short text for each client the update affects, to copy. Nothing is sent from here; the user notes what was. */
async function writeTo() {
  const uid = S.match.uid, ids = S.match.clients.filter((c) => c.state === "yes").map((c) => c.id);
  let texts;
  try { ({ texts } = await N.call("update_text", uid, ids)); } catch (e) { return N.toast(`The texts couldn't be written. ${e.message}`, { bad: true }); }
  let at = 0;
  const key = (t) => `${uid}|${t.clientId}`, told = (t) => S.match.clients.find((c) => c.id === t.clientId)?.told || "", one = texts.length === 1;
  const dlg = N.sheet(`<h2 id="shHead">Write to ${one ? esc(texts[0].name) : `${texts.length} clients`}</h2><p>Nothing is sent from here. Copy ${one ? "the text" : "each text"} into your own mail or message, then tick Sent.</p>
    <ul class="wr-list">${texts.map((t, i) => `<li><button type="button" class="wr-who" data-i="${i}">${N.monogram({ id: t.clientId, name: t.name })}<span class="one-line">${esc(t.name)}</span></button><label><input type="checkbox" data-sent="${i}"><span></span></label></li>`).join("")}</ul>
    <textarea id="wrText" rows="11" aria-label="The text" spellcheck="true"></textarea><p class="form-error" role="alert" hidden></p>
    <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-close>Close</button><button class="btn" id="wrCopy">Copy</button></div>`, {
    cls: "wr-sheet",
    submit: async () => {
      if (!(await copyText(box.value))) { box.select(); throw new Error("It couldn't be copied. The text is selected: press Ctrl+C."); }
      $("#wrCopy", dlg).textContent = "Copied";
      $(`[data-sent="${at}"]`, dlg).focus();
    },
  });
  const box = $("#wrText", dlg);
  const pick = (i) => { at = i; box.value = letters.get(key(texts[i])) ?? texts[i].text; box.scrollTop = 0; $("#wrCopy", dlg).textContent = "Copy"; $$(".wr-who", dlg).forEach((b) => b.setAttribute("aria-current", String(Number(b.dataset.i) === i))); };
  const paint = () => $$("[data-sent]", dlg).forEach((b) => { const day = told(texts[b.dataset.sent]); b.checked = !!day; b.nextElementSibling.textContent = day ? `Sent ${N.fmtDate(day, "short")}` : "Sent"; });
  box.addEventListener("input", () => { letters.set(key(texts[at]), box.value); $("#wrCopy", dlg).textContent = "Copy"; });
  dlg.addEventListener("click", (e) => { const b = e.target.closest(".wr-who"); if (b) pick(Number(b.dataset.i)); });
  dlg.addEventListener("change", async (e) => {
    if (e.target.dataset.sent === undefined) return;
    const i = Number(e.target.dataset.sent), on = e.target.checked, c = S.match.clients.find((x) => x.id === texts[i].clientId);
    try {
      const { day, undo } = await N.call("set_told", [c.id], uid, on);
      c.told = day; paint(); paintMatches();
      N.toast(on ? `${c.name}: sent today.` : `${c.name}: not sent.`, { undo });
      N.changed();
      if (on && texts[i + 1] && !told(texts[i + 1])) { pick(i + 1); $("#wrCopy", dlg).focus(); }
    } catch (x) { paint(); const p = $(".form-error", dlg); p.textContent = `Not saved. ${x.message}`; p.hidden = false; }
  });
  dlg.addEventListener("close", () => (writing = null));
  writing = paint;
  paint(); pick(0); $("#wrCopy", dlg).focus();
}
/** Moving filing dates is never automatic: the person picks the filings and confirms the date. */
function openMove() {
  const x = S.ext, groups = new Map();
  for (const f of x.filings) {
    const k = `${f.name}|${f.period}|${f.due}`;
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(f);
  }
  $("#mvTitle").textContent = x.title || S.cur?.title || "";
  $("#mvDate").value = x.newDate || "";
  $("#mvError").hidden = true;
  N.valid($("#mvDate"));
  $("#mvList").innerHTML = [...groups.values()].map((fs, g) => `<fieldset><label class="mv-g"><input type="checkbox" data-g="${g}"><span><b>${N.whole(N.withPeriod(fs[0]))}</b><small>Due ${N.fmtDate(fs[0].due)} now</small></span></label>
    ${fs.map((f) => `<label><input type="checkbox" data-i="${x.filings.indexOf(f)}" data-of="${g}">${N.monogram({ id: f.clientId, name: f.clientName })}<span>${esc(f.clientName)}</span></label>`).join("")}</fieldset>`).join("");
  syncMove();
  $("#mv").showModal();
}
const moving = () => $$("#mvList [data-i]:checked").map((b) => S.ext.filings[Number(b.dataset.i)]);
function syncMove() {
  const n = moving().length;
  $("#mvGo").disabled = !n;
  $("#mvGo").textContent = n ? `Move ${plural(n, "date")}` : "Move dates";
  $$("#mvList [data-g]").forEach((g) => {
    const of = $$(`#mvList [data-of="${g.dataset.g}"]`), on = of.filter((b) => b.checked).length;
    g.checked = on === of.length; g.indeterminate = on > 0 && on < of.length;
  });
}
async function applyMove(e) {
  e.preventDefault();
  const list = moving(), el = $("#mvDate"), err = $("#mvError");
  fixYear(el);
  const fail = (text) => { err.textContent = text; err.hidden = false; };
  if (!N.invalid($("#mvForm"), !el.value ? [[el, "Pick the new due date."]] : oddDate(el) ? [[el, "Check the year."]] : [])) return;
  const free = N.hold($("#mvGo"));
  try {
    const res = await N.call("apply_extension", S.ext.uid, list.map((f) => ({ clientId: f.clientId, key: f.key })), el.value);
    $("#mv").close();
    N.toast(`${plural(res.changed ?? list.length, "filing")} moved to ${N.fmtDate(el.value)}.`, { undo: res.undo });
    N.changed();
    if (S.cur?.uid === S.ext.uid) loadMatches(S.cur);
  } catch (x) { fail(`Not moved. ${x.message}`); }
  free();
}
function bindMatches() {
  $("#dClientRows").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.open) showView("clients", { id: S.match.clients.find((c) => String(c.id) === b.dataset.open).id });
    else setMatch(b.dataset.id, b.dataset.m);
  });
  $("#dClientSum").addEventListener("click", (e) => {
    const act = e.target.closest("[data-sum]")?.dataset.sum;
    if (act === "list") { clUi.open = !clUi.open; clUi.all = false; $("#dClientFind").value = ""; if (clUi.open) orderClients(); paintMatches(); }
    else if (act) matchAll(act);
  });
  $("#dClientMore").onclick = () => { clUi.all = !clUi.all; paintClientRows(); };
  $("#dClientFind").addEventListener("input", () => paintClientRows());
  $("#dClientAdd").onclick = addClients;
  $("#dClientWrite").onclick = writeTo;
  $("#dMoveBtn").onclick = openMove;
  $("#mvList").addEventListener("change", (e) => {
    if (e.target.dataset.g) $$(`#mvList [data-of="${e.target.dataset.g}"]`).forEach((b) => (b.checked = e.target.checked));
    syncMove();
  });
  $("#mvDate").addEventListener("input", syncMove);
  $("#mvForm").addEventListener("submit", applyMove);
  $("#mvCancel").onclick = () => $("#mv").close();
  RW.on("changed", () => { if (S.cur && drawerOpen()) refreshMatches(); });
}
/** Another client was added, or an undo ran, while the pane is open. */
async function refreshMatches() {
  const uid = S.cur.uid, no = matchNo, was = answers;
  try {
    const res = await N.call("update_clients", uid);
    if (no !== matchNo || S.cur?.uid !== uid || was !== answers) return;
    S.match = { uid, clients: res.clients || [], others: res.others || [] };
    paintMatches(); writing?.();
  } catch (e) { console.warn(e); }
}

/* ---------------- Ctrl+K ---------------- */
/* What can be opened or done from here: [title, words that also find it, what it does, icon]. The icon is a screen of the
   rail or one of PAL_ICONS. DO comes first when nothing is typed; MORE is only found by typing. */
const focusOn = (sel) => { showView("settings"); $(sel).focus(); };
const DO = [
  ["Add a notice", "new reply pdf gst income tax", () => showView("work", { add: true }), "plus"],
  ["Add a client", "new", () => N.clientForm(), "plus"],
  ["Record an event", "something happened director shares charge auditor form", () => showView("clients", { event: true }), "plus"],
  ["Create a digest", "client pdf report", () => showView("digest"), "digest"],
  ["Fetch updates", "check now", () => startFetch(), "fetch"],
  ["Undo the last change", "take back", () => (undoStack.length ? undo() : N.toast("There is nothing to undo.")), "undo"],
  ["Keyboard shortcuts", "help keys", () => $("#keys").showModal(), "keys"],
];
const GO = [
  ["Today", "", () => showView("today"), "today"], ["Work", "notices replies jobs", () => showView("work"), "work"],
  ["Calendar", "", () => showView("calendar"), "calendar"], ["Clients", "", () => showView("clients"), "clients"],
  ["Register", "", () => showView("register"), "register"], ["Dates from updates", "deadlines due register", () => showView("deadlines"), "calendar"],
  ["Digest", "pdf report", () => showView("digest"), "digest"], ["Sources", "", () => showView("sources"), "sources"], ["Settings", "", () => showView("settings"), "settings"],
];
const MORE = [
  ["Mark filings filed", "mark filed done file today", () => showView("today"), "today"],
  ["Import clients", "excel csv", () => showView("clients", { import: true }), "clients"],
  ["Theme and colours", "settings appearance dark light", () => focusOn("#looks [aria-checked=true]"), "settings"],
  ["Firm name and logo", "settings letterhead", () => focusOn("#firmName"), "settings"],
  ["Your practice", "settings practice CA CS chartered accountant company secretary areas", () => focusOn("#practiceSeg [aria-checked=true]"), "settings"],
  ["Back up or restore", "settings copy zip backup", () => focusOn("#backupBtn"), "settings"],
];
const PAL_ICONS = {
  plus: `<path d="M10 4v12M4 10h12"/>`, find: `<circle cx="8.500" cy="8.500" r="5.500"/><path d="m13 13 4 4"/>`,
  fetch: `<path d="M10 3v10M5.800 9.200 10 13.400l4.200-4.200M4 16.800h12"/>`, undo: `<path d="M7.500 4 4 7.500 7.500 11M4.300 7.500H12a4.200 4.200 0 0 1 0 8.400H8"/>`,
  keys: `<rect x="2.500" y="5" width="15" height="10.500" rx="2"/><path d="M5.800 8.200h.01M8.600 8.200h.01M11.400 8.200h.01M14.200 8.200h.01M6.800 12.200h6.400"/>`,
};
const palIcon = (name) => `<svg class="ico" viewBox="0 0 20 20" aria-hidden="true">${PAL_ICONS[name] || $(`.nav-item[data-view="${name}"] svg`).innerHTML}</svg>`;
const HIT = { client: ["Clients", "clients"], job: ["Notices", "work"], filing: ["Filings", "calendar"], update: ["Updates", "register"], event: ["Record an event", "plus"] };

/* The last clients, notices and updates that were opened. The window keeps no browser storage, so this lasts until Notified is closed. */
const RECENT = "notified.recent";
function recent() { try { return JSON.parse(localStorage.getItem(RECENT)) || []; } catch { return []; } }
function setRecent(list) { try { localStorage.setItem(RECENT, JSON.stringify(list.slice(0, 5))); } catch { /* it is only a shortcut */ } }
const isSame = (a, b) => a.kind === b.kind && String(a.id) === String(b.id);
const forget = (h) => setRecent(recent().filter((x) => !isSame(x, h)));
function opened(h) { setRecent([h, ...recent().filter((x) => !isSame(x, h))]); }
/** A client's page and a notice are read from Python when they are opened. */
function noteCall(name, res) {
  if (name === "client" && S.view === "clients" && res?.client?.id) opened({ kind: "client", id: res.client.id, title: res.client.name, sub: "Client" });
  else if (name === "job" && S.view === "work" && res?.job?.id) opened({ kind: "job", id: res.job.id, title: res.job.title, sub: res.job.clientName, clientId: res.job.clientId });
}
/** An update counts as opened after a moment: running through the list with J must not push everything else out. */
function noteOpened(r) {
  setTimeout(() => { if (S.cur?.uid === r.uid) opened({ kind: "update", id: r.uid, title: r.title, sub: `${r.regulator}${r.date ? `, ${shortDate(parseISO(r.date))}` : ""}` }); }, 1200);
}
/** What is no longer there is dropped, and the list it would be in opens instead. */
async function reopen(h) {
  if (h.kind === "update") { openUpdate(h.id, true); return; }
  try { await N.call(h.kind, h.id); }
  catch { forget(h); showView(h.kind === "client" ? "clients" : "work"); return; }
  jump(h);
}

let hits = [], hitAt = 0, palNo = 0, palWords = [], palBusy = false, palNext = null;
let palFound = [], palWait = false, palEnter = false;  // the last answer from Python; one is on its way; Enter was pressed meanwhile
const asDo = (group) => ([title, , run, icon]) => ({ group, title, sub: "", icon, run });
/** Screens and actions show with every key typed. Clients, notices and filings follow when Python has answered; until
    then those already listed stay if they fit the new text too. */
function findAll() {
  const q = $("#palQ").value.trim();
  palNo++; palEnter = false; palWait = !!q;
  if (!q) {
    palWords = []; palFound = [];
    hits = [...recent().map((h) => ({ ...asHit(h), group: "Recent", run: () => reopen(h) })), ...DO.map(asDo("Do")), ...GO.map(asDo("Go to"))];
    hitAt = 0; paintHits();
    return;
  }
  palWords = q.toLowerCase().split(/\s+/);
  palFound = palFound.filter((h) => fitsWords(`${h.title} ${h.sub || ""}`));
  hitAt = 0;
  listHits(q);
  askPython(q);
}
const fitsWords = (text) => palWords.every((w) => text.toLowerCase().includes(w));
/** One search at a time. Of the texts typed meanwhile only the last is looked for, or they queue up behind each other. */
async function askPalette(q) {
  if (palBusy) { palNext?.({}); return new Promise((done) => (palNext = done)).then((r) => r || askPalette(q)); }
  palBusy = true;
  try { return await N.call("palette", q); }
  finally { palBusy = false; const go = palNext; palNext = null; go?.(); }
}
const askPython = debounce(async (q) => {
  const no = palNo;
  if (q !== $("#palQ").value.trim()) return;
  let found = [];
  try { found = ((await askPalette(q)).hits || []).filter((h) => HIT[h.kind]); }
  catch (e) { console.warn(e); }
  if (no !== palNo || !$("#pal").open) return;
  const at = hitAt && hits[hitAt];  // someone has moved down the list: the choice stays on the same line
  palFound = found; palWait = false;
  listHits(q, at);
  if (palEnter) runHit(hitAt);
}, 120);
function listHits(q, at = null) {
  const flat = (t) => t.toLowerCase().replace(/\s+/g, ""), starts = ([t]) => flat(t).startsWith(flat(q)), fits = fitsWords;  // "reg" and Enter goes to the register
  const top = [...GO, ...DO, ...MORE].filter(starts).slice(0, 5), rest = [...DO, ...MORE, ...GO].filter((x) => !top.includes(x) && fits(`${x[0]} ${x[1]}`)).slice(0, 5);
  hits = [...top.map(asDo("Jump to")), ...Object.keys(HIT).flatMap((k) => palFound.filter((h) => h.kind === k).map(asHit)), ...rest.map(asDo("Actions")),
    { group: "Actions", title: `Search the register for “${q}”`, sub: "", icon: "find", run: () => showView("register", { q }) }];
  hitAt = Math.max(0, at ? hits.findIndex((h) => h.group === at.group && h.title === at.title && h.sub === at.sub) : 0);
  paintHits(!at);
}
const asHit = (h) => ({ group: HIT[h.kind][0], title: h.title, sub: h.kind === "event" ? "" : h.sub || "", icon: HIT[h.kind][1],
  mono: h.kind === "client" ? { id: h.id, name: h.title } : h.clientId != null && h.kind !== "update" ? { id: h.clientId, name: h.sub } : null, run: () => jump(h) });
function jump(h) {
  if (h.kind === "client") showView("clients", { id: h.clientId ?? h.id });
  else if (h.kind === "update") openUpdate(h.id);
  else if (h.kind === "job") showView("work", { id: h.jobId ?? h.id });
  else if (h.kind === "event") showView("clients", { event: h.id });
  else if (h.kind === "filing") {
    const at = String(h.id).indexOf("|"), split = h.clientId === undefined && at > 0;  // "clientId|key" when not given apart
    showView("calendar", { clientId: h.clientId ?? Number(String(h.id).slice(0, at)), key: h.key ?? (split ? String(h.id).slice(at + 1) : h.id), date: h.due });
  }
}
/** The typed letters in bold. The text is cut up first and each piece escaped, so that "&" or "<" cannot break the page. */
function inBold(text) {
  if (!palWords.length) return esc(text);
  const words = [...palWords].sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return String(text).split(new RegExp(`(${words.join("|")})`, "gi")).map((s, i) => (i % 2 ? `<b>${esc(s)}</b>` : esc(s))).join("");
}
function paintHits(top = true) {
  const box = $("#palHits"), groups = [];
  hits.forEach((h, i) => {
    if (groups.at(-1)?.name !== h.group) groups.push({ name: h.group, html: "" });
    groups.at(-1).html += `<div role="option" id="hit${i}" data-i="${i}" aria-selected="${i === hitAt}">${h.mono ? N.monogram(h.mono) : palIcon(h.icon)}<span class="one-line">${inBold(h.title)}</span><small>${esc(h.sub)}</small></div>`;
  });
  box.innerHTML = groups.map((g) => `<li role="group" aria-label="${esc(g.name)}"><div class="pal-g" aria-hidden="true">${esc(g.name)}</div>${g.html}</li>`).join("");
  if (top) box.scrollTop = 0;
  markHit();
}
/** Only the choice moves: the list stays as it is. */
function markHit(scroll = true) {
  $$("#palHits [role=option]").forEach((x, i) => x.setAttribute("aria-selected", String(i === hitAt)));
  $("#palQ").setAttribute("aria-activedescendant", hits.length ? `hit${hitAt}` : "");
  if (scroll) { if (hitAt) $(`#hit${hitAt}`)?.scrollIntoView({ block: "nearest" }); else $("#palHits").scrollTop = 0; }
  palFade();
}
function palFade() { const b = $("#palHits"); b.classList.toggle("has-more", b.scrollTop + b.clientHeight < b.scrollHeight - 6); }
function openPalette() {
  if ($("dialog[open]")) return;
  flushDraft();
  $("#palQ").value = "";
  $("#pal").showModal();
  $("#palQ").focus();
  findAll();
}
/** Enter while the answer is on its way: a screen or action that starts with what was typed stays first, so it runs at once.
    Anything else waits, or Enter would open what the text matched before. */
function enterHit() {
  if (palWait && !hitAt && hits[0]?.group !== "Jump to") palEnter = true; else runHit(hitAt);
}
function runHit(i) { const h = hits[i]; if (h) { $("#pal").close(); h.run(); } }
function bindPalette() {
  const box = $("#palHits"), hit = (e) => e.target.closest("[role=option]");
  $("#findBtn").onclick = openPalette;
  $("#palQ").addEventListener("input", findAll);
  $("#palQ").addEventListener("keydown", (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step && hits.length) { e.preventDefault(); palEnter = false; hitAt = (hitAt + step + hits.length) % hits.length; markHit(); }
    else if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); if (!e.repeat) enterHit(); }
  });
  box.addEventListener("click", (e) => { const o = hit(e); if (o) runHit(Number(o.dataset.i)); });
  box.addEventListener("mousemove", (e) => { const o = hit(e); if (o && Number(o.dataset.i) !== hitAt) { hitAt = Number(o.dataset.i); markHit(false); } });
  box.addEventListener("scroll", palFade, { passive: true });
  $("#pal").addEventListener("click", (e) => { if (e.target.id === "pal") e.target.close(); });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") { e.preventDefault(); $("#pal").open ? $("#pal").close() : openPalette(); }
  }, true);
}

async function copyRef() {
  const ref = S.cur?.ref;
  if (ref) toast(await copyText(ref) ? `Copied ${esc(ref)}` : "The reference couldn't be copied.", 3000);
}
function bindDrawer() {
  $("#drawerClose").onclick = closeDrawer;
  $("#dPrev").onclick = () => moveSel(-1);
  $("#dNext").onclick = () => moveSel(1);
  $("#dOpen").onclick = () => S.cur && S.api.open_url(S.cur.url);
  $("#dPdf").onclick = () => S.cur && S.api.open_pdf(S.cur.uid);
  $("#dCopy").onclick = copyRef;
  $("#dShare").onclick = () => S.cur && copySummary([S.cur]);
  $("#stamps").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (b && S.cur) stamp([S.cur], b.getAttribute("aria-checked") === "true" ? "" : b.dataset.s);
  });
  $("#dOwner").addEventListener("input", (e) => edit({ owner: e.target.value }));
  $("#dNotes").addEventListener("input", (e) => edit({ notes: e.target.value }));
  $("#dDue").addEventListener("input", (e) => {
    const el = e.target;  // a half-typed date reads as "", and a half-typed year as 0002: settled on leaving the field
    if (!oddDate(el)) { if ($("#dDueHint").dataset.odd) paintDue(); edit({ due: el.value }); }
  });
  $("#dDue").addEventListener("blur", (e) => {
    const el = e.target;
    if (!S.cur) return;
    fixYear(el);
    if (!oddDate(el)) {  // deleting a date part by part ends in "", which no input event reports as a valid value
      if (el.value !== (S.cur.due || "")) edit({ due: el.value });
      if ($("#dDueHint").dataset.odd) paintDue();
    } else {
      const hint = $("#dDueHint");
      hint.textContent = el.validity.badInput ? "Date not saved. It is incomplete." : "Date not saved. Check the year.";
      hint.classList.add("is-late"); hint.dataset.odd = "1";
    }
    flushDraft();
    fieldLeft("due");
  });
  for (const id of ["dOwner", "dNotes", "dDue"]) $(`#${id}`).addEventListener("change", flushDraft);
  for (const id of ["dOwner", "dNotes"]) $(`#${id}`).addEventListener("blur", () => { flushDraft(); if (id === "dOwner") fieldLeft("owner"); setTimeout(settleFields); });  // by then the focus has moved
}

/* ---------------- keyboard ---------------- */
function onKey(e) {
  if (e.defaultPrevented || $("dialog[open]")) return;
  const at = document.activeElement, typing = /INPUT|TEXTAREA|SELECT/.test(at?.tagName) || !!at?.isContentEditable;
  if (e.key === "Escape") {
    if (at?.id === "q" || at?.closest?.(".view#view-sources, #view-digest, #view-settings")) return;
    if (typing && at.closest("#drawer")) { flushDraft(); activeList().focus({ preventScroll: true }); return; }  // out of the field first
    if (drawerOpen()) closeDrawer(); else if (S.picks.size) clearPicks();
    return;
  }
  const radios = !typing && at?.closest?.("[role=radiogroup]");
  if (radios && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
    const bs = $$("button", radios), b = bs[(bs.indexOf(at) + (e.key === "ArrowRight" ? 1 : -1) + bs.length) % bs.length];
    e.preventDefault(); b.focus();
    if (!radios.closest("#drawer")) b.click();  // arrowing over the stamps or the answers for a client must not save anything
    return;
  }
  if (e.altKey && !e.ctrlKey && !e.metaKey && /^Digit[1-8]$/.test(e.code)) {
    const b = $$(".nav-item")[Number(e.code[5]) - 1];
    e.preventDefault();
    if (!e.repeat) { showView(b.dataset.view); $(`#view-${b.dataset.view}`).focus({ preventScroll: true }); }
    return;
  }
  const ticking = /^(checkbox|radio)$/.test(at?.type);
  if ((typing && !ticking) || e.altKey) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { if (undoStack.length) { e.preventDefault(); if (!e.repeat) undo(); } return; }
  if (typing) return;
  const inList = ["register", "deadlines", "today"].includes(S.view) || drawerOpen();
  // A key held down must not run through entries nobody has read; only moving repeats.
  const held = e.repeat && !/^(ArrowUp|ArrowDown|[jk])$/i.test(e.key);
  if (e.ctrlKey || e.metaKey) return;
  if (e.key === "?") { e.preventDefault(); $("#keys").showModal(); return; }
  if (!inList) return;
  const onButton = at?.tagName === "BUTTON", r = current(), key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const field = (id) => r && (() => { select(r.uid, { open: true }); $(id).focus(); });
  const act = {
    ArrowDown: () => moveSel(1), j: () => moveSel(1), ArrowUp: () => moveSel(-1), k: () => moveSel(-1),
    1: () => stampKey(1), 2: () => stampKey(2), 3: () => stampKey(3), 4: () => stampKey(4), u: undo,
    Enter: !onButton && r && (() => select(r.uid, { open: true })),
    o: r && (() => S.api.open_url(r.url)),
    d: r && (() => { if (r.suggestedDue && !r.due) setDue(r, r.suggestedDue); else field("#dDue")(); }),
    w: field("#dOwner"), n: field("#dNotes"),
    c: () => copySummary(S.view === "register" && S.picks.size ? pickedRows() : r ? [r] : []),
    x: S.view === "register" && S.byUid.has(S.sel) && (() => pick(S.sel)),
    "/": S.view === "register" && (() => { if (overlay.matches) closeDrawer(); $("#q").focus(); }),
  }[key];
  if (act) { e.preventDefault(); if (!held) act(); }
}

/* ---------------- wiring ---------------- */
async function setSetting(key, value) {
  S.boot.settings[key] = value;
  if (key === "watchTerms" || key === "outputDir") S.stale = true;
  const res = await S.api.set_setting(key, value);
  if (res?.schedule) { S.boot.schedule = res.schedule; $("#schedText").textContent = res.schedule; }
  return res;
}

function bindRegister() {
  const reload = debounce(loadRegister, 250), list = $("#list");
  $("#q").addEventListener("input", reload);
  $("#q").addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadRegister();
    else if (e.key === "Escape") { if (e.target.value) { e.target.value = ""; loadRegister(); } else list.focus(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); list.focus(); moveSel(S.byUid.has(S.sel) ? 0 : 1); }
  });
  for (const id of ["fReg", "fTopic", "fOwner"]) $(`#${id}`).onchange = () => loadRegister();
  $$("#scopeSeg button").forEach((b) => (b.onclick = () => { if (words()) found.only = b.dataset.scope === "run"; else S.scope = b.dataset.scope; syncScope(); list.scrollTop = 0; loadRegister(); }));
  $("#regSub").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-found]");
    if (!b) return;
    found.only = b.dataset.found === "run"; list.scrollTop = 0;
    await loadRegister();
    ($("[data-found]") || list).focus({ preventScroll: true });
  });
  $("#tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (b) { S.tab = b.dataset.tab; list.scrollTop = 0; paintCounts(); loadRegister(); }
  });
  $("#openTracker").onclick = async () => { await flushDraft(); await queue; if (!(await S.api.open_tracker())) toast("No Excel tracker yet. Fetch updates first."); };
  $("#openFolder").onclick = () => S.api.open_folder();
  $("#keysBtn").onclick = () => $("#keys").showModal();
  $("#keys").addEventListener("click", (e) => { if (e.target.id === "keys") e.target.close(); });  // the backdrop

  list.addEventListener("mousedown", (e) => { if (e.shiftKey) { e.preventDefault(); list.focus({ preventScroll: true }); } });  // no text selection
  list.addEventListener("click", (e) => {
    const uid = e.target.closest(".entry")?.dataset.uid;
    if (!uid) return;
    const plain = !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.target.closest(".pick");
    if (plain && e.detail > 1) return;  // the second half of a double click
    lastClick = plain ? uid : null;
    if (e.shiftKey) { pickRange(uid); select(uid); }
    else if (!plain) { pick(uid); select(uid); }
    else { S.anchor = uid; select(uid, { open: true }); }
  });
  list.addEventListener("dblclick", openClicked);
  new ResizeObserver(() => {  // the bar grows when the pane opens beside it; the toast sits just above its top edge
    const bar = $("#bulk"), above = innerHeight - bar.getBoundingClientRect().top - 14;  // the toast's own bottom is 22px
    $("#toast").style.setProperty("--lift", bar.offsetHeight ? `${above}px` : "0px");
  }).observe($("#bulk"));

  $("#bulkStamps").innerHTML = S.boot.statuses.map((s, i) => `<button type="button" data-s="${esc(s)}" title="Key ${i + 1}">${STATUS_LABEL[s] || esc(s)}</button>`).join("");
  $("#bulkStamps").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { stamp(pickedRows(), b.dataset.s); clearPicks(); list.focus(); } });
  $("#bulkForm").addEventListener("input", syncBulk);
  $("#bulkForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    fixYear($("#bulkDue"));
    const owner = $("#bulkOwner").value.trim(), due = $("#bulkDue").value, rows = pickedRows();
    if (!rows.length || (!owner && !due)) return;
    if (due && (due < "2000" || due > "2100")) { toast("Check the year in the due date."); return; }
    await flushDraft();
    const what = [owner && `owner <b>${esc(owner)}</b>`, due && `due date <b>${shortDate(parseISO(due))}</b>`].filter(Boolean).join(" and ");
    commit(rows.map((r) => r.uid), { ...(owner && { owner }), ...(due && { due }) }, `Set ${what} on ${entries(rows.length)}.`);
    e.target.reset(); syncBulk(); list.focus();
  });
  $("#bulkCopy").onclick = () => copySummary(pickedRows());
  $("#bulkAll").onclick = () => { S.rows.forEach((r) => S.picks.add(r.uid)); paintPicks(); list.focus(); };
  $("#bulkClear").onclick = () => { clearPicks(); list.focus(); };
  syncBulk();
}

function bind() {
  $$(".nav-item").forEach((b) => (b.onclick = () => showView(b.dataset.view)));
  $$(".period button").forEach((b) => (b.onclick = () => setPeriod(Number(b.dataset.days))));
  $("#lookBtn").onclick = () => openLookBack($("#lookBack").hidden);
  $("#fromDate").addEventListener("change", () => setPeriod(0, false));
  $("#fromDate").addEventListener("blur", (e) => { fixYear(e.target); paintFrom(); });  // not on change, which fires at each digit of the year
  $("#fetchBtn").onclick = startFetch;
  $("#stopBtn").onclick = () => { S.api.cancel(); $("#fetchText").textContent = "Stopping…"; };
  $("#openDates").onclick = () => showView("deadlines");
  $("#dlBack").onclick = () => showView("register");
  bindToast();
  bindRegister();
  bindDeadlines();
  bindDrawer();
  bindMatches();
  bindPalette();
  $(".main").addEventListener("click", (e) => { if (overlay.matches && drawerOpen() && (e.target === e.currentTarget || e.target.inert)) closeDrawer(); });
  document.addEventListener("keydown", onKey);
  document.addEventListener("pointerdown", () => (pressed = true), true);
  for (const ev of ["pointerup", "pointercancel"]) document.addEventListener(ev, release, true);
  window.addEventListener("blur", release);
  window.addEventListener("blur", flushDraft);
  window.addEventListener("pagehide", flushDraft);
  let away = 0;
  window.addEventListener("blur", () => (away = Date.now()));
  window.addEventListener("focus", () => { refreshToday(); if (away && Date.now() - away > 2000) syncFromTracker(); });
  document.addEventListener("visibilitychange", () => (document.hidden ? flushDraft() : refreshToday()));
}

/** Everything on screen again from the database: after a restore. */
async function reloadAll() {
  const today = S.boot.today;
  S.boot = { ...S.boot, ...(await S.api.bootstrap()) };
  S.other.clear(); undoStack.length = 0; clearPicks(); window.Clients.forget(); setRecent([]);
  if (S.boot.today !== today) refreshToday();
  applyTheme(S.boot.settings.theme);
  paintLastFetch();
  await loadRegister();
  loadDeadlines();
  N.changed();
}

async function checkUpdate() {
  const u = await S.api.check_update();
  if (!u) return;
  $("#updateText").textContent = `Notified ${u.version} is available. You have ${S.boot.version}.`;
  $("#updateBanner").hidden = false;
  $("#updateNotes").onclick = () => S.api.open_url(u.page);
  $("#updateGet").hidden = !u.canDownload;
  $("#updateGet").onclick = async () => {
    $("#updateGet").disabled = true; $("#updateGet").textContent = "Downloading…";
    const r = await S.api.download_update();
    $("#updateText").textContent = r.ok ? "Downloaded to your Downloads folder. Quit Notified from its tray icon (closing the window may only hide it), then run the new file." : `Download failed: ${r.error}`;
    $("#updateGet").hidden = r.ok; $("#updateGet").disabled = false; $("#updateGet").textContent = "Download";
  };
}

async function init() {
  S.api = window.pywebview.api;
  S.boot = await S.api.bootstrap();
  applyTheme(S.boot.settings.theme);
  const days = S.boot.settings.days;
  setPeriod([7, 30, 90, -1].includes(days) ? days : 30, false);
  paintLastFetch();
  bind();
  window.Panels?.init?.();
  window.Today?.init?.();
  window.Work?.init?.();
  showView("today");
  if (!S.boot.lastRun) S.scope = "all";
  syncScope();
  await loadRegister();
  loadDeadlines();
  setTimeout(checkUpdate, 2500);
}
/* ---------------- shared with today.js, clients.js and calendar.js ---------------- */
/* N.api            the Python API. N.call("name", ...args) does the same but throws an Error with the plain sentence when the
                    answer is {ok: false} or the call fails, so one catch covers both.
   N.go(view, opts) "today" "work" "register" "clients" "calendar" "deadlines" "digest" "sources" "settings".
                    work:     Work.show({id, step, add, from})   from: a notice filing without a job yet
                    clients:  Clients.show({id, add, import, event, questions, ids})   event: open "Record an event"
                              questions: true or the key of one: what applies, one question for all clients (or for ids)
                    calendar: Calendar.show({key, clientId, date, list, group})  key: a filing to select; group: one filing of several clients
                    digest:   {clientId} or {clientIds}   register: {q, tab}   sources: {failing}
   N.toast(text, {undo, ms, bad, keep})  text is plain and gets escaped. undo is a token from the API or a function; it also
                    goes on the list for Ctrl+Z. A function leaves that list with the message, unless keep is true.
   N.invalid(form, [[el, text]]), N.ghost(n), N.undo(), N.sheet(html, {submit, bind})   see below.
   Whose.name, Whose.is(owner), Whose.html(id)   whose work is shown; every filing and client has an owner.
   N.fmtDate(iso, "long" | "short" | "")  "30 December 2026", "30 Dec" (year only if it is not this one), "30 Dec 2026".
   N.relDay(days)   "Tomorrow", "In 5 days", "3 days late".
   N.withPeriod(filing)            "GSTR-3B, December 2026", without saying a period twice.
   N.monogram({id, name}, big)     html, coloured by id.
   N.stamp(kind, fresh)            html. kind: filed, done, na, action, noted, new, check, late, moved, replied, closed, estimate. fresh: with the thump.
   N.clientForm(client?)           set by clients.js: opens the add/edit form. Until then it goes to Clients.
   N.markFiled(filings, {ticked})  ticked: false leaves every client unticked at first. Asks for the date and SRN, saves; resolves to {filings, undo} or null if cancelled.
   N.openUpdate(uid)               the reading pane, on top of any view.
   N.moveDates(uid)                the sheet that moves filing dates for an update that extends one. Resolves to false if none fits.
   N.changed()      call after saving anything about clients or filings: counts are brought up to date.
   N.on("changed", fn)             someone else saved something. Refresh if your view is showing (N.view). */
const STAMPS = { filed: ["Filed", "is-noted"], done: ["Done", "is-noted"], na: ["Not applicable", "is-irrelevant"], action: ["Affects them", "is-action"],
  noted: ["Noted", "is-noted"], new: ["New", ""], check: ["Confirm this date", "is-late"], late: ["Overdue", "is-action"], moved: ["Date changed", "is-late"],
  replied: ["Replied", "is-noted"], closed: ["Closed", "is-irrelevant"], estimate: ["Estimate", "is-late"] };
window.N = {
  get api() { return S.api; },
  get view() { return S.view; },
  get today() { return S.boot.today; },
  async call(name, ...args) {
    const res = await S.api[name](...args);
    if (res && res.ok === false) throw new Error(res.error || "That didn't work. Try again.");
    noteCall(name, res);
    return res;
  },
  go: (view, opts) => showView(view, opts),
  toast(text, { undo: back = null, ms, bad = false, keep = false } = {}) {
    if (undoing && text === "Undone.") text = `Undone: ${undoing}`;
    const fn = typeof back === "function" ? back : back && (async () => {
      try { await N.call("undo", back); N.toast("Undone.", { ms: 2500 }); N.changed(); }
      catch (e) { N.toast(`Not undone. ${e.message}`, { bad: true, undo: back }); }
    });
    const wait = ms || (fn || bad ? 10000 : 5000);
    // A token can be undone until the server says otherwise; a function may belong to the page it came from.
    const step = fn && { uids: [], said: text, run: fn, until: typeof back === "function" && !keep ? Date.now() + wait + 1000 : Infinity };
    if (step) { undoStack.push(step); if (undoStack.length > 30) undoStack.shift(); }
    toast(bad ? `<b>${esc(text)}</b>` : esc(text), wait, step ? { label: "Undo", fn: () => { const i = undoStack.indexOf(step); if (i >= 0) { undoStack.splice(i, 1); undoSaid(step); } } } : null);
  },
  esc,
  /** The text, escaped, with the names of forms and years kept on one line: GSTR-3B, FY 2025-26. */
  whole: (s) => esc(s).replace(/(?:\b[FA]Y )?\b[A-Z\d]{2,6}-[A-Z\d]{1,4}\b/g, `<span class="nb">$&</span>`),
  fmtDate(s, style = "") {
    const d = parseISO(String(s || "").slice(0, 10));
    if (!d) return "";
    return style === "long" ? `${d.getDate()} ${MONTHS_LONG[d.getMonth()]} ${d.getFullYear()}` : style === "short" ? dayMonth(d) : shortDate(d);
  },
  relDay: (n) => relDay(n),
  /** "GSTR-3B, December 2026": the period goes along unless the name already has it. */
  withPeriod: (f) => [f.name, ...N.unsaid(f, f.period)].join(", "),
  /** Those of the texts that the name of the filing doesn't say already. */
  unsaid: (f, ...texts) => texts.filter((t) => t && !f.name.toLowerCase().includes(t.toLowerCase())),
  monogram(c, big = false) {
    const key = String(c?.id ?? c?.name ?? ""), name = String(c?.name || "?").trim();
    const n = /^\d+$/.test(key) ? Number(key) : [...key].reduce((a, ch) => (a * 31 + ch.charCodeAt(0)) >>> 0, 7);
    return `<span class="mg${big ? " big" : ""}" style="--m:var(--m${n % 10})" aria-hidden="true">${esc([...name][0]?.toUpperCase() || "?")}</span>`;
  },
  stamp(kind, fresh = false) {
    const [label, cls] = STAMPS[kind] || [kind, ""];
    return `<span class="stamp ${cls}${fresh ? " is-fresh" : ""}">${esc(label)}</span>`;
  },
  /** Say what is wrong at the boxes it is about: [[el, "Pick the client."], ...]. Focuses the first; each mark goes as soon
      as that box is changed. Returns false when there was something to say, so: if (!N.invalid(form, list)) return; */
  invalid(form, list) {
    $$("[aria-invalid]", form).forEach((el) => N.valid(el));
    for (const [el, text] of list) {
      const id = `err_${el.id || Math.random().toString(36).slice(2)}`, host = el.closest(".cash") || el;
      host.insertAdjacentHTML("afterend", `<small class="field-err" id="${id}">${esc(text)}</small>`);
      el.setAttribute("aria-invalid", "true"); el.setAttribute("aria-errormessage", id); el.setAttribute("aria-describedby", id);
      for (const ev of ["input", "change"]) el.addEventListener(ev, () => N.valid(el), { once: true });
    }
    list[0]?.[0].focus();
    return !list.length;
  },
  valid(el) {
    document.getElementById(el.getAttribute("aria-errormessage"))?.remove();
    for (const a of ["aria-invalid", "aria-errormessage", "aria-describedby"]) el.removeAttribute(a);
  },
  /** n ruled lines where rows are on their way. Show them only if the answer takes longer than some 150 ms. */
  ghost: (n = 6) => `<div class="card ghost" aria-hidden="true">${"<i></i>".repeat(n)}</div>`,
  undo: () => undo(),
  /** Switches buttons off while something is saved. The answer switches them on again: const free = N.hold(b); ... free();
      The focus goes back to where it was, unless something else has it by then. */
  hold(...bs) {
    bs = bs.filter(Boolean);
    const at = document.activeElement;
    bs.forEach((b) => (b.disabled = true));
    return () => {
      bs.forEach((b) => (b.disabled = false));
      if (at?.isConnected && document.activeElement === document.body) at.focus({ preventScroll: true });
    };
  },
  /** A small sheet over the page. submit runs for its one main button and throws what is wrong; it closes the sheet itself. */
  sheet(html, { submit, bind, cls = "" } = {}) {
    const dlg = document.createElement("dialog");
    dlg.className = `sheet ${cls}`; dlg.setAttribute("aria-labelledby", "shHead");
    dlg.innerHTML = `<form novalidate>${html}</form>`;
    document.body.append(dlg);
    dlg.addEventListener("click", (e) => { if (e.target.closest("[data-close]")) dlg.close(); });
    dlg.addEventListener("close", () => setTimeout(() => dlg.remove(), 200));
    dlg.addEventListener("submit", async (e) => {
      e.preventDefault();
      const go = $("button.btn:not(.btn-quiet, [type=button])", dlg), err = $(".form-error", dlg);
      if (go.disabled) return;
      err.hidden = true;
      const free = N.hold(go);
      try { await submit(dlg); } catch (x) { err.textContent = x.message; err.hidden = false; }
      free();
    });
    bind?.(dlg);
    dlg.showModal();
    return dlg;
  },
  clientForm: (client) => showView("clients", client?.id ? { id: client.id, edit: true } : { add: true }),
  openUpdate: (uid) => openUpdate(uid),
  markFiled: (filings, opts) => window.Today.markFiled(filings, opts),
  async moveDates(uid) {
    const res = await N.call("extension_candidates", uid);
    if (!res.filings?.length) return false;
    S.ext = res; openMove();
    return true;
  },
  changed() { RW.emit("changed"); },
  on: (name, fn) => RW.on(name, fn),
};

/** Show an update in the reading pane, whichever view is open. */
async function openUpdate(uid, quiet = false) {
  let r = liveRow(uid) || S.other.get(uid);
  if (!r) {
    try { r = (await S.api.results("", "", "", "all", true, "", "", false)).rows.find((x) => x.uid === uid); }
    catch (e) { N.toast(`The update couldn't be opened. ${e.message}`, { bad: true }); return; }
    if (!r) {
      forget({ kind: "update", id: uid });
      if (quiet) showView("register"); else N.toast("This update is no longer in the register.", { bad: true });
      return;
    }
    S.other.set(uid, r);
  }
  S.sel = uid;
  openDrawer(r);
}

window.addEventListener("pywebviewready", init);
