/* Today: what is due, what changed for your clients, and the first-run welcome. Also owns the "Mark filed" sheet
   (N.markFiled) and the counts in the rail. Loaded after app.js and panels.js. */
"use strict";

window.Today = (() => {
  const DAYS_SHOWN = 23, CHIPS = 6;
  const SHORT = { "PF and ESI": "PF", "Income tax": "Tax" };
  let home = null, failed = "", skipped = false, loadNo = 0;
  let kept = new Map();       // filings marked filed here: they stay in place, stamped, until the view is opened again
  const wide = new Set();     // rows showing all their clients
  const box = () => $("#view-today");
  const idOf = (f) => `${f.clientId}|${f.key}`;
  const list = (v) => (Array.isArray(v) ? v : v ? [v] : []);
  const isFiled = (f) => f.state === "filed" || f.state === "na" || kept.has(idOf(f));
  const unsure = (f) => (f.maybe || []).length > 0;
  const num = (n) => n.toLocaleString("en-IN");

  /* ---------- data ---------- */
  async function load(paintIt = S.view === "today") {
    const no = ++loadNo;
    try { const res = await N.call("home"); if (no !== loadNo) return; home = res; failed = ""; }
    catch (e) { if (no !== loadNo) return; failed = e.message; }
    if (home) {
      for (const r of home.updates || []) { const had = S.other.get(r.uid); S.other.set(r.uid, had ? Object.assign(had, r) : r); }
      S.todayRows = [...forClients(), ...others()];
    }
    paintNav();
    if (paintIt && S.view === "today") repaint("today", paint);
  }
  const loadSoon = debounce(() => load(), 60);
  const rows = () => (home?.updates || []).map((u) => S.other.get(u.uid) || u);
  const forClients = () => rows().filter((u) => (u.clients || []).some((c) => c.state !== "no"));
  const others = () => rows().filter((u) => !(u.clients || []).some((c) => c.state !== "no")).slice(0, 5);

  function paintNav() {
    if (!home) return;
    const dueToday = list(home.today).filter((f) => f.key && f.state === "open" && !unsure(f)).length;
    const late = list(home.overdue).filter((f) => f.state === "open").length + (S.lateDates || 0);
    $("#navWork").textContent = home.workCount ? `${num(home.workCount)} open` : "";
    $("#navToday").textContent = dueToday ? `${num(dueToday)} due` : "";
    $("#navClients").textContent = home.counts?.clients ? num(home.counts.clients) : "";
    $("#navCalendar").textContent = late ? `${num(late)} overdue` : "";
  }

  /* ---------- filings ---------- */
  const areaAt = (f) => Filings.areaAt(f);  // the user's own work first
  /** One row per filing and date, with every client it is due for. */
  function grouped(filings) {
    const m = new Map();
    for (const f of filings) {
      const k = [f.manual ? idOf(f) : f.ruleId || f.name, f.period, f.due, unsure(f)].join("|");
      if (!m.has(k)) m.set(k, { id: k, filings: [] });
      m.get(k).filings.push(f);
    }
    return [...m.values()].sort((a, b) => a.filings[0].due.localeCompare(b.filings[0].due) || areaAt(a.filings[0]) - areaAt(b.filings[0]) || a.filings[0].name.localeCompare(b.filings[0].name));  // the same place before and after it is filed
  }
  const LISTS = ["overdue", "today", "week", "next"];
  /** Filings whose client has a question open: whether they apply is not known, so they are not counted as due. */
  const toCheck = () => [...list(home.check), ...["overdue", "today", "week"].flatMap((n) => list(home[n])).filter(unsure)].filter((f) => !isFiled(f));
  /** The lists as loaded, plus what was filed here since. */
  function section(name) {
    const now = list(home[name]).filter((f) => f.key && !unsure(f)), have = new Set(now.map(idOf));
    return [...now, ...[...kept.values()].filter((k) => k.from === name && !have.has(idOf(k.f))).map((k) => k.f)];
  }
  function tags(f) {
    const what = N.unsaid(f, f.form, f.period).join(", ");
    return [what && `<span>${esc(what)}</span>`, unsure(f) && `<span class="flag-check">Check if this applies</span>`,
      f.confidence === "check" && `<span class="flag-check">Confirm this date</span>`,
      f.estimated && "<span>Estimated date</span>",
      f.origDue && f.origDue !== f.due && `<span>Moved from ${N.fmtDate(f.origDue, "short")}</span>`].filter(Boolean).join("");
  }
  function filingRow(g) {
    const f = g.filings[0], n = daysUntil(f.due), done = g.filings.every(isFiled), color = Filings.color(f);
    const all = wide.has(g.id) || g.filings.length <= CHIPS + 1, shown = all ? g.filings : g.filings.slice(0, CHIPS);
    const fresh = g.filings.some((x) => kept.get(idOf(x))?.fresh);
    return `<div class="row${done ? " is-done" : ""}" data-g="${esc(g.id)}" style="--c:${color}"><i></i>
      <div class="a">${N.fmtDate(f.due, "short")}<small class="${n < 0 && !done ? "is-bad" : ""}">${N.relDay(n)}</small></div>
      <div><button class="t" data-act="open">${esc(f.name)}</button>
        ${tags(f) ? `<div class="s">${tags(f)}</div>` : ""}
        <div class="s">${shown.map((x) => `<button class="cl${isFiled(x) && !done ? " is-filed" : ""}" data-act="client" data-id="${esc(x.clientId)}">${N.monogram({ id: x.clientId, name: x.clientName })}<span>${esc(x.clientName)}</span></button>`).join("")}${
          all ? "" : `<button class="linkish" data-act="more">and ${g.filings.length - CHIPS} more</button>`}</div></div>
      <div class="r">${done ? Filings.stampOf({ ...f, state: "filed" }, fresh) : unsure(f) ? `<button class="btn btn-quiet btn-small" data-act="open">Check</button>` : g.filings.length === 1 && f.jobId ? Work.goBtn(f.jobId) : `<button class="btn btn-quiet btn-small" data-act="file">${Filings.verb(f)}</button>`}</div></div>`;
  }
  const sec = (head, note, body, late = false) => `<section class="sec"><div class="sec-h${late ? " is-late" : ""}"><h2>${head}</h2><span>${note}</span></div>${body}</section>`;
  const countOf = (gs) => { const n = gs.reduce((sum, g) => sum + g.filings.filter((f) => !isFiled(f)).length, 0); return n ? plural(n, "filing") : "All done"; };

  /* ---------- updates ---------- */
  function updateRow(u) {
    const c = tabColor(u.regulator), cl = (u.clients || []).filter((x) => x.state !== "no"), all = wide.has(u.uid) || cl.length <= CHIPS + 1;
    const shown = all ? cl : cl.slice(0, CHIPS), marks = stampsFor({ ...u, new: false, late: false });
    return `<div class="row is-update" data-uid="${esc(u.uid)}" id="t_${esc(u.uid)}" style="--c:${c};--tc:${c}"><i></i>
      <div class="a">${esc(u.regulator)}<small>${esc(u.type || "Update")}</small></div>
      <div><button class="t" data-act="update">${esc(u.title)}</button>
        ${shown.length ? `<div class="s">${shown.map((x) => `<button class="cl" data-act="client" data-id="${esc(x.id)}" title="${esc(x.why || "")}">${N.monogram(x)}<span>${esc(x.name)}</span></button>`).join("")}${all ? "" : `<button class="linkish" data-act="more">and ${cl.length - CHIPS} more</button>`}</div>` : ""}</div>
      <div class="r">${marks}</div></div>`;
  }

  /* ---------- hero ---------- */
  /** "Due tomorrow: GST annual return and 2 more", the user's own work first, then most clients. Names can start with a verb, so no "X is due". */
  function say(groups, when) {
    const [top, ...more] = [...groups].sort((x, y) => areaAt(x.filings[0]) - areaAt(y.filings[0]) || y.filings.length - x.filings.length);
    return `${when}: ${top.filings[0].name.split(":")[0]}${more.length ? ` and ${num(more.length)} more` : ""}`;
  }
  function headline() {
    const open = (name) => section(name).filter((f) => !isFiled(f));
    const late = grouped(open("overdue")), now = grouped(open("today")), week = grouped(open("week"));
    if (late.length) return say(late, "Overdue");
    if (now.length) return say(now, "Due today");
    if (week.length) {
      const day = week[0].filings[0].due, n = daysUntil(day);
      return say(week.filter((g) => g.filings[0].due === day), n === 1 ? "Due tomorrow" : `Due on ${DAYS_LONG[parseISO(day).getDay()]}`);
    }
    const ask = grouped(toCheck()).length;
    if (ask) return `${plural(ask, "filing")} to check: ${ask === 1 ? "does it" : "do they"} apply?`;  // not "nothing due": that is not known yet
    const next = section("next").filter((f) => !isFiled(f))[0];
    if (next) return `Nothing due this week. Next: ${next.name}, ${N.fmtDate(next.due, "short")}`;
    const fresh = home.counts?.new || 0;
    return home.counts?.clients ? "Nothing is due" : fresh ? `${plural(fresh, "new update")} to look at` : "You are up to date";
  }
  function subline() {
    const d = parseISO(S.boot.today), c = home.counts || {}, day = `${DAYS_LONG[d.getDay()]}, ${d.getDate()} ${MONTHS_LONG[d.getMonth()]}.`;
    if (!S.boot.lastRun) return `${day} Fetch updates to see what the regulators have published.`;
    if (!c.new) return `${day} No new updates since the last fetch.`;
    if (!c.clients) return day;  // the headline has the number
    return `${day} ${plural(c.new, "new update")}${c.forClients ? `, ${num(c.forClients)} of them may affect your clients` : ", none matched to your clients"}.`;
  }
  function strip() {
    const by = new Map((home.strip || []).map((x) => [x.date, list(x.filings)])), t = parseISO(S.boot.today);
    return `<div class="strip" role="group" aria-label="The next three weeks">${Array.from({ length: DAYS_SHOWN }, (_, i) => {
      const d = new Date(t.getFullYear(), t.getMonth(), t.getDate() + i), key = iso(d), fs = by.get(key) || [];
      const cls = [d.getDay() % 6 === 0 && "we", !i && "now", fs.length && "due", fs.length && fs.every(isFiled) && "ok"].filter(Boolean).join(" ");
      if (!fs.length) return `<span class="${cls}">${d.getDate()}</span>`;
      const areas = [...new Set([...fs].sort((a, z) => areaAt(a) - areaAt(z)).map((f) => f.area))], names = [...new Set(fs.map((f) => f.name))];
      const short = areas.map((a) => SHORT[a] || a), shown = short.length > 2 ? [short[0], `+${short.length - 1}`] : short;
      const say = `${N.fmtDate(key, "long")}: ${names.join(", ")}`;
      return `<button class="${cls}" data-act="day" data-date="${key}" title="${esc(say)}" aria-label="${esc(say)}"><b>${d.getDate()}</b><small>${shown.map((a) => `<i>${esc(a)}</i>`).join("")}</small></button>`;
    }).join("")}</div>`;
  }
  const fetchBtn = () => `<button class="btn btn-gold" data-act="fetch"${S.running ? " disabled" : ""}>${S.running ? "Fetching…" : "Fetch updates"}</button>`;
  const hero = () => `<header class="hero"><div class="hero-t"><div><h1>${esc(headline())}</h1><p>${esc(subline())}</p></div>${fetchBtn()}</div>${home.counts?.clients ? strip() : ""}</header>`;

  /* ---------- first run ---------- */
  const welcoming = () => home.firstRun && !skipped && !home.counts?.clients;
  function welcome() {
    const got = !!S.boot.lastRun;
    return `<header class="hero is-welcome"><h1>Know what each client must file, and by when</h1>
        <p>Add your clients and Notified works out their filings and due dates, then tells you which new circulars may affect them. Everything stays on this computer.</p></header>
      <div class="scroll"><div class="practice"><div><b>What do you mostly do?</b><p>It comes first in lists. You can change it in Settings.</p></div>
        <div class="seg" role="radiogroup" aria-label="Your practice">${[["ca", "CA"], ["cs", "CS"], ["both", "Both"]].map(([v, l]) => `<button role="radio" data-act="practice" data-id="${v}" aria-checked="${S.boot.settings.practice === v}">${l}</button>`).join("")}</div></div>
      <ol class="steps">
        <li><div><h2>Add a client</h2><p>A name and a type are enough to start. You can fill in the rest later.</p></div>
          <div class="r"><button class="btn" data-act="add">Add a client</button><button class="btn btn-quiet" data-act="import">Import from Excel</button></div></li>
        <li><div><h2>Fetch updates</h2><p>${got ? "Done. New circulars and notifications are in the register." : `Reads what ${S.boot.settings.practice === "cs" ? "MCA, SEBI, RBI, CBDT, CBIC" : "CBDT, CBIC, GSTN, MCA, SEBI, RBI"} and other regulators have published. The first time takes a few minutes.`}</p></div>
          <div class="r">${got ? `<span class="stamp is-noted">Done</span>` : `<button class="btn btn-quiet" data-act="fetch"${S.running ? " disabled" : ""}>${S.running ? "Fetching…" : "Fetch updates"}</button>`}</div></li>
        <li><div><h2>See what is due</h2><p>This page then shows what is due today, this week and next.</p></div></li>
      </ol><button class="linkish skip" data-act="skip">Skip, I only want the updates</button></div>`;
  }

  /* ---------- page ---------- */
  function side() {
    const c = home.counts || {}, bad = home.sources?.bad || [], at = String(home.lastFetch || S.boot.lastRun?.at || "");
    const badName = (b) => (typeof b === "string" ? b : b.name || b.id);
    const go = (act, text) => `<button class="linkish" data-act="${act}">${text}</button>`;
    return `<aside>${sec("To do", "", `<dl class="facts"><dt>To review</dt><dd>${c.toReview ? go("review", plural(c.toReview, "update")) : "Nothing"}</dd>
        <dt>Marked Action</dt><dd>${c.action ? go("action", plural(c.action, "update")) : "Nothing"}</dd></dl>`)}
      ${sec("Sources", "", `<dl class="facts"><dt>Last fetch</dt><dd>${at ? `${N.fmtDate(at, "short")}, ${esc(at.slice(11, 16))}` : "Not yet"}</dd>
        <dt>Needs a look</dt><dd>${bad.length ? go("sources", `${esc(bad.slice(0, 2).map(badName).join(", "))}${bad.length > 2 ? ` and ${bad.length - 2} more` : ""}`) : "None"}</dd></dl>`)}</aside>`;
  }
  function body() {
    const late = grouped(section("overdue")), now = grouped(section("today")), week = grouped(section("week")), check = grouped(toCheck()), fc = forClients(), other = others(), none = !late.length && !now.length && !week.length;
    const jobs = home.work || [], open = home.workCount || jobs.length;
    let html = jobs.length ? sec("Open notices", open > jobs.length ? `<button class="linkish" data-work="list">Show all ${num(open)}</button>` : plural(open, "notice"), jobs.map((j) => Work.row(j)).join("")) : "";
    if (!home.counts?.clients) {
      html += sec("Filings", "", `<p class="note">Add a client to see what they must file and by when. <button class="linkish" data-act="add">Add a client</button> or <button class="linkish" data-act="import">import a list from Excel</button>.</p>`);
    } else {
      if (late.length) html += sec("Overdue", countOf(late), late.map(filingRow).join(""), true);
      if (now.length) html += sec("Due today", countOf(now), now.map(filingRow).join(""));
      if (week.length) html += sec("This week", countOf(week), week.map(filingRow).join(""));
      if (none) {
        const next = grouped(section("next")).slice(0, 5);
        html += sec("Next up", "", next.length ? next.map(filingRow).join("") : `<p class="note">No filings are coming up. Open a client and check that its details are filled in.</p>`);
      }
      if (check.length) html += sec("Check if these apply", `<button class="linkish" data-act="clients">Answer in Clients</button>`,
        check.slice(0, 4).map(filingRow).join("") + (check.length > 4 ? `<p class="note">And ${num(check.length - 4)} more. A few yes or no answers about each client settle them.</p>` : ""));
      html += `<p class="note is-guide">Dates are a guide. Confirm them on the official site before you file.</p>`;
    }
    if (fc.length) html += sec("New for your clients", plural(fc.length, "update"), fc.map(updateRow).join(""));
    if (other.length) html += sec(fc.length ? "Other new updates" : "New updates", `<button class="linkish" data-act="register">Open the register</button>`, other.map(updateRow).join(""));
    return html;
  }
  function paint() {
    const el = box(), scroller = $(".scroll", el), top = scroller?.scrollTop || 0, at = el.contains(document.activeElement) && document.activeElement;
    const mark = at?.dataset?.act && [at.closest("[data-g],[data-uid]")?.id, at.closest("[data-g]")?.dataset.g, at.dataset.act, at.dataset.id];
    if (!home) {
      el.innerHTML = failed ? `<header class="hero"><h1>Today couldn't be read</h1><p>${esc(failed)}</p></header><div class="scroll"><button class="btn" data-act="retry">Try again</button></div>` : "";
      return;
    }
    el.innerHTML = welcoming() ? welcome() : `${hero()}<div class="scroll">${Work.tray(!!home.workCount)}<div class="two"><div>${body()}</div>${side()}</div></div>`;
    if (failed) N.toast(`Today couldn't be brought up to date. ${failed}`, { bad: true });
    $(".scroll", el).scrollTop = top;
    if (mark) $$("[data-act]", el).find((b) => b.dataset.act === mark[2] && b.dataset.id === mark[3] && b.closest("[data-g]")?.dataset.g === mark[1] && b.closest("[data-uid]")?.id === mark[0])?.focus({ preventScroll: true });
    if (S.sel) $(`[data-uid="${CSS.escape(S.sel)}"]`, el)?.classList.add("is-selected");
    kept.forEach((k) => (k.fresh = false));
  }

  async function fileRow(g) {
    const open = g.filings.filter((f) => !isFiled(f));
    const from = LISTS.find((n) => section(n).some((f) => idOf(f) === idOf(open[0])));
    await markFiled(open, {
      ticked: false,
      done: (saved) => { saved.forEach((f) => kept.set(idOf(f), { f, from, fresh: true })); paint(); },
      undone: (saved) => saved.forEach((f) => kept.delete(idOf(f))),
    });
  }
  async function onClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b) { const u = e.target.closest("[data-uid]"); if (u) select(u.dataset.uid, { open: true }); return; }
    const act = b.dataset.act, gid = b.closest("[data-g]")?.dataset.g, uid = b.closest("[data-uid]")?.dataset.uid;
    const g = gid && [...LISTS.flatMap((n) => grouped(section(n))), ...grouped(toCheck())].find((x) => x.id === gid);
    if (act === "update") select(uid, { open: true });
    else if (act === "client") N.go("clients", { id: S.other.get(uid)?.clients?.find((c) => String(c.id) === b.dataset.id)?.id ?? g?.filings.find((f) => String(f.clientId) === b.dataset.id)?.clientId });
    else if (act === "open" && unsure(g.filings[0]) && g.filings.length > 1) { const f = g.filings[0]; N.go("calendar", { date: f.due, group: `${f.ruleId}|${f.period}|${f.due}|true` }); }  // answer for all of them in one place
    else if (act === "open") N.go("calendar", { key: g.filings[0].key, clientId: g.filings[0].clientId, date: g.filings[0].due });
    else if (act === "day") { const f = (home.strip.find((x) => x.date === b.dataset.date)?.filings || [])[0]; N.go("calendar", { date: b.dataset.date, key: f?.key, clientId: f?.clientId }); }
    else if (act === "file") fileRow(g);
    else if (act === "more") { wide.add(gid || uid); paint(); }
    else if (act === "fetch") startFetch();
    else if (act === "add") N.clientForm();
    else if (act === "import") N.go("clients", { import: true });
    else if (act === "skip") { skipped = true; paint(); box().focus(); N.call("skip_welcome").catch((e) => N.toast(`Not remembered. ${e.message}`, { bad: true })); }
    else if (act === "practice") Panels.practice(b.dataset.id);
    else if (act === "retry") load();
    else if (act === "sources") N.go("sources", { failing: true });
    else if (act === "register") N.go("register");
    else if (act === "clients") N.go("clients");
    else if (act === "review" || act === "action") N.go("register", { tab: act === "review" ? "open" : ACTION });
  }

  /* ---------- the "Mark filed" sheet, shared with Clients and Calendar ---------- */
  const ackName = (f) => (f.area === "MCA" ? "SRN" : f.area === "GST" ? "ARN" : "Ack. no.");
  /** Ask when it was filed and under what number, then save. Resolves to {filings, undo}, or null if cancelled.
      ticked: the user has already picked these. Otherwise nothing is ticked: filed for one client is not filed for all. */
  function markFiled(filings, { done, undone, ticked = true } = {}) {
    const dlg = $("#filed"), many = filings.length > 1, f0 = filings[0], names = [...new Set(filings.map((f) => f.name))];
    const who = [...new Set(filings.map((f) => f.clientId))], tasks = filings.every((f) => f.task), word = tasks ? "done" : "filed";
    const mark = (n) => `Mark ${n ? `${num(n)} ` : ""}${word}`;
    $("#filedOnLabel").textContent = tasks ? "Done on" : "Filed on";
    $("#filedHead").textContent = names.length === 1 ? names[0] : plural(filings.length, "filing");
    $("#filedSub").textContent = many ? (names.length === 1 && who.length > 1 ? `Tick the clients it has been ${word} for.` : `${who.length === 1 ? `${f0.clientName}. ` : ""}Tick what has been ${word}.`) : `${f0.clientName}. Due ${N.fmtDate(f0.due)}.`;
    const same = (k) => filings.every((f) => f[k] === f0[k]);  // which month's return this is, when it is one return
    if (many && names.length === 1 && same("period")) $("#filedSub").prepend(`${[...N.unsaid(f0, f0.form, f0.period), same("due") && `due ${N.fmtDate(f0.due, "short")}`].filter(Boolean).join(", ")}. `);
    $("#filedOn").value = $("#filedOn").max = S.boot.today;
    $("#filedList").innerHTML = (many ? `<div class="fl is-all"><label><input type="checkbox" id="filedAll"><span>All ${num(filings.length)}</span></label></div>` : "") + filings.map((f, i) => (many
      ? `<div class="fl"><label><input type="checkbox" data-i="${i}"${ticked ? " checked" : ""}>${who.length > 1 ? `${N.monogram({ id: f.clientId, name: f.clientName })}<span>${esc(f.clientName)}${names.length > 1 ? `<small>${esc(N.withPeriod(f))}</small>` : ""}</span>` : `<span>${esc(N.withPeriod(f))}<small>Due ${esc(N.fmtDate(f.due, "short"))}</small></span>`}</label>
          ${f.task ? "" : `<input data-ack="${i}" aria-label="${esc(ackName(f))} for ${esc(f.clientName)}" placeholder="${esc(ackName(f))}" autocomplete="off" spellcheck="false">`}</div>`
      : f.task ? "" : `<label class="field"><span>${esc(ackName(f))} <em>optional, you can add it later</em></span><input data-ack="0" autocomplete="off" spellcheck="false"></label>`)).join("");
    const err = $("#filedError"), go = $("#filedGo");
    const picked = () => (many ? filings.filter((_, i) => $(`#filedList [data-i="${i}"]`).checked) : filings);
    const sync = (e) => {
      if (e?.target.id === "filedAll") $$("#filedList [data-i]").forEach((b) => (b.checked = e.target.checked));
      const n = picked().length, all = $("#filedAll");
      if (all) { all.checked = n === filings.length; all.indeterminate = n > 0 && n < filings.length; }
      go.disabled = !n; go.textContent = mark(many ? n : 0);
    };
    /** A number typed for a client says that one has been filed. */
    const typed = (e) => {
      const b = many && e.target.dataset.ack && e.target.value.trim() && $(`#filedList [data-i="${e.target.dataset.ack}"]`);
      if (b && !b.checked) { b.checked = true; sync(); }
    };
    err.hidden = true; sync();
    dlg.showModal();
    (!many ? $("[data-ack]", dlg) || go : ticked ? go : $("#filedAll")).focus();
    return new Promise((resolve) => {
      let answer = null, saving = false;
      const submit = async (e) => {
        e.preventDefault();
        if (saving) return;
        fixYear($("#filedOn"));
        const on = $("#filedOn").value, list = picked();
        const fail = (t) => { err.textContent = t; err.hidden = false; };
        if (!on || oddDate($("#filedOn"))) return fail(`Enter the date it was ${word}.`);
        if (on > S.boot.today) return fail("That date is in the future.");
        saving = true; go.disabled = true;
        const acks = list.map((f) => $(`#filedList [data-ack="${filings.indexOf(f)}"]`)?.value.trim() || "");
        try {
          const res = await N.call("set_filings", list.map((f) => ({ clientId: f.clientId, key: f.key })), { state: "filed", filedOn: on });
          const lost = [];
          for (const [i, f] of list.entries()) {
            if (acks[i]) try { await N.call("set_filing", f.clientId, f.key, { ack: acks[i] }); } catch { lost.push(`${acks[i]} for ${f.clientName}`); }
          }
          const saved = list.map((f, i) => ({ ...f, state: "filed", filedOn: on, ack: acks[i] || f.ack }));
          answer = { filings: saved, undo: res.undo };
          done?.(saved);
          dlg.close();
          if (lost.length) N.toast(`Marked filed, but these numbers were not saved: ${lost.join(", ")}. Add them in the calendar.`, { bad: true, ms: 20000 });
          else N.toast(many ? `${plural(list.length, tasks ? "item" : "filing")} marked ${word}.` : `${tasks ? "Done" : "Filed"} for ${f0.clientName}.`, { undo: res.undo && (async () => {
            try { await N.call("undo", res.undo); undone?.(saved); N.toast("Undone.", { ms: 2500 }); }
            catch (x) { N.toast(`Not undone. ${x.message}`, { bad: true }); }
            N.changed();
          }) });
          N.changed();
        } catch (x) { fail(`Not saved. ${x.message}`); }
        saving = false; go.disabled = false;
      };
      const form = $("#filedForm"), closed = () => {
        form.removeEventListener("submit", submit); dlg.removeEventListener("change", sync); dlg.removeEventListener("input", typed); dlg.removeEventListener("close", closed);
        resolve(answer);
      };
      form.addEventListener("submit", submit); dlg.addEventListener("change", sync); dlg.addEventListener("input", typed); dlg.addEventListener("close", closed);
    });
  }

  function init() {
    box().addEventListener("click", onClick);
    $("#filedCancel").onclick = () => $("#filed").close();
    RW.on("changed", loadSoon);
    RW.on("fetch:done", loadSoon);
    RW.on("busy", () => { if (S.view === "today" && home) $$("[data-act=fetch]", box()).forEach((b) => { b.disabled = S.running; b.textContent = S.running ? "Fetching…" : "Fetch updates"; }); });
    RW.on("rows", (uids) => { if (S.view === "today" && home && uids.some((u) => S.todayRows.some((r) => r.uid === u))) repaint("today", paint); });
  }
  function show() { kept = new Map(); wide.clear(); if (home) { $(".scroll", box())?.scrollTo(0, 0); paint(); } load(true); }
  function refresh() { if (home && S.view === "today") paint(); }  // colours differ per theme
  return { init, show, refresh, paintNav, markFiled };
})();
