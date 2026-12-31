/* Calendar: client filings and the due dates set on updates, as a month or as a list. The filing panel comes from clients.js. */
"use strict";

window.Calendar = (() => {
  const F = window.Filings, STEP = 3, FOLD = 8;
  const WIDE = 900;  // room for the panel beside the month; under this it slides over
  let view = "month", month = null, clientId = null, area = "", sel = null;  // sel: {date, group?} what the panel shows
  let data = null, updates = { rows: [], suggested: [] }, clients = [], no = 0, loading = null, ahead = STEP, showDone = false, earlier = false;
  let picks = new Set(), folds = new Map(), lastPick = "", shift = false, slow = 0, offers = [], dismissed = new Set();
  const root = () => $("#view-calendar");
  const fail = (what, e) => N.toast(`${what} ${e.message}`, { bad: true });
  const docked = () => root().clientWidth >= WIDE && view === "month";
  const monthStart = (s) => { const d = parseISO(s); return new Date(d.getFullYear(), d.getMonth(), 1); };
  const plusMonths = (d, n) => new Date(d.getFullYear(), d.getMonth() + n, 1);
  const weeks = () => { const [a, b] = range(); return Math.round((b - a + 86400000) / 604800000); };
  /** How many entries a day has room for: the grid is as high as the window allows. */
  const chips = () => Math.max(3, Math.floor((Math.max(92, (window.innerHeight - 246) / weeks()) - 32) / 25));
  const plusDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  const range = () => {
    if (view === "list") { const t = parseISO(N.today); return [t, plusDays(plusMonths(t, ahead + 1), -1)]; }
    const first = plusDays(month, -((month.getDay() + 6) % 7)), days = Math.ceil(((month.getDay() + 6) % 7 + new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()) / 7) * 7;
    return [first, plusDays(first, days - 1)];
  };

  /* ---------------- which dates ---------------- */
  async function show(o) {
    if (!month) month = monthStart(N.today);
    if (!data) shell();
    if (o) {
      if (o.list) view = "list";
      else if (o.date || o.key) view = "month";
      if (o.group) area = "";
      clientId = o.group ? null : o.clientId !== undefined && !o.key ? o.clientId : o.key ? null : clientId;
      if (o.date) { month = monthStart(o.date); sel = o.group ? { date: o.date, id: o.group } : { date: o.date, key: o.key, clientId: o.clientId }; }
      else if (o.key) {
        const f = await findFiling(o);
        if (f) { month = monthStart(f.due); sel = { date: f.due, key: o.key, clientId: f.clientId }; }
      }
    }
    picks.clear();
    await load(!!o?.key || !!o?.date);
    lookForOffers();
  }
  /** Before the first answer: the heading and the bar at once, ruled lines only if it takes long enough to notice. */
  function shell() {
    root().innerHTML = `${headHtml("", true)}${barHtml()}<div class="scroll" id="calWait" aria-busy="true"></div>`;
    clearTimeout(slow);
    slow = setTimeout(() => { const el = $("#calWait"); if (el) el.innerHTML = N.ghost(8); }, 150);
  }
  async function findFiling(o) {
    try {
      if (o.clientId != null) return (await N.call("client", o.clientId)).filings.find((f) => f.key === o.key);
      const t = parseISO(N.today), r = await N.call("filings", iso(plusMonths(t, -6)), iso(plusMonths(t, 13)));
      return [...r.filings, ...r.overdue].find((f) => f.key === o.key);
    } catch { return null; }
  }
  async function load(openSel = false) {
    const me = ++no, [from, to] = range();
    try {
      const [res, dl, cl] = await Promise.all([N.call("filings", iso(from), iso(to), clientId, area || null, true, earlier), S.api.deadlines(), N.call("client_names"), F.options(), Whose.load()]);
      if (me !== no) return;
      if (clientId == null && Whose.name) for (const n of ["filings", "overdue", "check"]) res[n] = (res[n] || []).filter((f) => Whose.is(f.owner));  // one person's work; updates stay everyone's
      data = res; updates = dl; clients = cl.clients;
      if (clientId != null && !clients.some((c) => c.id === clientId)) clientId = null;
      [...dl.rows, ...dl.suggested].forEach((r) => { const had = S.other.get(r.uid); S.other.set(r.uid, had ? Object.assign(had, r) : r); });
    } catch (e) {
      if (me !== no) return;
      clearTimeout(slow);
      root().innerHTML = `<header class="head"><div><h1>Calendar</h1></div></header><div class="cl-empty"><h2>The calendar couldn't be read</h2><p>${esc(e.message)}</p><button class="btn" data-act="retry">Try again</button></div>`;
      return;
    }
    paint();
    if (openSel && sel) reveal();
  }

  const groupId = (f) => `${f.ruleId}|${f.period}|${f.due}|${F.asks(f)}`;
  /** Filings that are the same work for several clients read as one entry; dates set on updates stand beside them. */
  function entries() {
    const by = new Map();
    for (const f of data.filings) {
      const k = f.manual || !f.ruleId ? F.idOf(f) : groupId(f);
      if (!by.has(k)) by.set(k, { id: k, date: f.due, filings: [] });
      by.get(k).filings.push(f);
    }
    const list = [...by.values()];
    if (clientId == null && !area) {
      updates.rows.forEach((r) => list.push({ id: `u:${r.uid}`, date: r.due, update: r }));
      updates.suggested.forEach((r) => list.push({ id: `u:${r.uid}`, date: r.suggestedDue, update: r, tip: true }));
    }
    const rank = (e) => (e.update ? 2 : closed(e) ? 3 : F.asks(e.filings[0]) ? 1 : 0);
    return list.sort((a, b) => a.date.localeCompare(b.date) || rank(a) - rank(b) || (a.filings && b.filings ? F.areaAt(a.filings[0]) - F.areaAt(b.filings[0]) : 0));
  }
  const closed = (e) => !e.update && e.filings.every(F.isClosed);
  const nameOf = (e) => (e.update ? e.update.title : e.filings[0].name);
  /** A day has room for a word or two, so the form is used where it is short and says what it is; the name is in the title.
      Where the form depends on the notice or the year, no form is named. */
  const shortOf = (e) => {
    if (e.update) return e.update.title;
    const { form, name } = e.filings[0], head = (form || "").split(/ \/ |,| and | \(/)[0];
    if (/ or /.test((form || "").slice(head.length))) return name.replace(/^Reply to the (.+) notice$/, "$1 reply").replace(/^./, (x) => x.toUpperCase());
    return head && head.length < 19 && !/^(Regulation|Integrated|Reconciliation|ECR|Online|Challan)/.test(head) ? head.replace("TDS/TCS", "TDS") : name;
  };
  const groupOf = (list, s) => list.find((e) => (s.id ? e.id === s.id : e.date === s.date && e.filings?.some((f) => f.key === s.key && (s.clientId == null || String(f.clientId) === String(s.clientId)))));

  /* ---------------- the page ---------------- */
  function paint() {
    const list = entries(), overdue = data.overdue || [], late = overdue.length;
    const none = !clients.length && !list.length;
    F.keepPlace(root(), () => {
      root().innerHTML = `${headHtml(late ? `<b class="is-bad">${plural(late, "filing")} overdue.</b> ` : "")}
      ${offers.filter((o) => !dismissed.has(o.uid)).slice(0, 1).map(offerHtml).join("")}
      ${barHtml()}
      ${none && !docked() ? emptyHtml() : ""}
      <div class="scroll" data-keep="${view}">${none && view === "list" ? "" : view === "month" ? monthHtml(list) : listHtml(list)}</div>${view === "list" ? bulkHtml() : ""}`;
    });
    if (view === "list") $$("[data-part]", root()).forEach((b) => (b.indeterminate = true));
    if (view === "month") {
      fit();
      const g = sel && groupOf(list, sel);
      if (docked()) { sidePane(list, g); }
      else if (F.isOpen() && F.current()) F.refresh(data.filings.concat(overdue));
      else if (F.isOpen() && sel) reveal(false);
    } else F.refresh(data.filings.concat(overdue));
  }
  const headHtml = (said, wait = false) => `<header class="head"><div><h1 tabindex="-1" data-home>Calendar</h1><p class="head-sub">${Whose.name && clientId == null ? `<b>${esc(Whose.name)}'s work.</b> ${Whose.allBtn()} ` : ""}${said}Dates are a guide; confirm on the official site.</p></div>
        <div class="head-tools">${clients.length || wait ? `<button class="btn btn-quiet" data-act="manual">Add a date</button><button class="btn" data-act="event">Record an event</button>` : ""}</div></header>`;
  const barHtml = () => `<div class="filters cal-bar">${view === "month" ? `<div class="cal-nav"><button class="icon-btn" data-act="prev" aria-label="Previous month" title="Previous month (Page Up)"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m12 5-5 5 5 5"/></svg></button><h2 aria-live="polite"><span class="cal-long">${MONTHS_LONG[month.getMonth()]}</span><span class="cal-brief">${MONTHS[month.getMonth()]}</span> ${month.getFullYear()}</h2><button class="icon-btn" data-act="next" aria-label="Next month" title="Next month (Page Down)"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m8 5 5 5-5 5"/></svg></button>${iso(month) === iso(monthStart(N.today)) ? "" : `<button class="linkish" data-act="today">Today</button>`}</div>` : `<h2 class="cal-h">What is due</h2>`}
        ${Whose.html("whoseCal")}<select id="calClient" aria-label="Client"><option value="">All clients</option>${clients.filter((c) => Whose.is(c.owner) || c.id === clientId).map((c) => `<option value="${esc(c.id)}" ${c.id === clientId ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
        <select id="calArea" aria-label="Area"><option value="">All areas</option>${S.boot.areas.map((a) => `<option value="${esc(a)}" ${a === area ? "selected" : ""}>${esc(a)}</option>`).join("")}</select>
        <div class="seg" role="radiogroup" aria-label="Show as"><button role="radio" data-act="view" data-v="month" aria-checked="${view === "month"}">Month</button><button role="radio" data-act="view" data-v="list" aria-checked="${view === "list"}">List</button></div></div>`;
  const emptyHtml = () => `<div class="cal-none"><h2>Your clients' due dates will be here</h2><p>Add a client and Notified works out what they must file, and by when.</p><div class="cl-acts"><button class="btn" data-act="add">Add a client</button><button class="btn btn-quiet" data-act="import">Import from Excel</button></div></div>`;
  const KEY = `<span class="cal-key" aria-label="What the entries look like"><span class="ev late">Overdue</span><span class="ev">Due</span><span class="ev maybe"><em>?</em>Check</span><span class="ev done"><svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m4.500 10.500 3.500 3.500 7-8"/></svg>Done</span></span>`;
  function monthHtml(list) {
    const [from, to] = range(), by = new Map(), count = Math.round((to - from) / 86400000) + 1;
    list.forEach((e) => { if (!by.has(e.date)) by.set(e.date, []); by.get(e.date).push(e); });
    const late = (data.overdue || []).filter((f) => f.due < iso(from)).length;
    const mine = data.filings.filter((f) => f.due.slice(0, 7) === iso(month).slice(0, 7) && !F.asks(f)), done = mine.filter(F.isClosed).length;
    const CHIPS = chips(), prog = !clients.length ? "" : `<div class="prog">${mine.length ? `<span>${done === mine.length ? `All ${done} done this month` : `${done} of ${mine.length} done this month`}</span><i aria-hidden="true"><b style="width:${(done / mine.length) * 100}%"></b></i>` : `<span>Nothing confirmed is due this month</span>`}${KEY}</div>`;
    tall = CHIPS;
    return `<div class="cal${docked() ? " is-wide" : ""}"><div>${late ? `<p class="cal-late"><b>${plural(late, "older filing")} still open.</b> <button class="linkish" data-act="view" data-v="list">Show them in the list</button></p>` : ""}${prog}
      <div class="month" role="group" aria-label="${MONTHS_LONG[month.getMonth()]} ${month.getFullYear()}">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => `<span aria-hidden="true">${d}</span>`).join("")}${Array.from({ length: count }, (_, i) => {
        const d = plusDays(from, i), key = iso(d), es = by.get(key) || [], shown = es.slice(0, CHIPS);
        return `<div class="cell${d.getDay() % 6 === 0 ? " we" : ""}${key === N.today ? " now" : ""}${d.getMonth() !== month.getMonth() ? " out" : ""}"><time datetime="${key}">${d.getDate() === 1 || !i ? `${d.getDate()} ${MONTHS[d.getMonth()]}` : d.getDate()}</time>${
          es.length > shown.length ? `<button class="ev-more" data-act="day" data-date="${key}" aria-label="All ${es.length} on ${N.fmtDate(key, "long")}">${es.length - shown.length} more</button>` : ""}${shown.map(chip).join("")}</div>`;
      }).join("")}</div></div>${docked() ? `<aside class="cal-side" id="calSide"></aside>` : ""}</div>`;
  }
  /** Where a name is cut, the number of clients gives way: the name says what it is, the number is in the panel. */
  function fit() {
    const cut = $$(".month .ev", root()).filter((b) => $("span", b).scrollWidth > $("span", b).clientWidth);
    cut.forEach((b) => b.classList.add("is-tight"));
  }
  function chip(e) {
    const on = sel && (sel.id === e.id || (sel.key && groupOf([e], sel))), n = e.filings?.length || 0, filed = e.filings?.filter(F.isClosed).length;
    const ask = !e.update && !closed(e) && F.asks(e.filings[0]), cls = e.update ? `is-update${e.tip ? " is-tip" : ""}` : closed(e) ? "done" : ask ? "maybe" : e.date < N.today ? "late" : "";
    const say = `${nameOf(e)}, ${N.fmtDate(e.date, "long")}${n > 1 ? `, ${filed === n ? `done for all ${n} clients` : `${n - filed} of ${n} clients still open`}` : n ? `, ${e.filings[0].clientName}` : ", from an update"}`;
    return `<button class="ev ${cls}${on ? " sel" : ""}" ${e.update ? "" : `style="--c:${F.color(e.filings[0])}"`} data-act="pick" data-id="${esc(e.id)}" title="${esc(say)}" data-say="${esc(nameOf(e))}" aria-label="${esc(ask ? `Check if it applies: ${say}` : say)}">${closed(e) ? `<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m4.500 10.500 3.500 3.500 7-8"/></svg>` : ask ? "<em>?</em>" : ""}<span>${esc(shortOf(e))}</span>${n > 1 ? `<small${filed && !closed(e) ? ` class="part"` : ""}>${closed(e) || !filed ? n : `${n - filed}<i> of ${n}</i>`}</small>` : ""}</button>`;
  }

  /* ---------------- the panel beside the month ---------------- */
  function sidePane(list, g) {
    const el = $("#calSide");
    if (!g && sel?.day) return paneFor(el, dayHtml(list));
    if (!g) {
      const mine = list.filter((e) => e.date.slice(0, 7) === iso(month).slice(0, 7));  // not the days of its neighbours at the edges
      const next = mine.find((e) => !closed(e) && !e.tip && e.date >= N.today) || mine.find((e) => !closed(e));
      if (!next) { F.close({ focus: false }); el.innerHTML = !clients.length ? emptyHtml() : `<p class="note">${mine.length ? "Everything this month is done." : "Nothing is due this month."}</p>`; return; }
      sel = { id: next.id, date: next.date }; g = next;
      $(`.ev[data-id="${CSS.escape(next.id)}"]`, root())?.classList.add("sel");
    }
    reveal(false, g);
  }
  function paneFor(host, html) {
    if (host) { F.close({ focus: false }); host.innerHTML = html; } else F.custom(`<div class="fp-bar"><span></span>${F.closeBtn()}</div>${html}`, { bind: (el) => { el.onclick = (e) => (e.target.closest("[data-act=close]") ? F.close() : onClick(e)); el.onsubmit = el.onchange = null; } });
  }
  /** Show what is selected: one filing, one filing for several clients, an update or a day. */
  function reveal(focus = true, g = null) {
    const list = entries(), host = docked() ? $("#calSide") : null;
    if (sel.day) return paneFor(host, dayHtml(list));
    g ||= groupOf(list, sel);
    if (!g) {  // the last client was answered for
      if (!host && F.isOpen() && !F.current()) { F.close({ focus: false }); $("[data-home]", root())?.focus({ preventScroll: true }); }
      return;
    }
    if (g.update) return paneFor(host, updateHtml(g));
    const one = sel.one || (sel.key && sel.clientId != null && `${sel.clientId}~${sel.key}`), f = g.filings.length === 1 ? g.filings[0] : one && F.find(g.filings, one);
    const back = sel.from ? { label: N.fmtDate(sel.from, "short"), fn: () => { sel = { day: true, date: sel.from }; paint(); reveal(); } }
      : g.filings.length > 1 ? { label: `All ${g.filings.length} clients`, fn: () => { sel = { id: g.id, date: g.date }; reveal(); } } : null;
    if (f) return void F.open(f, { host, focus, back, onClose: host ? null : unselect });
    paneFor(host, groupHtml(g));
    if (focus) $("[data-home]", host || $("#filingPane"))?.focus({ preventScroll: true });
  }
  const unselect = () => { sel = null; $$(".ev.sel", root()).forEach((b) => b.classList.remove("sel")); };
  const dateHead = F.dateHead;
  /** One filing for several clients: the panel both Calendar and Today have. */
  function groupHtml(g) {
    if (F.asks(g.filings[0])) return askHtml(g);
    return F.groupHtml(g.id, g.filings);
  }
  /** The same question for each client it is open for, answered here one after the other. */
  function askHtml(g) {
    const f = g.filings[0], by = new Map();
    g.filings.forEach((x) => { const k = x.maybe[0]; if (!by.has(k)) by.set(k, []); by.get(k).push(x); });
    return `<div class="fp" data-keep="panel" data-f="${esc(g.id)}">${dateHead(g.date, false)}<h2 tabindex="-1" data-home>${esc(f.name)}</h2>
      <p class="fp-meta">${esc([...N.unsaid(f, f.period, f.form), f.regulator || f.area, plural(g.filings.length, "client")].filter(Boolean).join(", "))}</p>
      <p class="fp-meta">Answer for each client to see whether this applies.</p>${g.filings.length > 2 && F.question(f.maybe[0]) ? `<div class="fp-main"><button class="btn btn-quiet" data-act="ask-many" data-k="${esc(f.maybe[0])}">Answer for all clients at once</button></div>` : ""}${[...by].map(([k, xs]) => { const q = F.question(k);
        return `<section><h3>${esc(q?.text || options(xs[0], k))}</h3>${q?.help ? `<p>${esc(q.help)}</p>` : ""}<ul class="cal-who">${xs.map((x) => `<li data-f="${esc(F.idOf(x))}"><button class="cl" data-act="one">${N.monogram({ id: x.clientId, name: x.clientName })}<span>${esc(x.clientName)}</span></button>${
          q ? `<span class="fp-acts cal-yn" role="group" aria-label="${esc(x.clientName)}">${F.answerButtons(k)}</span>` : `<button class="linkish" data-act="one"${F.tells("Check", x)}>Check</button>`}</li>`).join("")}</ul></section>`; }).join("")}</div>`;
  }
  const options = (f, k) => f.questions?.[f.maybe.indexOf(k)] || "Check if this applies";
  /** After an answer: the next client that still has to be answered, in the place of the one that left the list. */
  async function answer(b, f) {
    const at = $$(".cal-yn").indexOf(b.closest(".cal-yn"));
    const free = N.hold(...$$("button", b.parentElement));
    try {
      await F.setFact(f.clientId, b.dataset.k, b.dataset.v, false);
      N.changed();
      await loading;
      const left = $$(".cal-yn");
      (left.length ? $("button", left[Math.min(at, left.length - 1)]) : (F.isOpen() && $("#filingPane [data-home]")) || $("#calSide [data-home]") || $("[data-home]", root()))?.focus({ preventScroll: true });
    } catch (e) { free(); fail("Not saved.", e); }
  }
  const stillOf = (e) => { const n = e.filings.length, open = e.filings.filter((f) => !F.isClosed(f)).length; return !open ? `Done for all ${n} clients` : open < n ? `${open} of ${n} clients still open` : `${n} clients`; };
  function dayHtml(list) {
    const all = list.filter((e) => e.date === sel.date), es = [...all.filter((e) => !closed(e)), ...all.filter(closed)];
    return `<div class="fp" data-keep="panel">${dateHead(sel.date, es.every(closed))}<h2 tabindex="-1" data-home>${plural(es.length, "entry", "entries")}</h2>
      <ul class="cal-day">${es.map((e) => `<li><button class="${closed(e) ? "is-done" : ""}" data-act="pick" data-id="${esc(e.id)}" data-from="${esc(sel.date)}" style="--c:${e.update ? "var(--violet)" : F.color(e.filings[0])}"><b>${esc(nameOf(e))}</b><span>${e.update ? `${esc(e.update.regulator)}, ${e.tip ? "date read from the title" : "from an update"}` : e.filings.length > 1 ? stillOf(e) : esc(e.filings[0].clientName)}</span></button></li>`).join("")}</ul></div>`;
  }
  function updateHtml(g) {
    const r = g.update;
    return `<div class="fp" data-keep="panel" data-uid="${esc(r.uid)}">${dateHead(g.date, false)}<h2 tabindex="-1" data-home>${N.whole(r.title)}</h2>
      <p class="fp-meta">${esc([r.regulator, r.type, r.ref].filter(Boolean).join(", "))}</p>
      ${g.tip ? `<div class="fp-box"><h3>This date was read from the title</h3><p>Check the document before you rely on it.</p><div class="fp-acts"><button class="btn btn-small" data-act="tip-use">Set due date</button><button class="btn btn-quiet btn-small" data-act="tip-no">Not a deadline</button></div></div><button class="btn btn-quiet" data-act="update">Read the update</button>`
      : `<div class="fp-main"><button class="btn" data-act="up-done">Mark done</button><button class="btn btn-quiet" data-act="update">Read the update</button></div>`}
      <button class="linkish" data-act="offer">Does this move a client's due date?</button>
      <dl class="facts"><dt>Owner</dt><dd>${esc(r.owner || "Nobody yet")}</dd>${r.notes ? `<dt>Notes</dt><dd>${esc(r.notes)}</dd>` : ""}</dl></div>`;
  }

  /* ---------------- the list ---------------- */
  function listHtml(list) {
    const open = list.filter((e) => e.filings).flatMap((e) => e.filings).filter((f) => !F.isClosed(f)), late = [...(data.overdue || [])].sort(F.byDue), lateIds = new Set(late.map(F.idOf));
    const done = list.filter((e) => e.filings).flatMap((e) => e.filings).filter(F.isClosed), ahead_ = open.filter((f) => !lateIds.has(F.idOf(f)) && F.days(f) >= 0);
    const ups = clientId == null && !area ? updates : { rows: [], suggested: [] }, inWeek = (n) => n >= 0 && n <= 7;
    const mix = (fs, us, tip) => [...bundles(fs).map((g) => ({ date: g[0].due, n: g.length, html: g.length > 1 ? bundle(g) : F.row(g[0], { who: true, gap: true, tick: F.asks(g[0]) ? null : picks.has(F.idOf(g[0])) }) })), ...us.map((r) => ({ date: tip ? r.suggestedDue : r.due, n: 1, html: updateRow(r, tip) }))].sort((a, b) => a.date.localeCompare(b.date));
    const sec = (title, note, rows, bad = false) => (rows.length ? `<section class="sec"><div class="sec-h${bad ? " is-late" : ""}"><h2>${title}</h2><span>${note || rows.reduce((n, x) => n + x.n, 0)}</span></div>${rows.map((x) => x.html).join("")}</section>` : "");
    const [, to] = range(), html = sec("Overdue", "", mix(late, ups.rows.filter((r) => daysUntil(r.due) < 0)), true)
      + sec("In the next 7 days", "", mix(ahead_.filter((f) => inWeek(F.days(f))), ups.rows.filter((r) => inWeek(daysUntil(r.due)))))
      + sec("Later", `to ${N.fmtDate(iso(to), "short")}`, mix(ahead_.filter((f) => F.days(f) > 7), ups.rows.filter((r) => daysUntil(r.due) > 7)))
      + sec("Dates read from titles", "check the document first", mix([], ups.suggested, true));
    return `${html || `<p class="note">Nothing is due up to ${esc(N.fmtDate(iso(to)))}.</p>`}<div class="cal-end"><button class="linkish" data-act="ahead">Show ${STEP} more months</button>${data.hiddenEarlier || earlier ? `<button class="linkish" data-act="earlier" title="Open filings that fell due before the client was added, or more than six months ago">${earlier ? "Hide older filings" : Whose.name ? "Show older filings" : `Show ${plural(data.hiddenEarlier, "older filing")}`}</button>` : ""}${done.length ? `<button class="linkish" data-act="done">${showDone ? "Hide what is done" : `Show ${done.length} done`}</button>` : ""}</div>
      ${showDone ? sec("Done", "", mix(done, [])) : ""}`;
  }
  /** The same filing on the same day, for each client it is due for. */
  function bundles(fs) {
    const by = new Map();
    fs.forEach((f) => { const k = f.manual || !f.ruleId ? F.idOf(f) : `${groupId(f)}|${F.isClosed(f)}`; if (!by.has(k)) by.set(k, []); by.get(k).push(f); });
    return [...by.values()];
  }
  /** How many clients have this one behind them. */
  const doneOf = (f) => data.filings.filter((x) => F.isClosed(x) && x.ruleId && x.ruleId === f.ruleId && x.period === f.period && x.due === f.due).length;
  const foldId = (g) => `${groupId(g[0])}|${F.isClosed(g[0])}`;
  /** One heading for the filing, then a line for each client. Long ones start folded. */
  function bundle(g) {
    const f = g[0], id = foldId(g), n = F.days(f), done = F.isClosed(f), ask = F.asks(f), on = g.filter((x) => picks.has(F.idOf(x))).length, shut = folds.get(id) ?? g.length > FOLD;
    const what = N.unsaid(f, f.form, f.period).join(", ");
    return `<div class="row fl-row has-tick cal-g${shut ? "" : " is-open"}" data-f="g-${esc(id)}" data-g="${esc(id)}" style="--c:${F.color(f)}">${done || ask ? "<span></span>" : `<input type="checkbox" data-act="tick-all"${on ? " checked" : ""}${on && on < g.length ? " data-part" : ""} aria-label="Select ${esc(f.name)} for all ${g.length} clients">`}<i></i>
      <div class="a">${esc(N.fmtDate(f.due, "short"))}<small class="${n < 0 && !done ? "is-bad" : ""}">${done ? "" : esc(N.relDay(n))}</small></div>
      <div><button class="t cal-fold" data-act="fold" aria-expanded="${!shut}"><svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m8 5 5 5-5 5"/></svg>${esc(f.name)}</button><div class="s">${what ? `<span>${esc(what)}</span>` : ""}${f.confidence === "check" && !done ? `<span class="fl-ask">Confirm this date</span>` : ""}</div></div>
      <div class="r"><span class="pill${on ? " is-on" : ask ? " is-warn" : ""}">${on ? `${on} of ${g.length} ticked` : `${g.length} ${done ? (f.task ? "done" : "closed") : ask ? "to check" : `open${doneOf(f) ? `, ${doneOf(f)} done` : ""}`}`}</span></div></div>${shut ? "" : g.map((x) => { const id = F.idOf(x);
        return `<div class="row fl-row has-tick cal-c${F.current() && F.idOf(F.current()) === id ? " is-cur" : ""}" data-f="${esc(id)}" style="--c:${F.color(x)}">${done || ask ? "<span></span>" : `<input type="checkbox" data-act="tick"${picks.has(id) ? " checked" : ""} aria-label="Select ${esc(x.name)}, ${esc(x.clientName)}">`}<i></i><span></span>
      <button class="cl" data-act="open">${N.monogram({ id: x.clientId, name: x.clientName })}<span class="one-line">${esc(x.clientName)}</span>${x.ack ? `<small>${esc(x.ack)}</small>` : ""}</button>
      <div class="r">${done ? F.stampOf(x) : ask ? `<button class="btn btn-quiet btn-small" data-act="open"${F.tells("Check", x)}>Check</button>` : x.jobId ? Work.goBtn(x.jobId, F.tells("Continue", x)) : `<button class="btn btn-quiet btn-small" data-act="file"${F.tells(F.verb(x), x)}>${F.verb(x)}</button>`}</div></div>`; }).join("")}`;
  }
  function updateRow(r, tip) {
    const date = tip ? r.suggestedDue : r.due, n = daysUntil(date);
    return `<div class="row fl-row is-update has-tick" data-uid="${esc(r.uid)}" data-f="u-${esc(r.uid)}" style="--c:var(--violet)"><span></span><i></i><div class="a">${esc(N.fmtDate(date, "short"))}<small class="${n < 0 ? "is-bad" : ""}">${esc(N.relDay(n))}</small></div>
      <div><button class="t" data-act="update">${N.whole(r.title)}</button><div class="s"><span>${esc(r.regulator)}, from an update</span>${r.owner ? `<span>${esc(r.owner)}</span>` : ""}</div></div>
      <div class="r">${tip ? `<button class="btn btn-quiet btn-small" data-act="tip-use">Set due date</button><button class="linkish" data-act="tip-no">Not a deadline</button>` : `<button class="btn btn-quiet btn-small" data-act="up-done">Mark done</button>`}</div></div>`;
  }
  const everyOpen = () => { const seen = new Map(); [...(data.overdue || []), ...data.filings.filter((f) => F.days(f) >= 0)].forEach((f) => { if (!F.isClosed(f) && !F.asks(f)) seen.set(F.idOf(f), f); }); return [...seen.values()]; };
  const picked = () => everyOpen().filter((f) => picks.has(F.idOf(f)));
  function bulkHtml() {
    const fs = picked(), n = fs.length;
    return n ? `<div class="act-bar cal-bulk" role="group" aria-label="Selected filings"><b role="status">${n} selected</b><button class="linkish" data-act="pick-all">Select all ${everyOpen().length}</button><button class="linkish" data-act="pick-none">Clear</button><button class="btn end" data-act="bulk-file">Mark ${n} ${fs.every((f) => f.task) ? "done" : "filed"}</button></div>` : "";
  }
  /** After a tick only the boxes and the bar change; the list can have thousands of rows. */
  function paintTicks() {
    const of = new Map();
    for (const f of everyOpen()) { const k = foldId([f]), g = of.get(k) || [0, 0]; g[0]++; if (picks.has(F.idOf(f))) g[1]++; of.set(k, g); }
    for (const b of $$("[data-act=tick]", root())) b.checked = picks.has(b.closest("[data-f]").dataset.f);
    for (const b of $$("[data-act=tick-all]", root())) { const [n, on] = of.get(b.closest("[data-g]").dataset.g) || [0, 0]; b.checked = on > 0; b.indeterminate = on > 0 && on < n; }
    $(".cal-bulk", root())?.remove();
    root().insertAdjacentHTML("beforeend", bulkHtml());
  }

  /* ---------------- adding a date ---------------- */
  let dlg;
  function sheet(html, onSubmit) {
    if (!dlg) { dlg = document.createElement("dialog"); dlg.className = "sheet"; dlg.setAttribute("aria-labelledby", "calSheetHead"); document.body.append(dlg); }
    dlg.innerHTML = `<form novalidate>${html}</form>`;
    dlg.onclick = (e) => { if (e.target.closest("[data-close]")) dlg.close(); };
    dlg.onsubmit = async (e) => {
      e.preventDefault();
      const go = $("button.btn:not(.btn-quiet)", dlg), err = $(".form-error", dlg);
      err.hidden = true;
      const free = N.hold(go);
      try { await onSubmit(); } catch (x) { err.textContent = x.message; err.hidden = false; }
      free();
    };
    dlg.showModal();
  }
  const saved = async (p) => { try { return await p; } catch (e) { throw new Error(`Not saved. ${e.message}`); } };
  function addManual() {
    const who = clientId ?? (clients.length === 1 ? clients[0].id : null);
    sheet(`<h2 id="calSheetHead">Add a date</h2><p>For anything the regular filings don't cover, such as a reply to a notice.</p>
      <label class="field"><span>Client</span><select id="mClient">${who == null ? `<option value="">Pick a client</option>` : ""}${clients.map((c) => `<option value="${esc(c.id)}" ${c.id === who ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label>
      <label class="field"><span>What is due</span><input id="mName" autocomplete="off" maxlength="200" placeholder="e.g. Reply to GST notice"></label>
      <label class="field"><span>Due date</span><input type="date" id="mDue" value="${sel?.date > N.today ? esc(sel.date) : ""}"></label>
      <label class="field"><span>Note <em>optional</em></span><textarea id="mNote" rows="2"></textarea></label>
      <p class="form-error" role="alert" hidden></p><div class="sheet-actions"><button type="button" class="btn btn-quiet" data-close>Cancel</button><button class="btn">Add date</button></div>`, async () => {
      const c = clients.find((x) => String(x.id) === $("#mClient").value), name = $("#mName").value.trim(), due = $("#mDue");
      fixYear(due);
      if (!N.invalid(dlg, [!c && [$("#mClient"), "Pick a client."], !name && [$("#mName"), "Say what is due."], (!due.value || oddDate(due)) && [due, "Enter the full due date."]].filter(Boolean))) return;
      const res = await saved(N.call("add_manual", c.id, { name, due: due.value, note: $("#mNote").value.trim() })), f = res.filing;
      dlg.close();
      N.toast(`${name} added for ${c.name}, due ${N.fmtDate(f.due, "short")}.`, { undo: res.undo });
      month = monthStart(f.due); sel = { date: f.due, key: f.key, clientId: f.clientId };
      if (view === "month") picks.clear();
      N.changed();
    });
    ($("#mClient").value ? $("#mName") : $("#mClient")).focus();
  }

  /* ---------------- an update that may move a due date ---------------- */
  let offersFor = "";
  /** Look quietly through the dates read from titles for one that fits an open filing. */
  async function lookForOffers() {
    if (!clients.length) return;
    const rows = updates.suggested.filter((r) => r.tags?.includes("Deadline / Extension")).slice(0, 12), key = rows.map((r) => r.uid).join();
    if (key === offersFor) return;
    offersFor = key;
    const got = rows.length ? (await N.call("extension_offers", rows.map((r) => r.uid)).catch(() => ({ offers: [] }))).offers : [];
    const found = got.map((o) => ({ ...o, filings: o.filings.filter((f) => !F.isClosed(f) && f.due < o.newDate) })).filter((o) => o.filings.length);
    if (!found.length && !offers.length) return;
    offers = found;
    if (N.view === "calendar" && data) paint();
  }
  const offerHtml = (o) => `<div class="cal-offer" data-uid="${esc(o.uid)}"><div><b>An update may move a date</b><p>${N.whole(o.title)}</p><p>It mentions ${esc(N.fmtDate(o.newDate))}. ${plural(o.filings.length, "open filing")} may be affected.</p></div>
    <div class="cl-acts"><button class="btn btn-small" data-act="offer">Review</button><button class="btn btn-quiet btn-small" data-act="offer-no">Ignore</button></div></div>`;
  /** The sheet is app.js's, the same one the reading pane opens: nothing moves until filings are ticked there. */
  async function extension(uid) {
    let r;
    try { r = await N.call("extension_candidates", uid); } catch (e) { return fail("The filings couldn't be matched.", e); }
    if (!r.filings?.length) return N.toast("No open filing of your clients matches this update. You can still change a date from the filing itself.");
    S.ext = { ...r, uid };
    openMove();
  }

  /* ---------------- dates set on updates (kept from 0.6) ---------------- */
  async function saveUpdate(r, changes, said) {
    const before = Object.fromEntries(Object.keys(changes).map((k) => [k, r[k] || ""]));
    const put = async (c) => { if ((await enqueue(() => S.api.save_meta_bulk([r.uid], c))) === false) throw new Error("Try again."); writes++; applyLocal([r.uid], c); S.stale = true; loadDeadlinesSoon(); await load(); };
    try {
      await put(changes);
      N.toast(said, { undo: async () => { try { await put(before); } catch (e) { fail("Not undone.", e); } } });
    } catch (e) { fail("Not saved.", e); }
  }
  async function dropTip(r) {
    const put = async (on) => { await enqueue(() => S.api.dismiss_suggestion([r.uid], on)); S.stale = true; loadDeadlinesSoon(); await load(); };
    try { await put(true); N.toast(`${N.fmtDate(r.suggestedDue)} is no longer suggested.`, { undo: async () => { try { await put(false); } catch (e) { fail("Not undone.", e); } } }); }
    catch (e) { fail("Not saved.", e); }
  }

  /* ---------------- clicks and keys ---------------- */
  function turn(n) { month = n ? plusMonths(month, n) : monthStart(N.today); sel = null; if (!docked()) F.close({ focus: false }); load(); }
  async function onClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    if (!data && !/^(retry|event|prev|next|today)$/.test(b.dataset.act)) return;
    if (!data) return b.dataset.act === "retry" ? load() : b.dataset.act === "event" ? window.Events.open({ clientId }) : void turn({ prev: -1, next: 1, today: 0 }[b.dataset.act]);
    const act = b.dataset.act, fid = b.closest("[data-f]")?.dataset.f, uid = b.closest("[data-uid]")?.dataset.uid, inPanel = !!b.closest("#calSide .fp, #filingPane");
    const row = uid && [...updates.rows, ...updates.suggested].find((r) => r.uid === uid), f = fid && F.find([...data.filings, ...(data.overdue || [])], fid);
    if (inPanel && F.current()) return;  // the filing panel looks after its own buttons
    if (act === "retry") load();
    else if (act === "prev") turn(-1);
    else if (act === "next") turn(1);
    else if (act === "today") turn(0);
    else if (act === "view") { view = b.dataset.v; picks.clear(); sel = null; F.close({ focus: false }); await load(); $(`.seg [data-v="${view}"]`, root())?.focus(); }
    else if (act === "add") N.clientForm();
    else if (act === "import") N.go("clients", { import: true });
    else if (act === "fold") { const row = b.closest("[data-g]"); folds.set(row.dataset.g, row.classList.contains("is-open")); paint(); }
    else if (act === "event") window.Events.open({ clientId });
    else if (act === "manual") addManual();
    else if (act === "pick") { sel = { id: b.dataset.id, date: entries().find((x) => x.id === b.dataset.id)?.date, from: b.dataset.from }; $$(".ev", root()).forEach((x) => x.classList.toggle("sel", x.dataset.id === sel.id)); reveal(!docked() || !!b.dataset.from); }
    else if (act === "day") { sel = { day: true, date: b.dataset.date }; $$(".ev.sel", root()).forEach((x) => x.classList.remove("sel")); reveal(); }
    else if (act === "fact") answer(b, f);
    else if (act === "ask-many") N.go("clients", { questions: b.dataset.k });
    else if (act === "who-done") { F.foldDone(); reveal(false); $("[data-act=who-done]", docked() ? $("#calSide") : $("#filingPane"))?.focus({ preventScroll: true }); }
    else if (act === "one") { sel = { ...sel, one: fid }; reveal(); }
    else if (act === "file-one" || act === "file") fileAnd(b, [f]);
    else if (act === "file-all") fileAnd(b, groupOf(entries(), sel).filings.filter((x) => !F.isClosed(x)), { ticked: false });
    else if (act === "client") N.go("clients", { id: f.clientId });
    else if (act === "open") F.open(f);
    else if (act === "update") N.openUpdate(uid);
    else if (act === "up-done") saveUpdate(row, { status: NOTED }, "Marked done. The update stays in the register as Noted.");
    else if (act === "tip-use") saveUpdate(row, { due: row.suggestedDue }, `Due date set to ${N.fmtDate(row.suggestedDue)}.`);
    else if (act === "tip-no") dropTip(row);
    else if (act === "offer") extension(uid);
    else if (act === "offer-no") { dismissed.add(uid); paint(); N.toast("Ignored for now. The update is still in the register.", { undo: () => { dismissed.delete(uid); paint(); } }); }
    else if (act === "ahead") { ahead += STEP; load(); }
    else if (act === "earlier") { earlier = !earlier; load(); }
    else if (act === "done") { showDone = !showDone; paint(); }
    else if (act === "pick-all") { everyOpen().forEach((x) => picks.add(F.idOf(x))); paint(); }
    else if (act === "pick-none") { picks.clear(); paint(); }
    else if (act === "bulk-file") { if (await F.file(picked())) picks.clear(); paint(); }
  }
  /** After saving, on to the next one that can be marked; after Cancel, back to the button. */
  async function fileAnd(b, filings, opts) {
    const spot = () => (docked() ? $("#calSide") : view === "month" && F.isOpen() ? $("#filingPane") : root()) || root();
    const box = spot(), marks = (el) => $$("[data-act=file-one], .fl-row [data-act=file]", el), at = Math.max(0, marks(box).indexOf(b));
    if (!(await F.file(filings, opts))) return b.isConnected && F.land(b);
    await loading;
    if (N.view !== "calendar") return;
    const left = marks(spot());
    F.land(left[Math.min(at, left.length - 1)] || $("[data-act=file-all], [data-home]", spot()) || $("[data-home]", root()));
  }
  const el = root();
  el.addEventListener("click", (e) => { if (e.target.dataset?.act === "tick") shift = e.shiftKey; });
  el.addEventListener("mousedown", (e) => { if (e.shiftKey && e.target.dataset?.act === "tick") e.preventDefault(); });
  el.addEventListener("click", onClick);
  el.addEventListener("change", (e) => {
    const t = e.target;
    if (t.id === "calClient") { clientId = t.value ? clients.find((c) => String(c.id) === t.value).id : null; sel = null; picks.clear(); load(); }
    else if (t.id === "calArea") { area = t.value; sel = null; picks.clear(); load(); }
    else if (t.dataset.act === "tick") {
      const id = t.closest("[data-f]").dataset.f, ids = $$("[data-act=tick]", el).map((x) => x.closest("[data-f]").dataset.f), a = ids.indexOf(lastPick), z = ids.indexOf(id);
      (shift && a >= 0 ? ids.slice(Math.min(a, z), Math.max(a, z) + 1) : [id]).forEach((x) => (t.checked ? picks.add(x) : picks.delete(x)));
      lastPick = id; shift = false; paintTicks();
    }
    else if (t.dataset.act === "tick-all") {
      const id = t.closest("[data-g]").dataset.g, all = everyOpen().filter((f) => foldId([f]) === id).map(F.idOf), on = !all.every((x) => picks.has(x));
      all.forEach((x) => (on ? picks.add(x) : picks.delete(x))); paintTicks();
    }
  });
  el.addEventListener("keydown", (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || view !== "month") return;
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (e.key === "PageUp" || e.key === "PageDown") { e.preventDefault(); turn(e.key === "PageUp" ? -1 : 1); return; }
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key], evs = $$(".month .ev, .month .ev-more", el), i = evs.indexOf(document.activeElement);
    if (step && i >= 0) { e.preventDefault(); evs[Math.min(evs.length - 1, Math.max(0, i + step))].focus(); }
  });
  let wide = null, tall = 0;
  window.addEventListener("resize", debounce(() => { if (N.view !== "calendar" || !data || view !== "month") return; const n = chips(); if (tall && n !== tall) paint(); }, 120));
  new ResizeObserver(() => { if (N.view !== "calendar" || !data) return; const now = docked(); if (wide !== null && wide !== now) { F.close({ focus: false }); paint(); } wide = now; }).observe(el);
  N.on("changed", () => { offersFor = ""; if (N.view === "calendar") (loading = load(!!sel?.key)).then(lookForOffers); });
  RW.on("fetch:done", () => { offersFor = ""; if (N.view === "calendar") show(); });
  const reload = debounce(async () => { await queue; if (N.view === "calendar") load(); }, 250);
  RW.on("rows", reload);  // an update was stamped or dated in the reading pane
  return { show, extension };
})();
