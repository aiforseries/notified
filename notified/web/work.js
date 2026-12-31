/* Work: every notice from the day it arrives to the reply. The list, "Is this right?", and the job with its steps.
   Also the drop zone on Today and what happens when a file is dropped anywhere in the window.
   Loaded last. Text that comes from a PDF or was typed is always escaped; letters are edited as plain text. */
"use strict";

window.Work = (() => {
  const F = window.Filings, MAX = 40 * 1024 * 1024;
  const root = () => $("#view-work");
  const fail = (what, e) => N.toast(`${what} ${e.message}`, { bad: true });
  const num = (n) => n.toLocaleString("en-IN");
  const blank = (v) => v === null || v === undefined || v === "";
  const newId = () => `n${Date.now().toString(36)}${Math.floor(Math.random() * 1e4).toString(36)}`;
  let mode = "list", no = 0, opts = null;   // mode: list, reading, form, job
  let O = null;                             // work_options()
  async function options() { return (O ||= await N.call("work_options")); }
  const kindOf = (id) => O?.kinds.find((k) => k.id === id);
  const AREAS = ["GST", "Income tax", "TDS", "Other"];

  /* ---------------- money ---------------- */
  const inr = (n) => (blank(n) ? "" : `${n < 0 ? "−" : ""}₹${Math.abs(n).toLocaleString("en-IN", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 })}`);
  /** "₹1,84,000" "Rs. 1.84 lakh" "2 crore" as a number; "" is null; anything else is NaN. */
  function money(text) {
    const t = String(text).toLowerCase().replace(/₹|rs\.?|inr|\/-|,|\s/g, "");
    if (!t) return null;
    const m = /^(\d*\.?\d+|\d+\.)(lakhs?|lacs?|crores?|cr)?$/.exec(t);
    return m ? Math.round(Number(m[1]) * (/^l/.test(m[2] || "") ? 1e5 : m[2] ? 1e7 : 1) * 100) / 100 : NaN;
  }
  const plainNum = (n) => (blank(n) ? "" : n.toLocaleString("en-IN", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 }));
  /** Reads a money field; marks it when it is no amount. */
  function readMoney(el) { const n = money(el.value), bad = Number.isNaN(n); el.setAttribute("aria-invalid", String(bad)); if (!bad && mode === "job") flag(el, ""); return bad ? undefined : n; }
  /** Says at a field of the job what is wrong with it, or takes that away again. */
  function flag(el, text) {
    const box = el.closest(".led-r")?.firstElementChild || el.closest(".field"), was = el.getAttribute("aria-describedby");
    el.setAttribute("aria-invalid", String(!!text));
    if (was) { $(`#${was}`)?.remove(); el.removeAttribute("aria-describedby"); }
    if (!text || !box) return;
    const id = `wkW${newId()}`;
    box.insertAdjacentHTML("beforeend", `<small class="wk-wrong" id="${id}">${esc(text)}</small>`);
    el.setAttribute("aria-describedby", id);
  }
  /** An amount that can't be read is in no figure and in no letter: nobody goes on past it unawares. */
  function oddMoney() {
    const el = $("[data-money][aria-invalid=true], [data-g=rate][aria-invalid=true]", root());
    if (el) { flag(el, ODD(el)); el.focus(); }
    return !!el;
  }
  function oddFigures() {
    if (step !== "figures" || !pend.job.figures || !refused.figures) return false;
    N.toast(`These figures aren't saved. ${refused.figures}`, { bad: true, ms: 9000 });
    return true;
  }
  const ODD = (el) => ("money" in el.dataset ? "Enter this amount in figures." : "Enter the rate in figures, up to 100.");
  const cash = (attrs, v, label) => `<span class="cash"><i aria-hidden="true">₹</i><input ${attrs} data-money inputmode="decimal" autocomplete="off" value="${esc(plainNum(v))}" aria-label="${esc(label)}"></span>`;

  /* ---------------- small parts ---------------- */
  const ICON = {
    ok: `<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10.5 3.5 3.5L15 6.5"/></svg>`,
    x: `<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5.5 5.5 9 9M14.5 5.5l-9 9"/></svg>`,
  };
  const btn = (act, label, cls = "btn-quiet btn-small", more = "") => `<button type="button" class="btn ${cls}" data-act="${act}" ${more}>${esc(label)}</button>`;
  const link = (act, label, more = "") => `<button type="button" class="linkish" data-act="${act}" ${more}>${esc(label)}</button>`;
  const mark = (state) => `<span class="wk-mark is-${state}" aria-hidden="true">${state === "ok" ? ICON.ok : state === "no" ? "!" : ""}</span>`;
  const sec = (title, note, body, cls = "") => `<section class="sec ${cls}"><div class="sec-h"><h2>${esc(title)}</h2><span>${note}</span></div>${body}</section>`;
  const size = (n) => (!n ? "" : n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`);
  const lower = (t) => (t ? t[0].toLowerCase() + t.slice(1) : "");
  const goBtn = (id) => `<button class="btn btn-quiet btn-small" data-work="open" data-id="${esc(id)}">Continue</button>`;

  /** One notice as a row: here, on Today and on a client's page. */
  function row(j, { who = true, fresh = false } = {}) {
    const open = j.state === "open", n = j.due ? daysUntil(j.due) : 0, at = j.steps.findIndex((s) => s.key === j.step);
    const sub = [who && j.clientName, open ? j.next : j.state === "replied" ? `Replied${j.sentOn ? ` on ${N.fmtDate(j.sentOn, "short")}` : ""}${j.ack ? `, ${j.ack}` : ""}` : "Closed", j.handler].filter(Boolean);
    return `<div class="job" data-job="${esc(j.id)}">${N.monogram({ id: j.clientId, name: j.clientName })}
      <div class="job-b"><button class="t" data-work="open" data-id="${esc(j.id)}">${esc(j.title)}</button><p>${sub.map((t) => `<span>${esc(t)}</span>`).join("")}</p>
        ${open ? `<div class="ticks" role="img" aria-label="Step ${at + 1} of ${j.steps.length}, ${esc(j.steps[at]?.name || "")}">${j.steps.map((s, i) => `<i class="${s.done || i < at ? "ok" : i === at ? "at" : ""}"></i>`).join("")}</div>` : ""}</div>
      <div class="job-w"><b>${esc(N.fmtDate(j.due, "short"))}</b><small class="${open && n < 0 ? "is-bad" : ""}">${open ? esc(N.relDay(n)) : "Reply date"}</small></div>
      <div class="job-r">${open ? goBtn(j.id) : N.stamp(j.state, fresh)}</div></div>`;
  }

  /* ---------------- the tray: where a notice is dropped ---------------- */
  /** slim: there is work on the page already, so it takes one line. */
  const tray = (slim = false) => `<section class="tray${slim ? " is-slim" : ""}" aria-label="Add a notice"><div class="tray-art" aria-hidden="true"><i class="sh"></i><i class="sh"><b>Notice</b><u></u><u></u><u></u><u></u><u></u></i></div>
    <div class="tray-t"><h2>${slim ? "Another notice?" : "A notice has arrived?"}</h2><p>${slim ? "Drop the PDF here." : "Drop the PDF here. Notified reads the client, the reference and the dates from it on this PC, then sets up the reply."}</p></div>
    <div class="tray-a"><button class="btn${slim ? " btn-quiet btn-small" : ""}" data-work="pick">Choose the PDF</button><button class="linkish" data-work="manual">Start without a PDF</button></div></section>`;

  /* ================ which page ================ */
  /** {id, step, sub} a job; {add} a new notice; {from} a notice filing without a job; {client} a new notice for them. */
  async function show(o) {
    opts = o || null;
    const me = ++no;
    try { await options(); } catch (e) { return paintError(e); }
    if (me !== no) return;
    if (o?.from) return fromFiling(o.from);
    if (o?.add) return startForm({ clientId: o.client ?? null });
    if (o?.id != null) return openJob(o.id, o);
    leaveJob();
    mode = "list";
    await load();
  }
  function leaveJob() { flush(); J = null; L = {}; }
  function paintError(e) {
    mode = "list";
    root().innerHTML = `<header class="head"><div><h1 tabindex="-1" data-home>Work</h1></div></header><div class="cl-empty"><h2>Work couldn't be read</h2><p>${esc(e.message)}</p><button class="btn" data-act="retry">Try again</button></div>`;
  }
  const home = () => $("[data-home]", root())?.focus({ preventScroll: true });
  /** Repaints and puts the focus back; in a list, on the line it was on. */
  function place(paint) {
    const at = document.activeElement, li = root().contains(at) && at.closest("[data-paper]")?.dataset.paper, act = at?.dataset?.act;
    const typed = ["wkPaperName", "wkPaperFrom"].map((id) => $(`#${id}`)).filter(Boolean), of = typed[0]?.form.dataset.of;
    F.keepPlace(root(), paint);
    for (const el of typed) { const now = $(`#${el.id}`); if (now && now !== el && now.form.dataset.of === of) now.value = el.value; }  // not added yet
    if (li && !at.isConnected) { const now = $(`[data-paper="${li}"]`, root()); (now && ($(`[data-act="${act}"]`, now) || $("button", now)))?.focus({ preventScroll: true }); }
  }

  /* ================ the list, which is also the notices register ================ */
  const TABS = [["open", "Open"], ["replied", "Replied"], ["closed", "Closed"], ["all", "All"]];
  let jobs = [], counts = {}, tab = "open", by = "";
  async function load() {
    const me = ++no;
    try { const r = await N.call("work"); if (me !== no || mode !== "list") return; jobs = r.jobs; counts = r.counts || {}; }
    catch (e) { if (me === no) paintError(e); return; }
    repaint("work", () => mode === "list" && paintList());
  }
  function paintList() {
    const who = [...new Set(jobs.map((j) => j.handler).filter(Boolean))].sort();
    if (!who.includes(by)) by = "";
    const mine = jobs.filter((j) => !by || j.handler === by), shown = mine.filter((j) => tab === "all" || j.state === tab), late = shown.filter((j) => j.state === "open" && daysUntil(j.due) < 0).length;
    const count = (t) => (t === "all" ? mine.length : mine.filter((j) => j.state === t).length);
    const none = { open: ["Nothing is waiting for a reply", "Replied and closed notices are under the other tabs."], replied: ["No replies on record yet", "A notice moves here when you mark it replied."], closed: ["Nothing is closed yet", "Close a notice when nothing more is expected."], all: ["No notices", ""] }[tab];
    place(() => {
      root().innerHTML = `<header class="head"><div><h1 tabindex="-1" data-home>Work</h1><p class="head-sub">Notices from the day they arrive to the reply.${late ? ` <b class="is-bad">${plural(late, "reply", "replies")} overdue.</b>` : ""}</p></div>
        <div class="head-tools">${jobs.length ? `<button class="btn" data-act="add">Add a notice</button>` : ""}</div></header>${draftNote()}
        ${!jobs.length ? `<div class="scroll wk-first">${tray()}
            <ol class="wk-how"><li><b>Read</b>The app finds the client, reference and dates. You check them.</li><li><b>Collect</b>A list of papers for this kind of notice, and a letter that asks the client for them.</li><li><b>Reply</b>The letter fills itself in from the notice and your figures. You write the answers.</li></ol></div>`
        : `<div class="filters"><div class="seg" role="radiogroup" aria-label="Which notices" id="wkTabs">${TABS.map(([k, l]) => `<button role="radio" data-act="tab" data-k="${k}" aria-checked="${k === tab}">${l} <small>${count(k) || ""}</small></button>`).join("")}</div>
            ${who.length > 1 ? `<select id="wkBy" aria-label="Handled by"><option value="">Everyone</option>${who.map((w) => `<option ${w === by ? "selected" : ""}>${esc(w)}</option>`).join("")}</select>` : ""}</div>
          <div class="scroll" data-keep="list"><div class="jobs">${shown.map((j) => row(j)).join("") || `<div class="wk-none"><h3>${none[0]}</h3><p>${none[1]}</p></div>`}</div>${tab === "open" ? tray(true) : ""}</div>`}`;
    });
  }

  /* ================ a new notice: "Is this right?" ================ */
  let D = null;       // what is being entered: {token, name, read, f, hand:Set, from, adding}. Kept until it is set up or thrown away.
  let clients = [];
  const AMOUNTS = { compare: [["shown", "Amount the notice shows"], ["paid", "Amount paid or declared"]], demand: [["claimed", "Amount they ask for"]], none: [] };
  const labelsOf = (kind) => ({ ...Object.fromEntries((AMOUNTS[kind?.figures] || []).map(([k, l]) => [k, l])), ...(kind?.figureLabels || {}) });
  const draftNote = () => (D && mode === "list" ? `<div class="wk-box"><span>A notice${D.f.ref ? ` (${esc(D.f.ref)})` : ""} is half entered.</span><span class="wk-acts">${btn("form", "Go on with it")}${link("drop-draft", "Discard")}</span></div>` : "");
  const emptyForm = () => ({ clientId: null, kind: "", ref: "", dated: "", replyBy: "", period: "", to: "", asked: "", amounts: { shown: null, paid: null, claimed: null }, handler: "", rememberId: true });
  const loadClients = async () => { [{ clients }] = await Promise.all([N.call("clients"), F.options()]); };

  async function startForm(f = {}, more = {}) {
    leaveJob();
    try { await loadClients(); } catch (e) { return paintError(e); }
    if (!D || Object.keys(more).length || f.clientId != null) D = { token: "", name: "", read: null, from: null, hand: new Set(), adding: !clients.length, ...more, f: { ...emptyForm(), ...f } };
    if (D.f.clientId == null && clients.length === 1) D.f.clientId = clients[0].id;
    fillHandler();
    mode = "form"; paintForm(); home();
  }
  /** From the filing that "Something happened" made: its date and reference are known. */
  async function fromFiling(f) {
    const form = { clientId: f.clientId, replyBy: f.due, ref: f.period || "" };
    form.kind = kindOf(/it_defective$/.test(f.key) ? "it_139_9" : /it_adjustment$/.test(f.key) ? "it_143_1a" : "")?.id || "";  // the others don't say which notice it was
    await startForm(form, { from: f });
  }
  function fillHandler() { if (D && !D.f.handler) D.f.handler = clients.find((c) => c.id === D.f.clientId)?.owner || ""; }

  async function pick() {
    try {
      const r = await N.call("notice_pick");
      if (!r.cancelled && r.token) await took(r);
    } catch (e) { fail("The PDF couldn't be read.", e); }
  }
  const asBase64 = (file) => new Promise((done, bad) => { const r = new FileReader(); r.onload = () => done(String(r.result).split(",")[1] || ""); r.onerror = () => bad(new Error("Windows wouldn't let the file be read.")); r.readAsDataURL(file); });
  const tooBig = (file) => (file.size > MAX ? `${file.name} is larger than 40 MB.` : "");
  async function dropNotice(files) {
    const pdfs = files.filter((f) => /\.pdf$/i.test(f.name) || f.type === "application/pdf"), file = pdfs[0];
    if (!file) return N.toast("That is not a PDF. Save the notice as a PDF and drop it again, or start without one.", { bad: true });
    if (tooBig(file)) return N.toast(tooBig(file), { bad: true });
    const back = { mode, view: N.view };
    $("#toast").hidden = true;  // it was about the file before this one
    if (N.view !== "work") showView("work", { quiet: true });
    leaveJob(); no++;
    mode = "reading";
    root().innerHTML = `<div class="wk-reading" role="status"><div class="tray-art" aria-hidden="true"><i class="sh"></i><i class="sh"><b>Notice</b><u></u><u></u><u></u><u></u><u></u></i></div><h1 tabindex="-1" data-home>Reading the notice</h1><p>${esc(file.name)}</p></div>`;
    home();
    try { await options(); await took(await N.call("notice_drop", file.name, await asBase64(file)), pdfs.length > 1 ? "One notice at a time: the first PDF was read." : ""); }
    catch (e) { fail("The PDF couldn't be read.", e); D && back.mode === "form" ? (mode = "form", paintForm()) : N.go(back.view === "today" ? "today" : "work"); }
  }
  /** The PDF has been read: what was typed by hand stays, blanks are filled from it. */
  async function took(r, said = "") {
    const { type = "", ...g } = r.guess || {}, was = D, old = D && !D.token ? D : null, f = { ...emptyForm(), ...Object.fromEntries(Object.entries(g).filter(([, v]) => !blank(v))) };
    f.amounts = { ...emptyForm().amounts, ...(g.amounts || {}) };
    if (old) for (const k of Object.keys(f)) { if (k === "amounts") for (const a of Object.keys(f.amounts)) f.amounts[a] = old.f.amounts[a] ?? f.amounts[a]; else if (!blank(old.f[k])) f[k] = old.f[k]; }
    await startForm(f, { token: r.token, name: r.name, read: r.read || {}, from: old?.from || null, hand: old?.hand || new Set(), newType: type, guess: g });
    if (was?.token && was.token !== r.token) N.toast("This notice takes the place of the one that was half entered.", { undo: () => { D = was; mode = "form"; paintForm(); } });
    else if (said) N.toast(said);
  }

  const FIELDS = { clientId: "client", kind: "kind", ref: "ref", dated: "dated", replyBy: "reply_by", period: "period", to: "to", asked: "asked", shown: "shown", paid: "paid", claimed: "claimed" };
  const spanOf = (k) => (D.read?.spans || []).filter((s) => s.field === FIELDS[k] || (k === "clientId" && (s.field === "gstin" || s.field === "pan")) || s.field === `amounts.${k}`);
  /** The words of the notice with what was found marked. Offsets count characters as Python does. */
  function pageHtml() {
    const raw = D.read.text || "", t = /[\ud800-\udfff]/.test(raw) ? [...raw] : raw, cut = (a, b) => esc(typeof t === "string" ? t.slice(a, b) : t.slice(a, b).join(""));
    const back = Object.fromEntries(Object.entries(FIELDS).flatMap(([k, v]) => [[v, k], [`amounts.${v}`, k]]));
    /* a date can lie within the sentence that says what they ask, so the text is cut at every edge; the shortest leads a click */
    const keyOf = (s) => back[s.field] || (s.field === "gstin" || s.field === "pan" ? "clientId" : ""), fits = (D.read.spans || []).filter((s) => 0 <= s.start && s.start < s.end && s.end <= t.length);
    const spans = fits.filter((s, i) => !fits.some((o, n) => n !== i && keyOf(o) === keyOf(s) && o.start <= s.start && s.end <= o.end && (o.end - o.start > s.end - s.start || n < i))).sort((a, b) => a.end - a.start - (b.end - b.start));  // the PAN lies within the GSTIN
    const edges = [...new Set([0, t.length, ...spans.flatMap((s) => [s.start, s.end])])].sort((a, b) => a - b);
    return edges.slice(1).map((end, i) => {
      const from = edges[i], on = spans.filter((s) => s.start <= from && end <= s.end), keys = [...new Set(on.map(keyOf).filter(Boolean))];
      return on.length ? `<span class="hl${keys.length > 1 ? " is-in" : ""}"${keys.length ? ` data-h="${keys.join(" ")}"` : ""}>${cut(from, end)}</span>` : cut(from, end);
    }).join("");
  }
  /** Under a field: that the notice says something else, where the value came from, or that it was not found. */
  function hint(k) {
    const r = D.read, v = k in D.f.amounts ? D.f.amounts[k] : D.f[k], found = k in D.f.amounts ? D.guess?.amounts?.[k] : D.guess?.[k], day = k === "dated" || k === "replyBy", b = r?.because?.reply_by;
    const other = !["kind", "asked", "to"].includes(k) && !blank(v) && !blank(found) && String(v).toLowerCase() !== String(found).toLowerCase();
    const t = other ? `The notice says ${day ? N.fmtDate(found) : typeof found === "number" ? inr(found) : found}.` : k === "replyBy" && (b || r?.days || blank(v)) ? (b && (blank(v) || found) ? b : r?.days ? `The notice says within ${r.days} days. Count them from the day it reached the client.` : blank(v) ? kindOf(D.f.kind)?.hint : "") || ""
      : "", none = !t && r && !r.scanned && !r.locked && (r.text || "").trim() && blank(v) && !D.hand.has(k);
    return t || none ? `<small class="wk-hint${other || blank(v) ? " is-blank" : ""}">${esc(t || "Not found on the notice")}</small>` : "";
  }
  function paintForm() {
    const f = D.f, r = D.read, kind = kindOf(f.kind), got = r && !r.scanned && !r.locked && (r.text || "").trim(), because = r?.because || {}, lab = labelsOf(kind);
    const text = (k, label, more = "") => `<label class="field" data-k="${k}"><span>${label}</span><input id="wkF_${k}" data-f="${k}" value="${esc(f[k])}" autocomplete="off" spellcheck="false" ${more}>${hint(k)}</label>`;
    const areas = AREAS.filter((a) => O.kinds.some((k) => k.area === a));
    const cl = clients.find((c) => c.id === f.clientId), ids = r?.found && (r.found.gstin || r.found.pan), whose = clients.find((c) => c.id === r?.found?.clientId);
    const own = whose && whose === cl, theirs = cl && whose && !own, ask = ids && cl && !theirs && !(own && /GSTIN|PAN/.test(because.client || ""));
    place(() => {
      root().innerHTML = `<button class="linkish cl-back" data-act="list">All notices</button>
      <header class="head"><div><h1 tabindex="-1" data-home>${r ? "Is this right?" : "Add a notice"}</h1><p class="head-sub">${got ? "Read from the PDF on this PC. Nothing was sent anywhere. Point at a box to see where it came from." : r ? "The PDF is kept with the work. Fill in the details from it." : "Enter what the notice says. You can add the PDF now or later."}</p></div></header>
      <form class="rd" id="wkForm" novalidate>
        <div class="rd-l" data-keep="page">${got ? `<div class="sht rd-page" data-palette="${esc(S.boot.settings.palette)}" data-theme="light" tabindex="0" aria-label="The text of the notice">${pageHtml()}</div>`
          : r ? `<div class="rd-none"><h2>${r.locked ? "This PDF has a password" : "This PDF is a scan"}</h2><p>${r.locked ? "Open it with its password, print it to a new PDF, and drop that one here. Or fill in the details yourself." : "Its text can't be read. Fill in the details, with the PDF open beside this window."}</p><p class="rd-file">${esc(D.name)}</p>${btn("pick", "Choose another PDF")}</div>`
          : `<div class="rd-none">${tray().replace("Start without a PDF", "").replace("A notice has arrived?", "Do you have the PDF?").replace(/<button class="linkish" data-work="manual"><\/button>/, "")}<p>Drop it here and the blanks on the right are filled from it. What you have typed stays.</p></div>`}</div>
        <div class="rd-r" data-keep="form">
          ${D.adding ? newClient(r?.found || {}) : `<label class="field" data-k="clientId"><span>Client${own && because.client ? `, matched by ${esc({ "GSTIN matches": "GSTIN", "PAN matches": "PAN", "Name matches": "name" }[because.client] || lower(because.client))}` : ""}</span>
            <select id="wkF_clientId" data-f="clientId" ${D.from ? "disabled" : ""}>${cl ? "" : `<option value="">Pick a client</option>`}${clients.map((c) => `<option value="${esc(c.id)}" ${c === cl ? "selected" : ""}>${esc(c.name)}</option>`).join("")}${D.from ? "" : `<option value="new">Add a new client…</option>`}</select>${!cl && got ? `<small class="wk-hint is-blank">No client matches the notice. Pick one, or <button type="button" class="linkish" data-act="new-client">add this client</button>.</small>` : theirs ? `<small class="wk-hint is-blank">${/GSTIN|PAN/.test(because.client) ? `The ${because.client.split(" ")[0]} on this PDF is that of ${esc(whose.name)}.` : `This PDF names ${esc(whose.name)}.`} Check that it is the right one.</small>` : ""}</label>
            ${ask ? `<label class="wk-check"><input type="checkbox" id="wkF_rememberId" data-f="rememberId" ${f.rememberId ? "checked" : ""}><span>Keep the ${r.found.gstin ? "GSTIN" : "PAN"} ending ${esc((r.found.gstin || r.found.pan).slice(-4))} with ${esc(cl.name)}</span></label>` : ""}`}
          <label class="field" data-k="kind"><span>Kind of notice</span><select id="wkF_kind" data-f="kind">${kind ? "" : `<option value="">Pick the kind</option>`}${areas.map((a) => `<optgroup label="${esc(a)}">${O.kinds.filter((k) => k.area === a).map((k) => `<option value="${esc(k.id)}" ${k === kind ? "selected" : ""}>${esc(k.name)}${k.forms?.length && !k.forms.some((x) => k.name.includes(x)) ? ` (${esc(k.forms.slice(0, 2).join(", "))})` : ""}</option>`).join("")}</optgroup>`).join("")}</select>${hint("kind")}</label>
          ${text("ref", "Reference number", `maxlength="120"`)}
          <div class="row2">${text("dated", "Dated", `type="date"`)}${text("replyBy", "Reply by", `type="date" required`)}</div>
          ${text("period", "Period", `maxlength="80" placeholder="${kind?.area === "Income tax" ? "e.g. AY 2025-26" : "e.g. September 2026"}"`)}
          ${(AMOUNTS[kind?.figures] || []).length ? `<div class="${kind.figures === "compare" ? "row2" : ""}">${AMOUNTS[kind.figures].map(([k]) => `<div class="field" data-k="${k}"><span>${esc(lab[k])}</span>${cash(`id="wkF_${k}" data-f="${k}"`, f.amounts[k], lab[k])}${hint(k)}</div>`).join("")}</div>` : ""}
          ${text("to", "Addressed to <em>the officer you reply to</em>", `maxlength="300"`)}
          <label class="field" data-k="asked"><span>What they ask, in a sentence</span><textarea id="wkF_asked" data-f="asked" rows="2" maxlength="600">${esc(f.asked)}</textarea>${hint("asked")}</label>
          <label class="field"><span>Handled by <em>optional</em></span><input id="wkF_handler" data-f="handler" list="ownerList" value="${esc(f.handler)}" autocomplete="off" maxlength="80"></label>
        </div></form>
      <footer class="wk-foot"><p class="form-error" id="wkErr" role="alert" hidden></p><span class="sp"></span><button type="button" class="btn btn-quiet" data-act="drop-draft">Discard</button><button class="btn" form="wkForm" id="wkGo">Set up the work</button></footer>`;
    });
  }
  function newClient(found) {
    const types = F.options.v?.types || [];
    return `<fieldset class="wk-new"><legend>Add this client first</legend><label class="field"><span>Name</span><input id="wkNewName" value="${esc(D.newName ?? (found.name || ""))}" maxlength="200" autocomplete="off"></label>
      <label class="field"><span>Type</span><select id="wkNewType"><option value="">Pick the type</option>${types.map((t) => `<option value="${esc(t.key)}" ${D.newType === t.key ? "selected" : ""}>${esc(t.label)}</option>`).join("")}</select></label>
      ${found.gstin || found.pan ? `<p class="hint">The ${found.gstin ? "GSTIN" : "PAN"} on the notice, ending ${esc((found.gstin || found.pan).slice(-4))}, is kept with them.</p>` : ""}
      <p class="form-error" id="wkNewErr" role="alert" hidden></p><div class="wk-acts">${btn("save-client", "Add client", "btn-small")}${clients.length ? link("old-client", "Pick from the list") : ""}</div></fieldset>`;
  }
  async function saveClient(b) {
    const name = $("#wkNewName").value.trim(), type = $("#wkNewType").value, err = $("#wkNewErr"), found = D.read?.found || {};
    const say = (t, el) => { err.textContent = t; err.hidden = !t; el?.focus(); };
    if (!name) return say("Enter the client's name.", $("#wkNewName"));
    if (!type) return say("Pick the type of client.", $("#wkNewType"));
    say(""); b.disabled = true;
    try {
      const { client, undo } = await N.call("save_client", { name, type, facts: {}, gst_scheme: "", ...(found.gstin && { gstin: [found.gstin] }), ...(found.pan && { pan: found.pan }) });
      await loadClients();
      D.f.clientId = client.id; D.adding = false; fillHandler(); D.hand.add("clientId");
      paintForm();
      $("[data-f=kind]", root())?.focus();
      N.toast(`${client.name} is added. Answer the questions on the client's page later.`, { undo: async () => { await N.call("undo", undo); D && (D.f.clientId = null); await loadClients(); if (mode === "form") paintForm(); N.changed(); } });
      N.changed();
    } catch (e) { say(`Not added. ${e.message}`); b.disabled = false; }
  }
  const formErr = (t, el) => { const p = $("#wkErr"); if (!p) return; p.textContent = t; p.hidden = !t; el?.focus(); };
  async function setUp() {
    const f = D.f, at = (k) => $(`[data-f="${k}"]`, root()), go = $("#wkGo");
    if (go.disabled) return;
    for (const k of ["dated", "replyBy"]) { fixYear(at(k)); if (oddDate(at(k))) return formErr("Check this date. It is incomplete or the year is wrong.", at(k)); f[k] = at(k).value; }
    const odd = $("#wkForm [data-money][aria-invalid=true]");
    if (D.adding) return formErr("Add the client first.", $("#wkNewName"));
    if (f.clientId == null) return formErr("Pick the client.", at("clientId"));
    if (!f.kind) return formErr("Pick the kind of notice.", at("kind"));
    if (!f.replyBy) return formErr("Enter the date to reply by.", at("replyBy"));
    if (odd) return formErr("Enter this amount in figures.", odd);
    if (kindOf(f.kind)?.needsDated && !f.dated && !D.from) return formErr("Enter the date of the notice.", at("dated"));
    formErr(""); go.disabled = true;
    try {
      const { handler, rememberId, amounts, ...rest } = f, ask = !!$("[data-f=rememberId]", root());
      const res = await N.call("start_job", { ...rest, amounts, handler: handler.trim(), rememberId: ask && rememberId, ...(D.token && { token: D.token }), ...(D.from && { filingKey: D.from.key }) }), was = D;
      D = null;
      await openJob(res.job.id, { step: "read", job: res.job });
      N.toast("Set up. The reply date is on Today and in the Calendar.", { undo: async () => {
        await N.call("undo", res.undo);
        if (J?.id === res.job.id) J = null;
        D = { ...was, token: "", read: null, guess: null }; N.toast("Undone. The details are still here; choose the PDF again to keep it with them.");
        if (N.view === "work") { mode = "form"; paintForm(); }
        N.changed();
      } });
      N.changed();
    } catch (e) { formErr(`Not set up. ${e.message}`); go.disabled = false; }
  }
  /** Light the words a field came from, and the field the words went to. */
  function light(k, scroll = false) {
    if (mode !== "form") return;
    $$(".hl.is-on, .field.is-on", root()).forEach((el) => el.classList.remove("is-on"));
    if (!k) return;
    const spans = $$(`.hl[data-h~="${k}"]`, root());
    spans.forEach((el) => el.classList.add("is-on"));
    if (spans.length) $(`.field[data-k="${k}"]`, root())?.classList.add("is-on");
    if (scroll && spans[0]) { const box = $(".rd-l", root()), top = spans[0].getBoundingClientRect().top - box.getBoundingClientRect().top; if (top < 20 || top > box.clientHeight - 50) box.scrollBy({ top: top - box.clientHeight / 3, behavior: "auto" }); }
  }

  /* ================ one job ================ */
  let J = null, L = {}, step = "read", sub = "", marks = true;   // L: the letters, by kind. sub: "request" beside the papers, "due" and so on
  let editing = null, details = false, done = {}, fresh = false, allLog = false, blockAt = null, firmLogo = null;
  const DO = { read: "I've read it", papers: "Papers are ready", figures: "Figures are right", reply: "Reply is ready", check: "Checked", send: "Mark replied" };
  const idx = (k) => J.steps.findIndex((s) => s.key === k);
  const wanted = () => J.papers.filter((p) => p.source !== "notice" && p.state !== "na");
  const lacking = () => J.papers.filter((p) => p.state === "want");
  const fromClient = () => lacking().filter((p) => p.source === "client");

  async function openJob(id, { step: at, sub: s = "", job = null } = {}) {
    const me = ++no, same = J?.id === id;
    if (same) await flush(); else leaveJob();
    try { job ||= (await N.call("job", id)).job; }
    catch (e) { if (me === no) { fail("The notice couldn't be opened.", e); mode = "list"; J = null; await load(); } return; }
    if (me !== no) return;
    J = job; mode = "job"; sub = s; editing = null; details = false; allLog = false;
    if (!same) { L = {}; done = {}; refused = {}; }
    if (pend.id === id) onto(J, pend.job);  // what could not be saved yet
    const left = lost.get(id);
    if (left) { lost.delete(id); pend.id = id; Object.assign(pend.job, left.job); onto(J, left.job); for (const [k, v] of Object.entries(left.letter)) mergeInto(pend.letter[k] ||= {}, v); soon(); }
    step = J.steps.some((x) => x.key === at) ? at : J.state === "open" ? J.step : "send";
    if (!J.steps.some((x) => x.key === step)) step = "read";
    await needs();
    if (me !== no) return;
    paintJob(); home();
    if (has()) soon();
  }
  /** The letter a step shows. */
  async function needs() {
    const kind = step === "reply" ? "reply" : sub === "request" ? "request" : "";
    if (!kind) return;
    const id = J.id;
    try { const { letter } = await N.call("letter", id, kind); if (J?.id !== id) return; L[kind] = over(letter, kind); } catch (e) { fail("The letter couldn't be made.", e); L[kind] = null; }
    if (kind === "request" && firmLogo === null) firmLogo = await N.call("firm").then((r) => (r.firm || r).logo || "").catch(() => "");
  }
  async function goStep(k, { sub: s = "", focus = true } = {}) {
    if (oddMoney()) return;
    await flush();
    if (!J) return;
    if (k !== step && oddFigures()) return;
    step = k; sub = s; editing = null; details = k === "read" && ["title", "ref", "dated", "period", "to", "asked"].some((x) => x in pend.job && refused[x]);
    const id = J.id;
    await needs();
    if (J?.id !== id || mode !== "job") return;
    paintJob();
    if (has()) soon();
    $(".wk-body", root()).scrollTop = 0;
    if (focus) $("[data-step-h]", root())?.focus({ preventScroll: true });
  }

  /* ---------- saving: what is typed is kept at once and sent a moment later ---------- */
  const pend = { id: null, job: {}, letter: {} }, lost = new Map();
  let timer = 0, saving = Promise.resolve(), refused = {};  // refused: {what: why}, for this notice
  const has = () => Object.keys(pend.job).length + Object.keys(pend.letter).length > 0;
  function mergeInto(to, from) { for (const [k, v] of Object.entries(from)) to[k] = { ...to[k], ...v }; return to; }
  const soon = () => { say("Saving…"); clearTimeout(timer); timer = setTimeout(flush, 600); };
  const say = (t, bad = false) => { const el = $("#wkSaid"); if (el) { el.textContent = t; el.classList.toggle("is-bad", bad); } };
  /** The page's checks are a list, what is saved for them is only {read}: the one is not laid over the other. */
  const onto = (job, { checks, ...rest }) => Object.assign(job, rest, checks && { checks: job.checks.map((c) => (c.person ? { ...c, ok: checks.read } : c)) });
  function edit(change) { pend.id = J.id; for (const k in change) delete refused[k]; Object.assign(pend.job, change); onto(J, change); soon(); }
  function editLetter(kind, what) { pend.id = J.id; mergeInto(pend.letter[kind] ||= {}, what); soon(); }
  /** A copy of the job from the data file, with what could not be saved yet laid over it. */
  const kept = (job) => (pend.id === job.id ? onto({ ...job }, pend.job) : job);
  /** The fields that were refused say why, wherever they are painted. */
  function showRefused() {
    for (const k of Object.keys(pend.job)) { const el = refused[k] && $(`[data-j="${k}"]`, root()); if (el && el.getAttribute("aria-invalid") !== "true") flag(el, refused[k]); }
  }
  /** The letter with what is typed and not saved yet laid over it. */
  function over(m, kind) {
    const p = pend.id === J?.id && pend.letter[kind];
    if (!m || !p) return m;
    for (const b of m.blocks) if (b.id in (p.edits || {})) { b.text = p.edits[b.id]; b.removed = b.text !== null && !b.text.trim(); }
    for (const f of m.fields) if (f.key in (p.fields || {})) f.value = p.fields[f.key] ?? f.auto;
    for (const x of m.parts) if (x.key in (p.parts || {})) x.on = p.parts[x.key];
    return m;
  }
  /** Saves what was typed. If it is refused, each thing goes by itself: one wrong detail doesn't hold up the rest. */
  async function send(id, job, letter) {
    const left = { job: {}, letter: {} }, here = () => J?.id === id;
    let got = null, error = null;
    const parts = [["", Object.entries(job).map(([k, v]) => ({ [k]: v }))], ...Object.entries(letter).map(([kind, what]) => [kind, Object.entries(what).flatMap(([part, all]) => Object.entries(all).map(([k, v]) => ({ [part]: { [k]: v } })))])];
    for (const [kind, all] of parts) {
      const lay = kind ? mergeInto : Object.assign;
      const put = async (what) => { const r = await (kind ? N.call("save_letter", id, kind, what) : N.call("save_job", id, what)); got = r.job || got; if (kind && here()) L[kind] = over(r.letter, kind); };
      const one = async (what) => {
        try { await put(what); } catch (e) {
          error = e; lay(kind ? (left.letter[kind] ||= {}) : left.job, what);
          const [k, v] = Object.entries(what)[0];
          if (!kind && here()) refused[k] = e.message;
          const el = !kind && here() && $(`[data-j="${k}"]`, root());
          if (el && el.value === v) flag(el, e.message);  // unless it has been put right meanwhile
        }
      };
      if (all.length === 1) await one(all[0]);
      else if (all.length) { try { await put(all.reduce((a, b) => lay(a, b), {})); } catch { for (const what of all) await one(what); } }
    }
    return { got, left, error };
  }
  function flush() {
    clearTimeout(timer);
    const by = $("#wkHandler");  // its name is saved on leaving the field, and the page may be left from within it
    if (by && by === document.activeElement && mode === "job" && J && by.value.trim() !== (J.handler || "")) { pend.id = J.id; pend.job.handler = J.handler = by.value.trim(); }
    if (!has()) return saving;
    const { id, job, letter } = pend, wrote = Object.keys(job);
    pend.job = {}; pend.letter = {};
    return (saving = saving.then(async () => {
      const { got, left, error } = await send(id, job, letter);
      if (J?.id !== id) {
        if (error) { lost.set(id, left); N.toast(`Not saved. ${error.message.replace(/[^.!?]$/, "$&.")} Open the notice again: what you typed is still there.`, { bad: true, ms: 15000 }); }
        return;
      }
      if (error) {  // still here: it goes along with the next save
        const more = has();  // typed meanwhile: that is not kept waiting
        pend.id = id; pend.job = { ...left.job, ...pend.job };
        for (const [k, v] of Object.entries(left.letter)) pend.letter[k] = mergeInto(mergeInto({}, v), pend.letter[k] || {});
        clearTimeout(timer); timer = setTimeout(flush, more ? 600 : 10000);
      }
      if (got && wrote.some((k) => k !== "notes") && step === "reply" && !letter.reply) await N.call("letter", id, "reply").then((r) => J?.id === id && (L.reply = over(r.letter, "reply")), () => null);
      if (J?.id !== id) return;
      take(got);
      if (error) say(`Not saved. ${error.message}`, true); else if (!has()) say("Saved");
    }));
  }
  /** A newer copy of the job: what is being typed stays, the rest of the page follows. */
  function take(job) {
    if (!job || J?.id !== job.id) return;
    J = kept(job);
    if (mode === "job") repaint("work-parts", paintParts);
  }
  /** A change made with a button: saved at once, then shown. Returns the answer, or null when it failed. */
  async function act(call, said, { undo = true, whole = true, saved = "" } = {}) {
    await flush();
    if (!J || (saved && unsaved(saved))) return null;
    try {
      const id = J.id, res = await call();
      if (J?.id === id && res.job) { J = kept(res.job); if (whole && mode === "job") paintJob(); }
      if (said) N.toast(typeof said === "function" ? said(res) : said, { undo: undo && res.undo });
      quietly();
      return res;
    } catch (e) { fail("Not saved.", e); return null; }
  }
  /** A file holds only what is saved: it is not made without the words on the page. */
  function unsaved(what) {
    if (!has()) return false;
    const why = $("#wkSaid")?.classList.contains("is-bad") ? $("#wkSaid").textContent.replace(/^Not saved\. /, "") : "Try again in a moment.";
    N.toast(`${what} Something you typed isn't saved yet. ${why}`, { bad: true, ms: 9000 });
    return true;
  }
  let mine = false;
  function quietly() { mine = true; N.changed(); mine = false; }  // the counts elsewhere follow; this page is up to date

  /* ---------- the page ---------- */
  function paintJob() {
    const closed = J.state !== "open";
    place(() => {
      root().innerHTML = `<header class="hero cover${closed ? " is-closed" : ""}" id="wkCover"></header>
        <div class="scroll wk-body" data-keep="step">${step === "reply" || sub === "request" ? `<div id="wkStep"></div>` : `<div class="two"><div id="wkStep"></div><aside id="wkSide"></aside></div>`}</div>
        <footer class="wk-foot" id="wkFoot"></footer>`;
      paintCover(); paintStep(); paintSide(); paintFoot(); showRefused();
    });
    fresh = false;
  }
  function paintParts() {
    if (mode !== "job" || !J) return;
    const at = document.activeElement;
    if (!$("#wkCover")) return;
    if (at?.id !== "wkHandler") place(paintCover);
    if (at?.id !== "wkNotes") place(paintSide);
    place(paintFoot);
    if (sub === "request" || step === "reply") paintLetter();
    else if (step === "figures") paintSums();
    else if (step === "check") place(paintStep);
  }
  function paintCover() {
    const n = J.due ? daysUntil(J.due) : 0, open = J.state === "open", furthest = idx(J.step);
    const el = $("#wkCover");
    if (!el) return;
    el.innerHTML = `<div class="cover-t"><div><button class="linkish" data-act="list">All notices</button><h1 tabindex="-1" data-home>${esc(J.title)}</h1></div>
        ${open ? `<div class="leaf${n < 0 ? " is-late" : ""}"><b>${esc(N.fmtDate(J.due, "short"))}</b><span>Reply by. <strong>${esc(N.relDay(n))}</strong></span></div>` : `<div class="leaf">${N.stamp(J.state, fresh)}<span>${J.sentOn ? esc(N.fmtDate(J.sentOn)) : ""}</span></div>`}</div>
      <div class="cover-m"><button class="cl" data-act="client">${N.monogram({ id: J.clientId, name: J.clientName })}<span>${esc(J.clientName)}</span></button>
        <label>Handled by <input id="wkHandler" list="ownerList" value="${esc(J.handler || "")}" placeholder="Nobody yet" autocomplete="off" maxlength="80"></label>${J.ref ? `<span class="ref">${esc(J.ref)}</span>` : ""}<span>${esc(J.kindName)}</span></div>
      <nav aria-label="Steps"><ol class="track">${J.steps.map((s, i) => { const ok = !open || s.done, next = open && !ok && i === furthest; return `<li class="${ok ? "ok" : ""}${next ? " next" : ""}${s.key === step ? " on" : ""}"><button data-act="step" data-k="${s.key}" ${s.key === step ? `aria-current="step"` : ""}><b aria-hidden="true">${ok ? ICON.ok : i + 1}</b><span>${esc(s.name)}</span>${ok ? `<span class="vh">, done</span>` : ""}</button></li>`; }).join("")}</ol></nav>`;
  }
  function paintSide() {
    const el = $("#wkSide");
    if (!el) return;
    const files = J.papers.filter((p) => p.file), log = [...(J.log || [])].sort((a, b) => String(b.at).localeCompare(String(a.at))), shown = allLog ? log : log.slice(0, 5);
    const at = document.activeElement?.id === "wkNotes" ? $("#wkNotes") : null;
    const notes = at ? at.value : J.notes || "";
    el.innerHTML = `${sec("Papers", files.length || "", `<ul class="wk-files">${files.map((p) => `<li>${link("open-paper", p.file, `data-id="${p.id}" title="Open ${esc(p.file)}"`)}${bad(p)}</li>`).join("") || `<li class="hint">No files yet.</li>`}</ul><p class="wk-fold">${link("folder", "Open the folder")}</p>`)}
      ${sec("Notes", "", `<textarea id="wkNotes" rows="3" aria-label="Notes" placeholder="Only your office sees this" maxlength="4000">${esc(notes)}</textarea>`)}
      ${sec("What happened", "", `<ol class="wk-log">${shown.map((l) => `<li>${esc(l.text)}<small>${esc(whenSaid(l.at))}</small></li>`).join("")}</ol>${log.length > shown.length ? link("all-log", `Show all ${log.length}`) : ""}`)}
      <p class="wk-del">${link("delete", "Delete this notice")}</p>`;
  }
  const whenSaid = (at) => { const d = String(at || "").slice(0, 10), n = d ? -daysUntil(d) : 0; return !d ? "" : n === 0 ? `Today, ${String(at).slice(11, 16)}` : n === 1 ? "Yesterday" : N.fmtDate(d, "short"); };
  const bad = (p) => (p.status === "missing" ? `<small class="is-bad">Not in its folder any more</small>` : p.status === "changed" ? `<small>Changed since it was added</small>` : "");
  function paintFoot() {
    const el = $("#wkFoot");
    if (!el) return;
    const i = idx(step), n = lacking().length, open = J.state === "open", was = $("#wkSaid")?.textContent || "", wrong = $("#wkSaid")?.classList.contains("is-bad");
    const label = step === "papers" && n ? `Go on without ${n === 1 ? "it" : `the ${n}`}` : step === "check" && J.checks.some((c) => !c.ok) ? "Go on anyway" : DO[step];
    const main = sub === "request" ? btn("back-papers", "Back to the papers", "") : !open ? (i < J.steps.length - 1 ? btn("next", "Next step", "btn-quiet") : "") : btn(step === "send" ? "replied" : "next", label, "");
    el.innerHTML = `${i > 0 && !sub ? link("back", "Back") : ""}<span class="wk-said${wrong ? " is-bad" : ""}" id="wkSaid" role="status">${esc(was)}</span><span class="sp"></span>${main}`;
  }
  const head = (title, text, tools = "") => `<div class="step-h"><div><h2 tabindex="-1" data-step-h>${esc(title)}</h2>${text ? `<p>${text}</p>` : ""}</div>${tools ? `<div class="wk-acts">${tools}</div>` : ""}</div>`;
  function paintStep() {
    const el = $("#wkStep");
    if (!el) return;
    if (sub === "request" || step === "reply") { el.innerHTML = letterPage(); paintLetter(); grow(); return; }
    el.innerHTML = { read: readStep, papers: papersStep, figures: figuresStep, check: checkStep, send: sendStep }[step]();
    if (step === "figures") paintSums();
    grow();
  }
  const repaintStep = () => place(paintStep);

  const isForm = (k) => !!k.replyForm && J.kind !== "other";  // "As the notice says" is no form

  /* ---------- 1. read ---------- */
  function readStep() {
    const k = J.kindInfo || {}, notice = J.papers.find((p) => p.source === "notice" && p.file), f = J.figures || {}, big = J.sums?.difference;
    const row = (label, small, value = "") => `<div class="led-r"><div><b>${label}</b>${small ? `<small>${small}</small>` : ""}</div><div>${value}</div></div>`;
    const field = (key, label, more = "") => `<label class="field"><span>${label}</span><input data-j="${key}" value="${esc(J[key] || "")}" autocomplete="off" ${more}></label>`;
    return `${head("What the notice says", esc(k.about || ""), notice ? btn("open-paper", "Open the PDF", "btn-quiet btn-small", `data-id="${notice.id}"`) : btn("notice-file", "Add the PDF"))}
      ${details ? `<div class="wk-edit">${field("title", "Title", `maxlength="160"`)}<div class="row2">${field("ref", "Reference number", `maxlength="120"`)}${field("dated", "Dated", `type="date"`)}</div><div class="row2">${field("period", "Period", `maxlength="80"`)}${field("to", "Addressed to", `maxlength="300"`)}</div>
          <label class="field"><span>What they ask, in a sentence</span><textarea data-j="asked" rows="2" maxlength="600">${esc(J.asked || "")}</textarea></label>${btn("details", "Done")}</div>`
      : `<div class="led">${row("What they ask", esc(J.asked || "Not filled in yet"), blank(big) ? "" : esc(inr(big)))}
          ${row("Reply by", esc(J.dueNote || ""), `${esc(N.fmtDate(J.due))}${J.state === "open" ? link("due", "Change", `aria-label="Change the reply date"`) : ""}`)}
          ${row("Sent by", esc([J.to || "Officer not filled in yet", J.dated && `dated ${N.fmtDate(J.dated)}`, J.period].filter(Boolean).join(", ")))}</div>
        <p class="wk-under">${link("details", "Change these details")}</p>`}
      ${sec("Points to answer", J.points.length || "", `<p class="hint">One line for each thing the notice asks. You write the answers in the Reply step.</p><ol class="pts">${J.points.map((p) => `<li data-p="${esc(p.id)}"><textarea data-pt="ask" rows="1" aria-label="Point" placeholder="What do they ask?" maxlength="1000">${esc(p.ask)}</textarea><button type="button" class="icon-btn" data-act="pt-del" aria-label="Remove this point" title="Remove">${ICON.x}</button></li>`).join("")}</ol>${link("pt-add", "Add a point")}`, "wk-gap")}
      ${k.tip || k.law ? `<div class="wk-tip">${k.tip ? `<p>${esc(k.tip)}</p>` : ""}${k.note ? `<p${k.confidence === "check" ? ` class="is-check"` : ""}>${esc(k.note)}</p>` : k.confidence === "check" ? `<p class="is-check">Confirm this on the official site.</p>` : ""}<p class="law">${isForm(k) ? `What to file: ${esc(k.replyForm)}. ` : ""}${esc(k.law || "")} ${k.source ? link("source", "Source") : ""}</p></div>` : ""}`;
  }

  /* ---------- 2. papers ---------- */
  function papersStep() {
    const list = J.papers.filter((p) => p.source !== "notice"), need = wanted(), got = need.filter((p) => p.state === "in").length, ask = fromClient().length;
    return `${head("Collect the papers", need.length ? `${got} of ${need.length} received. Drop a file on a line to add it.` : "Nothing is on the list yet.", ask ? btn("request", `Ask the client for ${ask}`) : "")}
      ${need.length ? `<div class="wk-bar" aria-hidden="true"><i style="width:${Math.round((got / need.length) * 100)}%"></i></div>` : ""}
      <ul class="pap">${list.map(paperRow).join("")}</ul>
      <form class="pap-add" id="wkPaper" data-of="${J.id}"><input id="wkPaperName" aria-label="Another paper" placeholder="Another paper you need" maxlength="160" autocomplete="off"><select id="wkPaperFrom" aria-label="Who has it?"><option value="client">From the client</option><option value="office">In our office</option></select><button class="btn btn-quiet">Add</button><span>or ${link("files", "add files you have")}</span></form>`;
  }
  function paperRow(p) {
    const from = p.source === "client" ? "From the client" : "In our office";
    if (editing === p.id) return `<li class="ck is-edit" data-paper="${p.id}">${mark(p.state === "in" ? "ok" : "")}<form data-form="paper"><input id="wkPapName" aria-label="Name of the paper" value="${esc(p.name)}" maxlength="160"><select aria-label="Who has it?"><option value="client" ${p.source === "client" ? "selected" : ""}>From the client</option><option value="office" ${p.source !== "client" ? "selected" : ""}>In our office</option></select><button class="btn btn-small">Save</button>${link("pap-cancel", "Cancel")}${link("pap-del", p.file ? "Remove the file" : "Delete the line", `data-id="${p.id}"`)}</form></li>`;
    const file = p.file ? `${link("open-paper", p.file, `data-id="${p.id}"`)} <span>${esc([size(p.size), p.added && N.fmtDate(p.added, "short")].filter(Boolean).join(", "))}</span>${bad(p)}` : `<span>${p.state === "na" ? "Not needed" : p.state === "in" ? "Received, no file" : from}</span>${p.state === "in" ? ` ${link("pap-want", "Not received yet")}` : ""}`;
    return `<li class="ck${p.state === "na" ? " is-off" : ""}" data-paper="${p.id}">${mark(p.state === "in" ? (p.status === "missing" ? "no" : "ok") : p.state === "na" ? "" : "wait")}
      <div><button type="button" class="t" data-act="pap-edit" data-id="${p.id}" title="Change">${esc(p.name)}</button><div class="s">${file}</div></div>
      <div class="r">${p.state === "in" ? `<label class="wk-check"><input type="checkbox" data-act="enclose" ${p.enclose ? "checked" : ""}><span>Send with the reply</span></label>${p.file ? "" : btn("pap-file", "Add file")}` : p.state === "na" ? btn("pap-want", "Needed after all") : `${link("pap-na", "Not needed")}${link("pap-in", "Received")}${btn("pap-file", "Add file")}`}</div></li>`;
  }
  async function addFiles(files, paperId = null) {
    const name = files.map((f) => f.name)[0];
    for (const f of files) if (tooBig(f)) { N.toast(tooBig(f), { bad: true }); return; }
    await flush();
    let last = null, n = 0;
    try {
      for (const f of files) { last = await N.call("paper_drop", J.id, n ? null : paperId ?? (step === "read" && !sub && !J.papers.some((p) => p.source === "notice") ? "notice" : null), f.name, await asBase64(f)); n++; }
    } catch (e) { fail(`${n ? `${plural(n, "file")} added. ` : ""}The file wasn't added.`, e); }
    if (!last) return;
    if (J?.id === last.job.id) { J = last.job; if (mode === "job") paintJob(); }
    N.toast(n === 1 ? `${name} is copied to this notice's papers.` : `${n} files are copied to this notice's papers.`, { undo: n === 1 && last.undo });
    quietly();
  }

  /* ---------- 3. figures ---------- */
  const FIG = { shown: "Amount the notice shows", paid: "Amount paid or declared", claimed: "Amount the notice asks for" };
  const figs = () => (J.figures = { shown: null, paid: null, claimed: null, due_on: "", pay_on: "", rate: null, use_interest: false, ...J.figures, explained: J.figures?.explained || [] });
  function figuresStep() {
    const f = figs(), k = J.kindInfo || {}, demand = k.figures === "demand", lab = { ...FIG, ...(k.figureLabels || {}) };
    const line = (key) => `<div class="led-r"><div><b>${esc(lab[key])}</b></div><div>${cash(`data-g="${key}"`, f[key], lab[key])}</div></div>`;
    const empty = blank(f.shown) && blank(f.paid) && blank(f.claimed);
    return `${head(demand ? "What they ask for" : "Where the difference comes from", "Change a figure and everything follows, including the reply.", empty ? btn("next", "No money in this one") : "")}
      <div class="led is-fig">${demand ? line("claimed") : line("shown") + line("paid")}
        ${demand ? "" : `<div class="led-r is-tot"><div>Difference</div><div data-sum="difference"></div></div>`}
        ${f.explained.map((x) => `<div class="led-r" data-x="${esc(x.id)}"><div><input data-xp="label" value="${esc(x.label)}" aria-label="What explains it" placeholder="What explains it? e.g. credit notes of October" maxlength="200" autocomplete="off"></div><div>${cash(`data-xp="amount"`, x.amount, "Amount explained")}<button type="button" class="icon-btn" data-act="x-del" aria-label="Remove this line" title="Remove">${ICON.x}</button></div></div>`).join("")}
        <div class="led-r is-add"><div>${link("x-add", f.explained.length ? "Add another explanation" : "Add what explains it")}</div><div></div></div>
        <div class="led-r is-tot"><div>Left to pay</div><div data-sum="left"></div></div></div><p class="wk-odd" id="wkOdd" role="status"></p>
      ${!k.interest && !f.use_interest ? "" : `<section class="sec wk-gap"><div class="sec-h"><h2>Interest on what is left</h2><label class="wk-check"><input type="checkbox" class="switch switch-sm" data-g="use_interest" ${f.use_interest ? "checked" : ""}><span>Work it out</span></label></div>
        ${f.use_interest ? `<div class="est"><div><label class="field"><span>Was due on</span><input type="date" data-g="due_on" value="${esc(f.due_on || "")}"></label><label class="field"><span>Paid, or will be paid, on</span><input type="date" data-g="pay_on" value="${esc(f.pay_on || "")}"></label>
          <label class="field"><span>Rate, % a year <em>blank uses the rate in the law</em></span><input data-g="rate" inputmode="decimal" value="${esc(f.rate ?? "")}" placeholder="${esc(J.sums?.builtInRate ?? "")}" autocomplete="off"></label></div><div class="est-r" id="wkEst" aria-live="polite"></div></div>`
        : `<p class="note">Turn this on to estimate the interest, with the working shown.</p>`}</section>`}`;
  }
  function paintSums() {
    const s = J.sums || {}, i = s.interest, box = $("#wkEst");
    $$("[data-sum]", root()).forEach((el) => { const v = s[el.dataset.sum]; el.textContent = blank(v) ? "–" : inr(v); });
    const odd = $("#wkOdd");
    if (odd) odd.textContent = s.difference < 0 ? "More was paid than the notice shows. Check the two amounts. The letter leaves the figures out." : s.left < 0 ? "What explains it comes to more than the difference. Check the amounts." : "";
    if (!box) return;
    const f = J.figures || {}, need = blank(s.left) ? "the figures above" : !f.due_on ? "the date it was due" : blank(f.rate) && blank(s.builtInRate) ? "the rate" : "";
    box.innerHTML = i ? `<div class="est-t"><span>${esc(N.fmtDate(i.from, "short"))}</span><i></i><b>${plural(i.days, "day")}</b><i></i><span>${esc(N.fmtDate(i.to, "short"))}</span></div>
        <div class="est-n">${N.stamp("estimate")}<strong>${esc(inr(i.amount))}</strong></div><p class="est-w">${esc(i.working)}</p>${blank(s.total) ? "" : `<p>With the amount left: <b>${esc(inr(s.total))}</b></p>`}
        <p class="est-l">${i.note ? `${esc(i.note)} ` : ""}${i.source ? `${link("est-source", "Source")}${i.checked ? `, checked ${esc(N.fmtDate(i.checked))}` : ""}.` : ""}</p>`
      : `<p class="est-l">${need ? `Enter ${need} to see the interest.` : "No interest: it is paid on or before the due date, or nothing is left to pay."}</p>`;
  }

  /* ---------- 4. the letter ---------- */
  const kindNow = () => (sub === "request" ? "request" : "reply");
  function letterPage() {
    const kind = kindNow(), m = L[kind], req = kind === "request";
    if (!m) return head(req ? "Ask for the papers" : "Write the reply", "") + `<div class="cl-empty"><p>The letter couldn't be made. What you typed is safe.</p>${btn("again", "Try again", "")}</div>`;
    return `<div class="dr"><div class="dr-f" data-keep="words">${req ? `<button type="button" class="linkish wk-up" data-act="back-papers">Back to the papers</button>` : ""}<h2 tabindex="-1" data-step-h>${req ? "Ask for the papers" : "Write the reply"}</h2>
        ${req ? `<p class="hint">The list comes from the papers still missing. Copy it into an email, or save it on your letterhead.</p>` : `<section><h3>Your answers</h3>${J.points.length ? J.points.map((p, i) => `<div class="ans" data-p="${esc(p.id)}"><label for="ans${i}">${esc(p.ask || "This point has no text yet")}</label><textarea id="ans${i}" data-pt="answer" rows="3" placeholder="Your answer" maxlength="8000">${esc(p.answer || "")}</textarea></div>`).join("") : `<p class="hint">No points yet. ${link("to-read", "Add what they ask")}</p>`}</section>`}
        <div id="wkParts"></div><section id="wkFields"></section></div>
      <div class="dr-p" data-keep="paper"><div class="bar"><label class="wk-check"><input type="checkbox" id="wkMarks" ${marks ? "checked" : ""}><span>Show what was filled in</span></label><div class="wk-acts">${req ? `${btn("copy-mail", "Copy for email", "btn-small")}${btn("save-docx", "Save as Word")}` : `${btn("save-pdf", "Save as PDF")}${btn("save-docx", "Save as Word", "btn-small")}`}</div></div>
        <div class="sht letter${marks ? "" : " is-plain"}" id="wkLetter" data-palette="${esc(S.boot.settings.palette)}" data-theme="light" role="group" aria-label="The letter"></div>
        <p class="hint" id="wkSavedAs"></p><p class="hint">Click any paragraph to change its words. Click a marked value to change it on the left. This is a starting point: read it as if you wrote it.</p></div></div>`;
  }
  const FT = { date: "date", money: "text", text: "text" };
  function paintLetter() {
    const kind = kindNow(), m = L[kind], page = $("#wkLetter");
    if (!page || !m) return;
    /* the fields: left alone while someone is in them */
    const parts = $("#wkParts"), fields = $("#wkFields");
    if (!parts.contains(document.activeElement) || parts.dataset.n !== String(m.parts.length)) {
      parts.dataset.n = m.parts.length;
      place(() => (parts.innerHTML = m.parts.length ? `<section><h3>Also in the letter</h3>${m.parts.map((p) => `<label class="wk-check"><input type="checkbox" data-part="${esc(p.key)}" ${p.on ? "checked" : ""}><span>${esc(p.label)}</span></label>`).join("")}</section>` : ""));
    } else m.parts.forEach((p) => { const b = $(`[data-part="${CSS.escape(p.key)}"]`, parts); if (b) b.checked = p.on; });
    const keys = m.fields.map((f) => f.key).join("|"), pt = (f) => J.points.some((p) => f.key.includes(p.id));
    const own = m.fields.filter((f) => !pt(f));   // an answer is written above, not twice
    if (fields.dataset.keys !== keys) {
      fields.dataset.keys = keys;
      place(() => (fields.innerHTML = own.length ? `<h3>Details</h3>${own.map((f) => `<div class="field" data-lk="${esc(f.key)}"><label for="lf_${esc(f.key)}">${esc(f.label)}</label>${f.type === "long" ? `<textarea id="lf_${esc(f.key)}" data-lf="${esc(f.key)}" rows="2"></textarea>` : f.type === "money" ? `<span class="cash"><i aria-hidden="true">₹</i><input id="lf_${esc(f.key)}" data-lf="${esc(f.key)}" data-money inputmode="decimal" autocomplete="off"></span>` : `<input id="lf_${esc(f.key)}" data-lf="${esc(f.key)}" type="${FT[f.type] || "text"}" autocomplete="off">`}</div>`).join("")}` : ""));
    }
    for (const f of own) {
      const el = $(`[data-lf="${CSS.escape(f.key)}"]`, fields), v = f.type === "money" && typeof f.value === "number" ? plainNum(f.value) : String(f.value ?? "");
      if (!el) continue;
      if (el !== document.activeElement && el.value !== v) el.value = v;
      el.closest(".field").classList.toggle("is-miss", !!f.missing);
      const off = $(".wk-hint", el.closest(".field"));
      if (!f.differs) off?.remove();
      else if (!off) el.closest(".field").insertAdjacentHTML("beforeend", `<small class="wk-hint is-blank">Not the figure from the working. ${link("lf-auto", "Use that one")}</small>`);
    }
    paintFiles(m);
    if (page.contains(document.activeElement) && document.activeElement.isContentEditable) { blockAt = kind; return around(page, m); }  // repainted once they leave it
    blockAt = null;
    paintPage(m);
  }
  function paintFiles(m) {
    const last = (m.files || []).at(-1), el = $("#wkSavedAs");
    if (el) el.innerHTML = last ? `Saved ${esc(whenSaid(last.at).replace(/^T/, "t").replace(/^Y/, "y"))} as ${esc(last.name)}${!last.there ? ". The file is not in its folder any more" : !last.current ? ". The letter has changed since" : ""}. ${link("folder", "Open the folder")}` : "";
  }
  const segs = (list) => (list || []).map((s) => (s.f ? `<span class="mf${s.missing ? " is-miss" : ""}" data-m="${esc(s.f)}">${s.missing ? `[${esc(String(s.t).replace(/^\[|\]$/g, ""))}]` : esc(s.t)}</span>` : esc(s.t))).join("");
  const autoText = (b) => (b.auto || []).map((s) => (s.missing ? `[${String(s.t).replace(/^\[|\]$/g, "")}]` : s.t)).join("");
  /** Repaints all of the letter but the paragraph someone is in. */
  function around(page, m) {
    const at = document.activeElement.closest("[data-b]"), now = document.createElement("div");
    paintPage(m, now);
    const same = at && [...now.children].find((x) => x.dataset.b === at.dataset.b);
    if (!same) return;
    const all = [...now.children], i = all.indexOf(same);
    for (const x of [...page.children]) if (x !== at) x.remove();
    at.before(...all.slice(0, i)); at.after(...all.slice(i + 1));
  }
  function paintPage(m, into = $("#wkLetter")) {
    const h = m.head || {}, gone = m.blocks.filter((b) => b.removed), page = into, seen = m.blocks.filter((b) => !b.removed);
    const block = (b) => {
      const own = b.text !== null && b.text !== undefined, name = { h: "Heading", li: "List item", sign: "Sign-off", right: "Date" }[b.type] || "Paragraph";
      return `<div class="lb is-${esc(b.type)}${own ? " is-own" : ""}${b.stale ? " is-stale" : ""}" data-b="${esc(b.id)}"><div class="lb-t" contenteditable="plaintext-only" role="textbox" aria-multiline="true" aria-label="${name}" spellcheck="false" data-text>${own ? esc(b.text) : segs(b.auto)}</div>${
        b.stale ? `<div class="lb-s"><span>The figures or details changed after you edited this.</span>${link("b-auto", "Use the new text")}${link("b-keep", "Keep mine")}</div>` : own ? `<button type="button" class="lb-u" data-act="b-auto" title="Put the app's own words back">Undo my changes</button>` : ""}</div>`;
    };
    const logo = h.logo && /^data:image\//.test(firmLogo || "") ? firmLogo : "", box = page.closest(".dr-p"), top = box?.scrollTop;
    /* the name and address on top are fields too: a click on them goes to the left like any other */
    const top_ = (key, v) => (!v ? "" : m.fields.some((f) => f.key === key) ? `<span class="mf${/^\[/.test(v) ? " is-miss" : ""}" data-m="${key}">${esc(v)}</span>` : esc(v));
    page.innerHTML = `<header class="lh">${logo ? `<img src="${esc(logo)}" alt="">` : ""}<div><b>${top_(m.fields.some((f) => f.key === "firm") ? "firm" : "name", h.name)}</b><p>${top_("address", h.address)}</p>${h.address || !h.name ? "" : `<button type="button" class="linkish" data-act="address">Add ${kindNow() === "request" ? (/^\[/.test(h.name) ? "your firm's name and" : "your firm's") : "the client's"} address</button>`}</div></header>${seen.map(block).join("")}${gone.length ? `<p class="lb-g">${plural(gone.length, "paragraph")} left out. ${link("b-back", "Put back")}</p>` : ""}`;
    if (box) box.scrollTop = top;
  }
  const textOf = (el) => el.innerText.replace(/\u00a0/g, " ").replace(/\n+$/, "");
  function blockTyped(el) {
    const id = el.closest("[data-b]").dataset.b, b = L[kindNow()]?.blocks.find((x) => x.id === id), t = textOf(el);
    if (!b) return;
    b.text = t === autoText(b) ? null : t;
    editLetter(kindNow(), { edits: { [id]: b.text === null ? null : b.text } });
  }
  async function setBlocks(ids, value, said) {
    const kind = kindNow(), old = Object.fromEntries(ids.map((id) => [id, L[kind].blocks.find((b) => b.id === id)?.text ?? null]));
    editLetter(kind, { edits: Object.fromEntries(ids.map((id) => [id, value(id)])) });
    await flush();
    if (said) N.toast(said, { undo: async () => { if (!J || !L[kind]) return; editLetter(kind, { edits: old }); await flush(); N.toast("Undone.", { ms: 2500 }); } });
  }
  function pulse(key) { $$("#wkLetter .mf").filter((x) => x.dataset.m === key).forEach((x) => { x.classList.remove("is-hot"); void x.offsetWidth; x.classList.add("is-hot"); }); }
  async function saveFile(type) {
    const kind = kindNow(), res = await act(async () => { const r = await N.call("save_letter_file", J.id, kind, type); if (r.letter) L[kind] = over(r.letter, kind); return r; }, (r) => `Saved as ${r.name}, with this notice's papers.`, { undo: false, whole: false, saved: "The file wasn't made." });
    if (res && mode === "job") paintParts();
  }

  /* ---------- 5. check ---------- */
  function checkStep() {
    const NAME = Object.fromEntries(J.steps.map((s) => [s.key, s.name.toLowerCase()]));
    return `${head("Check before it goes", "The app checks what it can. A person reads the rest.")}<ul class="pap">${J.checks.map((c) => (c.person
      ? `<li><label class="ck">${`<input type="checkbox" class="wk-tick" data-act="read-it" ${c.ok ? "checked" : ""}>`}<div><span class="t">${esc(c.text)}</span>${c.sub ? `<div class="s">${esc(c.sub)}</div>` : ""}</div></label></li>`
      : `<li class="ck">${mark(c.ok ? "ok" : "no")}<div><span class="t">${esc(c.text)}</span><span class="vh">${c.ok ? ", fine" : ", needs a look"}</span>${c.sub ? `<div class="s">${esc(c.sub)}</div>` : ""}</div><div class="r">${!c.ok && c.go ? btn("step", `Go to ${NAME[c.go] || c.go}`, "btn-quiet btn-small", `data-k="${esc(c.go)}"`) : ""}</div></li>`)).join("")}</ul>`;
  }

  /* ---------- 6. send, and what comes after ---------- */
  function sendStep() {
    const k = J.kindInfo || {}, enc = J.papers.filter((p) => p.enclose && p.file).length;
    if (J.state !== "open") {
      const closed = J.state === "closed";
      return `<section class="wk-done"><h2 tabindex="-1" data-step-h>${closed ? "This notice is closed" : "The reply is on record"}</h2><p>${J.sentOn ? `Filed on ${esc(N.fmtDate(J.sentOn, "long"))}${J.ack ? `, acknowledgement ${esc(J.ack)}` : ""}.` : ""}${J.ack || !J.sentOn ? "" : " No acknowledgement number is entered."}</p>
          ${closed ? "" : ackForm(true)}
          <label class="field"><span>How did it end? <em>optional</em></span><input data-j="outcome" value="${esc(J.outcome || "")}" placeholder="e.g. Dropped by order of 12 March" maxlength="300" autocomplete="off"></label>
          <div class="wk-acts">${closed ? "" : btn("close-job", "Close this notice", "")}${btn("order", "An order came", "btn-quiet")}${btn("folder", "Open the folder", "btn-quiet")}${link("reopen", "Reopen")}</div></section>
        ${closed ? "" : `<p class="note">What next? Close it when nothing more is expected. If an order comes, record it and Notified adds the dates for appeal and payment.</p>`}`;
    }
    const left = J.checks.filter((c) => !c.ok).length, n = (i, ok) => `<span class="wk-mark${ok ? " is-ok" : " is-no-"}" aria-hidden="true">${ok ? ICON.ok : i}</span>`;
    return `${head("Send the reply", "Notified doesn't file for you. It gets the pack ready and keeps the record.")}
      ${left ? `<div class="wk-box"><span>${left === 1 ? "One check is" : `${left} checks are`} still open.</span>${btn("step", "See the checks", "btn-quiet btn-small", `data-k="check"`)}</div>` : ""}
      <ul class="pap"><li class="ck">${n(1, done.pack)}<div><span class="t">Save the reply pack</span><div class="s">The letter${enc ? ` and ${plural(enc, "paper")}, numbered in order` : ". No papers are marked to go with it"}</div></div><div class="r">${btn("pack", done.pack ? "Save it again" : "Save the pack")}</div></li>
        <li class="ck">${n(2, done.portal)}<div><span class="t">File it on the portal</span><div class="s">${isForm(k) ? `What to file: ${esc(k.replyForm)}. Attach the pack to it` : "Attach the pack to your reply"}</div></div><div class="r">${k.portal ? btn("portal", "Open the portal") : ""}</div></li>
        <li class="ck is-top">${n(3, false)}<div><span class="t">Note the acknowledgement</span>${ackForm(false)}</div></li></ul>
      <p class="wk-under">Was more time granted? ${link("due", "Set the new date")}</p>`;
  }
  const ackForm = (late) => `<form class="ack" data-form="ack"><label class="field"><span>Filed on</span><input type="date" id="wkSent" max="${N.today}" value="${esc(sentNow().on ?? (J.sentOn || N.today))}"></label><label class="field"><span>Acknowledgement number <em>optional</em></span><input id="wkAck" value="${esc(sentNow().ack ?? (J.ack || ""))}" placeholder="From the portal" maxlength="80" autocomplete="off" spellcheck="false"></label>${late ? `<button class="btn btn-quiet">Save</button>` : ""}<p class="form-error" id="wkAckErr" role="alert" hidden></p></form>`;
  let sent = {};   // {id, on, ack}: typed there and not saved yet, for that notice only
  const sentNow = () => (sent.id === J.id ? sent : (sent = { id: J.id }));
  async function markReplied() {
    const on = $("#wkSent"), err = $("#wkAckErr"), bad = (t) => { err.textContent = t; err.hidden = false; on.focus(); };
    fixYear(on);
    if (!on.value || oddDate(on)) return bad("Enter the date it was filed.");
    if (on.value > N.today) return bad("That date is in the future.");
    const first = J.state === "open", what = { ack: $("#wkAck").value.trim(), sentOn: on.value };
    fresh = first;
    const res = await act(async () => { const x = await N.call("job_state", J.id, "replied", what); sent = {}; return x; }, first ? `Reply recorded for ${J.clientName}.` : "Saved.");
    fresh = false;
    if (res) { if (first) { $(".wk-body", root()).scrollTop = 0; $("[data-step-h]", root())?.focus({ preventScroll: true }); } }
  }
  async function remove() {
    const { id, title } = J;
    await flush();
    try {
      const res = await N.call("delete_job", id);
      J = null; L = {}; mode = "list";
      await load(); home();
      N.toast(`${title} deleted${res.filed ? ", with its reply date marked filed" : ""}.${res.kept ? " Its papers stay in the folder." : ""}`, { undo: res.undo, ms: 20000 });
      quietly();
    } catch (e) { fail("Not deleted.", e); }
  }

  /* ---------- a new reply date ---------- */
  function dueSheet() {
    let dlg = $("#wkDue");
    if (!dlg) {
      dlg = document.createElement("dialog");
      dlg.id = "wkDue"; dlg.className = "sheet"; dlg.setAttribute("aria-labelledby", "wkDueHead");
      document.body.append(dlg);
      dlg.addEventListener("click", (e) => { if (e.target.closest("[data-act=no]") || e.target === dlg) dlg.close(); });
      dlg.addEventListener("submit", async (e) => {
        e.preventDefault();
        const el = $("#wkDueOn"), err = $("#wkDueErr"), bad = (t) => { err.textContent = t; err.hidden = false; el.focus(); };
        fixYear(el);
        if (!el.value || oddDate(el)) return bad("Enter the full date.");
        const why = $("input[name=wkWhy]:checked", dlg).value;
        if (el.value === J.due) return bad("This is the date it has now.");
        dlg.close();
        await act(() => N.call("set_job_due", J.id, el.value, why), `Reply by ${N.fmtDate(el.value)} now, in the Calendar too.`);
      });
    }
    dlg.innerHTML = `<form novalidate><h2 id="wkDueHead">Change the reply date</h2><p>It is ${esc(N.fmtDate(J.due))} now.</p>
      <fieldset class="folder-how"><label><input type="radio" name="wkWhy" value="More time was granted" checked><span><b>More time was granted</b><small>The old date stays on the record.</small></span></label><label><input type="radio" name="wkWhy" value="The date was entered wrongly"><span><b>The date was entered wrongly</b><small>Check it against the notice.</small></span></label></fieldset>
      <label class="field"><span>New reply date</span><input type="date" id="wkDueOn" value=""></label><p class="form-error" id="wkDueErr" role="alert" hidden></p>
      <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-act="no">Cancel</button><button class="btn">Save new date</button></div></form>`;
    dlg.showModal();
    $("#wkDueOn").focus();
  }

  /* ================ clicks and typing ================ */
  const paperOf = (b) => J.papers.find((p) => String(p.id) === (b.dataset.id || b.closest("[data-paper]")?.dataset.paper));
  const ACTS = {
    list: () => N.go("work"),
    retry: () => show(opts),
    add: () => startForm(),
    tab: (b) => { tab = b.dataset.k; paintList(); },
    form: async () => { await loadClients().catch(() => {}); mode = "form"; paintForm(); home(); },
    "drop-draft": () => { const was = D; D = null; N.go("work"); if (was && (was.token || was.f.ref || was.f.asked || was.f.replyBy)) N.toast("The notice was not added.", { undo: () => { D = was; if (N.view === "work") { mode = "form"; paintForm(); } else N.go("work"); } }); },
    pick,
    "new-client": () => { D.adding = true; paintForm(); $("#wkNewName").focus(); },
    "old-client": () => { D.adding = false; paintForm(); $("[data-f=clientId]", root()).focus(); },
    "save-client": saveClient,
    client: () => N.go("clients", { id: J.clientId }),
    step: (b) => goStep(b.dataset.k),
    back: () => goStep(J.steps[idx(step) - 1].key),
    next: async () => {
      const next = J.steps[idx(step) + 1]?.key;
      if (!next || oddMoney()) return;
      await flush();
      if (!J || oddFigures()) return;
      if (J.state === "open" && idx(next) > idx(J.step)) edit({ step: next });
      await goStep(next);
      if (!has()) quietly();
    },
    replied: markReplied,
    "back-papers": () => goStep("papers"),
    request: () => goStep("papers", { sub: "request" }),
    again: () => goStep(step, { sub }),
    details: async () => {
      if (details) await flush();
      const odd = details && $(".wk-edit [aria-invalid=true]", root());
      if (odd) return odd.focus();
      details = !details; repaintStep(); (details ? $("[data-j=title]", root()) : $("[data-act=details]", root()))?.focus();
    },
    due: dueSheet,
    source: () => N.api.open_url(J.kindInfo.source),
    "est-source": () => N.api.open_url(J.sums.interest.source),
    "open-paper": (b) => N.call("open_paper", paperOf(b).id).catch((e) => fail("The file couldn't be opened.", e)),
    folder: () => N.call("open_job_folder", J.id).catch((e) => fail("The folder couldn't be opened.", e)),
    "all-log": () => { allLog = true; paintSide(); },
    delete: remove,
    "pt-add": () => { edit({ points: [...J.points, { id: newId(), ask: "", amount: null, answer: "" }] }); repaintStep(); grow(); $$("[data-pt=ask]", root()).at(-1).focus(); },
    "pt-del": (b) => {
      const id = b.closest("[data-p]").dataset.p, old = J.points, i = old.findIndex((p) => p.id === id);
      edit({ points: old.filter((p) => p.id !== id) }); repaintStep(); grow();
      ($$("[data-act=pt-del]", root())[Math.min(i, old.length - 2)] || $("[data-act=pt-add]", root())).focus();
      if (old[i].ask || old[i].answer) {
        const job = J.id, back = (now) => now.toSpliced(Math.min(i, now.length), 0, old[i]);  // the others may have changed since
        N.toast("Point removed.", { undo: async () => { if (J?.id !== job) { await saving; await N.call("save_job", job, { points: back((await N.call("job", job)).job.points) }); return; } edit({ points: back(J.points) }); await flush(); paintJob(); } });
      }
    },
    "to-read": () => goStep("read"),
    "notice-file": () => act(async () => { const r = await N.call("paper_pick", J.id, "notice"); return r.cancelled ? {} : r; }, (r) => (r.job ? "The notice is with its papers." : "")),
    files: () => act(async () => { const r = await N.call("paper_pick", J.id, null); return r.cancelled ? {} : r; }, ""),
    "pap-file": async (b) => { const p = paperOf(b), r = await act(async () => { const x = await N.call("paper_pick", J.id, p.id); return x.cancelled ? {} : x; }, ""); if (r?.job) N.toast(`${p.name} is in.`, { undo: r.undo }); },
    "pap-na": (b) => { const p = paperOf(b); act(() => N.call("set_paper", p.id, { state: "na" }), `${p.name} is not needed.`); },
    "pap-in": (b) => { const p = paperOf(b); act(() => N.call("set_paper", p.id, { state: "in" }), `${p.name} is received.`); },
    "pap-want": (b) => act(() => N.call("set_paper", paperOf(b).id, { state: paperOf(b).file ? "in" : "want" }), ""),
    "pap-edit": (b) => { editing = paperOf(b).id; repaintStep(); $("#wkPapName").focus(); $("#wkPapName").select(); },
    "pap-cancel": () => closeEdit(),
    "pap-del": (b) => { const p = paperOf(b); editing = null; act(() => N.call("delete_paper", p.id), p.file ? `${p.file} is moved to the Removed folder.` : `${p.name} is off the list.`); },
    "x-add": () => { const f = figs(); edit({ figures: { ...f, explained: [...f.explained, { id: newId(), label: "", amount: null }] } }); repaintStep(); $$("[data-xp=label]", root()).at(-1).focus(); },
    "x-del": async (b) => {
      const id = b.closest("[data-x]").dataset.x, f = figs(), x = f.explained.find((e) => e.id === id), job = J.id;
      edit({ figures: { ...f, explained: f.explained.filter((e) => e.id !== id) } }); repaintStep(); $("[data-act=x-add]", root()).focus(); flush();
      if (x.label || x.amount) N.toast("Line removed.", { undo: async () => { if (J?.id !== job) return; const g = figs(); edit({ figures: { ...g, explained: [...g.explained, x] } }); await flush(); paintJob(); } });
    },
    "lf-auto": async (b) => { editLetter(kindNow(), { fields: { [b.closest("[data-lk]").dataset.lk]: null } }); b.blur(); await flush(); },
    "b-auto": (b) => setBlocks([b.closest("[data-b]").dataset.b], () => null, "The app's own words are back."),
    "b-keep": (b) => { const id = b.closest("[data-b]").dataset.b; setBlocks([id], () => L[kindNow()].blocks.find((x) => x.id === id).text, ""); },
    "b-back": () => setBlocks(L[kindNow()].blocks.filter((b) => b.removed).map((b) => b.id), () => null, ""),
    address: () => (kindNow() === "request" ? (N.go("settings"), $("#firmAddress").focus()) : N.go("clients", { id: J.clientId, edit: true })),
    "save-docx": () => saveFile("docx"), "save-pdf": () => saveFile("pdf"),
    "copy-mail": async () => { await flush(); if (!J || unsaved("Not copied.")) return; try { const r = await N.call("request_text", J.id); N.toast((await copyText(`${r.subject}\n\n${r.text}`)) ? "Copied. Paste it into an email or a message." : "The text couldn't be copied."); } catch (e) { fail("Not copied.", e); } },
    pack: async () => { const r = await act(() => N.call("reply_pack", J.id), (x) => `Reply pack saved: the letter${x.count ? ` and ${plural(x.count, "paper")}` : ""}.`, { undo: false, whole: false, saved: "The pack wasn't made." }); if (r) { done.pack = true; J = kept((await N.call("job", J.id)).job); paintJob(); } },
    portal: async () => { try { await N.call("open_portal", J.id); done.portal = true; repaintStep(); } catch (e) { fail("The portal couldn't be opened.", e); } },
    "close-job": () => act(() => N.call("job_state", J.id, "closed"), "Closed. You can find it under Closed."),
    reopen: () => act(() => N.call("job_state", J.id, "open"), "Open again, and so is its reply date."),
    order: () => window.Events.open({ clientId: J.clientId, eventId: J.area === "GST" ? "gst_order" : J.area === "Other" ? null : "it_order" }),
  };
  function closeEdit() { const id = editing; editing = null; repaintStep(); $(`[data-paper="${id}"] .t`, root())?.focus(); }
  let busy = false;
  async function onClick(e) {
    const mf = e.target.closest(".mf[data-m]");
    if (mf && getSelection().isCollapsed) { const to = fieldFor(mf.dataset.m); if (to) { to.focus(); to.select?.(); } return; }
    const h = mode === "form" && e.target.closest(".hl[data-h]");
    if (h) return $(`[data-f="${h.dataset.h.split(" ")[0]}"]`, root())?.focus();
    const b = e.target.closest("[data-act]"), run = b && b.tagName === "BUTTON" && ACTS[b.dataset.act];
    if (!run || busy) return;
    if (b.closest(".hint, label")) e.preventDefault();
    busy = true;
    try { await run(b); } catch (x) { fail("That didn't work.", x); } finally { busy = false; }
  }
  /** The control on the left for a value in the letter: a field, or the answer to a point. */
  function fieldFor(key) { const i = J.points.findIndex((p) => key.includes(p.id)); return $(`[data-lf="${CSS.escape(key)}"]`, root()) || (i >= 0 ? $(`#ans${i}`) : null); }
  const grow = (el) => (el ? [el] : $$("textarea[data-pt]", root())).forEach((t) => { t.style.height = "auto"; if (t.scrollHeight) t.style.height = `${t.scrollHeight + 2}px`; });

  function onInput(e) {
    const t = e.target, d = t.dataset;
    if (t.closest("[data-text]")) return blockTyped(t.closest("[data-text]"));
    if (mode === "form") {
      const k = d.f;
      if (t.id === "wkNewName") D.newName = t.value; else if (t.id === "wkNewType") D.newType = t.value;
      if (!k || t.type === "checkbox" || t.tagName === "SELECT") return;
      D.hand.add(k); formErr("");
      if ("money" in d) { const n = readMoney(t); if (n !== undefined) D.f.amounts[k] = n; }
      else if (t.type === "date") { if (!oddDate(t)) D.f[k] = t.value; }
      else D.f[k] = t.value;
      $(".wk-hint", t.closest(".field"))?.remove();
      t.closest(".field").insertAdjacentHTML("beforeend", hint(k));
      return;
    }
    if (mode !== "job" || !J) return;
    if (t.id === "wkNotes") edit({ notes: t.value });
    else if (t.id === "wkAck") sentNow().ack = t.value;
    else if (t.id === "wkSent") sentNow().on = t.value;
    else if (d.j) {
      const wrong = d.j === "title" && !t.value.trim() ? "Give the notice a title." : d.j === "dated" && !oddDate(t) && t.value > N.today ? "That date is in the future." : "";
      if (wrong || t.getAttribute("aria-invalid") === "true") flag(t, wrong);
      if (!wrong && (t.type !== "date" || !oddDate(t))) edit({ [d.j]: t.value });
    }
    else if (d.pt) { const id = t.closest("[data-p]").dataset.p; edit({ points: J.points.map((p) => (p.id === id ? { ...p, [d.pt]: t.value } : p)) }); grow(t); }
    else if (d.g && t.type !== "checkbox") {
      let v = t.value;
      if ("money" in d) v = readMoney(t); else if (t.type === "date") { if (oddDate(t)) return; } else if (d.g === "rate") { v = v.trim() ? Number(v.replace("%", "")) : null; const wrong = Number.isNaN(v) || v < 0 || v > 100; if (wrong) { t.setAttribute("aria-invalid", "true"); return; } flag(t, ""); }
      if (v !== undefined) edit({ figures: { ...figs(), [d.g]: v } });
    }
    else if (d.xp) { const id = t.closest("[data-x]").dataset.x, v = d.xp === "amount" ? readMoney(t) : t.value, f = figs(); if (v !== undefined) edit({ figures: { ...f, explained: f.explained.map((x) => (x.id === id ? { ...x, [d.xp]: v } : x)) } }); }
    else if (d.lf) { const v = "money" in d ? readMoney(t) : t.type === "date" && oddDate(t) ? undefined : t.value; if (v !== undefined) editLetter(kindNow(), { fields: { [d.lf]: v } }); }
  }
  async function onChange(e) {
    const t = e.target, d = t.dataset;
    if (t.id === "wkBy") { by = t.value; paintList(); return; }
    if (mode === "form") {
      if (d.f === "clientId") {
        if (t.value === "new") { D.adding = true; paintForm(); $("#wkNewName").focus(); return; }
        const was = clients.find((c) => c.id === D.f.clientId)?.owner || "";
        D.f.clientId = clients.find((c) => String(c.id) === t.value)?.id ?? null; D.hand.add("clientId");
        if (D.f.handler === was) D.f.handler = "";
        fillHandler(); paintForm();
      } else if (d.f === "kind") { D.f.kind = t.value; D.hand.add("kind"); paintForm(); }
      else if (d.f === "rememberId") D.f.rememberId = t.checked;
      return;
    }
    if (mode !== "job" || !J) return;
    if (t.id === "wkHandler") { edit({ handler: t.value.trim() }); await flush(); O = null; options().catch(() => {}); }
    else if (t.id === "wkMarks") { marks = t.checked; $("#wkLetter").classList.toggle("is-plain", !marks); }
    else if (d.part) { editLetter(kindNow(), { parts: { [d.part]: t.checked } }); flush(); }
    else if (d.g === "use_interest") { edit({ figures: { ...figs(), use_interest: t.checked } }); repaintStep(); flush(); }
    else if (d.act === "enclose") { const p = paperOf(t); act(() => N.call("set_paper", p.id, { enclose: t.checked }), ""); }
    else if (d.act === "read-it") { edit({ checks: { read: t.checked } }); flush(); }
  }
  function onFocusOut(e) {
    const t = e.target, d = t.dataset || {};
    if (t.type === "date" && (mode === "form" || mode === "job")) { const was = t.value; fixYear(t); if (t.value !== was || t.value === "") onInput({ target: t }); }
    if ("money" in d && t.getAttribute("aria-invalid") !== "true") t.value = plainNum(money(t.value));
    if (mode === "form") return light(null);
    if (mode !== "job" || !J) return;
    if (("money" in d || d.g === "rate") && t.getAttribute("aria-invalid") === "true") flag(t, ODD(t));
    if ("text" in d) {
      const b = L[kindNow()]?.blocks.find((x) => x.id === t.closest("[data-b]")?.dataset.b), kind = kindNow();
      if (b && b.text === "") { const id = b.id; flush().then(() => N.toast("Paragraph left out.", { undo: async () => { if (!J || !L[kind]) return; editLetter(kind, { edits: { [id]: null } }); await flush(); } })); }
      else if (has()) flush();
      if (blockAt) setTimeout(() => repaint("work-letter", () => mode === "job" && paintLetter()));
    } else if (has()) flush();
  }
  function onFocusIn(e) {
    const t = e.target, k = t.closest?.("[data-k].field")?.dataset.k;
    if (mode === "form") light(k, true);
    else if (t.dataset?.lf) pulse(t.dataset.lf);
    else if (t.dataset?.pt === "answer") { const id = t.closest("[data-p]").dataset.p; $$("#wkLetter .mf").filter((x) => x.dataset.m.includes(id)).forEach((x) => pulse(x.dataset.m)); }
  }
  async function onSubmit(e) {
    e.preventDefault();
    const f = e.target;
    if (f.id === "wkForm") return setUp();
    if (f.dataset.form === "ack") return markReplied();
    if (f.id === "wkPaper") {
      const name = $("#wkPaperName").value.trim(), source = $("#wkPaperFrom").value;
      if (!name) return $("#wkPaperName").focus();
      if (await act(() => N.call("add_paper", J.id, { name, source }), "")) { const el = $("#wkPaperName"); if (el) { el.value = ""; el.focus(); $("#wkPaperFrom").value = source; } }
    } else if (f.dataset.form === "paper") {
      const id = editing, name = $("#wkPapName").value.trim(), source = $("select", f).value;
      if (!name) return $("#wkPapName").focus();
      editing = null;
      if (await act(() => N.call("set_paper", id, { name, source }), "")) $(`[data-paper="${id}"] .t`, root())?.focus();
    }
  }
  function onKeyDown(e) {
    if (e.key === "Enter" && e.target.dataset?.pt === "ask" && !e.isComposing) { e.preventDefault(); ACTS["pt-add"](); return; }
    if (e.key === "Enter" && ["wkNewName", "wkNewType"].includes(e.target.id) && !e.isComposing) { e.preventDefault(); ACTS["save-client"]($("[data-act=save-client]", root())); return; }
    if (e.key !== "Escape" || $("dialog[open]") || drawerOpen()) return;
    const t = e.target;
    if (t.isContentEditable) { t.blur(); $("[data-step-h]", root())?.focus({ preventScroll: true }); }
    else if (mode === "job" && editing) closeEdit();
    else if (mode === "job" && details) ACTS.details();
    else if (mode === "job" && sub) goStep("papers");
    else return;
    e.preventDefault();
  }

  /* ================ files dropped anywhere ================ */
  /* A file dropped outside a drop zone would replace the app with the file, so every drop is caught. */
  let depth = 0;
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  const canDrop = () => !$("dialog[open]") && (N.view === "work" || (N.view === "today" && !drawerOpen())) && mode !== "reading";
  const onJob = () => N.view === "work" && mode === "job" && J;
  function veil(on) {
    let el = $("#wkVeil");
    if (!el) { el = document.createElement("div"); el.id = "wkVeil"; el.className = "veil"; el.setAttribute("aria-hidden", "true"); $(".app").append(el); }
    if (on) el.innerHTML = `<div><b>${onJob() ? "Drop to add it to the papers" : "Drop the notice here"}</b><span>${onJob() ? esc(J.title) : "It is read on this PC and goes nowhere else."}</span></div>`;
    el.classList.toggle("is-on", on);
    el.classList.toggle("is-low", !!(on && onJob() && step === "papers" && !sub));
  }
  function bindDrop() {
    const over = (e) => $$(".ck.is-over").forEach((x) => x.classList.toggle("is-over", x === e)) || e?.classList.add("is-over");
    window.addEventListener("dragenter", (e) => { if (hasFiles(e)) { e.preventDefault(); if (canDrop()) { depth++; veil(true); } } });
    window.addEventListener("dragleave", (e) => { if (hasFiles(e) && depth && --depth <= 0) { depth = 0; veil(false); over(null); } });
    window.addEventListener("dragover", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = canDrop() ? "copy" : "none";
      if (onJob()) over(e.target.closest?.("[data-paper]") || null);
    });
    window.addEventListener("drop", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0; veil(false); over(null);
      const files = [...e.dataTransfer.files], line = e.target.closest?.("[data-paper]")?.dataset.paper;
      if (!files.length || !canDrop()) return;
      onJob() ? addFiles(files, line ? Number(line) : null) : dropNotice(files);
    });
  }

  /* ================ wiring ================ */
  function init() {
    const el = root();
    el.addEventListener("click", onClick);
    el.addEventListener("input", onInput);
    el.addEventListener("change", onChange);
    el.addEventListener("focusin", onFocusIn);
    el.addEventListener("focusout", onFocusOut);
    el.addEventListener("submit", onSubmit);
    el.addEventListener("keydown", onKeyDown);
    el.addEventListener("mouseover", (e) => { if (mode === "form") light(e.target.closest("[data-h]")?.dataset.h.split(" ")[0] || e.target.closest(".field[data-k]")?.dataset.k || document.activeElement?.closest?.(".field[data-k]")?.dataset.k); });
    el.addEventListener("mousedown", (e) => { if (e.target.closest(".mf[data-m]") && fieldFor(e.target.closest(".mf").dataset.m)) e.preventDefault(); });
    /* rows and the tray are on Today and on a client's page too */
    document.addEventListener("click", (e) => {
      const b = e.target.closest("[data-work]"), r = !b && e.target.closest(".job[data-job]");
      if (r && !e.target.closest("button") && getSelection().isCollapsed) return N.go("work", { id: Number(r.dataset.job) });
      if (!b) return;
      const what = b.dataset.work;
      if (what === "open") N.go("work", { id: Number(b.dataset.id) });
      else if (what === "list") { tab = "open"; N.go("work"); }
      else if (what === "manual") N.go("work", { add: true });
      else if (what === "new") N.go("work", { add: true, client: Number(b.dataset.client) });
      else if (what === "pick") pickFrom();
    });
    bindDrop();
    N.on("changed", async () => {
      if (mine || N.view !== "work") return;
      if (mode === "list") return load();
      if (mode !== "job" || !J) return;
      await flush();  // an undo, or something saved elsewhere: read the job again
      if (!J) return;
      const id = J.id;
      try { const { job } = await N.call("job", id); if (J?.id !== id) return; J = kept(job); await needs(); if (J?.id === id) repaint("work", () => mode === "job" && J && paintJob()); }
      catch { if (J?.id === id) { J = null; N.go("work"); } }
    });
    new ResizeObserver(() => mode === "job" && grow()).observe(el);
  }
  async function pickFrom() {
    try { await options(); } catch (e) { return fail("The PDF couldn't be read.", e); }
    try {
      const r = await N.call("notice_pick");
      if (r.cancelled || !r.token) return;
      if (N.view !== "work") showView("work", { quiet: true });
      no++;
      await took(r);
    } catch (e) { fail("The PDF couldn't be read.", e); }
  }
  /** Colours differ per theme, and the letter carries its own. */
  function refresh() { $$("[data-palette]", root()).forEach((el) => (el.dataset.palette = S.boot.settings.palette)); if (mode === "list" && N.view === "work" && O) paintList(); }

  return { init, show: (o) => (o?.quiet ? null : show(o)), refresh, flush, row, tray, goBtn, open: (id) => N.go("work", { id }) };
})();
