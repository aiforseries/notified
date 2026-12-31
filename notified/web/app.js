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

let toastTimer;
/** html is trusted: callers escape data. action = {label, fn} adds a button. */
function toast(html, ms = 6000, action = null) {
  const t = $("#toast");
  t.innerHTML = html + (action ? ` <button class="linkish" id="toastAct">${esc(action.label)}</button>` : "");
  if (action) $("#toastAct").onclick = () => { t.hidden = true; action.fn(); };
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), ms);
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

/* ---------------- views ---------------- */
function showView(name, opts) {
  window.Work?.flush?.();
  if (name !== S.view) { closeDrawer(); select(null); }
  S.view = name;
  const nav = name === "deadlines" ? "register" : name;
  $$(".nav-item").forEach((b) => {
    b.classList.toggle("is-active", b.dataset.view === nav);
    b.dataset.view === nav ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current");
  });
  $$(".view").forEach((v) => v.classList.toggle("is-active", v.id === `view-${name}`));
  if (name === "register" && opts) {  // {q} searches everything, {tab} shows every entry with that status
    for (const id of ["q", "fReg", "fTopic", "fOwner"]) $(`#${id}`).value = "";
    $("#q").value = opts.q || ""; S.scope = "all"; S.tab = opts.tab || "";
    syncScope(); loadRegister();
  }
  else if (name === "register") { if (S.stale) loadRegister(); }
  else if (name === "deadlines") loadDeadlines();
  else if (name === "today") window.Today?.show?.(opts);
  else if (name === "clients") window.Clients?.show?.(opts);
  else if (name === "calendar") window.Calendar?.show?.(opts);
  else if (name === "work") window.Work?.show?.(opts);
  else window.Panels?.show?.(name, opts);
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
  const ok = await S.api.fetch(since, false).catch(() => false);
  if (!ok) { setBusy(false); paintLastFetch(); }
}
RW.on("fetch:started", () => { setBusy(true); $("#fetchText").textContent = "Scheduled check…"; });
RW.on("fetch:progress", (p) => {
  if (!S.running) setBusy(true);
  if (p.phase === "sources") {
    $("#fetchFill").style.width = `${Math.round((p.done / p.total) * 88)}%`;
    $("#fetchText").textContent = `Checking ${p.done} of ${p.total}`;
  } else {
    $("#fetchFill").style.width = "94%";
    const l = p.line.replace(/\.\.\.$/, "…");
    $("#fetchText").textContent = /PDF/.test(l) ? (/Index/.test(l) ? "Indexing PDFs…" : "Saving PDFs…") : "Writing tracker…";
  }
});
RW.on("fetch:done", async (p) => {
  S.other.clear();
  $("#fetchFill").style.width = "100%";
  setTimeout(() => setBusy(false), 350);
  const boot = await S.api.bootstrap().catch(() => null);
  if (boot) { S.boot.lastRun = boot.lastRun; S.boot.schedule = boot.schedule; }
  paintLastFetch();
  if (p.allFailed) {
    toast("<b>No source could be reached.</b> Nothing was changed. Check the internet connection, then fetch again.", 12000);
    return;
  }
  let msg = p.stopped ? "<b>Stopped.</b> " : "";
  msg += p.new ? `<b>${plural(p.new, "new entry", "new entries")}</b> in the register.` : "No new entries since the last fetch.";
  if (p.newHidden) msg += ` ${plural(p.newHidden, "new event or notice", "new events and notices")} hidden.`;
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
RW.on("fetch:error", (msg) => { setBusy(false); paintLastFetch(); toast(`<b>Fetch failed.</b> ${esc(msg)}`, 10000); });

/* ---------------- saving ---------------- */
/* Every write goes through one queue so quick stamps land in the order they were made. */
let queue = Promise.resolve();
let writes = 0;  // bumped by every change: a list asked for before one and answered after it is out of date
function enqueue(fn) { const p = queue.then(fn); queue = p.catch(() => {}); return p; }

/** The row as the page holds it now. Rows are replaced on every load, so a reference kept from earlier may be stale. */
const liveRow = (uid) => activeMap().get(uid) || (S.cur?.uid === uid ? S.cur : null) || S.byUid.get(uid) || S.dlByUid.get(uid) || S.other.get(uid);

const undoStack = [];  // {uids, run}: run() puts things back, and throws if that could not be saved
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
  const step = undoStack.pop();
  if (!step) return;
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
  RW.emit("rows", uids);
}

function repaintEntry({ uid }) {
  repaint(`entry ${uid}`, () => {
    const el = $(`#list .entry[data-uid="${CSS.escape(uid)}"]`), r = S.byUid.get(uid);
    if (el && r) el.outerHTML = entryHtml(r);
  });
}

/* ---------------- register ---------------- */
function syncScope() { $$("#scopeSeg button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.scope === S.scope))); }
const hasFilters = () => !!($("#q").value.trim() || $("#fReg").value || $("#fTopic").value || $("#fOwner").value);

let loadNo = 0;
/** results() for the filters on screen, never older than the last change made here. Null once a later load has started. */
async function askResults(no, status, watch) {
  for (;;) {
    const w = writes;
    await queue;  // read our own writes
    const res = await S.api.results($("#q").value.trim(), $("#fReg").value, $("#fTopic").value, S.scope, S.showNoise,
      status, $("#fOwner").value, watch);
    await released();
    if (no !== loadNo) return null;
    if (w === writes) return res;
  }
}
async function loadRegister() {
  const no = ++loadNo;
  flushDraft();
  if (S.tab === "watch" && !S.boot.settings.watchTerms?.length) S.tab = "open";
  const watch = S.tab === "watch", asked = ["fReg", "fTopic", "fOwner"].map((id) => [id, $(`#${id}`).value]);
  let res;
  try { res = await askResults(no, watch ? "" : S.tab, watch); }
  catch (e) {
    if (no === loadNo) toast(`<b>The register couldn't be read.</b> ${esc(e.message)}`, 12000);
    return;
  }
  if (!res) return;  // a later keystroke has already asked again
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
  try { await queue; res = await S.api.results($("#q").value.trim(), $("#fReg").value, $("#fTopic").value, S.scope, S.showNoise, "", $("#fOwner").value, false); }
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
  const where = S.scope === "run" ? "in the latest fetch" : "fetched so far", open = c.open || 0, all = c.all || 0;
  $("#regSub").textContent = !S.hasHistory ? "Nothing fetched yet."
    : !all || open === all ? `${entries(all)} ${where}`
    : open ? `${open.toLocaleString("en-IN")} of ${entries(all)} ${where} left to review` : `All ${entries(all)} ${where} marked`;
}

/** Status and New answer different questions, so an entry can carry both. */
function stampsFor(r) {
  const label = STATUS_LABEL[r.status];
  let html = "";
  if (r.new) html += `<span class="stamp">New</span>`;
  else if (r.late && isOpen(r)) html += `<span class="stamp is-late">Posted late</span>`;
  if (label === "Action") html += `<span class="stamp is-action">Action</span>`;
  if (label === "Noted") html += `<span class="stamp is-noted">Noted</span>`;
  if (label === "Not relevant") html += `<span class="stamp is-irrelevant">Not relevant</span>`;
  return html;
}
function dueFlag(r) {
  if (!r.due) return r.tags.includes("Deadline / Extension") ? `<span class="flag-deadline">Deadline or extension</span>` : "";
  const n = daysUntil(r.due), when = dayMonth(parseISO(r.due));
  if (isDone(r)) return `<span>Due ${when}</span>`;
  if (n < 0) return `<span class="flag-overdue">Overdue since ${when}</span>`;
  return `<span class="flag-deadline">Due ${n === 0 ? "today" : n === 1 ? "tomorrow" : when}</span>`;
}
/** Stamped since the list was loaded: it stays put, greyed, until the list is next loaded. */
function isSettled(r) { return S.tab === "open" ? !isOpen(r) : !!S.tab && S.tab !== "watch" && r.status !== S.tab; }

function entryHtml(r) {
  const c = tabColor(r.regulator);
  const topics = r.tags.filter((t) => t !== "Deadline / Extension" && t !== "Key change").slice(0, 2).join(", ");
  const key = r.tags.includes("Key change") ? `<span class="flag-key">Key change</span>` : "";
  const watch = r.watch?.length ? `<span class="flag-watch">Watching ${esc(r.watch.join(", "))}</span>` : "";
  const also = r.also.length ? `<span>Also via ${esc([...new Set(r.also.map((a) => a.regulator || a.source))].join(", "))}</span>` : "";
  const picked = S.picks.has(r.uid);
  return `<article class="entry${S.sel === r.uid ? " is-selected" : ""}${picked ? " is-picked" : ""}${isSettled(r) ? " is-settled" : ""}" role="option"
      aria-selected="${picked}" id="e_${esc(r.uid)}" data-uid="${esc(r.uid)}" style="--tab:${c};--tab-text:${c}">
    <span class="pick" aria-hidden="true"><i></i></span>
    <span class="tab"></span>
    <div class="who"><div class="reg">${esc(r.regulator)}</div><div class="type">${esc(r.type)}</div></div>
    <div class="what">
      <div class="title">${esc(r.title)}</div>
      <div class="sub">${r.ref ? `<span class="ref">${esc(r.ref)}</span>` : ""}${dueFlag(r)}${key}${watch}${r.owner ? `<span class="owner">${esc(r.owner)}</span>` : ""}${topics ? `<span>${esc(topics)}</span>` : ""}${also}</div>
      ${r.snippet ? `<div class="snip">${snippetHtml(r.snippet)}</div>` : ""}
    </div>
    <div class="mark-col">${stampsFor(r)}</div>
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
    html += `<div class="group-day" role="presentation" style="--n:${rows.length}"><h2 class="day" role="presentation">${esc(head)}<small>${rows.length}</small></h2>${rows.map(entryHtml).join("")}</div>`;
  }
  list.innerHTML = html;
}

function renderEmpty(box) {
  const tab = TABS.find((t) => t.value === S.tab), n = S.counts.all || 0, run = S.scope === "run";
  const clear = () => { for (const id of ["q", "fReg", "fTopic", "fOwner"]) $(`#${id}`).value = ""; loadRegister(); };
  const goTab = (t) => { S.tab = t; loadRegister(); };
  const goAll = () => { S.scope = "all"; syncScope(); loadRegister(); };
  let head, text, act = null;
  if (!S.hasHistory) {
    [head, text, act] = ["Nothing in the register yet", `Choose how far back to look in the sidebar, then fetch updates from the ${sourcesOn()} sources that are switched on.`, ["Fetch updates", startFetch]];
  } else if (n && S.tab === "open") {
    [head, text, act] = hasFilters()
      ? ["Nothing open here", `${n === 1 ? "The one entry" : `All ${entries(n)}`} matching these filters ${n === 1 ? "has" : "have"} been marked.`, [`Show ${n === 1 ? "it" : `all ${n.toLocaleString("en-IN")}`}`, () => goTab("")]]
      : ["Nothing left to review", `Every entry ${run ? "in the latest fetch" : "fetched so far"} has been marked.`, run ? ["Look at everything", goAll] : ["Show all entries", () => goTab("")]];
  } else if (n && S.tab) {
    [head, text, act] = S.tab === "watch" ? ["No watchlist matches", "None of these entries mention a word on your watchlist.", null]
      : [`Nothing marked ${tab.label}`, `None of the ${entries(n)} ${hasFilters() ? "matching these filters" : run ? "in the latest fetch" : "fetched so far"} ${n === 1 ? "is" : "are"} marked ${tab.label}.`, run ? ["Look at everything", goAll] : null];
  } else if (hasFilters()) {
    [head, text, act] = run ? ["No match in the latest fetch", "Earlier entries may match.", ["Search everything", goAll]]
      : ["No entries match", "Try a different search, regulator or topic.", ["Clear filters", clear]];
  } else [head, text, act] = ["No entries", run ? "The latest fetch brought in nothing for the register." : "Nothing to show.", run ? ["Look at everything", goAll] : null];
  box.innerHTML = `<h3>${esc(head)}</h3><p>${esc(text)}</p>${act ? `<div><button class="btn${S.hasHistory ? " btn-quiet" : ""}">${esc(act[0])}</button></div>` : ""}`;
  if (act) $("button", box).onclick = act[1];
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
async function stamp(rows, status, said) {
  await flushDraft();
  const label = STATUS_LABEL[status], many = rows.length > 1;
  return commit(rows.map((r) => r.uid), { status }, said || (status ? `${many ? `${entries(rows.length)} marked` : "Marked"} <b>${esc(label)}</b>.` : "Mark removed."));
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
    if (repaint && S.view === "deadlines") toast(`<b>Deadlines couldn't be read.</b> ${esc(e.message)}`, 10000);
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
      <div class="title">${esc(r.title)}</div>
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
function edit(change) {
  if (!S.cur) return;
  if (draft && draft.uid !== S.cur.uid) flushDraft();
  draft ||= { uid: S.cur.uid, changes: {} };
  Object.assign(draft.changes, change);
  paintSaved("");
  clearTimeout(draftTimer);
  draftTimer = setTimeout(flushDraft, 600);
}
/** Save what is being typed, here and in Work. Python calls it too, before the window closes. */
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
function paintSaved(text, bad = false) { $("#dSaved").textContent = text; $("#dSaved").classList.toggle("is-bad", bad); }

function openDrawer(r) {
  if (!r) return;
  const d = $("#drawer"), same = S.cur?.uid === r.uid;
  if (!same) flushDraft();
  if (!d.classList.contains("is-open")) S.opener = document.activeElement;
  S.cur = r;
  d.style.setProperty("--tab-text", tabColor(r.regulator));
  $("#dMeta").innerHTML = `<b>${esc(r.regulator)}</b><span>${esc(r.type || "Update")}</span><span>${r.date ? shortDate(parseISO(r.date)) : "No date given"}</span>${r.late ? "<span>Posted late</span>" : ""}`;
  $("#dTitleTxt").textContent = r.title;
  $("#dRef").textContent = r.ref || "";
  $("#dRefLine").hidden = !r.ref;
  $("#dPdf").disabled = !r.pdf;
  const snip = $("#dSnip");
  snip.hidden = !r.snippet;
  snip.innerHTML = r.snippet ? `Found in the PDF: ${snippetHtml(r.snippet)}` : "";
  if (!same) { paintFields(r, true); noteShown(r); paintSaved(""); $(".drawer-inner").scrollTop = 0; loadMatches(r); }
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
    if (!box.children.length) box.innerHTML = S.boot.statuses.map((s, i) => `<button role="radio" data-s="${esc(s)}" title="Key ${i + 1}">${STATUS_LABEL[s] || esc(s)}</button>`).join("");
    [...box.children].forEach((b) => b.setAttribute("aria-checked", String(b.dataset.s === r.status)));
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
let matchNo = 0;
async function loadMatches(r) {
  const box = $("#dClients"), no = ++matchNo;
  box.hidden = true;
  $("#dMove").hidden = true;
  let res;
  try { res = await N.call("update_clients", r.uid); } catch (e) { console.warn(e); return; }
  if (no !== matchNo || S.cur?.uid !== r.uid) return;
  S.match = { uid: r.uid, clients: res.clients || [], others: res.others || [], fresh: null };
  paintMatches();
  if (!r.tags.includes("Deadline / Extension") && !r.suggestedDue) return;
  try { res = await N.call("extension_candidates", r.uid); } catch (e) { console.warn(e); return; }
  if (no !== matchNo || S.cur?.uid !== r.uid || !res.filings?.length) return;
  S.ext = res;
  $("#dMoveText").textContent = `${res.newDate ? `This may move a due date to ${N.fmtDate(res.newDate)}.` : "This may move a due date."} ${plural(res.filings.length, "open filing")} may be affected.`;
  $("#dMove").hidden = false;
}
function paintMatches() {
  const m = S.match, box = $("#dClients");
  box.hidden = !m.clients.length && !m.others.length;
  $("#dClientRows").innerHTML = m.clients.map((c) => `<li class="${c.state === "no" ? "is-no" : ""}">
      ${N.monogram(c)}
      <div><button type="button" class="cl-name" data-open="${esc(c.id)}">${esc(c.name)}</button>${c.why ? `<small>${esc(c.why)}</small>` : ""}</div>
      <div class="r">${c.state ? `${c.state === "yes" ? N.stamp("action", m.fresh === c.id) : `<span class="hint">Doesn't affect them</span>`}<button type="button" class="linkish" data-m="" data-id="${esc(c.id)}">Change</button>`
        : `<button type="button" class="btn btn-quiet btn-small" data-m="yes" data-id="${esc(c.id)}">Affects them</button><button type="button" class="btn btn-quiet btn-small" data-m="no" data-id="${esc(c.id)}">Doesn't</button>`}</div>
    </li>`).join("");
  $("#dClientNone").hidden = m.clients.length > 0;
  const add = $("#dClientAdd");
  add.hidden = !m.others.length;
  add.innerHTML = `<option value="">Add another client</option>${m.others.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("")}`;
}
async function setMatch(id, state) {
  const m = S.match, uid = m.uid;
  let c = m.clients.find((x) => String(x.id) === String(id));
  const other = !c && m.others.find((x) => String(x.id) === String(id));
  const was = c?.state || "";
  if (other) { c = { ...other, why: "Added by you", state: "" }; m.clients.push(c); m.others = m.others.filter((x) => x !== other); }
  c.state = state; m.fresh = state === "yes" ? c.id : null;
  paintMatches();
  m.fresh = null;
  try { await N.call("match", c.id, uid, state); N.changed(); }
  catch (e) {
    c.state = was;
    if (other) { m.clients = m.clients.filter((x) => x !== c); m.others.push(other); }
    if (S.match === m) paintMatches();
    N.toast(`Not saved. ${e.message}`, { bad: true });
  }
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
  $("#mvList").innerHTML = [...groups.values()].map((fs, g) => `<fieldset><label class="mv-g"><input type="checkbox" data-g="${g}"><span><b>${esc(N.withPeriod(fs[0]))}</b><small>Due ${N.fmtDate(fs[0].due)} now</small></span></label>
    ${fs.map((f) => `<label><input type="checkbox" data-i="${x.filings.indexOf(f)}" data-of="${g}">${N.monogram({ id: f.clientId, name: f.clientName })}<span>${esc(f.clientName)}</span></label>`).join("")}</fieldset>`).join("");
  syncMove();
  $("#mv").showModal();
}
const moving = () => $$("#mvList [data-i]:checked").map((b) => S.ext.filings[Number(b.dataset.i)]);
function syncMove() {
  const n = moving().length;
  $("#mvGo").disabled = !n || !$("#mvDate").value;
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
  if (oddDate(el)) { fail("Check the year of the new date."); return; }
  $("#mvGo").disabled = true;
  try {
    const res = await N.call("apply_extension", S.ext.uid, list.map((f) => ({ clientId: f.clientId, key: f.key })), el.value);
    $("#mv").close();
    N.toast(`${plural(res.changed ?? list.length, "filing")} moved to ${N.fmtDate(el.value)}.`, { undo: res.undo });
    N.changed();
    if (S.cur?.uid === S.ext.uid) loadMatches(S.cur);
  } catch (x) { fail(`Not moved. ${x.message}`); }
  $("#mvGo").disabled = false;
}
function bindMatches() {
  $("#dClientRows").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.open) { showView("clients", { id: S.match.clients.find((c) => String(c.id) === b.dataset.open).id }); return; }
    setMatch(b.dataset.id, b.dataset.m);
    ($(`#dClientRows [data-id="${CSS.escape(b.dataset.id)}"]`) || $("#dClientAdd")).focus({ preventScroll: true });
  });
  $("#dClientAdd").onchange = (e) => { if (e.target.value) setMatch(e.target.value, "yes"); };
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
  const uid = S.cur.uid, no = matchNo;
  try {
    const res = await N.call("update_clients", uid);
    if (no !== matchNo || S.cur?.uid !== uid) return;
    S.match = { uid, clients: res.clients || [], others: res.others || [], fresh: null };
    if (!$("#dClients").contains(document.activeElement)) paintMatches();
  } catch (e) { console.warn(e); }
}

/* ---------------- Ctrl+K ---------------- */
const JUMPS = [
  ["Today", "", () => showView("today")], ["Work", "notices replies jobs", () => showView("work")], ["Add a notice", "new reply pdf gst income tax", () => showView("work", { add: true })], ["Register", "", () => showView("register")], ["Clients", "", () => showView("clients")],
  ["Calendar", "", () => showView("calendar")], ["Dates from updates", "deadlines due register", () => showView("deadlines")],
  ["Digest", "pdf report", () => showView("digest")], ["Sources", "", () => showView("sources")], ["Settings", "", () => showView("settings")],
  ["Add client", "new", () => N.clientForm()], ["Import clients", "excel csv", () => showView("clients", { import: true })],
  ["Something happened", "event director shares charge auditor form", () => showView("clients", { event: true })],
  ["Create digest", "client pdf report", () => showView("digest")],
  ["Fetch updates", "check", () => startFetch()],
  ["Theme and colours", "settings appearance dark light", () => { showView("settings"); $("#looks [aria-checked=true]").focus(); }],
  ["Firm name and logo", "settings letterhead", () => { showView("settings"); $("#firmName").focus(); }],
  ["Your practice", "settings practice CA CS chartered accountant company secretary areas", () => { showView("settings"); $("#practiceSeg [aria-checked=true]").focus(); }],
  ["Back up or restore", "settings copy zip backup", () => { showView("settings"); $("#backupBtn").focus(); }],
];
const HIT_SUB = { client: "Client", filing: "Filing", update: "Update", event: "Something happened", job: "Notice" };
let hits = [], hitAt = 0, palNo = 0, palBusy = false, palNext = null;
/** One search at a time. Of the texts typed meanwhile only the last is looked for, or they queue up behind each other. */
async function askPalette(q) {
  if (palBusy) { palNext?.({}); return new Promise((done) => (palNext = done)).then((r) => r || askPalette(q)); }
  palBusy = true;
  try { return await N.call("palette", q); }
  finally { palBusy = false; const go = palNext; palNext = null; go?.(); }
}
async function findAll() {
  const q = $("#palQ").value.trim(), ql = q.toLowerCase(), no = ++palNo;
  const words = ql.split(/\s+/), fits = (text) => words.every((w) => text.toLowerCase().includes(w));
  const screens = JUMPS.filter(([t, more]) => !ql || fits(`${t} ${more}`)).slice(0, q ? 5 : 8)
    .map(([title, , run]) => ({ title, sub: "Go to", run }));
  const flat = (t) => t.toLowerCase().replace(/\s+/g, ""), top = q ? screens.filter((s) => flat(s.title).startsWith(flat(q))) : [];  // "reg" and Enter goes to the register
  let found = [];
  if (q) {
    try { found = ((await askPalette(q)).hits || []).filter((h) => h.kind !== "screen"); }
    catch (e) { console.warn(e); }
    if (no !== palNo) return;
  }
  hits = [...top, ...found.map((h) => ({ title: h.title, sub: h.sub || HIT_SUB[h.kind] || "", mono: h.kind === "client" ? h : null, run: () => jump(h) })), ...screens.filter((s) => !top.includes(s))];
  if (q) hits.push({ title: `Search the register for “${q}”`, sub: "Register", run: () => showView("register", { q }) });
  hitAt = 0;
  paintHits();
}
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
function paintHits() {
  $("#palHits").innerHTML = hits.map((h, i) => `<li role="option" id="hit${i}" data-i="${i}" aria-selected="${i === hitAt}"><span>${h.mono ? `${N.monogram({ id: h.mono.id, name: h.title })} ` : ""}${esc(h.title)}</span><small>${esc(h.sub)}</small></li>`).join("");
  $("#palQ").setAttribute("aria-activedescendant", hits.length ? `hit${hitAt}` : "");
  $(`#hit${hitAt}`)?.scrollIntoView({ block: "nearest" });
}
function openPalette() {
  if ($("dialog[open]")) return;
  flushDraft();
  $("#palQ").value = "";
  hits = []; paintHits();
  $("#pal").showModal();
  $("#palQ").focus();
  findAll();
}
function runHit(i) { const h = hits[i]; if (h) { $("#pal").close(); h.run(); } }
function bindPalette() {
  const later = debounce(findAll, 120);
  $("#findBtn").onclick = openPalette;
  $("#palQ").addEventListener("input", later);
  $("#palQ").addEventListener("keydown", (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step && hits.length) { e.preventDefault(); hitAt = (hitAt + step + hits.length) % hits.length; paintHits(); }
    else if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); runHit(hitAt); }
  });
  $("#palHits").addEventListener("click", (e) => { const li = e.target.closest("li"); if (li) runHit(Number(li.dataset.i)); });
  $("#palHits").addEventListener("mousemove", (e) => { const li = e.target.closest("li"); if (li && Number(li.dataset.i) !== hitAt) { hitAt = Number(li.dataset.i); $$("#palHits li").forEach((x, i) => x.setAttribute("aria-selected", String(i === hitAt))); } });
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
  });
  for (const id of ["dOwner", "dNotes", "dDue"]) $(`#${id}`).addEventListener("change", flushDraft);
  for (const id of ["dOwner", "dNotes"]) $(`#${id}`).addEventListener("blur", () => { flushDraft(); setTimeout(settleFields); });  // by then the focus has moved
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
    if (radios.id !== "stamps") b.click();  // arrowing over the stamps must not mark the entry
    return;
  }
  if (typing || e.altKey) return;
  const inList = ["register", "deadlines", "today"].includes(S.view) || drawerOpen();
  // A key held down must not run through entries nobody has read; only moving repeats.
  const held = e.repeat && !/^(ArrowUp|ArrowDown|[jk])$/i.test(e.key);
  if (e.ctrlKey || e.metaKey) { if (e.key.toLowerCase() === "z" && inList && undoStack.length) { e.preventDefault(); if (!held) undo(); } return; }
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
  $$("#scopeSeg button").forEach((b) => (b.onclick = () => { S.scope = b.dataset.scope; syncScope(); list.scrollTop = 0; loadRegister(); }));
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
  S.other.clear(); undoStack.length = 0; clearPicks();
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
                    clients:  Clients.show({id, add, import, event})   event: open "Something happened"
                    calendar: Calendar.show({key, clientId, date, list, group})  key: a filing to select; group: one filing of several clients
                    digest:   {clientId}   register: {q, tab}   sources: {failing}
   N.toast(text, {undo, ms, bad})  text is plain and gets escaped. undo is a token from the API or a function.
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
    return res;
  },
  go: (view, opts) => showView(view, opts),
  toast(text, { undo: back = null, ms, bad = false } = {}) {
    const fn = typeof back === "function" ? back : back && (async () => {
      try { await N.call("undo", back); N.toast("Undone.", { ms: 2500 }); N.changed(); }
      catch (e) { N.toast(`Not undone. ${e.message}`, { bad: true, undo: back }); }
    });
    toast(bad ? `<b>${esc(text)}</b>` : esc(text), ms || (fn || bad ? 10000 : 5000), fn ? { label: "Undo", fn } : null);
  },
  esc,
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
async function openUpdate(uid) {
  let r = liveRow(uid) || S.other.get(uid);
  if (!r) {
    try { r = (await S.api.results("", "", "", "all", true, "", "", false)).rows.find((x) => x.uid === uid); }
    catch (e) { N.toast(`The update couldn't be opened. ${e.message}`, { bad: true }); return; }
    if (!r) { N.toast("This update is no longer in the register.", { bad: true }); return; }
    S.other.set(uid, r);
  }
  S.sel = uid;
  openDrawer(r);
}

window.addEventListener("pywebviewready", init);
