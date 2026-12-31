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
      for (const r of home.updates || []) { const had = S.other.get(r.uid); S.other.set(r.uid, had ? Object.assign(had, r) : r); }
      S.todayRows = [...forClients(), ...others()];
    }
    paintNav();
    const wait = pressedAt + 450 - Date.now(), show = () => S.view === "today" && repaint("today", paint);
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
    const f = g.filings[0], open = g.filings.filter((x) => !isFiled(x)), cls = gold ? "btn btn-gold" : "btn btn-quiet btn-small", say = gold ? ` data-g="${esc(g.id)}" title="${esc(f.name)}"` : "";
    if (unsure(f)) return `<button class="${cls}" data-act="open"${say}>${gold ? "Answer questions" : "Check"}</button>`;
    if (open.length === 1 && g.filings.length === 1 && f.jobId) return gold ? `<button class="${cls}" data-work="open" data-id="${esc(f.jobId)}" title="${esc(f.name)}">Continue</button>` : Work.goBtn(f.jobId);
    return `<button class="${cls}" data-act="file"${say}>${Filings.verb(f)}</button>`;
  }
  function filingRow(g) {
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
      <div><button class="t" data-act="update">${esc(u.title)}</button>
        ${!cl.length ? "" : wide.has(u.uid) ? `<div class="s">${who.map(whoBtn).join("")}<button class="linkish" data-act="less" aria-expanded="true">Show fewer</button></div>` : whoLine(who)}</div>
      <div class="r">${marks}</div></div>`;
  }

  /* ---------- hero ---------- */
  const stillOpen = (name) => section(name).filter((f) => !isFiled(f));
  const count = (gs) => gs.reduce((n, g) => n + g.filings.length, 0);
  /** What comes first: {when, n, top, one}: top is the user's own work first, then most clients; one: it is the only one. null when no filing is due this week. */
  function lead() {
    const of = (when, gs) => ({ when, n: count(gs), one: gs.length === 1, top: [...gs].sort((x, y) => areaAt(x.filings[0]) - areaAt(y.filings[0]) || y.filings.length - x.filings.length)[0] });
    const late = grouped(stillOpen("overdue")), now = grouped(stillOpen("today")), week = grouped(stillOpen("week"));
    if (late.length) return of("Overdue", late);
    if (now.length) return of("Due today", now);
    if (!week.length) return null;
    const day = week[0].filings[0].due, n = daysUntil(day);
    return of(n === 1 ? "Due tomorrow" : n === 7 ? "Due in 7 days" : `Due on ${DAYS_LONG[parseISO(day).getDay()]}`, week.filter((g) => g.filings[0].due === day));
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
    if (top) return `${top.when}: ${top.one ? top.top.filings[0].name : plural(top.n, "filing")}`;
    const ask = grouped(toCheck()).length;
    if (ask) return `${plural(ask, "filing")} to check: ${ask === 1 ? "does it" : "do they"} apply?`;  // not "nothing due": that is not known yet
    const next = stillOpen("next")[0];
    if (next) return `Nothing due this week. Next: ${next.name}, ${N.fmtDate(next.due, "short")}`;
    const fresh = home.counts?.new || 0;
    return home.counts?.clients ? "Nothing is due" : fresh ? `${plural(fresh, "new update")} to look at` : "You are up to date";
  }
  /** The first filing, what for today still needs an answer, then the day and the new updates, quieter. */
  function subline(top, end) {
    const next = end && (top?.top.filings[0] || stillOpen("next")[0]), rel = next && N.relDay(daysUntil(next.due));
    const first = next ? `Next: ${next.name}, ${rel[0].toLowerCase()}${rel.slice(1)}` : top && !end ? `${top.one ? "" : `${top.top.filings[0].name}, `}${clientsOf(top.top)}` : "";
    const ask = top && !end ? askToday() : [];
    return `${first ? `<b>${esc(first)}</b> ` : ""}${ask.length ? `<button class="linkish" data-act="open" data-g="${esc(grouped(ask)[0].id)}">${ask.length === 1 ? "1 more for today: does it apply?" : `${num(ask.length)} more for today: do they apply?`}</button> ` : ""}<span>${esc(news())}</span>`;
  }
  function news() {
    const d = parseISO(S.boot.today), c = home.counts || {}, day = `${DAYS_LONG[d.getDay()]}, ${d.getDate()} ${MONTHS_LONG[d.getMonth()]}.`;
    const n = S.hasHistory ? S.newOpen : c.new, mine = S.hasHistory ? Math.min(n, forClients().filter((u) => u.new && isOpen(u)).length) : c.forClients;  // the number in the rail
    if (!S.boot.lastRun) return `${day} Fetch updates to see what the regulators have published.`;
    if (!n) return `${day} No new updates${c.new ? " left to look at" : " since the last fetch"}.`;
    if (!c.clients) return day;  // the headline has the number
    return `${day} ${plural(n, "new update")}${mine ? `, ${num(mine)} of them may affect your clients` : ", none matched to your clients"}.`;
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
    const act = !S.boot.lastRun ? fetchBtn() : end ? N.stamp("done", end.fresh) : top ? doBtn(top.top, true) : ask ? doBtn(ask, true) : fetchBtn();
    return `<header class="hero"><div class="hero-t"><div><h1>${esc(headline(top, end))}</h1><p>${subline(top, end)}</p></div>${act}</div>${home.counts?.clients ? strip() : ""}</header>`;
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
    const jobs = home.work || [], open = home.workCount || jobs.length, shown = jobs.slice(0, 3);
    const notices = (jobs.length ? sec("Open notices", open > shown.length ? `<button class="linkish" data-work="list">Show all ${num(open)}</button>` : plural(open, "notice"), shown.map((j) => Work.row(j)).join("")) : "")
      + (jobs.length || home.counts?.clients ? Work.tray(true) : "");  // without either it stands on top, in full
    let html = "";
    if (!home.counts?.clients) {
      html = notices + sec("Filings", "", `<p class="note">Add a client to see what they must file and by when. <button class="linkish" data-act="add">Add a client</button> or <button class="linkish" data-act="import">import a list from Excel</button>.</p>`);
    } else {
      if (late.length) html += sec("Overdue", countOf(late), late.map(filingRow).join(""), true);
      if (now.length) html += sec("Due today", countOf(now), now.map(filingRow).join(""));
      if (week.length) html += sec("This week", countOf(week), week.map(filingRow).join(""));
      if (none) {
        const next = grouped(section("next")).slice(0, 5);
        html += sec("Next up", "", next.length ? next.map(filingRow).join("") : `<p class="note">No filings are coming up. Open a client and check that its details are filled in.</p>`);
      }
      html += `<p class="note is-guide">Dates are a guide. Confirm them on the official site before you file.</p>${notices}`;
      if (check.length) html += sec("Check if these apply", `<button class="linkish" data-act="clients">Answer in Clients</button>`,
        check.slice(0, 4).map(filingRow).join("") + (check.length > 4 ? `<p class="note">And ${num(check.length - 4)} more. A few yes or no answers about each client settle them.</p>` : ""));
    }
    if (fc.length) html += sec(fc.some(isOpen) ? "New for your clients" : "Lately for your clients", plural(fc.length, "update"), fc.map(updateRow).join(""));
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
    if (mark) $$("[data-act]", el).find((b) => b.dataset.act === mark[2] && b.dataset.id === mark[3] && b.classList.contains("btn-gold") === mark[4] && b.closest("[data-g]")?.dataset.g === mark[1] && b.closest("[data-uid]")?.id === mark[0])?.focus({ preventScroll: true });
    if (S.sel) $(`[data-uid="${CSS.escape(S.sel)}"]`, el)?.classList.add("is-selected");
    kept.forEach((k) => (k.fresh = false));
  }

  /** Which: the clients ticked in the row, or null to ask in the sheet. */
  async function fileRow(g, which = null, from = null) {
    const open = which || g.filings.filter((f) => !isFiled(f)), inHead = from?.classList.contains("btn-gold");
    const where = LISTS.find((n) => section(n).some((f) => idOf(f) === idOf(open[0])));
    const res = await markFiled(open, {
      ticked: !!which,
      done: (saved) => { pressedAt = Date.now(); saved.forEach((f) => { kept.set(idOf(f), { f, from: where, fresh: true }); wide.get(g.id)?.picks.delete(idOf(f)); }); paint(); },
      undone: (saved) => saved.forEach((f) => kept.delete(idOf(f))),
    });
    if (S.view === "today") focusAfter(g.id, res, inHead);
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
  const findGroup = (id) => [...LISTS.flatMap((n) => grouped(section(n))), ...grouped(toCheck())].find((x) => x.id === id);
  async function onClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b) { const u = e.target.closest("[data-uid]"); if (u) select(u.dataset.uid, { open: true }); return; }
    const act = b.dataset.act, gid = b.closest("[data-g]")?.dataset.g, uid = b.closest("[data-uid]")?.dataset.uid;
    const g = gid && findGroup(gid);
    if (act === "update") select(uid, { open: true });
    else if (act === "client") N.go("clients", { id: S.other.get(uid)?.clients?.find((c) => String(c.id) === b.dataset.id)?.id ?? g?.filings.find((f) => String(f.clientId) === b.dataset.id)?.clientId });
    else if (act === "open" && unsure(g.filings[0]) && g.filings.length > 1) { const f = g.filings[0]; N.go("calendar", { date: f.due, group: `${f.ruleId}|${f.period}|${f.due}|true` }); }  // answer for all of them in one place
    else if (act === "open") N.go("calendar", { key: g.filings[0].key, clientId: g.filings[0].clientId, date: g.filings[0].due });
    else if (act === "day") { const f = (home.strip.find((x) => x.date === b.dataset.date)?.filings || [])[0]; N.go("calendar", { date: b.dataset.date, key: f?.key, clientId: f?.clientId }); }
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
    else if (act === "clients") N.go("clients");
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
      top.innerHTML = `<label class="field" id="filedFindBox"><span>Find a client</span><input type="search" id="filedFind" autocomplete="off" spellcheck="false" placeholder="Type a name, Enter ticks it"></label>`;
      top.append($("#filedOn").closest("label"));
      const said = document.createElement("span");
      said.id = "filedCount"; said.className = "filed-count"; said.setAttribute("role", "status");
      $("#filedCancel").before(said);
    }
    return $("#filedFind");
  }
  /** Ask when it was filed and under what number, then save. Resolves to {filings, undo}, or null if cancelled.
      ticked: the user has already picked these. Otherwise nothing is ticked: filed for one client is not filed for all. */
  function markFiled(filings, { done, undone, ticked = true } = {}) {
    const dlg = $("#filed"), many = filings.length > 1, f0 = filings[0], names = [...new Set(filings.map((f) => f.name))];
    const who = [...new Set(filings.map((f) => f.clientId))], tasks = filings.every((f) => f.task), word = tasks ? "done" : "filed";
    const mark = (n) => `Mark ${n ? `${num(n)} ` : ""}${word}`;
    const find = sheetTop(), long = many && filings.length > FIND_FROM;
    find.value = ""; $("#filedFindBox").hidden = !long; $("#filedTop").classList.toggle("has-find", long); dlg.classList.toggle("is-many", many);
    $("#filedOnLabel").textContent = tasks ? "Done on" : "Filed on";
    $("#filedHead").textContent = names.length === 1 ? names[0] : plural(filings.length, "filing");
    $("#filedSub").textContent = many ? (names.length === 1 && who.length > 1 ? `Tick the clients it has been ${word} for.` : `${who.length === 1 ? `${f0.clientName}. ` : ""}Tick what has been ${word}.`) : `${f0.clientName}. Due ${N.fmtDate(f0.due)}.`;
    const same = (k) => filings.every((f) => f[k] === f0[k]);  // which month's return this is, when it is one return
    if (many && names.length === 1 && same("period")) $("#filedSub").prepend(`${[...N.unsaid(f0, f0.form, f0.period), same("due") && `due ${N.fmtDate(f0.due, "short")}`].filter(Boolean).join(", ")}. `);
    $("#filedOn").value = $("#filedOn").max = S.boot.today;
    $("#filedList").innerHTML = (many ? `<div class="fl is-all"><label><input type="checkbox" id="filedAll"><span id="filedAllSay">All ${num(filings.length)}</span></label></div>` : "") + filings.map((f, i) => (many
      ? `<div class="fl"><label><input type="checkbox" data-i="${i}"${ticked ? " checked" : ""}>${who.length > 1 ? `${N.monogram({ id: f.clientId, name: f.clientName })}<span>${esc(f.clientName)}${names.length > 1 ? `<small>${esc(N.withPeriod(f))}</small>` : ""}</span>` : `<span>${esc(N.withPeriod(f))}<small>Due ${esc(N.fmtDate(f.due, "short"))}</small></span>`}</label>
          ${f.task ? "" : `<input data-ack="${i}" aria-label="${esc(ackName(f))} for ${esc(f.clientName)}" placeholder="${esc(ackName(f))}" autocomplete="off" spellcheck="false">`}</div>`
      : f.task ? "" : `<label class="field"><span>${esc(ackName(f))} <em>optional, you can add it later</em></span><input data-ack="0" autocomplete="off" spellcheck="false"></label>`)).join("");
    const err = $("#filedError"), go = $("#filedGo");
    const picked = () => (many ? filings.filter((_, i) => $(`#filedList [data-i="${i}"]`).checked) : filings);
    const ticks = () => $$("#filedList [data-i]"), lines = () => $$("#filedList .fl:not(.is-all)"), seen = () => ticks().filter((b) => !b.closest(".fl").hidden);
    const sync = (e) => {
      if (e?.target.id === "filedAll") seen().forEach((b) => (b.checked = e.target.checked));
      const n = picked().length, all = $("#filedAll"), here = seen(), on = here.filter((b) => b.checked).length;
      if (all) { all.checked = !!here.length && on === here.length; all.indeterminate = on > 0 && on < here.length; }
      $("#filedCount").textContent = many ? `${num(n)} of ${num(filings.length)} ticked` : "";
      go.disabled = !n; go.textContent = mark(many ? n : 0);
    };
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
    const onKeys = (e) => {
      if (e.target === find && e.key === "Enter") {
        e.preventDefault();
        const b = find.value.trim() && seen()[0];
        if (b) { b.checked = true; last = b; find.value = ""; filter(); b.closest(".fl").scrollIntoView({ block: "nearest" }); }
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
      if (b && !b.checked) { b.checked = true; sync(); }
    };
    const onType = (e) => (e.target === find ? filter() : typed(e));
    N.valid($("#filedOn"));
    err.hidden = true; sync();
    dlg.showModal();
    (!many ? $("[data-ack]", dlg) || go : long ? find : ticked ? go : $("#filedAll")).focus();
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
          }), keep: true });
          N.changed();
        } catch (x) { fail(`Not saved. ${x.message}`); }
        saving = false; go.disabled = false;
      };
      const form = $("#filedForm"), closed = () => {
        form.removeEventListener("submit", submit); dlg.removeEventListener("change", sync); dlg.removeEventListener("input", onType); dlg.removeEventListener("keydown", onKeys); dlg.removeEventListener("click", onRange); dlg.removeEventListener("close", closed);
        resolve(answer);
      };
      form.addEventListener("submit", submit); dlg.addEventListener("change", sync); dlg.addEventListener("input", onType); dlg.addEventListener("keydown", onKeys); dlg.addEventListener("click", onRange); dlg.addEventListener("close", closed);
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
