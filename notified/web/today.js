/* Today: what is due, what changed for your clients, and the first-run welcome. Also owns the "Mark filed" sheet
   (N.markFiled) and the counts in the rail. Loaded after app.js and panels.js. */
"use strict";

window.Today = (() => {
  const DAYS_SHOWN = 23, NAMES = 4, FIND_FROM = 8;
  const SHORT = { "PF and ESI": "PF", "Income tax": "Tax" };
  let home = null, failed = "", skipped = false, loadNo = 0;
  let kept = new Map();       // filings marked filed here: they stay in place, stamped, until the view is opened again
  const wide = new Map();     // rows opened to all their clients: id -> {q, picks}
  let pressedAt = 0;          // a stamp just pressed may finish before the page is painted again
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
      Whose.got({ name: home.whose, owners: home.owners });
      if (kept.size) LISTS.forEach((n) => list(home[n]).forEach((f) => f.state === "open" && !kept.get(idOf(f))?.now && kept.delete(idOf(f))));  // opened again in its panel
      kept.forEach((k) => (k.now = false));
      for (const r of home.updates || []) { const had = S.other.get(r.uid); S.other.set(r.uid, had ? Object.assign(had, r) : r); }
      S.todayRows = [...forClients(), ...others()];
    }
    paintNav();
    const wait = pressedAt + 450 - Date.now(), show = () => { if (S.view === "today") repaint("today", () => { paint(); refreshPane(); }); };
    if (paintIt) wait > 0 ? setTimeout(show, wait) : show();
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
    $("#navClients").textContent = "";  // the rail counts what waits for someone, not what there is
    $("#navClients").parentElement.title = home.counts?.clients ? plural(home.counts.clients, "client") : "";
    $("#navCalendar").textContent = late ? `${num(late)} overdue` : "";
  }

  /* ---------- filings ---------- */
  const areaAt = (f) => Filings.areaAt(f);  // the user's own work first
  /** One row per filing and date, with every client it is due for. */
  function grouped(filings) {
    const m = new Map();
    for (const f of filings) {
      const k = [f.manual || f.jobId ? idOf(f) : f.ruleId || f.name, f.period, f.due, unsure(f)].join("|");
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
  /** What to know about it. That it may not apply is said once, by the heading of its list. */
  function tags(f) {
    const what = N.unsaid(f, f.form, f.period).join(", ");
    return [what && `<span>${esc(what)}</span>`, f.confidence === "check" && `<span class="flag-check">Confirm this date</span>`,
      f.estimated && "<span>Estimated date</span>",
      f.origDue && f.origDue !== f.due && `<span>Moved from ${N.fmtDate(f.origDue, "short")}</span>`].filter(Boolean).join("");
  }
  /** Up to four clients on one line. What doesn't fit is taken off by fit(), so the number left always adds up. */
  const whoBtn = (x) => `<button class="cl" data-act="client" data-id="${esc(x.clientId)}" title="${esc(x.why || x.clientName)}">${N.monogram({ id: x.clientId, name: x.clientName })}<span>${esc(x.clientName)}</span></button>`;
  function whoLine(xs) {
    const shown = xs.slice(0, NAMES), rest = xs.length - shown.length;
    return `<div class="s who-line" data-n="${xs.length}">${shown.map(whoBtn).join("")}<button class="linkish" data-act="more" aria-expanded="false"${rest ? "" : " hidden"}>and ${num(rest)} more</button></div>`;
  }
  function fit() {
    for (const line of $$(".who-line", box())) {
      const names = $$(".cl", line), more = $(".linkish", line);
      while (names.length > 1 && line.scrollWidth > line.clientWidth) { names.pop().remove(); more.hidden = false; more.textContent = `and ${num(Number(line.dataset.n) - names.length)} more`; }
    }
  }
  const hit = (x, q) => !q || x.clientName.toLowerCase().includes(q.trim().toLowerCase());
  /** A row opened in place: every client still open, to tick and mark together. Where the question is whether it applies, there is nothing to tick. */
  function openList(g, xs) {
    const st = wide.get(g.id), ticks = !unsure(g.filings[0]) && xs.length > 1, n = xs.filter((x) => st.picks.has(idOf(x))).length;
    return `<div class="who-all">${xs.length > FIND_FROM ? `<input type="search" data-act="find" value="${esc(st.q)}" placeholder="Find a client" aria-label="Find a client" autocomplete="off">` : ""}
      <div class="who-grid">${xs.map((x) => `<div${hit(x, st.q) ? "" : " hidden"}>${ticks ? `<input type="checkbox" data-act="tick" data-id="${esc(x.clientId)}"${st.picks.has(idOf(x)) ? " checked" : ""} aria-label="Tick ${esc(x.clientName)}">` : ""}<button class="cl" data-act="client" data-id="${esc(x.clientId)}">${N.monogram({ id: x.clientId, name: x.clientName })}<span class="one-line">${esc(x.clientName)}</span></button></div>`).join("")}</div>
      <div class="who-end">${ticks ? `<button class="btn btn-small" data-act="file-ticked"${n ? "" : " disabled"}>${markLabel(g, n)}</button>` : ""}<button class="linkish" data-act="less" aria-expanded="true">Show fewer</button></div></div>`;
  }
  const markLabel = (g, n) => `Mark ${n ? `${num(n)} ` : ""}${g.filings[0].task ? "done" : "filed"}`;
  /** The one thing to press for a filing, the same in its row and in the head. */
  function doBtn(g, gold = false) {
    const f = g.filings[0], open = g.filings.filter((x) => !isFiled(x)), cls = gold ? "btn btn-gold" : "btn btn-quiet btn-small", say = (label) => (gold ? ` data-g="${esc(g.id)}" title="${esc(f.name)}"` : Filings.tells(label, f, g.filings.length === 1));
    if (unsure(f)) return `<button class="${cls}" data-act="open"${say("Check")}>${gold ? "Answer questions" : "Check"}</button>`;
    if (open.length === 1 && g.filings.length === 1 && f.jobId) return gold ? `<button class="${cls}" data-work="open" data-id="${esc(f.jobId)}" title="${esc(f.name)}">Continue</button>` : Work.goBtn(f.jobId, say("Continue"));
    return `<button class="${cls}" data-act="file"${say(Filings.verb(f))}>${Filings.verb(f)}</button>`;
  }
  /** The open notice whose reply date a filing is. */
  const noticeOf = (f) => (f.jobId && !isFiled(f) && list(home.work).find((j) => j.id === f.jobId)) || null;
  const nameOf = (f) => noticeOf(f)?.title || f.name;
  function noticeRow(g, j) {
    const f = g.filings[0], n = daysUntil(f.due);
    return `<div class="row" data-g="${esc(g.id)}" data-job="${esc(j.id)}" style="--c:${Filings.color(f)}"><i></i>
      <div class="a">${N.fmtDate(f.due, "short")}<small class="${n < 0 ? "is-bad" : ""}">${N.relDay(n)}</small></div>
      <div class="fr"><div class="fr-h"><button class="t" data-work="open" data-id="${esc(j.id)}">${esc(j.title)}</button></div><div class="s is-notice">${whoBtn(f)}<span class="one-line">${esc(Work.nextOf(j))}</span></div></div>
      <div class="r">${doBtn(g)}</div></div>`;
  }
  function filingRow(g) {
    const job = noticeOf(g.filings[0]);
    if (job) return noticeRow(g, job);
    const f = g.filings[0], n = daysUntil(f.due), open = g.filings.filter((x) => !isFiled(x)), done = !open.length, all = g.filings.length, got = all - open.length;
    const fresh = g.filings.some((x) => kept.get(idOf(x))?.fresh), more = tags(f), xs = done ? g.filings : open, isWide = !done && wide.has(g.id);
    return `<div class="row${done ? " is-done" : ""}" data-g="${esc(g.id)}" style="--c:${Filings.color(f)}"><i></i>
      <div class="a">${N.fmtDate(f.due, "short")}<small class="${n < 0 && !done ? "is-bad" : ""}">${N.relDay(n)}</small></div>
      <div class="fr"><div class="fr-h"><button class="t" data-act="open">${esc(f.name)}</button>${more ? `<div class="s">${more}</div>` : ""}</div>
        ${got && !done ? `<span class="meter"><i><b style="width:${(got / all) * 100}%"></b></i>${num(got)} of ${num(all)} ${f.task ? "done" : "filed"}</span>` : ""}
        ${isWide ? openList(g, open) : whoLine(xs)}</div>
      <div class="r">${done ? Filings.stampOf({ ...f, state: "filed" }, fresh) : doBtn(g)}</div></div>`;
  }
  const sec = (head, note, body, late = false) => `<section class="sec"><div class="sec-h${late ? " is-late" : ""}"><h2>${head}</h2><span>${note}</span></div>${body}</section>`;
  const countOf = (gs) => { const n = gs.reduce((sum, g) => sum + g.filings.filter((f) => !isFiled(f)).length, 0); return n ? plural(n, "filing") : N.stamp("done"); };

  /* ---------- updates ---------- */
  function updateRow(u) {
    const c = tabColor(u.regulator), cl = (u.clients || []).filter((x) => x.state !== "no"), who = cl.map((x) => ({ clientId: x.id, clientName: x.name, why: x.why }));
    const marks = stampsFor({ ...u, new: false, late: false });
    return `<div class="row is-update" data-uid="${esc(u.uid)}" id="t_${esc(u.uid)}" style="--c:${c}"><i></i>
      <div class="a">${esc(u.regulator)}<small>${esc(u.type || "Update")}</small></div>
      <div><button class="t" data-act="update">${N.whole(u.title)}</button>
        ${!cl.length ? "" : wide.has(u.uid) ? `<div class="s">${who.map(whoBtn).join("")}<button class="linkish" data-act="less" aria-expanded="true">Show fewer</button></div>` : whoLine(who)}</div>
      <div class="r">${marks}</div></div>`;
  }

  /* ---------- hero ---------- */
  const stillOpen = (name) => section(name).filter((f) => !isFiled(f));
  /** What comes first, {when, top}: the first row of the first list. null when no filing is due this week. */
  function lead() {
    const of = (when, gs) => ({ when, top: gs[0] });
    const late = grouped(stillOpen("overdue")), now = grouped(stillOpen("today")), week = grouped(stillOpen("week"));
    if (late.length) return of("Overdue", late);
    if (now.length) return of("Due today", now);
    if (!week.length) return null;
    const day = week[0].filings[0].due, n = daysUntil(day);
    return of(n === 1 ? "Due tomorrow" : n === 7 ? "Due in 7 days" : `Due on ${DAYS_LONG[parseISO(day).getDay()]}`, week);
  }
  /** Dated today, but whether they apply is not answered yet. */
  const askToday = () => list(home.today).filter((f) => unsure(f) && !isFiled(f));
  /** Overdue and today had filings, none is open any more and nothing dated today waits for an answer. */
  function finished() {
    const today = list((home.strip || []).find((x) => x.date === S.boot.today)?.filings), had = [...section("overdue"), ...section("today"), ...today];
    if (!had.length || had.some((f) => !isFiled(f)) || askToday().length) return null;
    return { fresh: [...kept.values()].some((k) => k.fresh) };
  }
  const clientsOf = (g) => (g.filings.length === 1 ? g.filings[0].clientName : plural(g.filings.length, "client"));
  function headline(top, end) {
    if (end) return "Everything due today is done";
    if (top) return `${top.when}: ${nameOf(top.top.filings[0])}`;
    const ask = grouped(toCheck()).length;
    if (ask) return `${plural(ask, "filing")} to check: ${ask === 1 ? "does it" : "do they"} apply?`;  // not "nothing due": that is not known yet
    const next = stillOpen("next")[0], me = Whose.name;
    if (next) return `Nothing ${me ? `for ${me}` : "due"} this week. Next: ${nameOf(next)}, ${N.fmtDate(next.due, "short")}`;
    if (me) return `Nothing for ${me}`;
    const fresh = home.counts?.new || 0;
    return home.counts?.clients ? "Nothing is due" : fresh ? `${plural(fresh, "new update")} to look at` : "You are up to date";
  }
  /** One line under it: whose, how many clients, the day. What else waits stands in its own section below. */
  function subline(top, end) {
    const next = end && (top?.top.filings[0] || stillOpen("next")[0]), rel = next && N.relDay(daysUntil(next.due)), me = Whose.name;
    const first = next ? `Next: ${nameOf(next)}, ${rel[0].toLowerCase()}${rel.slice(1)}` : top && !end ? clientsOf(top.top) : "";
    const d = parseISO(S.boot.today), said = me ? `${me}'s work${first ? `: ${first}` : ""}` : first;
    return `${said ? `<b>${esc(said)}</b> ` : ""}<span>${DAYS_LONG[d.getDay()]}, ${d.getDate()} ${MONTHS_LONG[d.getMonth()]}</span>${me && !quiet(top) ? ` ${Whose.allBtn()}` : ""}`;
  }
  /** Nothing at all is there for the person chosen: showing everyone is the one thing to press. */
  const quiet = (top) => !!Whose.name && !top && !toCheck().length && !finished() && !home.workCount;
  /** What the last fetch brought, for the heading of the updates. */
  function news() {
    const c = home.counts || {}, n = S.hasHistory ? S.newOpen : c.new, mine = S.hasHistory ? Math.min(n, forClients().filter((u) => u.new && isOpen(u)).length) : c.forClients;  // the number in the rail
    if (!S.boot.lastRun) return "Fetch updates to see what the regulators have published.";
    if (!n) return `No new updates${c.new ? " left to look at" : " since the last fetch"}.`;
    return `${plural(n, "new update")}${!c.clients ? "" : mine ? `, ${num(mine)} may affect your clients` : ", none matched to your clients"}`;
  }
  function strip() {
    const by = new Map((home.strip || []).map((x) => [x.date, list(x.filings)])), t = parseISO(S.boot.today);
    return `<div class="strip" role="group" aria-label="The next three weeks">${Array.from({ length: DAYS_SHOWN }, (_, i) => {
      const d = new Date(t.getFullYear(), t.getMonth(), t.getDate() + i), key = iso(d), fs = by.get(key) || [], open = fs.filter((f) => !isFiled(f)).length;
      const cls = [d.getDay() % 6 === 0 && "we", !i && "now", fs.length && "due", fs.length && !open && "ok", open && i && "soon"].filter(Boolean).join(" ");
      const month = d.getDate() === 1 ? `<em>${MONTHS[d.getMonth()]}</em>` : "";
      if (!fs.length) return `<span class="${cls}">${month}<b>${d.getDate()}</b></span>`;
      const areas = [...new Set([...fs].sort((a, z) => areaAt(a) - areaAt(z)).map((f) => f.area))], names = [...new Set(fs.map((f) => f.name))];
      const short = areas.map((a) => SHORT[a] || a), shown = short.length > 2 ? [short[0], `+${short.length - 1}`] : short;
      const say = `${N.fmtDate(key, "long")}: ${names.join(", ")}`, h = open > 20 ? 18 : open > 8 ? 13 : open > 2 ? 9 : 4;
      const bar = open && i ? `<u style="height:${h}px;margin-top:${18 - h}px"></u>` : "";  // the more to file, the higher
      return `<button class="${cls}" data-act="day" data-date="${key}" title="${esc(say)}" aria-label="${esc(say)}">${month}<b>${d.getDate()}</b>${bar}<small>${shown.map((a) => `<i>${esc(a)}</i>`).join("")}</small></button>`;
    }).join("")}</div>`;
  }
  const fetchBtn = () => `<button class="btn btn-gold" data-act="fetch"${S.running ? " disabled" : ""}>${S.running ? "Fetching…" : "Fetch updates"}</button>`;
  function hero() {
    const top = lead(), end = finished(), ask = !top && grouped(toCheck())[0];
    const act = quiet(top) ? Whose.allBtn("btn btn-gold") : !S.boot.lastRun && !top && !ask ? fetchBtn() : end ? N.stamp("done", end.fresh) : top ? doBtn(top.top, true) : ask ? doBtn(ask, true) : fetchBtn();
    return `<header class="hero"><div class="hero-t"><div><h1>${esc(headline(top, end))}</h1><p>${subline(top, end)}</p></div><div class="hero-r">${Whose.html("whoseToday")}${act}</div></div>${home.counts?.clients ? strip() : ""}</header>`;
  }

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
    const next = none ? grouped(section("next")).slice(0, 5) : [], above = new Set([...late, ...now, ...week, ...next].flatMap((g) => g.filings.map((f) => f.jobId)));
    const jobs = home.work || [], rest = jobs.filter((j) => !above.has(j.id)), shown = rest.slice(0, 3);   // each notice stands on the page once
    const notices = (rest.length ? sec(rest.length < jobs.length ? "Other open notices" : "Open notices", rest.length > shown.length ? `<button class="linkish" data-work="list">Show all ${num(jobs.length)}</button>` : plural(rest.length, "notice"), shown.map((j) => Work.row(j)).join("")) : "")
      + (jobs.length || home.counts?.clients ? Work.tray(true) : "");  // without either it stands on top, in full
    let html = "";
    if (!home.counts?.clients) {
      html = notices + sec("Filings", "", `<p class="note">Add a client to see what they must file and by when. <button class="linkish" data-act="add">Add a client</button> or <button class="linkish" data-act="import">import a list from Excel</button>.</p>`);
    } else {
      if (late.length) html += sec("Overdue", countOf(late), late.map(filingRow).join(""), true);
      const ask = askToday().length;  // dated today, but whether they apply is not answered yet
      if (now.length) html += sec("Due today", `${countOf(now)}${ask ? ` <button class="linkish" data-act="questions">${num(ask)} more to check</button>` : ""}`, now.map(filingRow).join(""));
      if (week.length) html += sec("This week", countOf(week), week.map(filingRow).join(""));
      if (none) {
        html += sec("Next up", "", next.length ? next.map(filingRow).join("") : `<p class="note">${Whose.name ? `Nothing is coming up for ${esc(Whose.name)}${check.length ? " until the questions below are answered" : ""}. ${Whose.allBtn()}` : `No filings are coming up. ${check.length ? "The answers below may bring some." : "Open a client and check that its details are filled in."}`}</p>`);
      }
      html += `<p class="note is-guide">Dates are a guide. Confirm them on the official site before you file.</p>${notices}`;
      if (check.length) html += sec("Check if these apply", `<button class="linkish" data-act="questions">Answer for all clients</button>`,
        check.slice(0, 4).map(filingRow).join("") + (check.length > 4 ? `<p class="note">And ${num(check.length - 4)} more. A few yes or no answers settle them for all clients.</p>` : ""));
    }
    if (fc.length) html += sec(fc.some(isOpen) ? "New for your clients" : "Lately for your clients", esc(news()), fc.map(updateRow).join(""));
    else if (!other.length && home.counts?.clients) html += sec("Updates", "", `<p class="note">${esc(news())}${S.boot.lastRun ? "" : ` <button class="linkish" data-act="fetch"${S.running ? " disabled" : ""}>${S.running ? "Fetching…" : "Fetch updates"}</button>`}</p>`);
    if (other.length) html += sec(fc.length ? "Other new updates" : "New updates", `<button class="linkish" data-act="register">Open the register</button>`, other.map(updateRow).join(""));
    return html;
  }
  function paint() {
    const el = box(), scroller = $(".scroll", el), top = scroller?.scrollTop || 0, at = el.contains(document.activeElement) && document.activeElement;
    if (at?.matches?.("[data-act=find]")) (wide.get(at.closest("[data-g]").dataset.g) || {}).q = at.value;
    const mark = at?.dataset?.act && [at.closest("[data-uid]")?.id, at.closest("[data-g]")?.dataset.g, at.dataset.act, at.dataset.id, at.classList.contains("btn-gold")];
    if (!home) {
      if (failed) el.removeAttribute("aria-busy"), el.innerHTML = `<header class="hero"><h1>Today couldn't be read</h1><p>${esc(failed)}</p></header><div class="scroll"><button class="btn" data-act="retry">Try again</button></div>`;  // until then the empty cover in index.html stays
      return;
    }
    el.removeAttribute("aria-busy");
    el.innerHTML = welcoming() ? welcome() : `${hero()}<div class="scroll">${home.counts?.clients || home.workCount ? "" : Work.tray()}<div class="two"><div>${body()}</div>${side()}</div></div>`;
    if (failed) N.toast(`Today couldn't be brought up to date. ${failed}`, { bad: true });
    fit();
    $(".scroll", el).scrollTop = top;
    if (at?.tagName === "H1") $("h1", el)?.focus({ preventScroll: true });
    else if (at?.id && !mark) document.getElementById(at.id)?.focus({ preventScroll: true });
    else if (at?.dataset?.whoseAll !== undefined) ($("#whoseToday") || $("h1", el)).focus({ preventScroll: true });
    if (mark) $$("[data-act]", el).find((b) => b.dataset.act === mark[2] && b.dataset.id === mark[3] && b.classList.contains("btn-gold") === mark[4] && b.closest("[data-g]")?.dataset.g === mark[1] && b.closest("[data-uid]")?.id === mark[0])?.focus({ preventScroll: true });
    if (S.sel) $(`[data-uid="${CSS.escape(S.sel)}"]`, el)?.classList.add("is-selected");
    kept.forEach((k) => (k.fresh = false));
  }

  /** Which: the clients ticked in the row, or null to ask in the sheet. */
  async function fileRow(g, which = null, from = null) {
    const open = g.filings.filter((f) => !isFiled(f)), inHead = from?.classList.contains("btn-gold");
    const res = await markFiled(g.filings.filter((f) => !isFiled(f)), {
      ticked: which || open.length === 1,
      done: (saved) => saved.forEach((f) => wide.get(g.id)?.picks.delete(idOf(f))),
    });
    if (S.view === "today") focusAfter(g.id, res, inHead);
  }
  /** Marked while Today is open: its row stays where it is, stamped. */
  function keep(saved) {
    pressedAt = Date.now();
    const where = new Map(LISTS.flatMap((n) => section(n).map((f) => [idOf(f), n])));
    saved.forEach((f) => kept.set(idOf(f), { f, from: where.get(idOf(f)), fresh: true, now: true }));
    paint();
  }
  /** After saving: the same row while some of its clients are open, then the next open one, then the heading. After Cancel: where it was. */
  function focusAfter(id, saved, inHead) {
    const rows = $$(".row[data-g]", box()), at = rows.findIndex((r) => r.dataset.g === id), btn = (r) => r && $(".r button", r);
    const to = (inHead && $(".hero .btn-gold", box())) || [rows[at], ...(saved ? rows.slice(at + 1) : [])].map(btn).find(Boolean) || $(".sec-h h2", rows[at]?.closest(".sec") || box());
    if (!to) return;
    if (to.tagName === "H2") to.tabIndex = -1;
    to.focus({ preventScroll: true });
    to.scrollIntoView({ block: "nearest" });
  }
  /* ---------- the panel: a filing opens here, and Today stays ---------- */
  let shown = null;  // {gid, day, id}: what the panel shows. id: one client's filing of the group
  const askFor = (g) => N.go("clients", { questions: g.filings[0].maybe[0] });
  const dayOf = (date) => grouped(list((home.strip || []).find((x) => x.date === date)?.filings).filter((f) => f.key));
  const inPane = () => shown && (shown.day ? dayOf(shown.day) : [...LISTS.flatMap((n) => grouped(section(n))), ...grouped(toCheck())]).find((g) => g.id === shown.gid);
  const asKept = (f) => (kept.has(idOf(f)) ? { ...f, ...kept.get(idOf(f)).f } : f);
  /** After the panel closes: back on the row, or the day, that was pressed. */
  const paneClosed = (focus) => {
    const was = shown;
    shown = null;
    if (!focus || S.view !== "today" || !was) return;
    if (was.day) $(`.strip [data-date="${was.day}"]`, box())?.focus({ preventScroll: true });
    else ($$(".row[data-g]", box()).find((r) => r.dataset.g === was.gid)?.querySelector("button.t") || $("h1", box()))?.focus({ preventScroll: true });
  };
  function openGroup(g, day = "") {
    shown = { gid: g.id, day, id: g.filings.length === 1 ? idOf(g.filings[0]) : "" };
    drawPane(true);
  }
  function openDay(date) {
    const gs = dayOf(date);
    if (gs.length === 1) { openGroup(gs[0], date); shown.only = true; return; }
    shown = { gid: "", day: date, id: "" };
    drawPane(true);
  }
  async function drawPane(focus) {
    const g = inPane(), one = shown.id && g?.filings.find((f) => idOf(f) === shown.id), day = shown.day, mine = shown;
    const toDay = day && dayOf(day).length > 1 && { label: N.fmtDate(day, "short"), fn: () => { shown = { gid: "", day, id: "" }; drawPane(true); } };
    if (one) {
      try {
        const { filing } = await N.call("filing", one.clientId, one.key);
        if (shown !== mine) return;
        const back = g.filings.length > 1 ? { label: `All ${g.filings.length} clients`, fn: () => { shown = { ...mine, id: "" }; drawPane(true); } } : toDay || null;
        if (focus) await Filings.open(filing, { back, onClose: paneClosed }); else Filings.refresh([filing]);
      } catch (e) { if (focus) N.toast(`The filing couldn't be opened. ${e.message}`, { bad: true }); else if (shown === mine) Filings.close(); }
      return;
    }
    if (!g && (shown.gid || !day)) return Filings.close();
    const bar = `<div class="fp-bar">${g && toDay ? `<button class="linkish" data-act="back">${esc(toDay.label)}</button>` : "<span></span>"}${Filings.closeBtn()}</div>`;
    const html = g ? Filings.groupHtml(g.id, g.filings.map(asKept)) + "" : dayHtml(day);
    Filings.custom(bar + html, { focus, onClose: paneClosed, bind: (el) => { el.onsubmit = el.onchange = null; el.onclick = (e) => paneClick(e, toDay); } });
  }
  function dayHtml(date) {
    const gs = dayOf(date);
    return `<div class="fp" data-keep="panel">${Filings.dateHead(date, gs.every((g) => g.filings.every(isFiled)))}<h2 tabindex="-1" data-home>${plural(gs.length, "filing")}</h2>
      <ul class="cal-day">${gs.map((g) => { const f = g.filings[0], open = g.filings.filter((x) => !isFiled(x)).length, n = g.filings.length;
        return `<li><button class="${open ? "" : "is-done"}" data-act="group" data-gid="${esc(g.id)}" style="--c:${Filings.color(f)}"><b>${esc(f.name)}</b><span>${n > 1 ? (open ? (open < n ? `${num(open)} of ${num(n)} clients still open` : `${num(n)} clients`) : `All ${num(n)} ${f.task ? "done" : "filed"}`) : esc(f.clientName)}</span></button></li>`; }).join("")}</ul>
      <button class="linkish fp-cal" data-act="calendar">Show in Calendar</button></div>`;
  }
  async function paneClick(e, toDay) {
    const b = e.target.closest("[data-act]"), g = inPane();
    if (!b) return;
    const act = b.dataset.act, fid = b.closest("li[data-f]")?.dataset.f, f = g?.filings.find((x) => Filings.idOf(x) === fid);
    if (act === "close") Filings.close();
    else if (act === "back") toDay.fn();
    else if (act === "group") openGroup(dayOf(shown.day).find((x) => x.id === b.dataset.gid), shown.day);
    else if (act === "one") { shown = { ...shown, id: idOf(f) }; drawPane(true); }
    else if (act === "who-done") { Filings.foldDone(); drawPane(false); }
    else if (act === "calendar") N.go("calendar", { date: shown.day });
    else if (act === "file-one" || act === "file-all") {
      const marks = () => $$("[data-act=file-one]", $("#filingPane")), at = marks().indexOf(b);
      const res = await markFiled(act === "file-one" ? [f] : g.filings.filter((x) => !isFiled(x)), { ticked: act === "file-one" });
      if (!res) return;
      drawPane(false);
      const left = marks();
      (left[Math.min(Math.max(at, 0), left.length - 1)] || $("#filingPane [data-home]"))?.focus({ preventScroll: true });
    }
  }
  /** Today has been read again: the panel shows what is so now. */
  function refreshPane() { if (shown && Filings.isOpen()) drawPane(false); else shown = null; }
  const findGroup = (id) => [...LISTS.flatMap((n) => grouped(section(n))), ...grouped(toCheck())].find((x) => x.id === id);
  async function onClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b) { const u = e.target.closest("[data-uid]"); if (u) select(u.dataset.uid, { open: true }); return; }
    const act = b.dataset.act, gid = b.closest("[data-g]")?.dataset.g, uid = b.closest("[data-uid]")?.dataset.uid;
    const g = gid && findGroup(gid);
    if (act === "update") select(uid, { open: true });
    else if (act === "client") N.go("clients", { id: S.other.get(uid)?.clients?.find((c) => String(c.id) === b.dataset.id)?.id ?? g?.filings.find((f) => String(f.clientId) === b.dataset.id)?.clientId });
    else if (act === "open" && unsure(g.filings[0]) && (g.filings.length > 1 || b.classList.contains("btn-gold"))) askFor(g);
    else if (act === "open") openGroup(g);
    else if (act === "day") openDay(b.dataset.date);
    else if (act === "questions") N.go("clients", { questions: toCheck()[0]?.maybe[0] || true });
    else if (act === "file") fileRow(g, null, b);
    else if (act === "file-ticked") fileRow(g, g.filings.filter((f) => !isFiled(f) && wide.get(gid).picks.has(idOf(f))), b);
    else if (act === "more") { wide.set(gid || uid, { q: "", picks: new Set() }); paint(); $("[data-act=find], .who-grid input, .who-grid button", $$("[data-g]", box()).find((r) => r.dataset.g === gid && r.classList.contains("row")) || document.createElement("p"))?.focus({ preventScroll: true }); }
    else if (act === "less") { wide.delete(gid || uid); paint(); if (gid) focusAfter(gid); else $(`[data-uid="${CSS.escape(uid)}"] .t`, box())?.focus({ preventScroll: true }); }
    else if (act === "fetch") startFetch();
    else if (act === "add") N.clientForm();
    else if (act === "import") N.go("clients", { import: true });
    else if (act === "skip") { skipped = true; paint(); box().focus(); N.call("skip_welcome").catch((e) => N.toast(`Not remembered. ${e.message}`, { bad: true })); }
    else if (act === "practice") Panels.practice(b.dataset.id);
    else if (act === "retry") load();
    else if (act === "sources") N.go("sources", { failing: true });
    else if (act === "register") N.go("register");
    else if (act === "review" || act === "action") N.go("register", { tab: act === "review" ? "open" : ACTION });
  }

  function onTick(e) {
    const t = e.target, r = t.closest(".row[data-g]"), st = r && wide.get(r.dataset.g);
    if (!st || t.dataset.act !== "tick") return;
    const f = findGroup(r.dataset.g).filings.find((x) => String(x.clientId) === t.dataset.id), go = $("[data-act=file-ticked]", r);
    t.checked ? st.picks.add(idOf(f)) : st.picks.delete(idOf(f));
    go.disabled = !st.picks.size; go.textContent = markLabel({ filings: [f] }, st.picks.size);
  }
  function onFind(e) {
    if (e.target.dataset.act !== "find") return;
    const r = e.target.closest("[data-g]"), q = (wide.get(r.dataset.g).q = e.target.value);
    $$(".who-grid > div", r).forEach((d) => (d.hidden = !hit({ clientName: $("span.one-line", d).textContent }, q)));
  }

  /* ---------- the "Mark filed" sheet, shared with Clients and Calendar ---------- */
  const ackName = (f) => (f.area === "MCA" ? "SRN" : f.area === "GST" ? "ARN" : "Ack. no.");
  /** The find box and the date share the top line of the sheet; the box is there for long lists only. */
  function sheetTop() {
    let top = $("#filedTop");
    if (!top) {
      top = document.createElement("div");
      top.id = "filedTop"; top.className = "filed-top";
      $("#filedSub").after(top);
      top.innerHTML = `<label class="field" id="filedFindBox"><span>Find a client</span><input type="search" id="filedFind" autocomplete="off" spellcheck="false" placeholder="Type a name, press Enter"></label>`;
      top.append($("#filedOn").closest("label"));
      const said = document.createElement("span");
      said.id = "filedCount"; said.className = "filed-count"; said.setAttribute("role", "status");
      $("#filedCancel").before(said);
    }
    return $("#filedFind");
  }
  /** Ask when it was filed and under what number, then save. Resolves to {filings, undo}, or null if cancelled.
      ticked: true, all are picked; false, none: filed for one client is not filed for all; or a list of those picked.
      The user can also turn it round and tick only those that stay open. */
  function markFiled(filings, { done, undone, ticked = true } = {}) {
    const dlg = $("#filed"), many = filings.length > 1, f0 = filings[0], names = [...new Set(filings.map((f) => f.name))];
    const who = [...new Set(filings.map((f) => f.clientId))], tasks = filings.every((f) => f.task), word = tasks ? "done" : "filed", seg = $("#filedSeg");
    const picks = Array.isArray(ticked) ? new Set(ticked.map(idOf)) : null, preset = (f) => (picks ? picks.has(idOf(f)) : !!ticked);
    let mode = "only", said = "";  // except: the ticked ones stay open
    const people = who.length > 1, home_ = S.view === "today";
    seg.hidden = filings.length < 3;
    $("[data-mode=except]", seg).textContent = people ? "Everyone except those I tick" : "All except those I tick";
    const find = sheetTop(), long = many && filings.length > FIND_FROM;
    $("#filedSub").after(seg);  // which way round comes before the names
    find.value = ""; $("#filedFindBox").hidden = !long; $("#filedTop").classList.toggle("has-find", long); dlg.classList.toggle("is-many", many);
    $("#filedOnLabel").textContent = tasks ? "Done on" : "Filed on";
    $("#filedHead").textContent = names.length === 1 ? names[0] : plural(filings.length, "filing");
    $("#filedSub").textContent = many ? (names.length === 1 && who.length > 1 ? "" : `${who.length === 1 ? `${f0.clientName}. ` : ""}Say what has been ${word}.`) : `${f0.clientName}. Due ${N.fmtDate(f0.due)}.`;
    const same = (k) => filings.every((f) => f[k] === f0[k]);  // which month's return this is, when it is one return
    if (many && names.length === 1 && people && !same("period")) $("#filedSub").textContent = plural(who.length, "client");
    if (many && names.length === 1 && same("period")) $("#filedSub").prepend(`${[...N.unsaid(f0, f0.form, f0.period), same("due") && `due ${N.fmtDate(f0.due, "short")}`].filter(Boolean).join(", ")}${people ? `, ${num(filings.length)} clients still open` : ""}. `);
    $("#filedOn").value = $("#filedOn").max = S.boot.today;
    $("#filedList").innerHTML = (many ? `<div class="fl is-all"><label><input type="checkbox" id="filedAll"><span id="filedAllSay">All ${num(filings.length)}</span></label></div>` : "") + filings.map((f, i) => (many
      ? `<div class="fl"><label><input type="checkbox" data-i="${i}"${preset(f) ? " checked" : ""}>${who.length > 1 ? `${N.monogram({ id: f.clientId, name: f.clientName })}<span>${esc(f.clientName)}${names.length > 1 ? `<small>${esc(N.withPeriod(f))}</small>` : ""}</span>` : `<span>${esc(N.withPeriod(f))}<small>Due ${esc(N.fmtDate(f.due, "short"))}</small></span>`}</label>
          ${f.task ? "" : `<input data-ack="${i}" aria-label="${esc(ackName(f))} for ${esc(f.clientName)}" placeholder="${esc(ackName(f))}" autocomplete="off" spellcheck="false">`}<span class="fl-open">Stays open</span></div>`
      : f.task ? "" : `<label class="field"><span>${esc(ackName(f))} <em>optional, you can add it later</em></span><input data-ack="0" autocomplete="off" spellcheck="false"></label>`)).join("");
    const err = $("#filedError"), go = $("#filedGo");
    const boxAt = (i) => $(`#filedList [data-i="${i}"]`);
    const picked = () => (many ? filings.filter((_, i) => boxAt(i).checked === (mode === "only")) : filings);
    const ticks = () => $$("#filedList [data-i]"), lines = () => $$("#filedList .fl:not(.is-all)"), seen = () => ticks().filter((b) => !b.closest(".fl").hidden);
    /** The fewer ones by name, above the button: a wrong tick is seen before it is saved. */
    const naming = (list) => {
      const rest = filings.filter((f) => !list.includes(f)), few = rest.length && rest.length <= list.length ? rest : list, of = [...new Set(few.map((f) => (people ? f.clientName : N.withPeriod(f))))];
      return !rest.length ? "" : `${few === rest ? "Staying open" : `To be marked ${word}`}: <b>${esc(of.slice(0, 6).join(", "))}</b>${of.length > 6 ? ` and ${num(of.length - 6)} more` : ""}`;
    };
    /** The button always says what will happen. */
    const mark = (n) => { const rest = filings.length - n; return !many || !n ? `Mark ${word}` : !rest ? `Mark all ${num(n)} ${word}` : `Mark ${num(n)} ${word}, leave ${num(rest)} open`; };
    const sync = (e) => {
      if (e?.target.id === "filedAll") seen().forEach((b) => (b.checked = e.target.checked));
      if (e && e.target !== find) said = "";
      const n = picked().length, all = $("#filedAll"), here = seen(), on = here.filter((b) => b.checked).length;
      if (all) { all.checked = !!here.length && on === here.length; all.indeterminate = on > 0 && on < here.length; }
      $("#filedCount").textContent = said;
      $("#filedNames").innerHTML = many && n ? naming(picked()) : "";
      go.disabled = !n; go.textContent = mark(n);
      dlg.classList.toggle("is-except", mode === "except");
    };
    /** Turned round, the same ones are filed as before: what was ticked is now not, and the other way. With nothing ticked yet, nothing is. */
    const turn = (to) => {
      if (to === mode) return;
      if (ticks().some((b) => b.checked)) ticks().forEach((b) => (b.checked = !b.checked));
      mode = to; said = "";
      paintMode(); sync();
    };
    const paintMode = () => $$("button", seg).forEach((b) => b.setAttribute("aria-checked", String(b.dataset.mode === mode)));
    const onSeg = (e) => { const b = e.target.closest("#filedSeg button"); if (b) turn(b.dataset.mode); };
    const onArrows = (e) => { if (/^Arrow(Left|Right)$/.test(e.key) && e.target.closest("#filedSeg")) { e.preventDefault(); turn(mode === "only" ? "except" : "only"); $("[aria-checked=true]", seg).focus(); } };
    paintMode();
    /** Typing hides the others and keeps every tick. */
    const filter = () => {
      const q = find.value.trim().toLowerCase();
      lines().forEach((el, i) => (el.hidden = !!q && !`${filings[i].clientName} ${N.withPeriod(filings[i])}`.toLowerCase().includes(q)));
      const n = seen().length;
      $("#filedAllSay").textContent = !q ? `All ${num(filings.length)}` : n ? `All ${num(n)} shown` : "No client matches";
      $("#filedAll").disabled = !n;
      sync();
    };
    let last = null;  // where a range started
    const labelAt = (b) => { const f = filings[Number(b.dataset.i)]; return people ? f.clientName : N.withPeriod(f); };
    const onKeys = (e) => {
      if (e.target === find && e.key === "Enter") {
        e.preventDefault();
        const q = find.value.trim().toLowerCase(), here = q ? seen() : [], same_ = here.filter((x) => labelAt(x).toLowerCase() === q), b = here.length === 1 ? here[0] : same_.length === 1 ? same_[0] : null;
        if (b) {   // it only ever adds a tick: a name typed twice doesn't take it off again
          said = b.checked ? `${labelAt(b)} is ticked already` : mode === "only" ? `${labelAt(b)} will be marked ${word}` : `${labelAt(b)} stays open`;
          b.checked = true; last = b; find.value = "";
          filter(); b.closest(".fl").scrollIntoView({ block: "nearest" });
        } else if (here.length) {
          said = `${plural(here.length, people ? "client matches" : "filing matches", people ? "clients match" : "filings match")}. Pick one.`;
          sync(); here[0].focus();
        }
      } else if (many && (e.key === "ArrowDown" || e.key === "ArrowUp") && (e.target === find || e.target.type === "checkbox")) {
        const bs = [...($("#filedAll") ? [$("#filedAll")] : []), ...seen()], i = bs.indexOf(e.target), to = i < 0 ? (e.key === "ArrowDown" ? bs[1] : null) : bs[i + (e.key === "ArrowDown" ? 1 : -1)] || (long && i === 0 ? find : null);
        e.preventDefault(); to?.focus();
      }
    };
    const onRange = (e) => {
      const b = e.target.closest("[data-i]");
      if (!b) return;
      const bs = seen(), a = bs.indexOf(last), z = bs.indexOf(b);
      if (e.shiftKey && a >= 0) { bs.slice(Math.min(a, z), Math.max(a, z) + 1).forEach((x) => (x.checked = b.checked)); getSelection().removeAllRanges(); }
      last = b;
    };
    /** A number typed for a client says that one has been filed. */
    const typed = (e) => {
      const b = many && e.target.dataset.ack && e.target.value.trim() && $(`#filedList [data-i="${e.target.dataset.ack}"]`);
      if (b && b.checked !== (mode === "only")) { b.checked = mode === "only"; sync(); }
    };
    const onType = (e) => (e.target === find ? filter() : typed(e));
    N.valid($("#filedOn"));
    err.hidden = true; sync();
    dlg.showModal();
    (!many ? $("[data-ack]", dlg) || go : long ? find : ticked === true ? go : $("#filedAll")).focus();
    return new Promise((resolve) => {
      let answer = null, saving = false;
      const submit = async (e) => {
        e.preventDefault();
        if (saving) return;
        fixYear($("#filedOn"));
        const on = $("#filedOn").value, list = picked();
        const fail = (t) => { err.textContent = t; err.hidden = false; };
        const wrong = !on || oddDate($("#filedOn")) ? `Enter the date it was ${word}.` : on > S.boot.today ? "That date is in the future." : "";
        if (!N.invalid(dlg, wrong ? [[$("#filedOn"), wrong]] : [])) return;
        saving = true;
        const free = N.hold(go);
        const acks = list.map((f) => $(`#filedList [data-ack="${filings.indexOf(f)}"]`)?.value.trim() || "");
        try {
          const res = await N.call("set_filings", list.map((f) => ({ clientId: f.clientId, key: f.key })), { state: "filed", filedOn: on });
          const lost = [];
          for (const [i, f] of list.entries()) {
            if (acks[i]) try { await N.call("set_filing", f.clientId, f.key, { ack: acks[i] }); } catch { lost.push(`${acks[i]} for ${f.clientName}`); }
          }
          const saved = list.map((f, i) => ({ ...f, state: "filed", filedOn: on, ack: acks[i] || f.ack }));
          answer = { filings: saved, undo: res.undo };
          if (home_) keep(saved);
          done?.(saved);
          dlg.close();
          if (lost.length) N.toast(`Marked filed, but these numbers were not saved: ${lost.join(", ")}. Add them in the calendar.`, { bad: true, ms: 20000 });
          else N.toast(many ? `${plural(list.length, tasks ? "item" : "filing")} marked ${word}${list.length < filings.length ? `, ${num(filings.length - list.length)} left open` : ""}.` : `${tasks ? "Done" : "Filed"} for ${f0.clientName}.`, { undo: res.undo && (async () => {
            try { await N.call("undo", res.undo); saved.forEach((f) => kept.delete(idOf(f))); undone?.(saved); N.toast("Undone.", { ms: 2500 }); }
            catch (x) { N.toast(`Not undone. ${x.message}`, { bad: true }); }
            N.changed();
          }), keep: true });
          N.changed();
        } catch (x) { fail(`Not saved. ${x.message}`); }
        saving = false; free();
      };
      const form = $("#filedForm"), closed = () => {
        form.removeEventListener("submit", submit); dlg.removeEventListener("change", sync); dlg.removeEventListener("input", onType); dlg.removeEventListener("keydown", onKeys); dlg.removeEventListener("click", onRange); dlg.removeEventListener("click", onSeg); dlg.removeEventListener("keydown", onArrows); dlg.removeEventListener("close", closed);
        resolve(answer);
      };
      form.addEventListener("submit", submit); dlg.addEventListener("change", sync); dlg.addEventListener("input", onType); dlg.addEventListener("keydown", onKeys); dlg.addEventListener("click", onRange); dlg.addEventListener("click", onSeg); dlg.addEventListener("keydown", onArrows); dlg.addEventListener("close", closed);
    });
  }

  function init() {
    const el = box();
    el.addEventListener("click", onClick);
    el.addEventListener("change", onTick);
    el.addEventListener("input", onFind);
    let was = 0;
    const again = debounce(() => S.view === "today" && home && !welcoming() && repaint("today", paint), 80);  // more or fewer names fit on a line
    new ResizeObserver(() => { const w = el.clientWidth; if (w && was && w !== was) again(); if (w) was = w; }).observe(el);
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
