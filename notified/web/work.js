/* Work: every notice from the day it arrives to the reply. The list, "Is this right?", and the job with its steps.
   Also the drop zone on Today and what happens when a file is dropped anywhere in the window.
   Loaded last. Text that comes from a PDF or was typed is always escaped; letters are edited as plain text. */
"use strict";

window.Work = (() => {
  const F = window.Filings, MAX = 40 * 1024 * 1024;
  const root = () => $("#view-work");
  const fail = (what, e) => N.toast(`${what} ${e.message}`, { bad: true });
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
    go: `<svg viewBox="0 0 20 20"><path d="m7.5 4.5 5.500 5.500-5.500 5.500"/></svg>`,
  };
  const btn = (act, label, cls = "btn-quiet btn-small", more = "") => `<button type="button" class="btn ${cls}" data-act="${act}" ${more}>${esc(label)}</button>`;
  const link = (act, label, more = "") => `<button type="button" class="linkish" data-act="${act}" ${more}>${esc(label)}</button>`;
  const mark = (state) => `<span class="wk-mark is-${state}" aria-hidden="true">${state === "ok" ? ICON.ok : /^no/.test(state) ? "!" : ""}</span>`;
  const sec = (title, note, body, cls = "") => `<section class="sec ${cls}"><div class="sec-h"><h2>${esc(title)}</h2><span>${note}</span></div>${body}</section>`;
  const size = (n) => (!n ? "" : n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`);
  const lower = (t) => (t ? t[0].toLowerCase() + t.slice(1) : "");
  const goBtn = (id, more = "") => `<button class="btn btn-quiet btn-small" data-work="open" data-id="${esc(id)}"${more}>Continue</button>`;

  /** A question over the page. click: what its buttons do, by their data-act; "no" closes it. */
  function ask(id, html, { submit = null, click = {}, closed = null } = {}) {
    let dlg = $(`#${id}`);
    if (!dlg) {
      dlg = document.createElement("dialog");
      dlg.id = id; dlg.className = "sheet"; dlg.setAttribute("aria-labelledby", `${id}Head`);
      document.body.append(dlg);
      const run = async (b, what) => {   // one thing at a time: a second Enter while it is saved does nothing
        if (b.disabled) return;
        const free = N.hold(b);
        try { await what?.(b); } finally { free(); }
      };
      dlg.addEventListener("click", (e) => {
        const b = e.target.closest("[data-act]"), r = dlg.getBoundingClientRect();
        if (b?.dataset.act === "no" || (e.target === dlg && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom))) return dlg.close();
        if (b) run(b, dlg.on.click[b.dataset.act]);
      });
      dlg.addEventListener("submit", (e) => { e.preventDefault(); run($("button.btn:not(.btn-quiet, [type=button])", dlg), dlg.on.submit); });
      dlg.addEventListener("close", () => dlg.on.closed?.());
    }
    dlg.on = { submit, click, closed };
    dlg.innerHTML = html;
    dlg.showModal();
    return dlg;
  }

  /* ---------------- whose turn it is ---------------- */
  const short = (d) => N.fmtDate(d, "short"), noStop = (t) => String(t || "").replace(/\.$/, "");
  const turnOf = (j) => j.turn || { who: "", text: j.next };
  const whoHas = (t) => ({ office: "Us", client: "Client", reader: t.name || "Reader" }[t.who] || "");
  const turnText = (t) => (t.who === "client" ? `Waiting for ${noStop(t.text)}` : noStop(t.text));

  const known = new Map();   // the notices that stood in a list: the title is there before the notice is
  /** One notice as a row: here, on Today and on a client's page. A click anywhere on it opens the notice. */
  function row(j, { who = true, fresh = false } = {}) {
    known.set(j.id, j);
    const open = j.state === "open", n = j.due ? daysUntil(j.due) : 0, t = turnOf(j), papers = open && j.papersWanted > 0;
    const sub = [who && j.clientName, open && j.hearing && !j.hearing.done && `Hearing ${short(j.hearing.on)}`, j.handler].filter(Boolean);
    const next = open ? turnText(t) : j.state === "replied" ? `Replied${j.sentOn ? ` on ${short(j.sentOn)}` : ""}` : "Closed", small = !open ? j.ack : t.since ? `since ${short(t.since)}` : j.asks && j.step === "papers" && t.who === "office" ? `${j.asks.n} with the client since ${short(j.asks.on)}` : "";
    return `<div class="job" data-job="${esc(j.id)}"><div class="job-g">${N.monogram({ id: j.clientId, name: j.clientName })}
      <div class="job-b"><button class="t" data-work="open" data-id="${esc(j.id)}" title="${esc(j.title)}">${esc(j.title)}</button>${sub.length ? `<p>${sub.map((x) => `<span>${esc(x)}</span>`).join("")}</p>` : ""}</div>
      <div class="job-m"><div class="job-n${open && t.late ? " is-bad" : ""}"><span title="${esc(next)}">${esc(next)}</span>${small ? ` <small>${esc(small)}</small>` : ""}</div>
        <div class="job-f">${open && whoHas(t) ? `<b>${esc(whoHas(t))}</b>` : ""}${papers ? `<small>${j.papersIn} of ${j.papersWanted} papers</small>` : ""}</div></div>
      <div class="job-w">${j.due ? `<b>${esc(short(j.due))}</b><small class="${open && n < 0 ? "is-bad" : ""}">${open ? esc(N.relDay(n)) : "Reply date"}</small>` : `<b>No date</b>`}</div>
      <div class="job-r">${open ? `<span class="job-go" aria-hidden="true">${ICON.go}</span>` : N.stamp(j.state, fresh)}</div></div></div>`;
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
    waitFor(o);
    try { await options(); } catch (e) { return paintError(e); }
    if (me !== no) return;
    if (o?.from) return fromFiling(o.from);
    if (o?.add) return startForm({ clientId: o.client ?? null });
    if (o?.id != null) return openJob(o.id, o);
    leaveJob();
    mode = "list";
    await load();
  }
  /** The title, and lines where the rest will be, when the answer takes a moment. */
  function waitFor(o) {
    clearTimeout(slow);
    if (o?.from || o?.add || (o?.id != null ? J?.id === o.id : $("#wkRows, .wk-first", root()))) return;
    const j = known.get(o?.id);
    slow = setTimeout(() => {
      root().innerHTML = `${o?.id == null ? `<header class="head"><div><h1 tabindex="-1" data-home>Work</h1></div></header>` : `<header class="hero cover"><div class="cover-t"><div><button class="linkish" data-act="list">All notices</button><h1 tabindex="-1" data-home>${esc(j?.title || "")}&nbsp;</h1></div></div><div class="cover-m">${j ? `<span class="cl">${N.monogram({ id: j.clientId, name: j.clientName })}<span>${esc(j.clientName)}</span></span>` : ""}</div></header>`}<div class="scroll" aria-busy="true">${N.ghost(7)}</div>`;
    }, 150);
  }
  let slow = 0;
  function leaveJob() { flush(); J = null; L = {}; }
  function paintError(e) {
    clearTimeout(slow);
    mode = "list";
    root().innerHTML = `<header class="head"><div><h1 tabindex="-1" data-home>Work</h1></div></header><div class="cl-empty"><h2>Work couldn't be read</h2><p>${esc(e.message)}</p><button class="btn" data-act="retry">Try again</button></div>`;
  }
  const home = () => $("[data-home]", root())?.focus({ preventScroll: true });
  /** Repaints and puts the focus back; in a list, on the line it was on. */
  function place(paint) {
    clearTimeout(slow);
    const at = document.activeElement, li = root().contains(at) && at.closest("[data-paper]")?.dataset.paper, act = at?.dataset?.act;
    const caret = at && /^(TEXTAREA|INPUT)$/.test(at.tagName) && at.id && root().contains(at) && at.selectionStart !== null ? [at.id, at.selectionStart, at.selectionEnd] : null;
    const typed = ["wkPaperName", "wkPaperFrom"].map((id) => $(`#${id}`)).filter(Boolean), of = typed[0]?.form.dataset.of;
    F.keepPlace(root(), paint);
    for (const el of typed) { const now = $(`#${el.id}`); if (now && now !== el && now.form.dataset.of === of) now.value = el.value; }  // not added yet
    if (caret && !at.isConnected && document.activeElement?.id === caret[0]) try { document.activeElement.setSelectionRange(caret[1], caret[2]); } catch { /* a field without a caret */ }
    if (li && !at.isConnected) { const now = $(`[data-paper="${li}"]`, root()); (now && ($(`[data-act="${act}"]`, now) || $("button", now)))?.focus({ preventScroll: true }); }
  }

  /* ================ the list, which is also the notices register ================ */
  const TABS = [["open", "Open"], ["replied", "Replied"], ["closed", "Closed"], ["all", "All"]];
  let jobs = [], tab = "open", by = "", turn = "", find = "", owners = [], ownerOf = new Map();   // by: whose work, the same choice as on Today
  const alike = (a, b) => String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
  const isMine = (j, name) => !name || alike(j.handler || ownerOf.get(j.clientId), name);
  /** The choice of person is kept with the data. Who looks after a client counts where a notice has nobody of its own. */
  async function people(list) {
    const [w, c] = await Promise.all([N.call("whose").catch(() => ({ name: "", owners: [] })), list.some((j) => !j.handler) ? N.call("client_names").catch(() => null) : null]);
    if (c) ownerOf = new Map(c.clients.map((x) => [x.id, x.owner || ""]));
    return w;
  }
  async function load() {
    const me = ++no;
    try {
      const r = await N.call("work"), w = await people(r.jobs);
      if (me !== no || mode !== "list") return;
      jobs = r.jobs; by = w.name; owners = w.owners;
    } catch (e) { if (me === no) paintError(e); return; }
    repaint("work", () => mode === "list" && paintList());
  }
  const TURNS = [["office", "Us"], ["client", "Client"], ["reader", "Reader"]];
  function seen() {
    const q = find.trim().toLowerCase().split(/\s+/).filter(Boolean), few = jobs.length <= 8;
    const mine = jobs.filter((j) => isMine(j, by)), hit = few || !q.length ? mine : mine.filter((j) => { const t = [j.clientName, j.title, j.ref, j.period, j.kindName].join(" ").toLowerCase(); return q.every((w) => t.includes(w)); });
    const turns = TURNS.filter(([k]) => mine.some((j) => j.state === "open" && turnOf(j).who === k)), on = turns.length > 1 && (tab === "open" || tab === "all") && turns.some(([k]) => k === turn) ? turn : "";
    return { mine, hit, turns, on, shown: hit.filter((j) => (tab === "all" || j.state === tab) && (!on || (j.state === "open" && turnOf(j).who === on))) };
  }
  const countIn = (list, t) => (t === "all" ? list.length : list.filter((j) => j.state === t).length);
  /** The rows under their heads. */
  function rows() {
    const { shown, hit, on } = seen(), late = (j) => j.state === "open" && !!j.due && daysUntil(j.due) < 0, week = (j) => daysUntil(j.due) <= 7, hidden = jobs.filter((j) => tab === "all" || j.state === tab).length;
    const none = { open: ["Nothing is waiting for a reply", "Replied and closed notices are under the other tabs."], replied: ["No replies on record yet", "A notice moves here when you mark it replied."], closed: ["Nothing is closed yet", "Close a notice when nothing more is expected."], all: ["No notices", ""] }[tab];
    if (!shown.length) return `<div class="jobs"><div class="wk-none">${hidden ? `<h3>No notice fits this choice</h3><p>${plural(hidden, "notice is", "notices are")} hidden by ${[find.trim() && hit.length < hidden && "the search", (on || by) && "who has it"].filter(Boolean).join(" and ") || "your choice"}.</p>${btn("show-all", "Show all notices")}` : `<h3>${none[0]}</h3><p>${none[1]}</p>`}</div></div>`;
    const open = shown.filter((j) => j.state === "open"), rest = shown.filter((j) => j.state !== "open");
    const groups = [["No reply date yet", open.filter((j) => !j.due)], ["Late", open.filter(late)], ["This week", open.filter((j) => j.due && !late(j) && week(j))], ["Later", open.filter((j) => j.due && !week(j))], [tab === "all" ? "Replied and closed" : "", rest]].filter(([, g]) => g.length);
    return `<div class="jobs is-ledger">${groups.map(([name, g], i) => `<section${name ? ` aria-label="${name}"` : ""}><div class="job-h${name ? "" : " is-plain"}"><div class="job-g">${name ? `<h2>${name}<small>${g.length}</small></h2>` : `<h2>Notice</h2>`}${i ? "" : `<span>${rest.length && !open.length ? "What happened" : "Next step"}</span><span>${rest.length && !open.length ? "" : "Whose turn"}</span><span class="r">Reply by</span><span></span>`}</div></div>${g.map((j) => row(j)).join("")}</section>`).join("")}</div>`;
  }
  function paintList() {
    const { mine, hit, turns, on } = seen(), late = mine.filter((j) => j.state === "open" && j.due && daysUntil(j.due) < 0).length;
    const who = [...owners]; for (const n of [by, ...jobs.map((j) => j.handler)]) if (n && !who.some((w) => alike(w, n))) who.push(n);
    who.sort((a, b) => a.localeCompare(b));
    place(() => {
      root().innerHTML = `<header class="head"><div><h1 tabindex="-1" data-home>Work</h1><p class="head-sub">Notices from the day they arrive to the reply.${late ? ` <b class="is-bad">${plural(late, "reply", "replies")} overdue.</b>` : ""}</p></div>
        <div class="head-tools">${jobs.length ? `<button class="btn" data-act="add">Add a notice</button>` : ""}</div></header>${draftNote()}
        ${!jobs.length ? `<div class="scroll wk-first">${tray()}
            <ol class="wk-how"><li><b>Read</b>The app finds the client, reference and dates. You check them.</li><li><b>Collect</b>A list of papers for this kind of notice, and a letter that asks the client for them.</li><li><b>Reply</b>The letter fills itself in from the notice and your figures. You write the answers.</li></ol></div>`
        : `<div class="filters wk-filters"><div class="seg" role="radiogroup" aria-label="Which notices" id="wkTabs">${TABS.map(([k, l]) => `<button role="radio" data-act="tab" data-k="${k}" aria-checked="${k === tab}">${l} <small>${countIn(hit, k) || ""}</small></button>`).join("")}</div>
            ${turns.length > 1 && (tab === "open" || tab === "all") ? `<select id="wkTurn" aria-label="Whose turn" class="${on ? "is-set" : ""}"><option value="">Whose turn: anyone</option>${turns.map(([k, l]) => `<option value="${k}" ${k === on ? "selected" : ""}>Whose turn: ${l.toLowerCase()}</option>`).join("")}</select>` : ""}
            ${who.length > 1 || by ? `<select id="wkBy" aria-label="Whose work, also on Today and in the Calendar" class="${by ? "is-set" : ""}"><option value="">Everyone's work</option>${who.map((w) => `<option value="${esc(w)}" ${alike(w, by) ? "selected" : ""}>${esc(w)}</option>`).join("")}</select>` : ""}
            ${jobs.length > 8 ? `<div class="search"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="9" cy="9" r="5.500"/><path d="m13.200 13.200 4 4"/></svg><input id="wkFind" type="search" value="${esc(find)}" placeholder="Client, notice or reference" aria-label="Find a notice" autocomplete="off" spellcheck="false"></div>` : ""}</div>
          <div class="scroll" data-keep="list"><div id="wkRows">${rows()}</div>${tab === "open" ? tray(true) : ""}</div>`}`;
    });
  }
  /** While someone types in the search box only the rows and the counts change. */
  function sift() {
    $("#wkRows").innerHTML = rows();
    const { hit } = seen();
    $$("#wkTabs button small").forEach((el, i) => (el.textContent = countIn(hit, TABS[i][0]) || ""));
  }
  async function pickPerson(name) {
    by = name; paintList();
    try { await N.call("set_whose", name); quietly(); } catch (e) { fail("Your choice isn't kept.", e); }
  }

  /* ================ a new notice: "Is this right?" ================ */
  let D = null;       // what is being entered: {token, name, read, f, hand:Set, from, adding}. Kept until it is set up or thrown away.
  let clients = [];
  const AMOUNTS = { compare: [["shown", "Amount the notice shows"], ["paid", "Amount paid or declared"]], demand: [["claimed", "Amount they ask for"]], none: [] };
  const labelsOf = (kind) => ({ ...Object.fromEntries((AMOUNTS[kind?.figures] || []).map(([k, l]) => [k, l])), ...(kind?.figureLabels || {}) });
  const draftNote = () => (D && mode === "list" ? `<div class="wk-box"><span>A notice${D.f.ref ? ` (${esc(D.f.ref)})` : ""} is half entered.</span><span class="wk-acts">${btn("form", "Go on with it")}${link("drop-draft", "Discard")}</span></div>` : "");
  const emptyForm = () => ({ clientId: null, kind: "", ref: "", dated: "", replyBy: "", period: "", to: "", asked: "", amounts: { shown: null, paid: null, claimed: null }, handler: "", points: [], hearing: null, rememberId: true });
  const loadClients = async () => { [{ clients }] = await Promise.all([N.call("client_names"), F.options()]); };

  async function startForm(f = {}, more = {}) {
    leaveJob();
    try { await loadClients(); } catch (e) { return paintError(e); }
    if (!D || Object.keys(more).length || f.clientId != null) D = { token: "", name: "", read: null, from: null, hand: new Set(), adding: !clients.length, ...more, f: { ...emptyForm(), ...f } };
    if (D.f.clientId == null && clients.length === 1) D.f.clientId = clients[0].id;
    fillHandler();
    mode = "form"; paintForm(); home();
  }
  /** From the filing that "Record an event" made: its date and reference are known. */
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
    leaveJob(); no++; clearTimeout(slow);
    mode = "reading";
    root().innerHTML = `<div class="wk-reading" role="status"><div class="tray-art" aria-hidden="true"><i class="sh"></i><i class="sh"><b>Notice</b><u></u><u></u><u></u><u></u><u></u></i></div><h1 tabindex="-1" data-home>Reading the notice</h1><p>${esc(file.name)}</p></div>`;
    home();
    try { await options(); await took(await N.call("notice_drop", file.name, await asBase64(file)), pdfs.length > 1 ? "One notice at a time: the first PDF was read." : ""); }
    catch (e) { fail("The PDF couldn't be read.", e); D && back.mode === "form" ? (mode = "form", paintForm()) : N.go(back.view === "today" ? "today" : "work"); }
  }
  /** The PDF has been read: what was typed by hand stays, blanks are filled from it. */
  async function took(r, said = "") {
    const { type = "", amountChoices = [], ...g } = r.guess || {}, was = D, old = D && !D.token ? D : null, f = { ...emptyForm(), ...Object.fromEntries(Object.entries(g).filter(([, v]) => !blank(v))) };
    f.amounts = { ...emptyForm().amounts, ...(g.amounts || {}) };
    f.points = (g.points || []).map((p, i) => ({ ask: p.ask, amount: p.amount ?? null, n: i + 1 }));   // n: its words in the notice
    if (f.points.length) f.asked = "";   // the points say it already
    if (old) for (const k of Object.keys(f)) { if (k === "amounts") for (const a of Object.keys(f.amounts)) f.amounts[a] = old.f.amounts[a] ?? f.amounts[a]; else if (k === "points" || k === "hearing") { if (old.hand.has(k)) f[k] = old.f[k]; } else if (!blank(old.f[k])) f[k] = old.f[k]; }
    await startForm(f, { token: r.token, name: r.name, read: r.read || {}, from: old?.from || null, hand: old?.hand || new Set(), newType: type, guess: g, choices: amountChoices });
    if (was?.token && was.token !== r.token) N.toast("This notice takes the place of the one that was half entered.", { undo: () => { D = was; mode = "form"; paintForm(); } });
    else if (said) N.toast(said);
  }

  const FIELDS = { clientId: "client", kind: "kind", ref: "ref", dated: "dated", replyBy: "reply_by", period: "period", to: "to", asked: "asked", hearing: "hearing", shown: "shown", paid: "paid", claimed: "claimed" };
  /** The words of the notice with what was found marked. Offsets count characters as Python does. */
  function pageHtml() {
    const raw = D.read.text || "", t = /[\ud800-\udfff]/.test(raw) ? [...raw] : raw, cut = (a, b) => esc(typeof t === "string" ? t.slice(a, b) : t.slice(a, b).join(""));
    const back = Object.fromEntries(Object.entries(FIELDS).filter(([k]) => k !== "asked" || inWords()).flatMap(([k, v]) => [[v, k], [`amounts.${v}`, k]]));
    /* a date can lie within the sentence that says what they ask, so the text is cut at every edge; the shortest leads a click */
    const keyOf = (s) => (s.field.startsWith("point:") ? (D.f.points.some((p) => `point:${p.n}` === s.field) ? s.field : "") : "") || back[s.field] || (s.field === "gstin" || s.field === "pan" ? "clientId" : ""), fits = (D.read.spans || []).filter((s) => !(s.field.startsWith("point:") && !keyOf(s)) && 0 <= s.start && s.start < s.end && s.end <= t.length);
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
        <div class="rd-l" data-keep="page">${got ? `<button type="button" class="btn btn-small rd-pick" id="wkPick" data-act="pick-point" hidden>Add as a point</button><div class="sht rd-page" data-palette="${esc(S.boot.settings.palette)}" data-theme="light" tabindex="0" aria-label="The text of the notice">${pageHtml()}</div>`
          : r && !r.locked && !D.scan?.fail ? `<div id="wkScan"></div>`
          : r ? `<div class="rd-none"><h2>${r.locked ? "This PDF has a password" : "This PDF is a scan"}</h2><p>${r.locked ? "Open it with its password, print it to a new PDF, and drop that one here. Or fill in the details yourself." : "Its text can't be read. Fill in the details, with the PDF open beside this window."}</p><p class="rd-file">${esc(D.name)}</p>${btn("pick", "Choose another PDF")}</div>`
          : `<div class="rd-none">${tray().replace(`class="btn" data-work="pick"`, `class="btn btn-quiet" data-work="pick"`).replace("Start without a PDF", "").replace("A notice has arrived?", "Do you have the PDF?").replace(/<button class="linkish" data-work="manual"><\/button>/, "")}<p>Only the blanks are filled from it. What you have typed stays.</p></div>`}</div>
        <div class="rd-r" data-keep="form">
          ${D.adding ? newClient(r?.found || {}) : `<label class="field" data-k="clientId"><span>Client${own && because.client ? `, matched by ${esc({ "GSTIN matches": "GSTIN", "PAN matches": "PAN", "Name matches": "name" }[because.client] || lower(because.client))}` : ""}</span>
            <select id="wkF_clientId" data-f="clientId" ${D.from ? "disabled" : ""}>${cl ? "" : `<option value="">Pick a client</option>`}${clients.map((c) => `<option value="${esc(c.id)}" ${c === cl ? "selected" : ""}>${esc(c.name)}</option>`).join("")}${D.from ? "" : `<option value="new">Add a new client…</option>`}</select>${!cl && got ? `<small class="wk-hint is-blank">No client matches the notice. Pick one, or <button type="button" class="linkish" data-act="new-client">add this client</button>.</small>` : theirs ? `<small class="wk-hint is-blank">${/GSTIN|PAN/.test(because.client) ? `The ${because.client.split(" ")[0]} on this PDF is that of ${esc(whose.name)}.` : `This PDF names ${esc(whose.name)}.`} Check that it is the right one.</small>` : ""}</label>
            ${ask ? `<label class="wk-check"><input type="checkbox" id="wkF_rememberId" data-f="rememberId" ${f.rememberId ? "checked" : ""}><span>Keep the ${r.found.gstin ? "GSTIN" : "PAN"} ending ${esc((r.found.gstin || r.found.pan).slice(-4))} with ${esc(cl.name)}</span></label>` : ""}`}
          <label class="field" data-k="kind"><span>Kind of notice</span><select id="wkF_kind" data-f="kind">${kind ? "" : `<option value="">Pick the kind</option>`}${areas.map((a) => `<optgroup label="${esc(a)}">${O.kinds.filter((k) => k.area === a).map((k) => `<option value="${esc(k.id)}" ${k === kind ? "selected" : ""}>${esc(k.name)}${k.forms?.length && !k.forms.some((x) => k.name.includes(x)) ? ` (${esc(k.forms.slice(0, 2).join(", "))})` : ""}</option>`).join("")}</optgroup>`).join("")}</select>${hint("kind")}</label>
          ${text("ref", "Reference number", `maxlength="120"`)}
          <div class="row2">${text("dated", "Dated", `type="date"`)}${text("replyBy", "Reply by", `type="date" required`)}</div>
          ${text("period", "Period", `maxlength="80" placeholder="${kind?.area === "Income tax" ? "e.g. AY 2025-26" : "e.g. September 2026"}"`)}
          ${(AMOUNTS[kind?.figures] || []).length ? `<div class="${kind.figures === "compare" ? "row2" : ""}">${AMOUNTS[kind.figures].map(([k]) => `<div class="field" data-k="${k}"><span>${esc(lab[k])}</span>${cash(`id="wkF_${k}" data-f="${k}"`, f.amounts[k], lab[k])}${hint(k)}</div>`).join("")}</div>${kind.figures === "demand" ? amountPick() : ""}` : ""}
          ${text("to", "Addressed to <em>the officer you reply to</em>", `maxlength="300"`)}
          ${inWords() ? `<label class="field" data-k="asked"><span>What they ask, in a sentence</span><textarea id="wkF_asked" data-f="asked" rows="2" maxlength="600">${esc(f.asked)}</textarea>${hint("asked")}</label>` : ""}
          <fieldset class="rd-pts"><legend>What they ask, point by point</legend>${f.points.length ? `<ol class="pts">${f.points.map((p, i) => `<li class="field"${p.n ? ` data-k="point:${p.n}"` : ""}><textarea data-fp="${i}" rows="1" aria-label="Point ${i + 1}" placeholder="What do they ask?" maxlength="1000">${esc(p.ask)}</textarea><button type="button" class="icon-btn" data-act="fp-del" data-i="${i}" aria-label="Remove point ${i + 1}" title="Remove">${ICON.x}</button></li>`).join("")}</ol>` : `<p class="hint">${kind?.id && kind.id !== "other" ? "Without any here, the usual points of this kind are set up." : "You answer them one by one in the reply."}</p>`}${link("fp-add", "Add a point")}${got ? `<span class="hint">or select the words in the notice</span>` : ""}${inWords() ? "" : `<p class="rd-more">${link("in-words", "Add a sentence that sums it up")}</p>`}</fieldset>
          ${f.hearing ? `<fieldset class="rd-hear field" data-k="hearing"><legend>Personal hearing</legend><div class="row2"><span class="wk-one"><input type="date" id="wkHearOn" data-fh="on" aria-label="Date of the hearing" value="${esc(f.hearing.on || "")}"></span><input id="wkHearAt" data-fh="time" aria-label="Time of the hearing" value="${esc(f.hearing.time || "")}" placeholder="e.g. 11:30 AM" maxlength="40" autocomplete="off"></div><small class="wk-hint">It goes in the Calendar too. ${link("fh-del", "No hearing")}</small></fieldset>` : `<p class="rd-more">${link("fh-add", "Add a hearing")}</p>`}
          <label class="field"><span>Handled by <em>optional</em></span><input id="wkF_handler" data-f="handler" list="ownerList" value="${esc(f.handler)}" autocomplete="off" maxlength="80"></label>
        </div></form>
      <footer class="wk-foot"><p class="form-error" id="wkErr" role="alert" hidden></p><span class="sp"></span><button type="button" class="btn btn-quiet" data-act="drop-draft">Discard</button><button class="btn" form="wkForm" id="wkGo">Set up the work</button></footer>`;
      grow();
    });
    if (r?.scanned && !r.locked) { if (!D.scan) scanPage(1); paintScan(); }
  }
  /** One sentence for all they ask: only where no points were found, or someone wants one. */
  const inWords = () => !!D.f.asked || D.words || !D.f.points.some((p) => p.n);
  /** Several amounts stand on the notice: which one is it? */
  function amountPick() {
    const c = D.choices || [], now = D.f.amounts.claimed;
    return c.length > 1 ? `<div class="rd-amts" id="wkAmts" role="group" aria-label="Amounts on the notice">${c.map((x) => `<button type="button" data-act="amt" data-v="${x.amount}" aria-pressed="${x.amount === now}"><span>${esc(x.label)}</span><b>${esc(inr(x.amount))}</b></button>`).join("")}</div>` : "";
  }
  /** A scan has no words to read, but its page can be seen beside the form. */
  async function scanPage(n) {
    const d = D, old = d.scan;
    d.scan = { ...old, busy: true };
    try { const r = await N.call("notice_page", d.token, n); d.scan = { n, pages: r.pages, image: r.image, wide: old?.wide || false }; }
    catch (e) { d.scan = old?.image ? { ...old, busy: false } : { fail: true }; if (old?.image) fail("That page can't be shown.", e); }
    if (D === d && mode === "form") d.scan.fail ? paintForm() : paintScan(true);
  }
  function paintScan(top = false) {
    const el = $("#wkScan"), s = D?.scan;
    if (!el || !s) return;
    if (!s.image) { el.innerHTML = `<p class="hint">Opening the page.</p>`; return; }
    el.innerHTML = `<div class="rd-bar">${s.pages > 1 ? `${btn("scan-back", "Previous page", "btn-quiet btn-small", s.n < 2 ? "disabled" : "")}<span>Page ${s.n} of ${s.pages}</span>${btn("scan-next", "Next page", "btn-quiet btn-small", s.n >= s.pages ? "disabled" : "")}` : `<span>This is a scan. Fill in the details from it.</span>`}<span class="sp"></span>${btn("scan-size", s.wide ? "Fit to width" : "Full size")}</div>
      <div class="sht rd-img${s.wide ? " is-wide" : ""}" tabindex="0" aria-label="Page ${s.n} of the notice"><img src="${/^data:image\//.test(s.image) ? s.image : ""}" alt="Page ${s.n} of the notice"></div>`;
    if (top) $(".rd-l", root()).scrollTop = 0;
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
    say("");
    const free = N.hold(b);
    try {
      const { client, undo } = await N.call("save_client", { name, type, facts: {}, gst_scheme: "", ...(found.gstin && { gstin: [found.gstin] }), ...(found.pan && { pan: found.pan }) });
      await loadClients();
      D.f.clientId = client.id; D.adding = false; fillHandler(); D.hand.add("clientId");
      paintForm();
      $("[data-f=kind]", root())?.focus();
      N.toast(`${client.name} is added. Answer the questions on the client's page later.`, { undo: async () => { await N.call("undo", undo); D && (D.f.clientId = null); await loadClients(); if (mode === "form") paintForm(); N.changed(); } });
      N.changed();
    } catch (e) { say(`Not added. ${e.message}`); free(); }
  }
  function addPoint(text) {
    D.f.points.push({ ask: text.slice(0, 1000), amount: null }); D.hand.add("points");
    paintForm();
    const el = $$("[data-fp]", root()).at(-1);
    el.focus({ preventScroll: true }); el.scrollIntoView({ block: "nearest" });
  }
  /** What is selected in the text of the notice. */
  function picked() {
    const s = getSelection(), page = mode === "form" && $(".rd-page", root());
    return page && s.rangeCount && !s.isCollapsed && page.contains(s.anchorNode) && page.contains(s.focusNode) ? s.toString().replace(/\s+/g, " ").trim() : "";
  }
  /** "Add as a point" stands just under the words that are selected. */
  function offerPoint() {
    const b = mode === "form" && $("#wkPick");
    if (!b) return;
    const t = picked();
    b.hidden = t.length < 4;
    if (b.hidden) return;
    const box = $(".rd-l", root()), r = getSelection().getRangeAt(0).getBoundingClientRect(), at = box.getBoundingClientRect();
    b.style.top = `${r.bottom - at.top + box.scrollTop + 6}px`;
    b.style.left = `${Math.max(30, Math.min(r.left - at.left + r.width / 2 - 55, box.clientWidth - 140))}px`;
  }
  const formErr = (t, el) => { const p = $("#wkErr"); if (!p) return; p.textContent = t; p.hidden = !t; el?.focus(); };
  async function setUp() {
    const f = D.f, at = (k) => $(`[data-f="${k}"]`, root()), go = $("#wkGo");
    if (go.disabled) return;
    const day = Object.fromEntries(["dated", "replyBy"].map((k) => { fixYear(at(k)); const bad = oddDate(at(k)); if (!bad) f[k] = at(k).value; return [k, bad && "Check this date. It is incomplete or the year is wrong."]; }));
    const odd = $("#wkForm [data-money][aria-invalid=true]");
    if (D.adding) return formErr("Add the client first.", $("#wkNewName"));
    const h = f.hearing && $("#wkHearOn");
    if (h) fixYear(h);
    formErr("");
    if (!N.invalid($("#wkForm"), [f.clientId == null && [at("clientId"), "Pick the client."], !f.kind && [at("kind"), "Pick the kind of notice."],
      (day.dated || (kindOf(f.kind)?.needsDated && !f.dated && !D.from)) && [at("dated"), day.dated || "Enter the date of the notice."],
      (day.replyBy || !f.replyBy) && [at("replyBy"), day.replyBy || "Enter the date to reply by."],
      odd && [odd, "Enter this amount in figures."], h && (!h.value || oddDate(h)) && [h, "Enter the day of the hearing, or press No hearing."]].filter(Boolean))) return;
    if (h) f.hearing.on = h.value;
    const free = N.hold(go);
    try {
      const { handler, rememberId, amounts, points, hearing, ...rest } = f, ask = !!$("[data-f=rememberId]", root());
      const res = await N.call("start_job", { ...rest, amounts, points: points.filter((p) => p.ask.trim()).map((p) => ({ ask: p.ask, amount: p.amount })), hearing: hearing?.on ? hearing : null, handler: handler.trim(), rememberId: ask && rememberId, ...(D.token && { token: D.token }), ...(D.from && { filingKey: D.from.key }) }), was = D;
      D = null;
      await openJob(res.job.id, { step: "read", job: res.job });
      N.toast("Set up. The reply date is on Today and in the Calendar.", { undo: async () => {
        await N.call("undo", res.undo);
        const here = J?.id === res.job.id;
        if (here) J = null;
        if (D && (D.token || D.from || D.hand.size)) {   // another one is half entered by now
          N.toast("Undone. The notice you are entering now is kept.");
          if (here && N.view === "work") N.go("work");
          return N.changed();
        }
        D = { ...was, token: "", read: null, guess: null, scan: null }; N.toast("Undone. The details are still here; choose the PDF again to keep it with them.");
        if (N.view === "work") { mode = "form"; paintForm(); }
        N.changed();
      } });
      N.changed();
    } catch (e) { formErr(`Not set up. ${e.message}`); free(); }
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
  let J = null, L = {}, step = "read", sub = "", marks = true;   // L: the letters, by kind. sub: a letter beside a step, "request" or "time"
  let ptAt = null, leaf = "write", foldOpen = false;       // the reply: the point being answered, the side in sight in a narrow window, the details
  let told = {}, reading = false, fineOpen = false;        // told: letters copied or saved, and not yet said to be sent, by job and kind
  const LETTERS = ["request", "time"], onLetter = () => step === "reply" || LETTERS.includes(sub);
  let reads = false;   // the letter with what a reader needs beside it, in place of the answers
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
    J = kept(job); mode = "job"; sub = s; editing = null; details = false; allLog = false;
    if (!same) { L = {}; done = {}; refused = {}; ptAt = null; leaf = "write"; foldOpen = false; reading = !J.review && !!(J.drafts.to || J.drafts.note); fineOpen = false; }
    const left = lost.get(id);
    if (left) { lost.delete(id); pend.id = id; Object.assign(pend.job, left.job); onto(J, left.job); for (const [k, v] of Object.entries(left.letter)) mergeInto(pend.letter[k] ||= {}, v); soon(); }
    step = J.steps.some((x) => x.key === at) ? at : J.state === "open" ? J.step : "send";
    if (!J.steps.some((x) => x.key === step)) step = "read";
    reads = !at && !s && J.state === "open" && J.review?.state === "asked";   // someone has it to read: that comes first
    if (reads) { step = "reply"; leaf = "letter"; }
    await needs();
    if (me !== no) return;
    paintJob(); home();
    if (has()) soon();
  }
  /** The letter a step shows. */
  async function needs() {
    if (!onLetter()) return;
    const kind = kindNow();
    const id = J.id;
    try { const { letter } = await N.call("letter", id, kind); if (J?.id !== id) return; L[kind] = over(letter, kind); } catch (e) { fail("The letter couldn't be made.", e); L[kind] = null; }
    if (kind === "request" && firmLogo === null) firmLogo = await N.call("firm").then((r) => (r.firm || r).logo || "").catch(() => "");
  }
  async function goStep(k, { sub: s = "", focus = true, read = false } = {}) {
    if (oddMoney()) return;
    await flush();
    if (!J) return;
    if (k !== step && oddFigures()) return;
    step = k; sub = s; reads = read; editing = null; details = k === "read" && ["title", "ref", "dated", "period", "to", "asked"].some((x) => x in pend.job && refused[x]);
    const id = J.id;
    await needs();
    if (J?.id !== id || mode !== "job") return;
    paintJob();
    if (has()) soon();
    $(".wk-body", root()).scrollTop = 0;
    if (focus) $("[data-step-h]", root())?.focus({ preventScroll: true });
  }

  /* ---------- saving: what is typed is kept at once and sent a moment later ---------- */
  const pend = { id: null, job: {}, letter: {} }, under = [], lost = new Map();   // under: sent and not answered yet, the oldest first
  let timer = 0, saving = Promise.resolve(), refused = {};  // refused: {what: why}, for this notice
  const has = () => Object.keys(pend.job).length + Object.keys(pend.letter).length > 0;
  function mergeInto(to, from) { for (const [k, v] of Object.entries(from)) to[k] = { ...to[k], ...v }; return to; }
  const soon = () => { say("Saving…"); clearTimeout(timer); timer = setTimeout(flush, 600); };
  const say = (t, bad = false) => { const el = $("#wkSaid"); if (el) { el.textContent = t; el.classList.toggle("is-bad", bad); } };
  /** The page's checks are a list, what is saved for them is only {read}: the one is not laid over the other. */
  const onto = (job, { checks, ...rest }) => Object.assign(job, rest, checks && { checks: job.checks.map((c) => (c.person ? { ...c, ok: checks.read } : c)) });
  function edit(change) { pend.id = J.id; for (const k in change) delete refused[k]; Object.assign(pend.job, change); onto(J, change); soon(); }
  function editLetter(kind, what) { pend.id = J.id; mergeInto(pend.letter[kind] ||= {}, what); soon(); }
  const waiting = (id) => [...under, pend].filter((x) => x.id === id);
  /** A copy of the job from the data file, with what is not in there yet laid over it. */
  const kept = (job) => waiting(job.id).reduce((j, x) => onto(j, x.job), { ...job });
  /** The fields that were refused say why, wherever they are painted. */
  function showRefused() {
    for (const k of Object.keys(pend.job)) { const el = refused[k] && $(`[data-j="${k}"]`, root()); if (el && el.getAttribute("aria-invalid") !== "true") flag(el, refused[k]); }
  }
  /** The letter with what is typed and not saved yet laid over it. */
  function over(m, kind) {
    for (const { letter: { [kind]: p } } of m ? waiting(J?.id) : []) {
      if (!p) continue;
      for (const b of m.blocks) if (b.id in (p.edits || {})) { b.text = p.edits[b.id]; b.removed = b.text !== null && !b.text.trim(); }
      for (const f of m.fields) if (f.key in (p.fields || {})) f.value = p.fields[f.key] ?? f.auto;
      for (const x of m.parts) if (x.key in (p.parts || {})) x.on = p.parts[x.key];
    }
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
    const now = { ...pend }, { id, job, letter } = now;
    under.push(now);
    pend.job = {}; pend.letter = {};
    return (saving = saving.then(async () => {
      const { got, left, error } = await send(id, job, letter);
      under.splice(under.indexOf(now), 1);
      if (J?.id !== id) {
        if (error) { lost.set(id, left); N.toast(`Not saved. ${error.message.replace(/[^.!?]$/, "$&.")} Open the notice again: what you typed is still there.`, { bad: true, ms: 15000 }); }
        return;
      }
      if (error) {  // still here: it goes along with the next save
        const more = has();  // typed meanwhile: that is not kept waiting
        const after = waiting(id);  // what was typed since is newer than what was refused
        pend.id = id; pend.job = { ...Object.fromEntries(Object.entries(left.job).filter(([k]) => !after.some((x) => k in x.job))), ...pend.job };
        for (const [kind, all] of Object.entries(left.letter)) {
          const old = {};
          for (const [part, vals] of Object.entries(all)) old[part] = Object.fromEntries(Object.entries(vals).filter(([k]) => !after.some((x) => k in (x.letter[kind]?.[part] || {}))));
          pend.letter[kind] = mergeInto(old, pend.letter[kind] || {});
        }
        clearTimeout(timer); timer = setTimeout(flush, more ? 600 : 10000);
      }
      if (got && Object.keys(job).some((k) => k !== "notes" && k !== "drafts") && step === "reply" && !letter.reply) await N.call("letter", id, "reply").then((r) => J?.id === id && (L.reply = over(r.letter, "reply")), () => null);
      if (J?.id !== id) return;
      take(got);
      if (error) say(`Not saved. ${error.message}`, true); else if (!has() && !under.length) say(Object.keys(job).join() === "drafts" && !Object.keys(letter).length ? "Draft kept" : "Saved");
    }));
  }
  /** A newer copy of the job: what is being typed stays, the rest of the page follows. */
  function take(job) {
    if (!job || J?.id !== job.id) return;
    J = kept(job);
    if (mode === "job") repaint("work-parts", paintParts);
  }
  /** A change made with a button: saved at once, then shown. Returns the answer, or null when it failed. refused: says why
      in a place of its own. */
  async function act(call, said, { undo = true, whole = true, saved = "", refused: no = (e) => fail("Not saved.", e) } = {}) {
    await flush();
    if (!J || (saved && unsaved(saved))) return null;
    try {
      const id = J.id, res = await call();
      if (J?.id === id && res.job) { J = kept(res.job); if (whole && mode === "job") paintJob(); }
      if (said) N.toast(typeof said === "function" ? said(res) : said, { undo: undo && res.undo });
      quietly();
      return res;
    } catch (e) { no(e); return null; }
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
        <div class="scroll wk-body" data-keep="step">${onLetter() ? `<div id="wkStep"></div>` : `<div class="two"><div id="wkStep"></div><aside id="wkSide"></aside></div>`}</div>
        <footer class="wk-foot" id="wkFoot"></footer>`;
      paintCover(); paintStep(); paintSide(); paintFoot(); showRefused();
    });
    fresh = false;
  }
  function paintParts() {
    if (mode !== "job" || !J) return;
    const at = document.activeElement;
    if (!$("#wkCover")) return;
    if (at?.id !== "wkHandler") { place(paintCover); if (at?.id !== "wkNotes") place(paintSide); }
    place(paintFoot);
    if (onLetter()) paintLetter();
    else if (step === "figures") paintSums();
    else if (step === "check" && !/^(TEXTAREA|INPUT)$/.test($("#wkStep").contains(at) ? at.tagName : "")) place(paintStep);
  }
  /** Typed in a form that is sent off with a button: kept with the notice until then. */
  const draft = (k, v) => edit({ drafts: { ...J.drafts, [k]: v } });
  const handler = () => `<input id="wkHandler" list="ownerList" value="${esc(J.handler || "")}" placeholder="Nobody yet" autocomplete="off" maxlength="80">`;
  function paintCover() {
    const n = J.due ? daysUntil(J.due) : 0, open = J.state === "open", furthest = idx(J.step), thin = step !== "read" || !!sub, t = turnOf(J);
    const el = $("#wkCover");
    if (!el) return;
    const turn = open && whoHas(t) ? `<span class="turn${t.late ? " is-late" : ""}" title="${esc(`${turnText(t)}${t.since ? `, since ${short(t.since)}` : ""}`)}"><b>${esc(whoHas(t))}</b> ${esc(turnText(t))}</span>` : "";
    const cl = `<button class="cl" data-act="client" title="${esc(J.clientName)}">${N.monogram({ id: J.clientId, name: J.clientName })}<span>${esc(J.clientName)}</span></button>`, back = `<button class="linkish" data-act="list">All notices</button>`;
    el.classList.toggle("is-thin", thin);
    el.innerHTML = `${thin ? `<div class="cover-1">${back}<h1 tabindex="-1" data-home title="${esc(J.title)}">${esc(J.title)}</h1>${cl}${turn || `<span class="turn"></span>`}
        ${open ? `<div class="leaf${n < 0 ? " is-late" : ""}"><span class="vh">Reply by </span><b>${esc(J.due ? short(J.due) : "No date")}</b><strong>${J.due ? esc(N.relDay(n)) : ""}</strong></div>` : `<div class="leaf">${N.stamp(J.state)}</div>`}</div>`
      : `<div class="cover-t"><div>${back}<h1 tabindex="-1" data-home>${esc(J.title)}</h1></div>
        ${open ? `<div class="leaf${n < 0 ? " is-late" : ""}"><b>${esc(J.due ? short(J.due) : "No date")}</b><span>Reply by. <strong>${J.due ? esc(N.relDay(n)) : ""}</strong></span></div>` : `<div class="leaf">${N.stamp(J.state, fresh)}<span>${J.sentOn ? esc(N.fmtDate(J.sentOn)) : ""}</span></div>`}</div>
      <div class="cover-m">${cl}<label>Handled by ${handler()}</label>${J.ref ? `<span class="ref">${esc(J.ref)}</span>` : ""}<span>${esc(J.kindName)}</span></div>`}
      <nav aria-label="Steps"><ol class="track">${J.steps.map((s, i) => {
        const left = open && s.open > 0, ok = !open || (s.done && !left), next = open && i === furthest, say = left && i <= furthest ? s.say : "";
        return `<li class="${ok ? "ok" : ""}${next ? " next" : ""}${s.key === step ? " on" : ""}"><button data-act="step" data-k="${s.key}" ${s.key === step ? `aria-current="step"` : ""}><b aria-hidden="true">${ok ? ICON.ok : i + 1}</b><span>${esc(s.name)}${say ? `<small>${esc(say)}</small>` : ""}</span>${ok ? `<span class="vh">, done</span>` : ""}</button></li>`;
      }).join("")}</ol></nav>`;
  }
  function paintSide() {
    const el = $("#wkSide");
    if (!el) return;
    const files = J.papers.filter((p) => p.file), log = [...(J.log || [])].sort((a, b) => String(b.at).localeCompare(String(a.at))), shown = allLog ? log : log.slice(0, 5);
    const at = document.activeElement?.id === "wkNotes" ? $("#wkNotes") : null;
    const notes = at ? at.value : J.notes || "";
    const h = J.hearing, days = [h && `<div class="led-r"><div><b>${h.done ? "Hearing was on" : "Hearing"}</b><small>${esc(N.fmtDate(h.on))}${h.time ? `, ${esc(h.time)}` : ""}</small></div><div>${J.state === "open" ? link("hearing", "Change", `aria-label="Change the hearing"`) : ""}</div></div>`,
      J.timeAsked && `<div class="led-r"><div><b>More time asked</b><small>Until ${esc(N.fmtDate(J.timeAsked.until))}, asked on ${esc(short(J.timeAsked.on))}</small></div><div>${link("time-back", "Not asked")}</div></div>`].filter(Boolean);
    el.innerHTML = `${days.length ? `<section class="sec is-days">${days.join("")}</section>` : ""}
      ${step === "read" ? "" : `<label class="wk-by"><span>Handled by</span>${handler()}</label>`}${sec("Papers", files.length || "", `<ul class="wk-files">${files.map((p) => `<li>${link("open-paper", p.file, `data-id="${p.id}" title="Open ${esc(p.file)}"`)}${bad(p)}</li>`).join("") || `<li class="hint">No files yet.</li>`}</ul><p class="wk-fold">${link("folder", "Open the folder")}</p>`)}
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
    const label = step === "papers" && n ? `Go on, ${n} still to come` : step === "check" && J.checks.some((c) => !c.ok) ? "Go on anyway" : DO[step];
    const main = reads ? btn("step", "Back to the checks", "btn-quiet", `data-k="check"`) : sub ? btn("back-papers", sub === "request" ? "Back to the papers" : "Back to the notice", "btn-quiet") : !open ? (i < J.steps.length - 1 ? btn("next", "Next step", "btn-quiet") : btn("next-notice", "Next notice", "")) : btn(step === "send" ? "replied" : "next", label, step === "papers" && n ? "btn-quiet" : "");
    el.innerHTML = `${i > 0 && !sub ? link("back", "Back") : ""}<span class="wk-said${wrong ? " is-bad" : ""}" id="wkSaid" role="status">${esc(was)}</span><span class="sp"></span>${main}`;
  }
  const head = (title, text, tools = "") => `<div class="step-h"><div><h2 tabindex="-1" data-step-h>${esc(title)}</h2>${text ? `<p>${text}</p>` : ""}</div>${tools ? `<div class="wk-acts">${tools}</div>` : ""}</div>`;
  function paintStep() {
    const el = $("#wkStep");
    if (!el) return;
    if (onLetter()) { el.innerHTML = letterPage(); paintLetter(); grow(); return; }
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
      ${sec("Points to answer", J.points.length || "", `<p class="hint">One line for each thing the notice asks. You write the answers in the Reply step.</p><ol class="pts">${J.points.map((p) => `<li data-p="${esc(p.id)}"><textarea data-pt="ask" rows="1" aria-label="Point" placeholder="What do they ask?" maxlength="1000">${esc(p.ask)}</textarea><span class="amt">${blank(p.amount) ? "" : esc(inr(p.amount))}</span><button type="button" class="icon-btn" data-act="pt-del" aria-label="Remove this point" title="Remove">${ICON.x}</button></li>`).join("")}</ol>${link("pt-add", "Add a point")}`)}
      ${details ? `<div class="wk-edit">${field("title", "Title", `maxlength="160"`)}<div class="row2">${field("ref", "Reference number", `maxlength="120"`)}${field("dated", "Dated", `type="date"`)}</div><div class="row2">${field("period", "Period", `maxlength="80"`)}${field("to", "Addressed to", `maxlength="300"`)}</div>
          <label class="field"><span>What they ask, in a sentence</span><textarea data-j="asked" rows="2" maxlength="600">${esc(J.asked || "")}</textarea></label>${btn("details", "Done")}</div>`
      : `<div class="led">${J.asked ? row("In short", esc(J.asked), blank(big) ? "" : esc(inr(big))) : blank(big) ? "" : row(k.figures === "demand" ? "Amount they ask for" : "Difference they point out", "", esc(inr(big)))}
          ${row("Reply by", esc(J.dueNote || ""), `${esc(N.fmtDate(J.due))}${J.state === "open" ? link("due", "Change", `aria-label="Change the reply date"`) : ""}`)}
          ${row("Sent by", esc([J.to || "Officer not filled in yet", J.dated && `dated ${N.fmtDate(J.dated)}`, J.period].filter(Boolean).join(", ")))}
          <div class="led-r is-add"><div>${link("details", "Change these details")}</div><div>${J.hearing || J.state !== "open" ? "" : link("hearing", "Add a hearing")}</div></div></div>`}
      ${k.tip || k.law ? `<div class="wk-tip">${k.tip ? `<p>${esc(k.tip)}</p>` : ""}${k.note ? `<p${k.confidence === "check" ? ` class="is-check"` : ""}>${esc(k.note)}</p>` : k.confidence === "check" ? `<p class="is-check">Confirm this on the official site.</p>` : ""}<p class="law">${isForm(k) ? `What to file: ${esc(k.replyForm)}. ` : ""}${esc(k.law || "")} ${k.source ? link("source", "Source") : ""}</p></div>` : ""}`;
  }

  /* ---------- 2. papers ---------- */
  function papersStep() {
    const list = J.papers.filter((p) => p.source !== "notice"), need = wanted(), got = need.filter((p) => p.state === "in").length, open = J.state === "open";
    const from = fromClient(), fresh_ = from.filter((p) => !p.asked).length, late = J.asks?.late;
    const tools = !open || !from.length ? "" : fresh_ ? btn("request", `Ask the client for ${plural(fresh_, "paper")}`, "") : late ? btn("request", `Remind the client about ${plural(from.length, "paper")}`, "") : btn("request", "Ask the client again");
    const group = (name, ps, said) => (ps.length ? sec(name, `${ps.filter((p) => p.state === "in").length} of ${ps.filter((p) => p.state !== "na").length} in${said}`, `<ul class="pap">${ps.map(paperRow).join("")}</ul>`, "pap-g") : "");
    const by = J.asks?.by;
    return `${head("Collect the papers", need.length ? `${got} of ${need.length} received. Drop a file on a line to add it.` : "Nothing is on the list yet.", tools)}
      ${toldBox("request")}
      ${group("From the client", list.filter((p) => p.source === "client"), by ? `, wanted by ${esc(short(by))}` : "")}${group("From your office", list.filter((p) => p.source !== "client"), "")}
      <form class="pap-add" id="wkPaper" data-of="${J.id}"><input id="wkPaperName" aria-label="Another paper" placeholder="Another paper you need" maxlength="160" autocomplete="off"><select id="wkPaperFrom" aria-label="Who has it?"><option value="client">From the client</option><option value="office">In our office</option></select><button class="btn btn-quiet">Add</button><span>or ${link("files", "add files you have")}</span></form>`;
  }
  function paperRow(p) {
    if (editing === p.id) return `<li class="ck is-edit" data-paper="${p.id}">${mark(p.state === "in" ? "ok" : "")}<form data-form="paper"><input id="wkPapName" aria-label="Name of the paper" value="${esc(p.name)}" maxlength="160"><select aria-label="Who has it?"><option value="client" ${p.source === "client" ? "selected" : ""}>From the client</option><option value="office" ${p.source !== "client" ? "selected" : ""}>In our office</option></select><button class="btn btn-small">Save</button>${link("pap-cancel", "Cancel")}${link("pap-del", p.file ? "Remove the file" : "Delete the line", `data-id="${p.id}"`)}</form></li>`;
    const of = (label) => `aria-label="${esc(`${label}: ${p.name}`)}"`;
    const a = p.asked, asked = a ? `Asked ${short(a.first || a.on)}${a.first && a.first !== a.on ? `, again ${short(a.on)}` : ""}${a.by ? `, wanted by ${short(a.by)}` : ""}` : p.source === "client" ? "Not asked for yet" : "Not here yet";
    const file = p.file ? `${link("open-paper", p.file, `data-id="${p.id}"`)} <span>${esc([size(p.size), p.added && N.fmtDate(p.added, "short")].filter(Boolean).join(", "))}</span>${bad(p)}` : `<span>${esc(p.state === "na" ? "Not needed" : p.state === "in" ? "Received, no file" : asked)}</span>${p.state === "in" ? ` ${link("pap-want", "Not received yet", of("Not received yet"))}` : ""}`;
    return `<li class="ck${p.state === "na" ? " is-off" : ""}" data-paper="${p.id}">${mark(p.state === "in" ? (p.status === "missing" ? "no" : "ok") : p.state === "na" ? "" : "wait")}
      <div><button type="button" class="t" data-act="pap-edit" data-id="${p.id}" title="Change">${esc(p.name)}</button><div class="s">${file}</div></div>
      <div class="r">${p.state === "in" ? `<label class="wk-check"><input type="checkbox" data-act="enclose" ${p.enclose ? "checked" : ""}><span>Send with the reply</span></label>${p.file ? "" : btn("pap-file", "Add file", undefined, of("Add file"))}` : p.state === "na" ? btn("pap-want", "Needed after all", undefined, of("Needed after all")) : `${link("pap-na", "Not needed", of("Not needed"))}${link("pap-in", "Received", of("Received"))}${btn("pap-file", "Add file", undefined, of("Add file"))}`}</div></li>`;
  }
  /* The app doesn't send anything itself, so it asks whether a letter that was copied or saved has gone out. */
  const toldNow = (kind) => J.state === "open" && told[`${J.id} ${kind}`];
  const tell = (kind, on = true) => { on ? (told[`${J.id} ${kind}`] = true) : delete told[`${J.id} ${kind}`]; const el = $("#wkToldAt"); if (el) el.innerHTML = toldBox(kind); };
  const toldBox = (kind) => (toldNow(kind) ? `<div class="wk-box is-told"><span><b>Did you send it?</b> ${kind === "request" ? "Then the app can tell you when to remind the client." : "The reply date stays as it is until the time is given."}</span><span class="wk-acts">${btn("told-yes", "Yes, asked today", "btn-quiet btn-small", `data-k="${kind}"`)}${link("told-no", "Not yet", `data-k="${kind}"`)}</span></div>` : "");

  /** dropped: by hand, so it may be the wrong notice. What can't be looked at is added all the same. */
  const needsPdf = () => step === "read" && !sub && !J.papers.some((p) => p.source === "notice");  // the first file is then the notice itself
  async function addFiles(files, paperId = null, dropped = false) {
    const name = files.map((f) => f.name)[0], id = J.id, own = needsPdf();
    for (const f of files) if (tooBig(f)) { N.toast(tooBig(f), { bad: true }); return; }
    await flush();
    let res = null;
    try {
      const all = [];
      for (const f of files) all.push({ name: f.name, b64: await asBase64(f) });
      if (dropped && files.length === 1 && paperId === null && !own && /\.pdf$/i.test(name)) {
        const other = await N.call("paper_peek", id, name, all[0].b64).catch(() => null);
        if (other?.other && J?.id === id && mode === "job") return otherNotice(other, () => putIn(id, all));
      }
      if (own || paperId !== null) {
        res = await N.call("paper_drop", id, paperId ?? "notice", all[0].name, all[0].b64);
        if (all.length > 1) { shown(res); N.toast(`${name} is copied to this notice's papers.`, { undo: res.undo }); return putIn(id, all.slice(1)); }
      } else return putIn(id, all);
    } catch (e) { return fail("The file wasn't added.", e); }
    shown(res);
    N.toast(`${name} is copied to this notice's papers.`, { undo: res.undo });
    quietly();
  }
  const shown = (res) => { if (J?.id === res.job.id) { J = kept(res.job); if (mode === "job") paintJob(); } };
  async function putIn(id, all) {
    try {
      const res = await N.call("papers_drop", id, all), one = all.length === 1;
      shown(res);
      N.toast(one ? `${all[0].name} is copied to this notice's papers.` : `${all.length} files are copied to this notice's papers.`, { undo: res.undo });
      quietly();
      sortPapers(id, res.added || []);
    } catch (e) { fail(all.length === 1 ? "The file wasn't added." : "The files weren't added.", e); }
  }
  /** Files that came without a line: which of the awaited papers are they? */
  function sortPapers(id, added) {
    const want = J?.id === id && mode === "job" ? lacking() : [], used = new Set(), one = added.length === 1;
    if (!want.length || !added.length || (one && !added[0].guess)) return;
    const dlg = ask("wkSort", `<form novalidate><h2 id="wkSortHead">${one ? "Which paper is this?" : "Which papers are these?"}</h2><p>${one ? "It is" : "They are"} with this notice already. Say which awaited ${one ? "paper it is" : "paper each one is"}.</p>
      <div class="wk-sort">${added.map((a, i) => { const g = a.guess && !used.has(a.guess) ? a.guess : null; if (g) used.add(g); return `<label class="field"><span title="${esc(a.name)}">${esc(a.name)}</span><select id="wkSort${i}" data-file="${a.id}"><option value="">Keep as its own paper</option>${want.map((p) => `<option value="${p.id}" ${p.id === g ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></label>`; }).join("")}</div>
      <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-act="no">Keep them all as they are</button><button class="btn">Save</button></div></form>`, { submit: async () => {
      const boxes = $$("select", dlg), got = new Set(), twice = boxes.filter((b) => b.value && (got.has(b.value) || !got.add(b.value)));
      if (!N.invalid(dlg, twice.map((b) => [b, "Another file is this paper already. Pick a different one."]))) return;
      const items = boxes.filter((b) => b.value).map((b) => ({ file: Number(b.dataset.file), paper: Number(b.value) }));
      dlg.close();
      if (items.length) await act(() => N.call("place_papers", id, items), `${plural(items.length, "paper")} received.`);
    } });
    if (one) $("[data-act=no]", dlg).textContent = "Keep it as it is";
  }
  function otherNotice(r, add) {
    let said = false;
    const g = r.guess || {}, line = (k, v) => (v ? `<div class="led-r"><div>${k}</div><div>${esc(v)}</div></div>` : "");
    const dlg = ask("wkOther", `<h2 id="wkOtherHead">This looks like another notice</h2><p>${esc(r.name)} is not in Work yet. You are in ${esc(J.title)}, ${esc(J.clientName)}.</p>
      <div class="led">${line("Kind", r.kindName)}${line("Client", r.clientName || "Not on your list")}${line("Reference", g.ref)}${line("Reply by", g.replyBy && N.fmtDate(g.replyBy))}</div>
      <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-act="add">Add it to these papers</button><button type="button" class="btn" data-act="new">Set it up as a new notice</button></div>`, {
      click: { add: () => { said = true; dlg.close(); add(); }, new: async () => { said = true; dlg.close(); await flush(); no++; took(r).catch((e) => fail("The notice couldn't be set up.", e)); } },
      closed: () => said || N.toast(`${r.name} was not added.`),
    });
    $("[data-act=new]", dlg).focus();
  }

  /* ---------- 3. figures ---------- */
  const FIG = { shown: "Amount the notice shows", paid: "Amount paid or declared", claimed: "Amount the notice asks for" };
  const figs = () => (J.figures = { shown: null, paid: null, claimed: null, due_on: "", pay_on: "", rate: null, use_interest: false, ...J.figures, explained: J.figures?.explained || [] });
  /** The points with an amount of their own, when there are several: each is explained by itself. */
  const grounds = () => { const ps = J.points.filter((p) => !blank(p.amount)); return ps.length > 1 ? ps : []; };
  const sum = (list) => Math.round(list.reduce((n, x) => n + (x.amount || 0), 0) * 100) / 100;
  const explains = (p) => (J.figures?.explained || []).filter((x) => x.point === p.id);
  const leftOn = (p) => Math.round((p.amount - sum(explains(p))) * 100) / 100;
  function figuresStep() {
    const f = figs(), k = J.kindInfo || {}, demand = k.figures === "demand", lab = { ...FIG, ...(k.figureLabels || {}) };
    const line = (key) => `<div class="led-r"><div><b>${esc(lab[key])}</b></div><div>${cash(`data-g="${key}"`, f[key], lab[key])}</div></div>`;
    const empty = blank(f.shown) && blank(f.paid) && blank(f.claimed), gs = grounds(), rest = f.explained.filter((x) => !gs.some((p) => p.id === x.point));
    const why = (x) => `<div class="led-r" data-x="${esc(x.id)}"><div><input data-xp="label" value="${esc(x.label)}" aria-label="What explains it" placeholder="What explains it? e.g. credit notes of October" maxlength="200" autocomplete="off"></div><div>${cash(`data-xp="amount"`, x.amount, "Amount explained")}<button type="button" class="icon-btn" data-act="x-del" aria-label="Remove this line" title="Remove">${ICON.x}</button></div></div>`;
    const add = (label, p = "") => `<div class="led-r is-add"><div>${link("x-add", label, p && `data-p="${esc(p)}"`)}</div><div></div></div>`;
    return `${head(demand ? "What they ask for" : "Where the difference comes from", "Change a figure and everything follows, including the reply.", empty ? btn("next", "No money in this one") : "")}
      <div class="led is-fig">${demand ? line("claimed") : line("shown") + line("paid")}
        ${demand ? "" : `<div class="led-r is-tot"><div>Difference</div><div data-sum="difference"></div></div>`}
        ${gs.map((p, i) => `<section class="fig-p" aria-label="Point ${i + 1}"><div class="led-r is-pt"><div><b title="${esc(p.ask)}">${N.whole(p.ask || `Point ${i + 1}`)}</b></div><div>${esc(inr(p.amount))}</div></div>${explains(p).map(why).join("")}
          <div class="led-r is-left"><div>${link("x-add", explains(p).length ? "Add another explanation" : "Add what explains it", `data-p="${esc(p.id)}"`)}</div><div>Left <b data-left="${esc(p.id)}"></b></div></div></section>`).join("")}
        ${rest.map(why).join("")}
        ${add(gs.length ? "Add something that explains the whole" : rest.length ? "Add another explanation" : "Add what explains it")}
        <div class="led-r is-tot"><div>Left to pay</div><div data-sum="left"></div></div></div><p class="wk-odd" id="wkOdd" role="status"></p>
      ${!k.interest && !f.use_interest ? "" : `<section class="sec wk-gap"><div class="sec-h"><h2>Interest on what is left</h2><label class="wk-check"><input type="checkbox" class="switch switch-sm" data-g="use_interest" ${f.use_interest ? "checked" : ""}><span>Work it out</span></label></div>
        ${f.use_interest ? `<div class="est"><div><label class="field"><span>Was due on</span><input type="date" data-g="due_on" value="${esc(f.due_on || "")}"></label><label class="field"><span>Paid, or will be paid, on</span><input type="date" data-g="pay_on" value="${esc(f.pay_on || "")}"></label>
          <label class="field"><span>Rate, % a year <em>blank uses the rate in the law</em></span><input data-g="rate" inputmode="decimal" value="${esc(f.rate ?? "")}" placeholder="${esc(J.sums?.builtInRate ?? "")}" autocomplete="off"></label></div><div class="est-r" id="wkEst" aria-live="polite"></div></div>`
        : `<p class="note">Turn this on to estimate the interest, with the working shown.</p>`}</section>`}`;
  }
  function paintSums() {
    const s = J.sums || {}, i = s.interest, box = $("#wkEst");
    $$("[data-sum]", root()).forEach((el) => { const v = s[el.dataset.sum]; el.textContent = blank(v) ? "–" : inr(v); });
    const gs = grounds(), of = sum(gs), odd = $("#wkOdd");
    $$("[data-left]", root()).forEach((el) => { const p = gs.find((x) => x.id === el.dataset.left); if (p) { el.textContent = inr(leftOn(p)); el.classList.toggle("is-bad", leftOn(p) < 0); } });
    if (odd) odd.textContent = gs.some((p) => leftOn(p) < 0) ? "What explains one of the points comes to more than its amount. Check the amounts." : gs.length && !blank(s.difference) && of !== s.difference ? (of > s.difference ? `The points add up to ${inr(of)}, more than the ${inr(s.difference)} in the notice. Check the amounts.` : `The points add up to ${inr(of)}, not ${inr(s.difference)}. Interest or a penalty may be the rest.`) : s.difference < 0 ? "More was paid than the notice shows. Check the two amounts. The letter leaves the figures out." : s.left < 0 ? "What explains it comes to more than the difference. Check the amounts." : "";
    if (!box) return;
    const f = J.figures || {}, need = blank(s.left) ? "the figures above" : !f.due_on ? "the date it was due" : blank(f.rate) && blank(s.builtInRate) ? "the rate" : "";
    box.innerHTML = i ? `<div class="est-t"><span>${esc(N.fmtDate(i.from, "short"))}</span><i></i><b>${plural(i.days, "day")}</b><i></i><span>${esc(N.fmtDate(i.to, "short"))}</span></div>
        <div class="est-n">${N.stamp("estimate")}<strong>${esc(inr(i.amount))}</strong></div><p class="est-w">${esc(i.working)}</p>${blank(s.total) ? "" : `<p>With the amount left: <b>${esc(inr(s.total))}</b></p>`}
        <p class="est-l">${i.note ? `${esc(i.note)} ` : ""}${i.source ? `${link("est-source", "Source")}${i.checked ? `, checked ${esc(N.fmtDate(i.checked))}` : ""}.` : ""}</p>`
      : `<p class="est-l">${need ? `Enter ${need} to see the interest.` : "No interest: it is paid on or before the due date, or nothing is left to pay."}</p>`;
  }

  /* ---------- 4. the letter ---------- */
  const kindNow = () => (LETTERS.includes(sub) ? sub : "reply");
  const SAY = { reply: ["Write the reply", ""], request: ["Ask for the papers", "The list comes from the papers still missing. Copy it into an email, or save it on your letterhead."], time: ["Ask for more time", "Fill in the day you ask for. The reply date stays as it is until the officer gives more time."] };
  function letterPage() {
    const kind = kindNow(), m = L[kind], reply = kind === "reply";
    if (!m) return head(SAY[kind][0], "") + `<div class="cl-empty"><p>The letter couldn't be made. What you typed is safe.</p>${btn("again", "Try again", "")}</div>`;
    return `<div class="dr is-${kind}" data-leaf="${leaf}"><div class="dr-tabs"><div class="seg" role="radiogroup" aria-label="What to show">${[["write", reads ? "Remarks" : reply ? "Write" : "Details"], ["letter", "Letter"]].map(([k, l]) => `<button type="button" role="radio" data-act="leaf" data-k="${k}" aria-checked="${leaf === k}">${l}</button>`).join("")}</div>${reply && !reads ? "<span data-written></span>" : ""}</div>
      <div class="dr-f" data-keep="words">${reads ? readerPane() : `<div class="dr-h"><h2 tabindex="-1" data-step-h>${SAY[kind][0]}</h2>${reply ? "<span data-written></span>" : ""}</div>
        ${reply ? `${remarks()}<div id="wkAns">${answers()}</div>` : `<p class="hint">${SAY[kind][1]}</p>`}`}
        <section class="sec fold" id="wkFold">${reply ? `<button type="button" class="sec-h" data-act="fold" aria-expanded="${foldOpen}" aria-controls="wkFoldIn"><h2>Details</h2><span id="wkFoldSay"></span><svg viewBox="0 0 14 14" aria-hidden="true"><path d="m3.500 5.500 3.500 3.500 3.500-3.500"/></svg></button>` : `<div class="sec-h"><h2>Details</h2></div>`}
          <div id="wkFoldIn"${reply && !foldOpen ? " hidden" : ""}><div id="wkFields" hidden></div><div id="wkParts"></div></div></section></div>
      <div class="dr-p" data-keep="paper"><div class="bar"><label class="wk-check"><input type="checkbox" id="wkMarks" ${marks ? "checked" : ""}><span>Show what was filled in</span></label><div class="wk-acts">${kind === "request" ? `${btn("copy-mail", "Copy the letter", "btn-small")}${btn("save-docx", "Save as Word")}` : kind === "time" ? `${btn("copy-mail", "Copy the letter", "btn-small")}${btn("save-pdf", "Save as PDF")}${btn("save-docx", "Save as Word")}` : `${btn("save-pdf", "Save as PDF")}${btn("save-docx", "Save as Word")}`}</div></div>
        ${reply ? "" : `<div id="wkToldAt">${toldBox(kind)}</div>`}
        <div class="sht letter${marks ? "" : " is-plain"}" id="wkLetter" data-palette="${esc(S.boot.settings.palette)}" data-theme="light" role="group" aria-label="The letter"></div>
        <p class="hint" id="wkSavedAs"></p><p class="hint">Click any paragraph to change its words. Click a marked value to change it where it is entered. This is a starting point: read it as if you wrote it.</p></div></div>`;
  }

  /* the reply, one point at a time */
  const said = (p) => !!(p.answer || "").trim();
  const ptSay = (p) => (said(p) ? "Written" : "To write");
  /** The point being answered: the one chosen, or the first without an answer. */
  function pointNow() {
    const i = J.points.findIndex((p) => p.id === ptAt);
    if (i >= 0) return i;
    const first = Math.max(0, J.points.findIndex((p) => !said(p)));
    ptAt = J.points[first]?.id ?? null;
    return first;
  }
  function answers() {
    const ps = J.points, n = ps.length;
    if (!n) return `<section class="ans is-none"><p>No points yet. ${link("to-read", "Add what they ask")}</p></section>`;
    const i = pointNow(), p = ps[i];
    return `${n > 1 ? `<nav class="pt-tabs ${n <= 3 ? "is-few" : n <= 6 ? "is-some" : "is-many"}" aria-label="Points of the notice">${ps.map((x, k) => `<button type="button" data-act="pt" data-v="${esc(x.id)}" ${k === i ? `aria-current="true"` : ""} class="${said(x) ? "is-said" : ""}" title="${esc(x.ask)}"><b>${k + 1}</b><span class="w">${esc(x.ask || "No text yet")}</span><em>${esc(ptSay(x))}</em></button>`).join("")}</nav>` : ""}
      <section class="ans" data-p="${esc(p.id)}"><div class="ans-q"><label for="ans${i}">${N.whole(p.ask || "This point has no text yet")}</label>${blank(p.amount) ? "" : `<b>${esc(inr(p.amount))}${explains(p).length && grounds().length ? `<small>${esc(inr(leftOn(p)))} left</small>` : ""}</b>`}</div>
        <textarea id="ans${i}" data-pt="answer" rows="9" placeholder="Your answer" maxlength="8000">${esc(p.answer || "")}</textarea>
        ${n > 1 ? `<div class="ans-f">${btn("pt-prev", "Previous point", "btn-quiet btn-small", i ? "" : "disabled")}<span><kbd>Alt</kbd> and an up or down arrow</span>${btn("pt-next", "Next point", "btn-quiet btn-small", i < n - 1 ? "" : "disabled")}</div>` : ""}</section>`;
  }
  function paintWritten() {
    const n = J.points.filter(said).length;
    $$("[data-written]", root()).forEach((el) => (el.textContent = J.points.length > 1 ? `${n} of ${J.points.length} points written` : ""));
    $$("#wkAns .pt-tabs button").forEach((b) => { const p = J.points.find((x) => x.id === b.dataset.v), on = !!p && said(p); b.classList.toggle("is-said", on); if (p) $("em", b).textContent = ptSay(p); });
  }
  /** Shows another point. Its words are kept from the first letter on, so nothing has to be saved first. */
  function toPoint(id, focus = true) {
    const box = $("#wkAns");
    if (!box || !J.points.some((p) => p.id === id)) return;
    ptAt = id;
    box.innerHTML = answers();
    grow();
    if (focus) { const t = $("textarea", box); t.focus({ preventScroll: true }); t.setSelectionRange(t.value.length, t.value.length); box.scrollIntoView({ block: "nearest" }); }
    lookAt(true);
    flush();
  }
  const pointBy = (step_) => { const to = J.points[pointNow() + step_]; if (to) toPoint(to.id); };
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  /** Marks the paragraph of the point in the letter, and brings it into sight. */
  function lookAt(move = false) {
    const id = kindNow() === "reply" && !reads && J.points.length > 1 ? `answer:${J.points[pointNow()].id}` : "";
    $$("#wkLetter .lb").forEach((el) => el.classList.toggle("is-now", el.dataset.b === id));
    const el = move && $("#wkLetter .lb.is-now"), box = $(".dr-p", root());
    if (!el || !box.clientHeight) return;
    const top = (el.previousElementSibling || el).getBoundingClientRect().top - box.getBoundingClientRect().top, end = el.getBoundingClientRect().bottom - box.getBoundingClientRect().top;
    if (top < 60 || end > box.clientHeight - 24) box.scrollBy({ top: top - 90, behavior: calm() ? "auto" : "smooth" });
  }
  /** The letter follows the answer while it is typed; what is saved comes back a moment later. */
  function follow(p) {
    const key = `answer:${p.id}`, b = L.reply?.blocks.find((x) => x.id === key);
    if (!b || !blank(b.text)) return;
    b.auto = [said(p) ? { f: key, t: p.answer.trim() } : { f: key, t: J.points.length > 1 ? `Answer to point ${J.points.indexOf(p) + 1}` : "Your answer", missing: true }];
    const el = $(`#wkLetter [data-b="${CSS.escape(key)}"] [data-text]`);
    if (el && el !== document.activeElement) el.innerHTML = segs(b.auto);
  }
  function setLeaf(k) {
    leaf = k;
    const dr = $(".dr", root());
    if (!dr) return;
    dr.dataset.leaf = k;
    $$(".dr-tabs button", dr).forEach((b) => b.setAttribute("aria-checked", String(b.dataset.k === k)));
    grow();
  }
  function setFold(on) { foldOpen = on; const el = $("#wkFoldIn"), b = $("[data-act=fold]", root()); if (el && b) { el.hidden = !on; b.setAttribute("aria-expanded", String(on)); } }
  const FT = { date: "date", money: "text", text: "text" };
  function paintLetter() {
    const kind = kindNow(), m = L[kind], page = $("#wkLetter");
    if (!page || !m) return;
    /* the fields: left alone while someone is in them */
    const parts = $("#wkParts"), fields = $("#wkFields");
    if (!parts.contains(document.activeElement) || parts.dataset.n !== String(m.parts.length)) {
      parts.dataset.n = m.parts.length;
      place(() => (parts.innerHTML = m.parts.length ? `<h3>Also in the letter</h3>${m.parts.map((p) => `<label class="wk-check"><input type="checkbox" data-part="${esc(p.key)}" ${p.on ? "checked" : ""}><span>${esc(p.label)}</span></label>`).join("")}` : ""));
    } else m.parts.forEach((p) => { const b = $(`[data-part="${CSS.escape(p.key)}"]`, parts); if (b) b.checked = p.on; });
    const keys = m.fields.map((f) => f.key).join("|"), pt = (f) => J.points.some((p) => f.key === `answer:${p.id}`);
    const own = m.fields.filter((f) => !pt(f)).sort((a, b) => (b.key === "more_time") - (a.key === "more_time"));   // an answer is written above, not twice
    if (fields.dataset.keys !== keys) {
      fields.dataset.keys = keys;
      fields.hidden = !own.length;
      place(() => (fields.innerHTML = own.length ? `${own.map((f) => `<div class="field${f.type === "long" || f.key === "ref" ? " is-wide" : ""}" data-lk="${esc(f.key)}"><label for="lf_${esc(f.key)}">${esc(f.label)}</label>${f.type === "long" ? `<textarea id="lf_${esc(f.key)}" data-lf="${esc(f.key)}" rows="2"></textarea>` : f.type === "money" ? `<span class="cash"><i aria-hidden="true">₹</i><input id="lf_${esc(f.key)}" data-lf="${esc(f.key)}" data-money inputmode="decimal" autocomplete="off"></span>` : `<input id="lf_${esc(f.key)}" data-lf="${esc(f.key)}" type="${FT[f.type] || "text"}" autocomplete="off">`}</div>`).join("")}` : ""));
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
    const miss = own.filter((f) => f.missing).length, fold = $("#wkFoldSay");
    if (fold) fold.innerHTML = `Reference, dates, who signs${miss ? ` <b>${miss} missing</b>` : ""}`;
    paintWritten();
    paintFiles(m);
    if (page.contains(document.activeElement) && document.activeElement.isContentEditable) { blockAt = kind; return around(page, m); }  // repainted once they leave it
    blockAt = null;
    paintPage(m);
    lookAt();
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
    const job = J.id, kind = kindNow(), old = Object.fromEntries(ids.map((id) => [id, L[kind].blocks.find((b) => b.id === id)?.text ?? null]));
    editLetter(kind, { edits: Object.fromEntries(ids.map((id) => [id, value(id)])) });
    await flush();
    if (said) N.toast(said, { undo: () => putBack(job, kind, old) });
  }
  /** Undo for paragraphs, also when another notice is open by now. */
  async function putBack(job, kind, edits) {
    if (J?.id === job) { editLetter(kind, { edits }); await flush(); }
    else { await saving; await N.call("save_letter", job, kind, { edits }); }
    N.toast("Undone.", { ms: 2500 });
  }
  function pulse(key) { $$("#wkLetter .mf").filter((x) => x.dataset.m === key).forEach((x) => { x.classList.remove("is-hot"); void x.offsetWidth; x.classList.add("is-hot"); }); }
  /** A letter that asks for time says until when. */
  function noDay() {
    if (kindNow() !== "time" || L.time?.fields.find((f) => f.key === "more_time")?.value) return false;
    toField("more_time");
    N.toast("Fill in the day you ask for first.", { bad: true });
    return true;
  }
  async function saveFile(type) {
    if (noDay()) return;
    const kind = kindNow(), res = await act(async () => { const r = await N.call("save_letter_file", J.id, kind, type); if (r.letter) L[kind] = over(r.letter, kind); return r; }, (r) => `Saved as ${r.name}, with this notice's papers.`, { undo: false, whole: false, saved: "The file wasn't made." });
    if (res && mode === "job") { paintParts(); if (kind !== "reply" && kindNow() === kind) tell(kind); }
  }

  /* ---------- 5. check ---------- */
  /** What is wrong, in words: a check is named after what it wants. [what is open, where the button goes] */
  const OPEN = { points: ["Not every point is answered", "Go to the point"], blanks: ["The reply has blanks", "Fill it in"], stale: ["Some text doesn't match the figures", "See the text"], papers: ["Papers are missing", "See the papers"],
    due: ["The reply date has passed", "Set a new date"], saved: ["The reply isn't saved as a file", "Go and save it"], read: ["Nobody has read the whole reply yet", "Open the letter"] };
  const wrongIn = (c) => (c.key === "due" && !J.due ? "There is no reply date" : c.key === "points" && !J.points.length ? "No points are set down" : OPEN[c.key]?.[0] || c.text);
  function checkStep() {
    const read = J.checks.find((c) => c.person), left = J.checks.filter((c) => !c.ok && !c.person), fine = J.checks.filter((c) => c.ok && !c.person);
    const line = (c) => `<li class="ck">${mark(c.ok ? "ok" : c.key === "due" ? "no" : "no-")}<div><span class="t">${esc(c.ok ? c.text : wrongIn(c))}</span><span class="vh">${c.ok ? ", fine" : ", needs a look"}</span>${c.sub ? `<div class="s">${esc(c.sub)}</div>` : ""}</div><div class="r">${c.ok ? "" : btn("fix", OPEN[c.key]?.[1] || "Go there", "btn-quiet btn-small", `data-k="${esc(c.key)}"`)}</div></li>`;
    return `${head("Check before it goes", left.length ? `${plural(left.length, "thing")} to look at${read && !read.ok ? ", and the letter to read through once more" : ""}.` : "The app found nothing open. A person reads the letter once more.")}<ul class="pap">${left.map(line).join("")}
      ${read ? `<li class="ck is-read">${`<input type="checkbox" class="wk-tick" id="wkRead" data-act="read-it" ${read.ok ? "checked" : ""}>`}<label for="wkRead"><span class="t">${esc(read.text)}</span>${read.sub ? `<div class="s">${esc(read.sub)}</div>` : ""}</label><div class="r">${btn("fix", "Open the letter", "btn-quiet btn-small", `data-k="read"`)}</div></li>` : ""}
      ${fine.length ? `<li class="is-fine"><button type="button" class="linkish" data-act="fine" aria-expanded="${fineOpen}">Fine: ${fine.length}</button><span>${fineOpen ? "" : esc(fine.map((c) => lower(c.text)).join(", "))}</span></li>${fineOpen ? fine.map(line).join("") : ""}` : ""}</ul>${reader()}`;
  }
  async function fix(k) {
    if (k === "due") return dueSheet();
    if (k === "papers") return goStep("papers");
    if (k === "points" && !J.points.length) return goStep("read");
    if (k === "points") ptAt = J.points.find((p) => !said(p))?.id ?? ptAt;
    leaf = ["stale", "saved", "read"].includes(k) ? "letter" : "write";
    await goStep("reply", { focus: false, read: k === "read" });
    const m = step === "reply" && L.reply;
    if (!m) return;
    if (k === "points") toPoint(ptAt);
    else if (k === "blanks") { const f = m.missing.find((x) => !x.startsWith("answer:")) || m.missing[0]; if (f) toField(f); }
    else if (k === "stale") { const el = $("#wkLetter .is-stale"), f = m.fields.find((x) => x.differs); if (el) { el.scrollIntoView({ block: "center" }); $("button", el)?.focus({ preventScroll: true }); } else if (f) toField(f.key); }
    else if (k === "saved") $("[data-act=save-pdf]", root())?.focus();
    else $("[data-step-h]", root())?.focus({ preventScroll: true });
  }

  /* a second person reads it: a note for the office, never a lock */
  function reader() {
    const r = J.review, v = J.drafts;
    if (J.state !== "open") return "";
    const form = `<form class="rev" data-form="review"><label class="field"><span>Who reads it?</span><input id="wkRevTo" list="ownerList" value="${esc(v.to ?? "")}" maxlength="80" autocomplete="off"></label><label class="field"><span>What to look at <em>optional</em></span><textarea id="wkRevNote" rows="2" maxlength="2000">${esc(v.note ?? "")}</textarea></label><p class="form-error" id="wkRevErr" role="alert" hidden></p><div class="wk-acts"><button class="btn btn-quiet">Give it to them</button>${link("rev-shut", "Cancel")}</div></form>`;
    if (reading) return sec("A second reader", "", form, "wk-gap");
    if (!r) return `<p class="wk-under">${link("rev-open", "Someone else should read it first")}</p>`;
    const note = r.note ? `<p class="rev-n">${esc(r.note)}</p>` : "";
    if (r.state === "asked") return sec(`With ${r.to} since ${short(r.asked)}`, "", `${note}<div class="wk-acts rev">${btn("fix", "Read it and answer", "btn-quiet btn-small", `data-k="read"`)}${link("rev-cancel", "Take it back")}</div>`, "wk-gap");
    if (r.state === "back") return sec(`${r.to || "The reader"} sent it back on ${short(r.on)}`, "", `${note}<div class="wk-acts rev">${btn("rev-seen", "Dealt with")}${link("rev-open", "Give it to someone again")}</div>`, "wk-gap");
    return sec(`Read by ${r.to || "a second person"} on ${short(r.on)}`, "", `${r.changed ? `<p class="rev-n is-new">The letter changed after that.</p>` : ""}${note}<div class="wk-acts rev">${link("rev-open", "Give it to someone again")}</div>`, "wk-gap");
  }
  /** Beside the letter while it is read: what to look at, and what the reader says to it. */
  function readerPane() {
    const r = J.review, asked = r?.state === "asked", read = J.checks.find((c) => c.person)?.ok;
    const top = (title, text) => `<div class="dr-h"><h2 tabindex="-1" data-step-h>${esc(title)}</h2></div><p class="hint">${esc(text)}</p>`, more = link("rev-write", "Change the answers");
    if (!asked) return `${top("Read it through", "Read the letter once from start to end. Click any paragraph to change its words.")}${remarks()}<div class="wk-acts rev">${read ? `<span class="rev-ok">You have read it, and nothing changed since.</span>` : btn("read-done", "I have read it all", "")}${more}</div>
      ${r ? "" : `<p class="wk-under">${link("rev-open", "Someone else should read it first")}</p>`}`;
    return `${top(`${r.to} reads the reply`, `Given on ${N.fmtDate(r.asked)}. Remarks are kept as you type.`)}${r.note ? sec("What to look at", "", `<p class="rev-n">${esc(r.note)}</p>`) : ""}
      <label class="field"><span>Remarks</span><textarea id="wkRevSay" rows="8" maxlength="4000" placeholder="What has to be changed">${esc(J.drafts.say || "")}</textarea></label><p class="form-error" id="wkRevErr" role="alert" hidden></p>
      <div class="wk-acts rev">${btn("rev-ok", "It can go", "")}${btn("rev-back", "Send back with remarks", "btn-quiet")}</div><p class="wk-under">${more} ${link("rev-cancel", "Take it back")}</p>`;
  }
  /** What the reader wants changed, on top of the reply. */
  const remarks = () => (J.state === "open" && J.review?.state === "back" ? `<div class="wk-box is-rem"><span><b>${esc(J.review.to || "The reader")}, ${esc(short(J.review.on))}</b>${esc(J.review.note)}</span>${btn("rev-seen", "Dealt with")}</div>` : "");
  const review = (what, info, said_) => act(async () => { const x = await N.call("review", J.id, what, info); reading = reads = false; return x; }, said_);
  const revErr = (t, el) => { const p = $("#wkRevErr"); if (p) { p.textContent = t; p.hidden = false; } el?.focus(); };

  /* ---------- 6. send, and what comes after ---------- */
  function sendStep() {
    const k = J.kindInfo || {}, enc = J.papers.filter((p) => p.enclose && p.file).length;
    if (J.state !== "open") {
      const closed = J.state === "closed";
      return `<section class="wk-done"><div class="done-h"><div><h2 tabindex="-1" data-step-h>${closed ? "This notice is closed" : "The reply is on record"}</h2><p>${J.sentOn ? `Filed on ${esc(N.fmtDate(J.sentOn, "long"))}${J.ack ? `, acknowledgement ${esc(J.ack)}` : ""}.` : ""}${J.ack || !J.sentOn ? "" : " No acknowledgement number is entered."}</p></div>${N.stamp(J.state, fresh)}</div>
          ${J.sentOn ? `<dl class="done-f"><div><dt>What</dt><dd>${esc(isForm(k) ? k.replyForm : "Reply to the notice")}${enc ? `, with ${plural(enc, "paper")}` : ""}</dd></div>${J.ref ? `<div><dt>Notice</dt><dd>${esc(J.ref)}</dd></div>` : ""}<div><dt>Client</dt><dd>${esc(J.clientName)}</dd></div></dl>` : ""}
          ${closed ? "" : ackForm(true)}
          <label class="field"><span>How did it end? <em>optional</em></span><input data-j="outcome" value="${esc(J.outcome || "")}" placeholder="e.g. Dropped by order of 12 March" maxlength="300" autocomplete="off"></label>
          <div class="wk-acts">${closed ? "" : btn("close-job", "Close this notice", "btn-quiet")}${btn("order", "An order came", "btn-quiet")}${btn("folder", "Open the folder", "btn-quiet")}${link("reopen", "Reopen")}</div></section>
        ${closed ? "" : `<p class="note">Close it when nothing more is expected. If an order comes, record it and Notified adds the dates for appeal and payment.</p>`}`;
    }
    const left = J.checks.filter((c) => !c.ok).length, packed = done.pack || (J.log || []).some((l) => /^Reply pack made/.test(l.text)), n = (i, ok) => `<span class="wk-mark${ok ? " is-ok" : " is-no-"}" aria-hidden="true">${ok ? ICON.ok : i}</span>`;
    return `${head("Send the reply", "Notified doesn't file for you. It gets the files ready and keeps the record.")}
      ${left ? `<div class="wk-box"><span>${left === 1 ? "One check is" : `${left} checks are`} still open.</span>${btn("step", "See the checks", "btn-quiet btn-small", `data-k="check"`)}</div>` : ""}
      <ul class="pap"><li class="ck">${n(1, packed)}<div><span class="t">Put the files in one folder</span><div class="s">The letter${enc ? ` and ${plural(enc, "paper")}, numbered in order` : ". No papers are marked to go with it"}</div></div><div class="r">${packed ? `${link("pack", "Make it again")}${btn("folder", "Open the folder")}` : btn("pack", "Make the folder")}</div></li>
        <li class="ck">${n(2, done.portal)}<div><span class="t">File it on the portal</span><div class="s">${isForm(k) ? `What to file: ${esc(k.replyForm)}. Attach the files to it` : "Attach the files to your reply"}${J.ref ? `. Notice ${esc(J.ref)}` : ""}</div></div><div class="r">${k.portal ? btn("portal", "Open the portal") : ""}</div></li>
        <li class="ck is-top">${n(3, false)}<div><span class="t">Note when it was filed</span>${ackForm(false)}</div></li></ul>
      <p class="wk-under">Not ready in time? ${link("time", "Ask for more time")}. Was more time granted? ${link("due", "Set the new date")}</p>`;
  }
  const ackForm = (late) => `<form class="ack" data-form="ack"><label class="field"><span>Filed on</span><input type="date" id="wkSent" max="${N.today}" value="${esc(J.drafts.on || J.sentOn || N.today)}"></label><label class="field"><span>Acknowledgement number <em>optional</em></span><input id="wkAck" value="${esc(J.drafts.ack ?? (J.ack || ""))}" placeholder="From the portal" maxlength="80" autocomplete="off" spellcheck="false"></label>${late ? `<button class="btn btn-quiet">Save</button>` : ""}<p class="form-error" id="wkAckErr" role="alert" hidden></p></form>`;
  async function markReplied(sure = false) {
    const on = $("#wkSent"), err = $("#wkAckErr"), bad = (t) => { err.textContent = t; err.hidden = false; on.focus(); };
    fixYear(on);
    if (!on.value || oddDate(on)) return bad("Enter the date it was filed.");
    if (on.value > N.today) return bad("That date is in the future.");
    const first = J.state === "open", what = { ack: $("#wkAck").value.trim(), sentOn: on.value };
    const left = first && sure !== true ? J.checks.filter((c) => !c.ok) : [];
    if (left.length) {
      const dlg = ask("wkSure", `<h2 id="wkSureHead">${left.length === 1 ? "One check is still open" : `${left.length} checks are still open`}</h2><p>You can mark it replied all the same.</p><ul class="wk-left">${left.map((c) => `<li>${esc(wrongIn(c))}</li>`).join("")}</ul>
        <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-act="see">See the checks</button><button type="button" class="btn" data-act="yes">Mark replied</button></div>`, { click: { see: () => { dlg.close(); goStep("check"); }, yes: () => { dlg.close(); markReplied(true); } } });
      return;
    }
    fresh = first;
    const res = await act(() => N.call("job_state", J.id, "replied", what), first ? `Reply recorded for ${J.clientName}.` : "Saved.");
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
    const asked = J.timeAsked?.until || "";
    const dlg = ask("wkDue", `<form novalidate><h2 id="wkDueHead">Change the reply date</h2><p>${J.due ? `It is ${esc(N.fmtDate(J.due))} now.` : "There is none yet."}${asked ? ` You asked for time until ${esc(N.fmtDate(asked))}.` : ""}</p>
      <fieldset class="folder-how"><label><input type="radio" name="wkWhy" value="More time was granted" checked><span><b>More time was granted</b><small>The old date stays on the record.</small></span></label><label><input type="radio" name="wkWhy" value="The date was entered wrongly"><span><b>The date was entered wrongly</b><small>Check it against the notice.</small></span></label></fieldset>
      <label class="field"><span>New reply date</span><input type="date" id="wkDueOn" value="${esc(asked)}"></label><p class="form-error" id="wkDueErr" role="alert" hidden></p>
      <div class="sheet-actions">${J.due ? `<button type="button" class="linkish wk-ask-time" data-act="time">Ask for more time</button>` : ""}<button type="button" class="btn btn-quiet" data-act="no">Cancel</button><button class="btn">Save new date</button></div></form>`, {
      click: { time: () => { dlg.close(); askTime(); } },
      submit: async () => {
        const el = $("#wkDueOn"), err = $("#wkDueErr"), bad = (t) => { err.textContent = t; err.hidden = false; el.focus(); };
        fixYear(el);
        if (!el.value || oddDate(el)) return bad("Enter the full date.");
        const why = $("input[name=wkWhy]:checked", dlg).value;
        if (el.value === J.due) return bad("This is the date it has now.");
        err.hidden = true;
        await act(async () => { const r = await N.call("set_job_due", J.id, el.value, why); dlg.close(); return r; }, `Reply by ${N.fmtDate(el.value)} now, in the Calendar too.`, { refused: (e) => bad(`Not saved. ${e.message}`) });
      } });
    $("#wkDueOn").focus();
  }
  /** A letter of its own, beside the step it was asked from. */
  const askTime = () => { leaf = "write"; return goStep(step, { sub: "time" }); };
  function hearingSheet() {
    const say = (t) => { const err = $("#wkHearErr"); err.textContent = t; err.hidden = !t; };
    const save = (on, time, said) => { say(""); return act(async () => { const r = await N.call("set_hearing", J.id, on, time); dlg.close(); return r; }, said, { refused: (e) => say(`Not saved. ${e.message}`) }); };
    const h = J.hearing, dlg = ask("wkHear", `<form novalidate><h2 id="wkHearHead">${h ? "Change the hearing" : "Add a hearing"}</h2><p>It goes in the Calendar too.</p>
      <div class="row2"><label class="field"><span>Date</span><input type="date" id="wkHearDay" value="${esc(h?.on || "")}"></label><label class="field"><span>Time <em>optional</em></span><input id="wkHearTime" value="${esc(h?.time || "")}" placeholder="e.g. 11:30 AM" maxlength="40" autocomplete="off"></label></div><p class="form-error" id="wkHearErr" role="alert" hidden></p>
      <div class="sheet-actions">${h ? `<button type="button" class="linkish wk-ask-time" data-act="off">Take it off</button>` : ""}<button type="button" class="btn btn-quiet" data-act="no">Cancel</button><button class="btn">Save</button></div></form>`, {
      click: { off: () => save("", "", "The hearing is off the Calendar.") },
      submit: () => {
        const el = $("#wkHearDay"), time = $("#wkHearTime").value.trim();
        fixYear(el);
        if (!el.value || oddDate(el)) { say("Enter the full date."); return el.focus(); }
        return save(el.value, time, `Hearing on ${N.fmtDate(el.value)}, in the Calendar too.`);
      } });
    $("#wkHearDay").focus();
  }

  /* ================ clicks and typing ================ */
  const paperOf = (b) => J.papers.find((p) => String(p.id) === (b.dataset.id || b.closest("[data-paper]")?.dataset.paper));
  const ACTS = {
    list: () => N.go("work"),
    retry: () => show(opts),
    add: () => startForm(),
    tab: (b) => { tab = b.dataset.k; paintList(); $(`#wkTabs [data-k="${tab}"]`)?.focus({ preventScroll: true }); },
    "show-all": () => { find = turn = ""; return by ? pickPerson("") : paintList(); },
    form: async () => { await loadClients().catch(() => {}); mode = "form"; paintForm(); home(); },
    "drop-draft": () => { const was = D; D = null; N.go("work"); if (was && (was.token || was.f.ref || was.f.asked || was.f.replyBy)) N.toast("The notice was not added.", { undo: () => { D = was; if (N.view === "work") { mode = "form"; paintForm(); } else N.go("work"); } }); },
    pick,
    "in-words": () => { D.words = true; paintForm(); $("#wkF_asked").focus(); },
    amt: (b) => { D.f.amounts.claimed = Number(b.dataset.v); D.hand.add("claimed"); paintForm(); },
    "fp-add": () => addPoint(""),
    "pick-point": () => { const t = picked(); if (t) { getSelection().removeAllRanges(); addPoint(t); } },
    "fp-del": (b) => {
      const i = Number(b.dataset.i), d = D, gone = d.f.points[i];
      d.f.points = d.f.points.filter((p) => p !== gone); d.hand.add("points"); paintForm();
      ($$("[data-act=fp-del]", root())[Math.min(i, d.f.points.length - 1)] || $("[data-act=fp-add]", root())).focus();
      if (gone.ask.trim()) N.toast("Point removed.", { undo: () => { if (D !== d) return; d.f.points = d.f.points.toSpliced(i, 0, gone); if (mode === "form") paintForm(); } });
    },
    "fh-add": () => { D.f.hearing = { on: "", time: "" }; D.hand.add("hearing"); paintForm(); $("#wkHearOn").focus(); },
    "fh-del": () => { const d = D, was = d.f.hearing; d.f.hearing = null; d.hand.add("hearing"); paintForm(); $("[data-act=fh-add]", root()).focus(); if (was.on) N.toast("No hearing.", { undo: () => { if (D !== d) return; d.f.hearing = was; if (mode === "form") paintForm(); } }); },
    "scan-back": () => scanPage(D.scan.n - 1), "scan-next": () => scanPage(D.scan.n + 1),
    "scan-size": () => { D.scan.wide = !D.scan.wide; paintScan(); $("[data-act=scan-size]", root()).focus(); },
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
    replied: () => markReplied(),
    "back-papers": () => goStep(step),
    request: () => { leaf = "write"; return goStep("papers", { sub: "request" }); },
    time: askTime,
    hearing: hearingSheet,
    "time-back": () => act(() => N.call("time_asked", J.id, ""), "The note that you asked for more time is removed."),
    leaf: (b) => { setLeaf(b.dataset.k); if (b.dataset.k === "letter") lookAt(true); },
    fold: () => setFold(!foldOpen),
    pt: (b) => toPoint(b.dataset.v),
    "pt-prev": () => pointBy(-1), "pt-next": () => pointBy(1),
    "told-no": (b) => { tell(b.dataset.k, false); if (!onLetter()) repaintStep(); },
    "told-yes": async (b) => {
      const kind = b.dataset.k, until = L.time?.fields.find((f) => f.key === "more_time")?.value;
      const res = await act(() => (kind === "request" ? N.call("papers_asked", J.id) : N.call("time_asked", J.id, until)), kind === "request" ? "Noted. The papers say when you asked for them." : `Noted: time asked until ${N.fmtDate(until)}.`);
      if (res && J) { tell(kind, false); await goStep(step); }
    },
    fix: (b) => fix(b.dataset.k),
    fine: () => { fineOpen = !fineOpen; repaintStep(); $("[data-act=fine]", root()).focus(); },
    "read-done": async () => { edit({ checks: { read: true } }); await goStep("check"); },
    "rev-write": () => { leaf = "write"; return goStep("reply"); },
    "rev-open": async () => { reading = true; if (step === "check") repaintStep(); else await goStep("check"); $("#wkRevTo")?.focus(); },
    "rev-shut": () => { reading = false; repaintStep(); $("[data-act=rev-open]", root())?.focus(); },
    "rev-ok": async () => { if (await review("ok", { by: J.review.to, note: $("#wkRevSay").value.trim() }, "Noted: it can go.")) await goStep("check"); },
    "rev-back": () => { const t = $("#wkRevSay"); return t.value.trim() ? review("back", { by: J.review.to, note: t.value.trim() }, "Sent back. The remarks stand on top of the reply.") : revErr("Say what has to be changed.", t); },
    "rev-cancel": () => review("cancel", {}, "Taken back."),
    "rev-seen": () => review("seen", {}, "The remarks are dealt with."),
    "next-notice": async () => {
      const id = J.id, r = await N.call("work", "open"), w = await people(r.jobs), to = r.jobs.find((j) => j.id !== id && turnOf(j).who === "office" && isMine(j, w.name));
      if (to) return N.go("work", { id: to.id });
      tab = "open"; N.go("work"); N.toast(r.jobs.length ? "No other notice is waiting for you." : "No other notice is open.");
    },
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
    files: async () => { const r = await act(async () => { const x = await N.call("paper_pick", J.id, null); return x.cancelled ? {} : x; }, ""); if (r?.job) { N.toast(r.added?.length > 1 ? `${r.added.length} files are copied to this notice's papers.` : "The file is copied to this notice's papers.", { undo: r.undo }); sortPapers(r.job.id, r.added || []); } },
    "pap-file": async (b) => { const p = paperOf(b), r = await act(async () => { const x = await N.call("paper_pick", J.id, p.id); return x.cancelled ? {} : x; }, ""); if (r?.job) N.toast(`${p.name} is in.`, { undo: r.undo }); },
    "pap-na": (b) => { const p = paperOf(b); act(() => N.call("set_paper", p.id, { state: "na" }), `${p.name} is not needed.`); },
    "pap-in": (b) => { const p = paperOf(b); act(() => N.call("set_paper", p.id, { state: "in" }), `${p.name} is received.`); },
    "pap-want": (b) => act(() => N.call("set_paper", paperOf(b).id, { state: paperOf(b).file ? "in" : "want" }), ""),
    "pap-edit": (b) => { editing = paperOf(b).id; repaintStep(); $("#wkPapName").focus(); $("#wkPapName").select(); },
    "pap-cancel": () => closeEdit(),
    "pap-del": (b) => { const p = paperOf(b); return act(async () => { const r = await N.call("delete_paper", p.id); editing = null; return r; }, p.file ? `${p.file} is moved to the Removed folder.` : `${p.name} is off the list.`); },
    "x-add": (b) => { const f = figs(), id = newId(), p = b.dataset.p; edit({ figures: { ...f, explained: [...f.explained, { id, label: "", amount: null, ...(p && { point: p }) }] } }); repaintStep(); $(`[data-x="${id}"] [data-xp=label]`, root()).focus(); },
    "x-del": async (b) => {
      const id = b.closest("[data-x]").dataset.x, f = figs(), x = f.explained.find((e) => e.id === id), job = J.id;
      edit({ figures: { ...f, explained: f.explained.filter((e) => e.id !== id) } }); repaintStep(); ($(`[data-act=x-add][data-p="${x.point}"]`, root()) || $("[data-act=x-add]:not([data-p])", root())).focus(); flush();
      if (x.label || x.amount) N.toast("Line removed.", { undo: async () => {
        const back = (g) => ({ figures: { ...g, explained: [...g.explained, x] } });
        if (J?.id !== job) { await saving; await N.call("save_job", job, back((await N.call("job", job)).job.figures)); return; }
        edit(back(figs())); await flush(); paintJob();
      } });
    },
    "lf-auto": async (b) => { editLetter(kindNow(), { fields: { [b.closest("[data-lk]").dataset.lk]: null } }); b.blur(); await flush(); },
    "b-auto": (b) => setBlocks([b.closest("[data-b]").dataset.b], () => null, "The app's own words are back."),
    "b-keep": (b) => { const id = b.closest("[data-b]").dataset.b; setBlocks([id], () => L[kindNow()].blocks.find((x) => x.id === id).text, ""); },
    "b-back": () => setBlocks(L[kindNow()].blocks.filter((b) => b.removed).map((b) => b.id), () => null, ""),
    address: () => (kindNow() === "request" ? (N.go("settings"), $("#firmAddress").focus()) : N.go("clients", { id: J.clientId, edit: true })),
    "save-docx": () => saveFile("docx"), "save-pdf": () => saveFile("pdf"),
    "copy-mail": async () => { const kind = kindNow(); if (noDay()) return; await flush(); if (!J || unsaved("Not copied.")) return; try { const r = await N.call("request_text", J.id, kind), ok = await copyText(`${r.subject}\n\n${r.text}`); N.toast(ok ? "Copied. Paste it into an email or a message." : "The text couldn't be copied.", { bad: !ok }); if (ok && kindNow() === kind) tell(kind); } catch (e) { fail("Not copied.", e); } },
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
    if (mf && getSelection().isCollapsed) return toField(mf.dataset.m);
    const h = mode === "form" && e.target.closest(".hl[data-h]");
    if (h && getSelection().isCollapsed) { const k = h.dataset.h.split(" ")[0]; return ($(`[data-f="${k}"]`, root()) || $(`[data-k="${k}"] :is(textarea, input)`, root()))?.focus(); }
    const b = e.target.closest("[data-act]"), run = b && b.tagName === "BUTTON" && ACTS[b.dataset.act];
    if (!run || busy) return;
    if (b.closest(".hint, label")) e.preventDefault();
    busy = true;
    try { await run(b); } catch (x) { fail("That didn't work.", x); } finally { busy = false; }
  }
  /** Where a value in the letter is entered: a field, or the answer to a point. */
  const hasField = (key) => (kindNow() === "reply" && J.points.some((p) => key === `answer:${p.id}`)) || !!$(`[data-lf="${CSS.escape(key)}"]`, root());
  function toField(key) {
    const p = kindNow() === "reply" && J.points.find((x) => key === `answer:${x.id}`);
    if (p) { if (reads) { reads = false; paintStep(); paintFoot(); } setLeaf("write"); return toPoint(p.id); }
    if (key === "answer:") return goStep("read");
    const el = $(`[data-lf="${CSS.escape(key)}"]`, root());
    if (!el) return;
    setLeaf("write"); setFold(true);
    el.focus({ preventScroll: true }); el.select?.(); el.scrollIntoView({ block: "nearest" });
  }
  const grow = (el) => (el ? [el] : $$("textarea:is([data-pt], [data-fp])", root())).forEach((t) => { const box = t.closest(".dr-f, .rd-r, .scroll"), top = box?.scrollTop; t.style.height = "auto"; if (t.scrollHeight) t.style.height = `${t.scrollHeight + 2}px`; if (box) box.scrollTop = top; });

  const DRAFTS = { wkAck: "ack", wkSent: "on", wkRevTo: "to", wkRevNote: "note", wkRevSay: "say" };
  function onInput(e) {
    const t = e.target, d = t.dataset;
    if (t.closest("[data-text]")) return blockTyped(t.closest("[data-text]"));
    if (t.id === "wkFind") { find = t.value; return sift(); }
    if (mode === "form") {
      const k = d.f;
      if (d.fp) { D.f.points[Number(d.fp)].ask = t.value; D.hand.add("points"); formErr(""); return grow(t); }
      if (d.fh) { D.f.hearing = { ...D.f.hearing, [d.fh]: d.fh === "on" && oddDate(t) ? "" : t.value }; D.hand.add("hearing"); return formErr(""); }
      if (t.id === "wkNewName") D.newName = t.value; else if (t.id === "wkNewType") D.newType = t.value;
      if (!k || t.type === "checkbox" || t.tagName === "SELECT") return;
      D.hand.add(k); formErr("");
      if ("money" in d) { const n = readMoney(t); if (n !== undefined) D.f.amounts[k] = n; }
      else if (t.type === "date") { if (!oddDate(t)) D.f[k] = t.value; }
      else D.f[k] = t.value;
      $(".wk-hint", t.closest(".field"))?.remove();
      t.closest(".field").insertAdjacentHTML("beforeend", hint(k));
      if (k === "claimed") $$("#wkAmts button").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.v) === D.f.amounts.claimed)));
      return;
    }
    if (mode !== "job" || !J) return;
    if (t.id === "wkNotes") edit({ notes: t.value });
    else if (t.id in DRAFTS) draft(DRAFTS[t.id], t.value);
    else if (d.j) {
      const wrong = d.j === "title" && !t.value.trim() ? "Give the notice a title." : d.j === "dated" && !oddDate(t) && t.value > N.today ? "That date is in the future." : "";
      if (wrong || t.getAttribute("aria-invalid") === "true") flag(t, wrong);
      if (!wrong && (t.type !== "date" || !oddDate(t))) edit({ [d.j]: t.value });
    }
    else if (d.pt) { const id = t.closest("[data-p]").dataset.p; edit({ points: J.points.map((p) => (p.id === id ? { ...p, [d.pt]: t.value } : p)) }); grow(t); if (d.pt === "answer") { paintWritten(); follow(J.points.find((p) => p.id === id)); } }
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
    if (t.id === "wkBy") return pickPerson(t.value);
    if (t.id === "wkTurn") { turn = t.value; paintList(); return; }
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
      if (b && b.text === "") { const job = J.id, old = { [b.id]: textWas || null }; flush().then(() => N.toast("Paragraph left out.", { undo: () => putBack(job, kind, old) })); }
      else if (has()) flush();
      if (blockAt) setTimeout(() => repaint("work-letter", () => mode === "job" && paintLetter()));
    } else if (has()) flush();
  }
  let textWas = null;   // the user's own words in the paragraph, before they changed them
  function onFocusIn(e) {
    const t = e.target, k = t.closest?.("[data-k].field")?.dataset.k;
    if (mode === "form") light(k, true);
    else if ("text" in (t.dataset || {})) textWas = L[kindNow()]?.blocks.find((x) => x.id === t.closest("[data-b]").dataset.b)?.text;
    else if (t.dataset?.lf) pulse(t.dataset.lf);
    else if (t.dataset?.pt === "answer") { lookAt(true); pulse(`answer:${t.closest("[data-p]").dataset.p}`); }
  }
  async function onSubmit(e) {
    e.preventDefault();
    const f = e.target;
    if (f.id === "wkForm") return setUp();
    if (busy) return;
    busy = true;
    const free = N.hold($("button:not([type=button])", f) || $("#wkFoot .btn:not(.btn-quiet)"));  // the date and number of a reply are saved by the button at the foot
    try { await sendForm(f); } finally { busy = false; free(); }
  }
  async function sendForm(f) {
    if (f.dataset.form === "ack") return markReplied();
    if (f.dataset.form === "review") { const to = $("#wkRevTo"), who = to.value.trim(); return who ? review("ask", { to: who, note: $("#wkRevNote").value.trim() }, `Given to ${who} to read.`) : revErr("Say who should read it.", to); }
    if (f.id === "wkPaper") {
      const name = $("#wkPaperName").value.trim(), source = $("#wkPaperFrom").value;
      if (!name) return $("#wkPaperName").focus();
      if (await act(() => N.call("add_paper", J.id, { name, source }), "")) { const el = $("#wkPaperName"); if (el) { el.value = ""; el.focus(); $("#wkPaperFrom").value = source; } }
    } else if (f.dataset.form === "paper") {
      const id = Number(f.closest("[data-paper]").dataset.paper), name = $("#wkPapName").value.trim(), source = $("select", f).value;
      if (!name) return $("#wkPapName").focus();
      if (await act(async () => { const r = await N.call("set_paper", id, { name, source }); editing = null; return r; }, "")) $(`[data-paper="${id}"] .t`, root())?.focus();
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
    else if (mode === "job" && reading) ACTS["rev-shut"]();
    else if (mode === "job" && sub) goStep(step);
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
    const job = onJob();
    if (on) el.innerHTML = job ? `<div class="half is-lit"><b>${needsPdf() ? "The PDF of this notice" : "Papers for this notice"}</b><span>${esc(J.title)}, ${esc(J.clientName)}</span></div><div class="half is-new"><b>A new notice</b><span>It is set up by itself</span></div>` : `<div><b>Drop the notice here</b><span>It is read on this PC and goes nowhere else.</span></div>`;
    el.classList.toggle("is-on", on);
    if (on) el.classList.toggle("is-two", !!job);
    el.classList.toggle("is-low", !!(on && job && step === "papers" && !sub));
  }
  /** Is the pointer on "A new notice"? It lights up; anywhere else counts as papers. */
  function onNew(e) {
    const el = $("#wkVeil.is-two .is-new"), r = el?.getBoundingClientRect(), hit = !!r && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    if (el) { el.classList.toggle("is-lit", hit); el.previousElementSibling.classList.toggle("is-lit", !hit); }
    return hit;
  }
  function bindDrop() {
    const over = (e) => $$(".ck.is-over").forEach((x) => x.classList.toggle("is-over", x === e)) || e?.classList.add("is-over");
    window.addEventListener("dragenter", (e) => { if (hasFiles(e)) { e.preventDefault(); if (canDrop()) { depth++; if (depth === 1) veil(true); } } });
    window.addEventListener("dragleave", (e) => { if (hasFiles(e) && depth && --depth <= 0) { depth = 0; veil(false); over(null); } });
    window.addEventListener("dragover", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = canDrop() ? "copy" : "none";
      if (onJob()) over(onNew(e) ? null : e.target.closest?.("[data-paper]") || null);
    });
    window.addEventListener("drop", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      const fresh_ = !!onJob() && onNew(e);
      depth = 0; veil(false); over(null);
      const files = [...e.dataTransfer.files], line = e.target.closest?.("[data-paper]")?.dataset.paper;
      if (!files.length || !canDrop()) return;
      onJob() && !fresh_ ? addFiles(files, line ? Number(line) : null, true) : dropNotice(files);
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
    el.addEventListener("mousedown", (e) => { if (e.target.closest(".mf[data-m]") && hasField(e.target.closest(".mf").dataset.m)) e.preventDefault(); });
    /* one point up or down, also when nothing has the focus */
    document.addEventListener("keydown", (e) => {
      if (!e.altKey || e.ctrlKey || e.metaKey || !/^Arrow(Up|Down)$/.test(e.key) || N.view !== "work" || mode !== "job" || !J || !onLetter() || kindNow() !== "reply" || J.points.length < 2 || $("dialog[open]") || drawerOpen() || e.target.matches?.("select, input[type=date]")) return;
      e.preventDefault();
      setLeaf("write"); pointBy(e.key === "ArrowUp" ? -1 : 1);
    });
    document.addEventListener("selectionchange", debounce(offerPoint, 60));
    el.addEventListener("mousedown", (e) => { if (e.target.closest("#wkPick")) e.preventDefault(); });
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

  return { init, show: (o) => (o?.quiet ? null : show(o)), refresh, flush, row, nextOf: (j) => { const t = turnOf(j), who = whoHas(t); return t.who && t.who !== "office" ? `${who}: ${turnText(t)}` : turnText(t); }, tray, goBtn, open: (id) => N.go("work", { id }) };
})();
