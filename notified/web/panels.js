/* Sources, Digest and Settings. Loaded after app.js, which owns S, the helpers and the register.
   app.js calls Panels.init() once the page has booted, show(view) when a view opens and refresh() after a theme change. */
"use strict";

window.Panels = (() => {
  const check = (box, fn) => $$("button", box).forEach((b) => b.setAttribute("aria-checked", String(fn(b))));
  const allSources = () => S.boot.groups.flatMap((g) => g.sources);
  const today = () => parseISO(S.boot.today);
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

  /** "Today, 16:54", "28 Dec", "28 Dec 2025": as short as it can be without being ambiguous. */
  function when(s) {
    if (!s) return "";
    const d = parseISO(s.slice(0, 10)), diff = Math.round((today() - d) / 86400000);
    if (diff === 0) return s.length > 10 ? `Today, ${s.slice(11, 16)}` : "Today";
    if (diff === 1) return "Yesterday";
    return d.getFullYear() === today().getFullYear() ? shortDate(d).replace(/ \d{4}$/, "") : shortDate(d);
  }

  /* ---------------- sources ---------------- */
  let health = {}, onlyFailing = false, kept = new Set();
  const isFailing = (s) => s.on && health[s.id]?.state === "error";
  const isPartial = (s) => s.on && health[s.id]?.state === "partial";  // some of it was read, and kept
  const needsLook = (s) => isFailing(s) || isPartial(s);
  const srcLabel = (s) => s.name.replace(`${s.regulator} - `, "").replace(/\s*\(via [^)]*\)/, "");

  /** Python's exception text means nothing to the reader; say what happened. The original stays in the tooltip. */
  function reason(err) {
    const e = String(err || "");
    if (/timed? ?out/i.test(e)) return "The site took too long to answer.";
    if (/\b(401|403|406|429)\b|forbidden|captcha|too many requests/i.test(e)) return "The site refused the request.";
    if (/\b404\b|not found/i.test(e)) return "The page has moved or been removed.";
    if (/\b5\d\d\b/.test(e)) return "The site returned a server error.";
    if (/ssl|certificate/i.test(e)) return "The site's security certificate was rejected.";
    if (/connect|resolve|network|proxy|dns|remote end/i.test(e)) return "The site could not be reached.";
    return "The page could not be read. Its layout may have changed.";
  }

  async function loadHealth() {
    try { health = (await S.api.source_health()) || {}; } catch { health = {}; }
    renderSources();
    renderLastRun();
  }

  function sourceRow(s) {
    const h = health[s.id] || { state: "never" }, bad = isFailing(s), part = isPartial(s);
    const via = s.name.match(/\(via ([^)]*)\)/);
    const never = h.state === "never";
    const checked = h.lastOk ? when(h.lastOk) : bad ? "Never" : "–";
    const err = bad ? `<p class="src-err" title="${esc(h.lastError)}">Not read ${esc(when(h.lastErrorAt).replace(/^[TY]/, (c) => c.toLowerCase()))}. ${reason(h.lastError)}</p>`
      : part ? `<p class="src-err" title="${esc(h.lastError)}">Partly read at the last check. New entries were kept, but some may be missing.</p>` : "";
    return `<div class="src${bad ? " is-failing" : part ? " is-partial" : ""}${s.on ? "" : " is-off"}" style="--tab:${tabColor(s.regulator)};--lines:${1 + (bad || part) + !!s.note}">
      <span class="tab"></span>${err}
      <label class="name" for="s_${esc(s.id)}"><span>${esc(srcLabel(s))}</span><small>${esc(s.regulator)}${via ? `<i>, via ${esc(via[1])}</i>` : ""}</small>${s.highVolume ? `<span class="pill">High volume</span>` : ""}</label>
      <span class="when">${checked}</span>
      <span class="when">${h.lastItem ? when(h.lastItem) : never ? "–" : "None yet"}</span>
      <span class="site">${s.homepage ? `<button type="button" class="linkish" data-site="${esc(s.id)}" aria-label="Open site: ${esc(s.name)}">Open site</button>` : ""}</span>
      <input type="checkbox" class="switch" id="s_${esc(s.id)}" data-src="${esc(s.id)}" ${s.on ? "checked" : ""}>
      ${s.note ? `<p class="src-note">${esc(s.note)}</p>` : ""}
    </div>`;
  }

  function renderSources() {
    const box = $("#sources"), q = $("#srcQ").value.trim(), ql = q.toLowerCase();
    const pdf = new Set(S.boot.pdfRegulators);
    const focus = box.contains(document.activeElement) ? document.activeElement : null;  // the re-render would drop it
    const mark = focus && ["src", "group", "pdf", "site"].filter((k) => focus.dataset[k]).map((k) => [k, focus.dataset[k]])[0];
    const all = allSources(), nOn = all.filter((s) => s.on).length, failing = all.filter(isFailing), look = all.filter(needsLook);
    let html = "";
    for (const g of S.boot.groups) {
      const rows = g.sources.filter((s) => (!ql || `${s.name} ${s.regulator} ${g.name}`.toLowerCase().includes(ql))
        && (!onlyFailing || needsLook(s) || kept.has(s.id)));
      if (!rows.length) continue;
      const on = g.sources.filter((s) => s.on).length, full = on === g.sources.length;
      html += `<section class="group">
        <div class="group-head"><h2>${esc(g.name)}</h2><span class="count">${on} of ${g.sources.length} on</span>
          <input type="checkbox" class="switch${on && !full ? " is-mixed" : ""}" data-group="${esc(g.name)}" ${full ? "checked" : ""} aria-label="All ${esc(g.name)} sources"></div>
        ${rows.map(sourceRow).join("")}
        ${onlyFailing ? "" : `<div class="pdfs"><span>Save PDFs for</span>${g.regulators.map((r) =>
          `<label><input type="checkbox" class="switch switch-sm" data-pdf="${esc(r)}" ${pdf.has(r) ? "checked" : ""}>${esc(r)}</label>`).join("")}</div>`}
      </section>`;
    }
    const checked = Object.values(health).some((h) => h.state !== "never");
    box.innerHTML = html || `<div class="card no-match"><h3>${q ? "No source matches" : "Nothing needs attention"}</h3><p>${
      q ? `Nothing here is called “${esc(q)}”.` : checked ? "Every source that is switched on was read at its last check."
        : "Sources have not been checked yet. Fetch updates to see how each one is doing."}</p>${q ? `<button class="btn btn-quiet" id="srcClear">Clear filters</button>` : ""}</div>`;
    if ($("#srcClear")) $("#srcClear").onclick = () => { const el = $("#srcQ"); el.value = ""; el.dispatchEvent(new Event("input", { bubbles: true })); el.focus(); };
    $("#srcCols").hidden = !html;
    $$(".is-mixed", box).forEach((el) => (el.indeterminate = true));  // the look alone would be read out as "off"
    if (mark) $$(`[data-${mark[0]}]`, box).find((el) => el.dataset[mark[0]] === mark[1])?.focus({ preventScroll: true });

    const nav = $("#navSources");
    nav.textContent = failing.length ? `${failing.length} failing` : "";
    nav.classList.toggle("is-bad", failing.length > 0);
    nav.parentElement.title = failing.length ? `${plural(failing.length, "source")} could not be read at the last check` : `${nOn} of ${all.length} sources switched on`;
    $("#srcCount").textContent = look.length; $("#srcCount").hidden = !look.length;
    check($("#srcSeg"), (b) => (b.dataset.show === "failing") === onlyFailing);
    $("#srcSub").textContent = `${nOn} of ${all.length} sources switched on.` +
      (S.boot.pdfRegulators.length ? ` PDFs are saved for ${S.boot.pdfRegulators.join(", ")}.` : " No PDFs are being saved.");
  }

  let lastSaved = null, saveNo = 0;  // lastSaved: the switches as they were last saved
  const switches = () => ({ on: new Set(allSources().filter((s) => s.on).map((s) => s.id)), pdf: [...S.boot.pdfRegulators] });
  async function saveSources() {
    const no = ++saveNo, now = switches();
    renderSources();
    renderLastRun();
    try { await S.api.save_selection([...now.on], now.pdf); lastSaved = now; return true; }
    catch (e) {
      if (no === saveNo) {  // else a later change is on its way with all of this one in it
        allSources().forEach((s) => (s.on = lastSaved.on.has(s.id)));
        S.boot.pdfRegulators = [...lastSaved.pdf];
        renderSources();
        renderLastRun();
        N.toast(`Not saved. ${e.message}`, { bad: true });
      }
      return false;
    }
  }
  async function switchAll(on) {
    const was = new Set(allSources().filter((s) => s.on).map((s) => s.id));
    allSources().forEach((s) => (s.on = on));
    if (!(await saveSources())) return;
    N.toast(`Every source is switched ${on ? "on" : "off"}.`, { keep: true, undo: async () => {
      allSources().forEach((s) => (s.on = was.has(s.id)));
      if (!(await saveSources())) throw new Error("The switches are as they were.");
    } });
  }
  function filterFailing(on) {
    onlyFailing = on;
    kept = new Set(on ? allSources().filter(needsLook).map((s) => s.id) : []);  // switching one off must not make it vanish
    $("#sources").scrollTop = 0;
    renderSources();
  }

  function bindSources() {
    lastSaved = switches();
    $("#sources").addEventListener("change", (e) => {
      const t = e.target;
      if (t.dataset.src) allSources().find((s) => s.id === t.dataset.src).on = t.checked;
      else if (t.dataset.group) S.boot.groups.find((g) => g.name === t.dataset.group).sources.forEach((s) => (s.on = t.checked));
      else if (t.dataset.pdf) {
        const set = new Set(S.boot.pdfRegulators);
        t.checked ? set.add(t.dataset.pdf) : set.delete(t.dataset.pdf);
        S.boot.pdfRegulators = [...set];
      }
      saveSources();
    });
    $("#sources").addEventListener("click", (e) => {
      const b = e.target.closest("[data-site]");
      if (b) S.api.open_url(allSources().find((s) => s.id === b.dataset.site).homepage);
    });
    $("#srcQ").addEventListener("input", renderSources);
    $("#srcQ").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.target.value = ""; renderSources(); } });
    $("#srcAll").onclick = () => switchAll(true);
    $("#srcNone").onclick = () => switchAll(false);
    $$("#srcSeg button").forEach((b) => (b.onclick = () => filterFailing(b.dataset.show === "failing")));
  }

  /* ---------------- digest ---------------- */
  let preset = "", only = "all", previewNo = 0, creating = false, canCreate = false, dBad = [];
  /** What is wrong with a period, as N.invalid() wants it. Said in the preview at once, and at the boxes when the button is pressed. */
  function periodFaults(from, to) {
    const bad = [];
    for (const [el, text] of [[$(from), "Pick a start date."], [$(to), "Pick an end date."]]) if (oddDate(el)) bad.push([el, "Check the date."]); else if (!el.value) bad.push([el, text]);
    if (!bad.length && $(from).value > $(to).value) bad.push([$(to), "This is before the start date."]);
    return bad;
  }
  const PRESETS = {
    week: () => [addDays(today(), -7), today()],
    month: () => [new Date(today().getFullYear(), today().getMonth(), 1), today()],
    lastMonth: () => [new Date(today().getFullYear(), today().getMonth() - 1, 1), new Date(today().getFullYear(), today().getMonth(), 0)],
    fy: () => [new Date(today().getFullYear() - (today().getMonth() < 3 ? 1 : 0), 3, 1), today()],
  };
  const pickedRegs = () => $$("#dRegs .chip[aria-pressed='true']").map((b) => b.dataset.r);

  function setPreset(name) {
    preset = name;
    if (name) { const [a, b] = PRESETS[name](); $("#dFrom").value = iso(a); $("#dTo").value = iso(b); N.valid($("#dFrom")); N.valid($("#dTo")); }
    check($("#dPreset"), (b) => b.dataset.p === name);
  }
  function setOnly(v) { only = v; check($("#dOnly"), (b) => b.dataset.only === v); preview(); }
  function syncGo() { $("#dGo").disabled = creating || !(canCreate || dBad.length); }

  /* a digest for one client, or one PDF for each of several */
  let mode = "", stood = false, who = "one", cdPreset = "month", clients = [], cdNo = 0, cdReady = false, cdBusy = false, cdBad = [];
  const ticked = new Set();   // ids chosen under "Several". It stays while the app is open, as the client does
  const DEFAULT_MSG = "Please find below the updates that affect you, and the dates coming up.";
  const oneClient = () => clients.find((c) => String(c.id) === $("#cdClient").value);
  const chosen = () => (who === "all" ? clients : who === "several" ? clients.filter((c) => ticked.has(c.id)) : [oneClient()].filter(Boolean));
  function setMode(m) {
    mode = m;
    const none = !clients.length, forOne = m === "client";
    check($("#dMode"), (b) => b.dataset.mode === m);
    $("#digestAll").hidden = forOne;
    $("#cd").hidden = !forOne || none;
    $("#cdEmpty").hidden = !forOne || !none;
    $("#cdGo").hidden = !forOne || none;
    $("#dGo").hidden = forOne;
    paintSub();
    if (!forOne) prepAll(); else if (!none) prepClient();
  }
  function paintSub() {
    const on = chosen();
    $("#digestSub").textContent = mode !== "client" ? "One PDF of the period's updates, grouped by topic, for a partner or the team."
      : on.length === 1 ? `One PDF for ${on[0].name}, with only what affects them.`
      : on.length ? `${plural(on.length, "PDF")}, one for each client, with only what affects them.` : "One PDF per client, with only what affects them.";
  }
  function setCdPreset(p) {
    cdPreset = p;
    if (p) { const [a, b] = PRESETS[p](); $("#cdFrom").value = iso(a); $("#cdTo").value = iso(b); N.valid($("#cdFrom")); N.valid($("#cdTo")); }
    check($("#cdPreset"), (b) => b.dataset.p === p);
  }
  function setWho(w) {
    who = w;
    check($("#cdWho"), (b) => b.dataset.who === w);
    $("#cdOne").hidden = w !== "one";
    $("#cdSeveral").hidden = w !== "several";
    if (w === "several") { if (!ticked.size && oneClient()) ticked.add(oneClient().id); paintTicks(); }
  }
  async function prepDigest(opts) {
    let error = null;
    try { clients = (await N.call("clients")).clients || []; } catch (e) { clients = []; error = e; }
    if (S.view !== "digest") return;
    const empty = (head, text, label, run) => { $("#cdEmpty").innerHTML = `<h2>${head}</h2><p>${esc(text)}</p><button class="btn">${label}</button>`; $("#cdEmpty button").onclick = run; };
    if (error) {   // what was chosen stays, for when they can be read again
      empty("Your clients couldn't be read", error.message, "Try again", () => prepDigest(opts));
      return setMode(opts?.clientId !== undefined || opts?.clientIds?.length ? "client" : mode || "client");
    }
    const sel = $("#cdClient"), was = opts?.clientId ?? sel.value;
    clients.sort((a, b) => byName(a.name, b.name));
    sel.innerHTML = clients.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
    if ([...sel.options].some((o) => o.value === String(was))) sel.value = String(was);
    const there = new Set(clients.map((c) => c.id)), owners = [...new Set(clients.map((c) => c.owner).filter(Boolean))].sort(byName);
    ticked.forEach((id) => there.has(id) || ticked.delete(id));
    fillSelect($("#cdOwner"), owners, "Everyone");
    $("#cdOwner").hidden = !owners.length;
    $("#cdAll").textContent = `All ${clients.length.toLocaleString("en-IN")}`;
    $("#cdWho").parentElement.hidden = clients.length < 2;
    if (opts?.clientIds?.length) { ticked.clear(); opts.clientIds.forEach((id) => there.has(id) && ticked.add(id)); }
    setWho(opts?.clientId !== undefined || clients.length < 2 ? "one" : opts?.clientIds?.length ? "several" : who);
    said("");
    empty("Add a client first", "A client digest lists only the updates and dates that affect one client.", "Add a client", () => N.clientForm());
    const kept = !stood && mode;
    setMode(opts?.clientId !== undefined || opts?.clientIds?.length ? "client" : kept || (clients.length ? "client" : "all"));
    stood = !kept && !clients.length;   // "All updates" only for want of clients: chosen afresh once there are some
  }
  /** The tick list, narrowed by the find box and the owner. What is ticked stays ticked when it is not shown. */
  const listed = () => { const q = $("#cdFind").value.trim().toLowerCase(), o = $("#cdOwner").value; return clients.filter((c) => c.name.toLowerCase().includes(q) && (!o || (c.owner && sameText(c.owner, o)))); };
  function paintTicks() {
    const rows = listed();
    $("#cdList").innerHTML = rows.map((c) => `<li><label><input type="checkbox" data-c="${esc(c.id)}" ${ticked.has(c.id) ? "checked" : ""}>${N.monogram(c)}<span class="one-line" title="${esc(c.name)}">${esc(c.name)}</span>${c.digestSent ? `<small>Sent ${N.fmtDate(c.digestSent, "short")}</small>` : ""}</label></li>`).join("") || `<li class="hint">No client matches.</li>`;
    paintTickCount();
  }
  function paintTickCount() {
    const rows = listed(), left = rows.filter((c) => !ticked.has(c.id)).length;
    $("#cdCount").textContent = `${ticked.size.toLocaleString("en-IN")} chosen`;
    $("#cdTick").textContent = rows.length < clients.length ? `Choose these ${rows.length.toLocaleString("en-IN")}` : "Choose all";
    $("#cdTick").hidden = !left;
    $("#cdClear").hidden = !ticked.size;
  }
  function prepClient() { if (cdPreset || !$("#cdFrom").value) setCdPreset(cdPreset || "month"); cdPreview(); }
  function syncCd() {
    const n = chosen().length;
    $("#cdGo").disabled = cdBusy || !(cdReady || cdBad.length);
    $("#cdGo").textContent = n > 1 ? `Create ${n.toLocaleString("en-IN")} PDFs` : "Create this PDF";
  }
  async function cdPreview() {
    const no = ++cdNo, page = $("#cdPage"), from = $("#cdFrom").value, to = $("#cdTo").value, on = chosen(), client = on[0];
    paintSub();
    cdBad = periodFaults("#cdFrom", "#cdTo");
    const stop = (head, text) => { cdReady = false; syncCd(); $("#cdNote").hidden = true; $("#cdLeft").textContent = ""; page.innerHTML = `<div class="cov"><h3>${head}</h3><p>${esc(text)}</p></div>`; };
    if (cdBad.length) { stop("Check the period", cdBad.map((x) => x[1]).join(" ")); return; }
    if (!client) { stop("No client chosen", "Tick the clients that should get a PDF."); return; }
    let p;
    try { p = await N.call("client_digest_preview", client.id, from, to, $("#cdMsg").value, $("#cdSure").checked); }
    catch (e) { if (no === cdNo) stop("No preview", e.message); return; }
    if (no !== cdNo) return;
    cdReady = true; syncCd();
    paintCd(p, p.firm || {}, client, on);
  }
  /** The words the PDF will have (clientdigest.py), laid out as one page. */
  function paintCd(p, firm, client, on) {
    const ul = (items) => `<ul>${items.map((x) => `<li>${x}</li>`).join("")}</ul>`, note = $("#cdNote"), c = p.counts || {}, every = on.length > 1;
    const groups = (gs) => gs.map((g) => `<h5>${esc(g.topic)}</h5>${ul(g.items.map((u) => `${N.whole(u.title)} <small>${esc(u.regulator)}${u.date ? `, ${N.fmtDate(u.date)}` : ""}</small>`))}`).join("");
    const affects = p.affects || [], may = p.mayAffect || [], msg = p.message ?? $("#cdMsg").value.trim();
    Object.assign($("#cdPage").dataset, { palette: S.boot.settings.palette, theme: "light" });  // the PDF is on white paper
    $("#cdPage").innerHTML = `<div class="cov">${firm.name || firm.logo ? `<div class="firm">${/^data:image\//.test(firm.logo || "") ? `<img src="${esc(firm.logo)}" alt="">` : ""}${esc(firm.name || "")}</div>` : ""}
        <h3>${esc(p.title)}</h3><p>${esc(client.name)}, ${esc(p.period)}</p></div>
      ${msg ? `<p class="msg">${esc(msg)}</p>` : ""}
      ${affects.length ? `<h4>Affects you</h4>${groups(affects)}` : ""}${may.length ? `<h4>May affect you</h4>${groups(may)}` : ""}
      ${affects.length || may.length ? "" : `<h4>Updates</h4><p class="none">No updates for this client in this period.</p>`}
      ${p.filings?.length ? `<h4>What is due next</h4>${ul(p.filings.map((f) => `${N.fmtDate(f.due)}: ${esc(N.withPeriod(f))}${f.estimated ? " <small>Estimated</small>" : ""}`))}` : ""}`;
    /* what to settle before it goes out, one line for each matter */
    const ask = every ? on.filter((x) => x.toAsk?.length) : p.toAsk?.length ? [client] : [], asks = every ? ask.reduce((n, x) => n + x.toAsk.length, 0) : p.toAsk?.length || 0;
    const open = on.filter((x) => x.toConfirm), sure = $("#cdSure").checked;
    const line = (head, text, id, label) => `<div><p><b>${head}</b><span>${esc(text)}</span></p><button type="button" class="btn btn-quiet btn-small" id="${id}">${label}</button></div>`;
    note.innerHTML = (asks ? line(`${plural(asks, "question")} open`, every ? `About ${some(ask.map((x) => x.name))}. Due dates may be missing.` : "Some due dates are left out.", "cdAsks", asks === 1 ? "Answer it" : "Answer them") : "")
      + (every && open.length ? line(`Updates to confirm for ${plural(open.length, "client")}`, sure ? "Left out until someone confirms them." : `Printed as "May affect you".`, "cdCheck", "Check them")
        : !every && (c.mayAffect || sure && client.toConfirm) ? line(sure ? "Updates to confirm" : `${plural(c.mayAffect, "update")} to confirm`, sure ? "Left out until someone confirms them." : `Printed as "May affect you".`, "cdCheck", c.mayAffect === 1 ? "Check it" : "Check them") : "");
    note.hidden = !note.innerHTML;
    if (asks) $("#cdAsks").onclick = () => N.go("clients", ask.length > 1 ? { questions: true, ids: ask.map((x) => x.id) } : { id: ask[0].id });
    if ($("#cdCheck")) $("#cdCheck").onclick = () => (every ? confirmSheet(open.map((x) => x.id)) : N.go("clients", { id: client.id }));
    $("#cdLeft").textContent = [every && `The page shows ${client.name}. Each client gets a PDF of their own.`,
      p.leftOut && `${plural(p.leftOut, "update")} left out because ${p.leftOut === 1 ? "it names" : "they name"} another client.`,
      p.overdueLeftOut && `${plural(p.overdueLeftOut, "overdue filing")} not printed.`,
      p.ownLeftOut && `${plural(p.ownLeftOut, "date")} you added yourself not printed.`].filter(Boolean).join(" ");
  }
  /** The updates that wait for a yes or no, each once for all the clients it was matched to. Saved together, with one Undo. */
  async function confirmSheet(ids) {
    let updates;
    try { ({ updates } = await N.call("to_confirm", ids)); } catch (e) { return N.toast(`The updates couldn't be read. ${e.message}`, { bad: true }); }
    const picks = new Map();
    const dlg = N.sheet(`<h2 id="shHead">Which updates affect them?</h2><p>One answer counts for every client named under the update. Leave out what you are not sure of.</p>
      <ul class="cf-list">${updates.map((u, i) => `<li><div><b>${N.whole(u.title)}</b><p>${esc(u.regulator)}${u.date ? `, ${N.fmtDate(u.date, "short")}` : ""}. <span title="${esc(u.clients.map((x) => x.name).join(", "))}">${u.clients.length > 2 ? plural(u.clients.length, "client") : esc(some(u.clients.map((x) => x.name)))}</span></p><button type="button" class="linkish" data-one="${i}">${u.clients.length > 1 ? "Answer client by client" : "Open it"}</button></div>
        <div class="seg is-small" role="radiogroup" aria-label="${esc(u.title)}">${[["yes", "Yes"], ["no", "No"]].map(([v, l]) => `<button type="button" role="radio" data-i="${i}" data-v="${v}" aria-checked="false">${l}</button>`).join("")}</div></li>`).join("") || `<li class="note">Everything is confirmed.</li>`}</ul>
      <p class="form-error" role="alert" hidden></p><div class="sheet-actions"><button type="button" class="btn btn-quiet" data-close>Cancel</button><button class="btn" disabled></button></div>`, { cls: "cf-sheet", submit: async () => { await save(); dlg.close(); } });
    const go = $(".sheet-actions .btn:not(.btn-quiet)", dlg), sync = () => { go.disabled = !picks.size; go.textContent = picks.size ? `Save ${plural(picks.size, "answer")}` : "Save answers"; };
    const save = async () => {
      const { undo } = await N.call("match_many", [...picks].flatMap(([i, state]) => updates[i].clients.map((x) => ({ clientId: x.id, uid: updates[i].uid, state }))));
      N.toast(`${plural(picks.size, "update")} answered.`, { undo, keep: true });
      N.changed();
    };
    dlg.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-v], [data-one]");
      if (!b) return;
      if (b.dataset.v) {
        const i = Number(b.dataset.i), on = b.getAttribute("aria-checked") === "true";
        on ? picks.delete(i) : picks.set(i, b.dataset.v);
        $$("[data-v]", b.parentElement).forEach((x) => x.setAttribute("aria-checked", String(!on && x === b)));
        return sync();
      }
      try { if (picks.size) await save(); } catch (x) { const p = $(".form-error", dlg); p.textContent = `Not saved. ${x.message}`; p.hidden = false; return; }
      dlg.close(); N.openUpdate(updates[Number(b.dataset.one)].uid);
    });
    sync(); ($("[data-v]", dlg) || $("[data-close]", dlg)).focus();
  }
  function said(text, bad = false) { $("#cdStatus").textContent = text; $("#cdStatus").classList.toggle("is-bad", bad); $("#cdDone").innerHTML = ""; if (text) $("#cdStatus").scrollIntoView({ block: "nearest" }); }
  /** What was saved and where. The folder can only be opened from here when it is the output folder. */
  function paintSaved(files, made, what) {
    said("");
    const cut = Math.max(files[0].lastIndexOf("/"), files[0].lastIndexOf("\\")), folder = files[0].slice(0, cut), plain = (s) => s.replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase();
    const i = clients.indexOf(oneClient()), next = who === "one" && clients[i + 1], here = plain(folder) === plain(S.boot.settings.outputDir || "");
    $("#cdDone").innerHTML = `<b>${files.length === 1 ? "Saved" : `Saved ${files.length.toLocaleString("en-IN")} PDFs`}</b><p title="${esc(files.length === 1 ? files[0] : folder)}">${esc(files.length === 1 ? files[0].slice(cut + 1) : `In ${folder}`)}</p>
      ${next || here ? `<div>${next ? `<button type="button" class="btn btn-quiet btn-small" id="cdNext" title="${esc(next.name)}">Next client</button>` : ""}${here ? `<button type="button" class="btn btn-quiet btn-small" id="cdOpen">Open the folder</button>` : ""}</div>` : ""}`;
    if (next) $("#cdNext").onclick = () => { $("#cdClient").value = String(next.id); said(""); cdPreview(); $("#cdClient").focus(); };
    if (here) $("#cdOpen").onclick = () => S.api.open_folder();
    const sent = new Set(), box = $("#cdDone");
    box.insertAdjacentHTML("beforeend", `<h4>${made.length > 1 ? "Tick each one you have sent" : "Have you sent it?"}</h4><ul class="cd-list">${made.map((m, i) => `<li><label><input type="checkbox" data-made="${i}">${N.monogram(m)}<span class="one-line" title="${esc(m.name)}">${esc(m.name)}</span></label></li>`).join("")}</ul>${made.length > 1 ? `<button type="button" class="linkish" id="cdSentAll">All sent</button>` : ""}`);
    const paint = () => { $$("[data-made]", box).forEach((b) => (b.checked = sent.has(made[b.dataset.made].id))); if ($("#cdSentAll")) $("#cdSentAll").hidden = sent.size === made.length; };
    const mark = async (list, on) => {
      const put = (yes) => {
        list.forEach((m) => { yes ? sent.add(m.id) : sent.delete(m.id); const c = clients.find((x) => x.id === m.id); if (c) c.digestSent = yes ? iso(today()) : ""; });
        paint(); paintTicks();
      };
      try {
        const { undo } = await N.call("set_told", list.map((m) => m.id), what, on);
        put(on);
        N.toast(`${list.length === 1 ? list[0].name : plural(list.length, "client")}: ${on ? "sent today" : "not sent"}.`, { undo: async () => { await N.call("undo", undo); put(!on); N.toast("Undone."); N.changed(); } });
        N.changed();
      } catch (e) { paint(); N.toast(`Not saved. ${e.message}`, { bad: true }); }
    };
    $(".cd-list", box).onchange = (e) => mark([made[Number(e.target.dataset.made)]], e.target.checked);
    if ($("#cdSentAll")) $("#cdSentAll").onclick = () => mark(made.filter((m) => !sent.has(m.id)), true);
    $("#cdDone").scrollIntoView({ block: "nearest" });
  }
  function bindClientDigest() {
    const later = debounce(cdPreview, 250), changed = () => { said(""); syncCd(); cdPreview(); };
    $("#cdMsg").value = DEFAULT_MSG;
    $$("#dMode button").forEach((b) => (b.onclick = () => { stood = false; setMode(b.dataset.mode); }));
    $$("#cdWho button").forEach((b) => (b.onclick = () => { setWho(b.dataset.who); changed(); }));
    $("#cdClient").onchange = changed;
    $("#cdFind").addEventListener("input", paintTicks);
    $("#cdFind").addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
    $("#cdOwner").onchange = paintTicks;
    $("#cdList").addEventListener("change", (e) => { const id = clients.find((c) => String(c.id) === e.target.dataset.c).id; e.target.checked ? ticked.add(id) : ticked.delete(id); paintTickCount(); said(""); syncCd(); paintSub(); later(); });
    $("#cdTick").onclick = () => { listed().forEach((c) => ticked.add(c.id)); paintTicks(); changed(); };
    $("#cdClear").onclick = () => { ticked.clear(); paintTicks(); changed(); };
    $$("#cdPreset button").forEach((b) => (b.onclick = () => { said(""); setCdPreset(b.dataset.p); cdPreview(); }));
    for (const id of ["#cdFrom", "#cdTo"]) {
      $(id).addEventListener("change", () => { said(""); setCdPreset(""); later(); });
      $(id).addEventListener("blur", (e) => { const was = e.target.value; fixYear(e.target); if (e.target.value !== was) later(); });
    }
    $("#cdMsg").addEventListener("input", later);
    $("#cdSure").onchange = () => { said(""); cdPreview(); };
    $("#cdFirm").onclick = () => { showView("settings"); $("#firmName").focus(); };
    $("#cdForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (cdBusy) return;
      cdBad = periodFaults("#cdFrom", "#cdTo");
      if (!N.invalid(e.target, cdBad) || !cdReady) return;
      const ids = chosen().map((c) => c.id);
      if (!ids.length) return;
      const free = N.hold($("#cdGo"));
      cdBusy = true; syncCd();
      said(ids.length > 1 ? `Creating ${ids.length} PDFs…` : "Creating the PDF…");
      try {
        const what = `digest:${$("#cdFrom").value}:${$("#cdTo").value}`, res = await N.call("make_client_digest", ids, $("#cdFrom").value, $("#cdTo").value, $("#cdMsg").value.trim(), $("#cdSure").checked);
        if (res.files?.length) paintSaved(res.files.map(String), res.made, what); else said("");
      } catch (x) { said(`Not created. ${x.message}`, true); }
      cdBusy = false; free(); syncCd();
    });
  }

  function prepAll() {
    if (preset) setPreset(preset);  // the app may have been open since yesterday
    if (!$("#dFrom").value) $("#dFrom").value = $("#fromDate").value || S.boot.today;
    if (!$("#dTo").value) $("#dTo").value = S.boot.today;
    const picked = new Set(pickedRegs()), regs = S.regulatorsInHistory;
    $("#dRegs").innerHTML = regs.length
      ? regs.map((r) => `<button type="button" class="chip" data-r="${esc(r)}" aria-pressed="${picked.has(r)}">${esc(r)}</button>`).join("")
      : `<span class="hint">Fetch updates first; regulators with entries appear here.</span>`;
    preview();
  }

  async function preview() {
    const no = ++previewNo, from = $("#dFrom").value, to = $("#dTo").value, box = $("#dPreview");
    dBad = periodFaults("#dFrom", "#dTo");
    if (dBad.length) {
      canCreate = false; syncGo();
      box.innerHTML = `<h2>Check the period</h2><p>${dBad.map((x) => x[1]).join(" ")}</p>`;
      return;
    }
    let p;
    try { p = await S.api.digest_preview(from, to, pickedRegs(), only); }
    catch (e) { p = { failed: `The digest could not be counted. ${e.message}` }; }
    if (p.error) p.failed = p.error;
    if (no !== previewNo) return;  // a later change has already asked again
    canCreate = !p.failed && p.total > 0; syncGo();
    if (p.failed) { box.innerHTML = `<h2>No preview</h2><p>${esc(p.failed)}</p>`; return; }
    if (!p.total) {
      const [head, text, btn] = !S.regulatorsInHistory.length ? ["Nothing fetched yet", "Fetch updates from the sidebar, then come back to create a digest.", ""]
        : only === "action" ? ["Nothing marked Action", "No entry in this period is stamped Action. Stamp the ones that matter in the register, or include everything.", "Include everything"]
        : only === "key" ? ["No key changes or deadlines", "Nothing in this period is tagged as a key change or a deadline.", "Include everything"]
        : ["Nothing in this period", pickedRegs().length ? "Try a longer period or more regulators." : "Try a longer period, or fetch further back.", ""];
      box.innerHTML = `<h2>${head}</h2><p>${text}</p>${btn ? `<button type="button" class="btn btn-quiet" id="dAll">${btn}</button>` : ""}`;
      if (btn) $("#dAll").onclick = () => { setOnly("all"); $("#dOnly button").focus(); };
      return;
    }
    const facts = [p.key && plural(p.key, "key change"), p.deadlines && plural(p.deadlines, "deadline")].filter(Boolean).join(", ");
    box.innerHTML = `<h2>${plural(p.total, "update")}</h2><p>${facts || "No key changes or deadlines"}</p>
      <ol class="toc">${p.topics.map((t) => `<li><span>${esc(t.name)}</span><i></i><b>${t.count.toLocaleString("en-IN")}</b></li>`).join("")}</ol>`;
  }

  function bindDigest() {
    bindClientDigest();
    const later = debounce(preview, 200);
    const dateEdited = () => { preset = ""; check($("#dPreset"), () => false); $("#dStatus").textContent = ""; later(); };
    $("#dFrom").addEventListener("change", dateEdited);
    $("#dTo").addEventListener("change", dateEdited);
    const settleYear = (e) => { const was = e.target.value; fixYear(e.target); if (e.target.value !== was) dateEdited(); };
    for (const id of ["#dFrom", "#dTo"]) {  // not on change, which fires at each digit of the year
      $(id).addEventListener("blur", settleYear);
      $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") settleYear(e); });
    }
    $$("#dPreset button").forEach((b) => (b.onclick = () => { setPreset(b.dataset.p); $("#dStatus").textContent = ""; preview(); }));
    $$("#dOnly button").forEach((b) => (b.onclick = () => { $("#dStatus").textContent = ""; setOnly(b.dataset.only); }));
    $("#dRegs").addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (!b) return;
      b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
      later();
    });
    $("#digestForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (creating) return;
      dBad = periodFaults("#dFrom", "#dTo");
      if (!N.invalid(e.target, dBad) || !canCreate) return;
      const free = N.hold($("#dGo"));
      creating = true; syncGo();
      const status = $("#dStatus");
      status.textContent = "Creating the digest…";
      try {
        const res = await S.api.make_digest($("#dFrom").value, $("#dTo").value, $("#dTitle").value, $("#dSub").value, pickedRegs(), only, $("#dWithNotes").checked);
        status.textContent = res.ok ? `Saved ${res.path.split(/[\\/]/).pop()}` : res.cancelled ? "" : res.error;
      } catch (err) { status.textContent = `The digest could not be created. ${err.message}`; }
      status.scrollIntoView({ block: "nearest" });
      creating = false; free(); syncGo();
    });
  }

  /* ---------------- settings ---------------- */
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

  const LOOKS = [["ink", "Ink", "Deep blue and coral"], ["oxblood", "Oxblood", "Bound-ledger red"], ["graphite", "Graphite", "Neutral with one blue"],
    ["aubergine", "Aubergine", "Plum and rose"], ["paper", "Paper", "Black on cream"]];
  /** Save a setting. If that fails the control goes back to what is really saved, and says so. */
  async function keep(key, value) {
    const was = S.boot.settings[key];
    try { await setSetting(key, value); }
    catch (e) { S.boot.settings[key] = was; N.toast(`Not saved. ${e.message}`, { bad: true }); }
    renderSettings();
  }
  async function look(key, value) {
    const was = S.boot.settings[key], show = () => { applyTheme(S.boot.settings.theme); renderSettings(); };
    const saving = setSetting(key, value);
    show();
    try { await saving; }
    catch (e) { S.boot.settings[key] = was; show(); N.toast(`Not saved. ${e.message}`, { bad: true }); }
  }
  /** Asked on the first run too (today.js). */
  async function practice(value) {
    const was = S.boot.settings.practice;
    try { await setSetting("practice", value); S.boot.areas = (await S.api.bootstrap()).areas; }
    catch (e) { S.boot.settings.practice = was; N.toast(`Not saved. ${e.message}`, { bad: true }); }
    renderSettings();
    N.changed();
  }

  /* the sections, listed beside them where there is room (panels.css) */
  let jumped = 0, markSection = () => {};
  function bindSetNav() {
    const box = $("#setBody"), heads = $$(".set-group > h2", box), nav = $("#setNav");
    nav.innerHTML = heads.map((h) => `<button type="button" data-to="${h.id}">${esc(h.textContent)}</button>`).join("");
    const mark = (id) => $$("button", nav).forEach((b) => (b.dataset.to === id ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current")));
    const look = () => {
      if (Date.now() < jumped || !box.clientHeight) return;  // the last sections cannot come to the top: what was pressed stays marked
      const top = box.getBoundingClientRect().top + 90, past = heads.filter((h) => h.getBoundingClientRect().top <= top);
      mark((box.scrollTop + box.clientHeight >= box.scrollHeight - 4 ? heads.at(-1) : past.at(-1) || heads[0]).id);
    };
    nav.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      jumped = Date.now() + 900;
      mark(b.dataset.to);
      const sec = $(`#${b.dataset.to}`).parentElement;
      box.scrollTo({ top: box.scrollTop + sec.getBoundingClientRect().top - box.getBoundingClientRect().top, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    });
    box.addEventListener("scroll", look, { passive: true });
    markSection = look;
  }

  function renderSettings() {
    const s = S.boot.settings;
    $("#outDir").textContent = $("#outDir").title = s.outputDir;
    check($("#themeSeg"), (b) => b.dataset.themeIs === s.theme);
    check($("#practiceSeg"), (b) => b.dataset.practice === s.practice);
    if (!$("#looks").children.length) $("#looks").innerHTML = LOOKS.map(([key, name, about]) => `<button type="button" class="look" role="radio" data-look="${key}"><span class="pv" data-palette="${key}" aria-hidden="true"><i></i><b>Due</b></span>${name}<small>${about}</small></button>`).join("");
    check($("#looks"), (b) => b.dataset.look === s.palette);
    $$("#looks .pv").forEach((p) => (p.dataset.theme = isDark() ? "dark" : "light"));
    check($("#autoSeg"), (b) => b.dataset.auto === s.autoCheck);
    $("#autoDay").innerHTML = DAYS.map((d, i) => `<option value="${i}">${d}</option>`).join("");
    $("#autoDay").value = String(s.autoWeekday);
    $("#autoTime").innerHTML = Array.from({ length: 17 }, (_, i) => `<option>${String(i + 6).padStart(2, "0")}:00</option>`).join("");
    $("#autoTime").value = s.autoTime;
    $("#autoDay").hidden = s.autoCheck !== "weekly";
    $("#autoTime").hidden = s.autoCheck === "off";
    $("#schedText").textContent = S.boot.schedule;
    $$("[data-setting]").forEach((el) => (el.checked = !!s[el.dataset.setting]));
    $("#about").innerHTML = `Notified ${esc(S.boot.version)}. Free and open source under the MIT licence. Reads public regulator websites; titles and dates are as published, so rely on the official document before acting. <button class="linkish" id="ghLink">Source code and releases</button>`;
    $("#ghLink").onclick = () => S.api.open_url("https://github.com/aiforseries/notified");
    renderWatch();
    renderLastRun();
  }

  function renderLastRun() {
    const r = S.boot.lastRun, failing = allSources().filter(isFailing).length;
    let html = "Nothing fetched yet.";
    if (r?.at) {
      const at = when(r.at), time = at.startsWith("Today") ? "" : `, ${r.at.slice(11, 16)}`;
      html = `${esc(at + time)}. ${plural(r.count || 0, "entry", "entries")}${r.since ? ` published since ${shortDate(parseISO(r.since))}` : ""}.`;
      if (failing) html += ` <button class="linkish" id="lastFailing">${plural(failing, "source")} could not be read</button>`;
    }
    $("#lastRun").innerHTML = html;
    if (failing && r?.at) $("#lastFailing").onclick = () => { showView("sources"); filterFailing(true); };
  }

  /* firm details: typed text stays until it is saved */
  let firmLogo = "", firmDirty = false, firmRead = false;   // firmRead: the boxes hold what is saved. Until then nothing may be saved over it
  const firmSay = (t, bad = false) => { $("#firmStatus").textContent = t; $("#firmStatus").classList.toggle("is-bad", bad); };
  function paintLogo() {
    const shown = /^data:image\//.test(firmLogo);
    $("#firmImg").hidden = !shown;
    if (shown) $("#firmImg").src = firmLogo;
    $("#firmLogoName").textContent = !firmLogo ? "No logo" : shown ? "" : firmLogo.split(/[\\/]/).pop();
    $("#firmPick").textContent = firmLogo ? "Change" : "Choose";
    $("#firmNoLogo").hidden = !firmLogo;
  }
  function firmOpen(read, failed = false) {
    firmRead = read;
    for (const id of ["#firmName", "#firmAddress"]) { $(id).readOnly = !read; $(id).disabled = failed; }
    for (const id of ["#firmPick", "#firmNoLogo", "#firmSave"]) $(id).disabled = !read;
  }
  async function loadFirm() {
    if (firmDirty) return;
    try {
      const res = await N.call("firm"), f = res.firm || res;
      if (firmDirty) return;
      $("#firmName").value = f.name || ""; $("#firmAddress").value = f.address || ""; firmLogo = f.logo || "";
      paintLogo(); firmOpen(true);
    } catch (e) {
      firmOpen(false, true);
      firmSay(`Your firm's details couldn't be read. ${e.message}`, true);
      $("#firmStatus").insertAdjacentHTML("beforeend", ` <button type="button" class="linkish">Try again</button>`);
      $("#firmStatus button").onclick = async () => { firmSay(""); await loadFirm(); (firmRead ? $("#firmName") : $("#firmStatus button"))?.focus(); };
    }
  }
  function bindFirm() {
    firmOpen(false);
    const touched = () => { firmDirty = true; firmSay(""); };
    $("#firmName").addEventListener("input", touched);
    $("#firmAddress").addEventListener("input", touched);
    $("#firmPick").onclick = async () => {
      try { const res = await N.call("pick_logo"); if (res?.logo) { firmLogo = res.logo; paintLogo(); touched(); firmSay("Press Save to keep this logo."); } }
      catch (e) { firmSay(e.message, true); }
    };
    $("#firmNoLogo").onclick = () => { firmLogo = ""; paintLogo(); touched(); firmSay("Press Save to remove the logo."); $("#firmPick").focus(); };
    $("#firmForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!firmRead || $("#firmSave").disabled) return;
      const sent = { name: $("#firmName").value.trim(), address: $("#firmAddress").value.trim(), logo: firmLogo };
      const free = N.hold($("#firmSave"));
      try { await N.call("save_firm", sent); firmDirty = false; firmSay("Saved."); }
      catch (x) { firmSay(`Not saved. ${x.message}`, true); }
      free();
    });
  }

  /* backup and restore */
  const restoreSays = (i) => `${i.made ? `Made on ${N.fmtDate(i.made)}` : "This backup"}${i.clients !== undefined ? `, with ${plural(i.clients, "client")} and ${plural(i.updates || 0, "update")}` : ""}. `;
  const mb = (n) => (n < 1048576 ? `${Math.max(1, Math.round(n / 1024)).toLocaleString("en-IN")} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(n < 10485760 ? 1 : 0)} MB` : `${(n / 1073741824).toFixed(1)} GB`);
  async function loadBackupSize() {
    try {
      const r = await N.call("backup_size");
      $("#backupSize").textContent = r.files ? `${plural(r.files, "file")}, ${mb(r.papers)}. The rest is about ${mb(r.data)}.` : `None kept yet. The rest is about ${mb(r.data)}.`;
    } catch (e) { $("#backupSize").textContent = ""; console.warn(e); }
  }
  function bindBackup() {
    const say = (t) => ($("#backupStatus").textContent = t), papers = $("#backupPapers");
    $("#backupBtn").onclick = async (e) => {
      const b = e.currentTarget;
      const free = N.hold(b);
      say("Backing up…");
      try { await flushDraft(); await queue; const res = await N.call("backup", papers.checked); say(res.path ? `Saved ${res.path}` : ""); }
      catch (x) { say(`Not backed up. ${x.message}`); }
      free();
    };
    let token = null;
    $("#restoreBtn").onclick = async () => {
      let res;
      try { res = await N.call("restore_pick"); } catch (x) { N.toast(x.message, { bad: true }); return; }
      if (!res?.token) return;
      token = res.token;
      $("#restoreText").textContent = `${restoreSays(res.info || res)}Your clients, filings, notes, register and settings go back to how they were then. What you have now is kept as a copy.${(res.info || res).papers ? ` ${plural(res.info.papers, "file")} of papers come${res.info.papers === 1 ? "s" : ""} back too, and none that you have now is deleted.` : ""}`;
      $("#restoreError").hidden = true;
      $("#restoreDlg").showModal();
    };
    $("#restoreNo").onclick = () => $("#restoreDlg").close();
    $("#restoreGo").onclick = async (e) => {
      const b = e.currentTarget;
      const free = N.hold(b);
      b.textContent = "Restoring…";
      try {
        await flushDraft(); await queue;
        const { kept, note } = await N.call("restore", token);
        firmDirty = false;
        await reloadAll();
        renderSettings(); loadHealth(); loadFirm();
        $("#restoreDlg").close();
        N.toast(`Restored.${kept ? ` What you had before is kept as ${kept}` : ""}${note ? ` ${note}` : ""}`, { ms: 15000 });
      } catch (x) { $("#restoreError").textContent = `Not restored. ${x.message}`; $("#restoreError").hidden = false; }
      free(); b.textContent = "Restore";
    };
  }

  /* watchlist: may hold hundreds of client names, so it is sorted, scrolls and can be searched */
  const byName = (a, b) => a.localeCompare(b, "en", { sensitivity: "base", numeric: true });
  function renderWatch() {
    const terms = S.boot.settings.watchTerms || [], many = terms.length > 24;
    $("#watchHead").hidden = !many;
    if (!many) $("#watchFind").value = "";
    const q = $("#watchFind").value.trim().toLowerCase(), shown = terms.filter((t) => t.toLowerCase().includes(q)).sort(byName);
    $("#watchCount").textContent = q ? `${shown.length} of ${plural(terms.length, "term")}` : plural(terms.length, "term");
    $("#watchChips").hidden = !shown.length;
    $("#watchChips").innerHTML = shown.map((t) =>
      `<li class="term"><span title="${esc(t)}">${esc(t)}</span><button type="button" data-term="${esc(t)}" aria-label="Remove ${esc(t)}"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="m3 3 6 6M9 3 3 9"/></svg></button></li>`).join("");
  }
  const some = (list) => (list.length > 3 ? `${list.slice(0, 3).join(", ")} and ${list.length - 3} more` : list.join(", "));

  /** The engine has the last word on what is kept, so the chips always show what is really being watched. */
  async function saveWatch(terms, said, undoable = true) {
    const was = S.boot.settings.watchTerms || [], status = $("#watchStatus");
    let res;
    try { res = await setSetting("watchTerms", terms); }
    catch (e) {
      S.boot.settings.watchTerms = was;
      status.textContent = `Not saved. ${e.message}`;
      return false;
    }
    if (res?.watchTerms) S.boot.settings.watchTerms = res.watchTerms;
    const kept = new Set(S.boot.settings.watchTerms.map((t) => t.toLowerCase()));
    const dropped = res?.dropped?.length ? res.dropped : terms.filter((t) => !kept.has(t.toLowerCase()));
    renderWatch();
    const added = terms.filter((t) => kept.has(t.toLowerCase()) && !was.includes(t));
    status.textContent = dropped.length ? `Not added: ${some(dropped)}. The list holds ${plural(kept.size, "term")}.${added.length ? ` ${plural(added.length, "term")} added.` : ""}` : said;
    status.classList.toggle("is-bad", dropped.length > 0);
    if (undoable && (added.length || !dropped.length)) {
      N.toast(added.length ? `${plural(added.length, "term")} added to the watchlist.` : "Removed from the watchlist.",
        { keep: true, undo: async () => { if (!(await saveWatch(was, "Undone.", false))) throw new Error("The watchlist is as it was."); } });
    }
    loadRegister();
    return true;
  }
  const splitTerms = (text) => text.split(/[,;\t\r\n]+/).map((t) => t.trim().replace(/\s+/g, " ")).filter(Boolean);
  async function addWatch() {
    const input = $("#watchInput"), status = $("#watchStatus"), terms = S.boot.settings.watchTerms || [];
    const asked = splitTerms(input.value), have = new Set(terms.map((t) => t.toLowerCase())), fresh = [];
    input.focus();
    if (!asked.length) return;
    for (const t of asked) {
      if (!/[\p{L}\p{N}]/u.test(t) || have.has(t.toLowerCase())) continue;  // punctuation alone would never match
      have.add(t.toLowerCase());
      fresh.push(t);
    }
    if (!fresh.length) {
      const known = asked.filter((t) => have.has(t.toLowerCase()));
      status.textContent = known.length ? `Already on the list: ${some(known)}.` : "A term needs at least one letter or number.";
      return;
    }
    if (await saveWatch([...terms, ...fresh], `Watching ${some(fresh)}.`)) input.value = "";
  }

  let folder = null;
  function bindSettings() {
    bindSetNav();
    $("#outChange").onclick = async () => {
      let res;
      try { await flushDraft(); await queue; res = await S.api.pick_folder(); }
      catch (x) { N.toast(`The folder couldn't be opened. ${x.message}`, { bad: true }); return; }
      if (!res) return;
      if (res.same) { N.toast("That is the folder already in use."); return; }
      folder = res;
      const ask = res.here && !res.there;
      $("#folderHead").textContent = res.there ? "This folder already has Notified data" : "Change the output folder?";
      $("#folderText").textContent = `${res.path}${res.there ? ". Notified will open what is in it. What you see now stays in the old folder, and nothing is joined." : ""}`;
      $("#folderHow").hidden = !ask;
      $("#folderHow input").checked = true;
      $("#folderGo").textContent = res.there ? "Open it" : "Change folder";
      $("#folderError").hidden = true;
      $("#folderDlg").showModal();
    };
    $("#folderNo").onclick = () => $("#folderDlg").close();
    $("#folderForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const b = $("#folderGo"), said = b.textContent, copy = !$("#folderHow").hidden && $("#folderHow input").checked;
      const free = N.hold(b);
      b.textContent = copy ? "Copying…" : "Opening…";
      try {
        const { path, old } = await N.call("use_folder", folder.path, copy);
        firmDirty = false;
        await reloadAll();
        renderSettings(); loadHealth(); loadFirm();
        $("#folderDlg").close();
        N.toast(`Notified now uses ${path}. The old folder, ${old}, is unchanged.`, { ms: 15000 });
      } catch (x) { $("#folderError").textContent = `Not changed. ${x.message}`; $("#folderError").hidden = false; }
      free(); b.textContent = said;
    });
    $("#outOpen").onclick = () => S.api.open_folder();
    $$("#themeSeg button").forEach((b) => (b.onclick = () => look("theme", b.dataset.themeIs)));
    $("#looks").addEventListener("click", (e) => { const b = e.target.closest(".look"); if (b) look("palette", b.dataset.look); });
    $$("#practiceSeg button").forEach((b) => (b.onclick = () => practice(b.dataset.practice)));
    $$("#autoSeg button").forEach((b) => (b.onclick = () => keep("autoCheck", b.dataset.auto)));
    $("#autoDay").onchange = (e) => keep("autoWeekday", Number(e.target.value));
    $("#autoTime").onchange = (e) => keep("autoTime", e.target.value);
    $$("[data-setting]").forEach((el) => (el.onchange = () => keep(el.dataset.setting, el.checked)));
    $("#watchForm").addEventListener("submit", (e) => { e.preventDefault(); addWatch(); });
    $("#watchInput").addEventListener("paste", (e) => {  // a one-line field would run a pasted column of names together
      const text = e.clipboardData.getData("text");
      if (!/[\r\n\t]/.test(text.trim())) return;
      e.preventDefault();
      const el = e.target, list = splitTerms(text);
      el.setRangeText(list.join(", "), el.selectionStart, el.selectionEnd, "end");
      $("#watchStatus").textContent = `${plural(list.length, "term")} pasted. Press Add to watch them.`;
    });
    $("#watchFind").addEventListener("input", renderWatch);
    $("#watchFind").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.target.value = ""; renderWatch(); } });
    $("#watchChips").addEventListener("click", async (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const gone = b.dataset.term, i = $$("#watchChips button").indexOf(b), top = $("#watchChips").scrollTop;
      if (!(await saveWatch(S.boot.settings.watchTerms.filter((t) => t !== gone), `Stopped watching ${gone}.`))) return;
      $("#watchChips").scrollTop = top;
      ($$("#watchChips button")[Math.min(i, $$("#watchChips button").length - 1)] || $("#watchInput")).focus({ preventScroll: true });
    });
  }

  /* ---------------- shared ---------------- */
  async function refreshRun() {
    try { S.boot.lastRun = (await S.api.bootstrap()).lastRun; } catch { /* keep what we have */ }
  }

  function init() {
    bindSources();
    bindDigest();
    bindSettings();
    bindFirm();
    bindBackup();
    for (const id of ["srcSeg", "dMode", "cdWho", "cdPreset", "dPreset", "dOnly", "looks", "themeSeg", "practiceSeg", "autoSeg"]) {  // radio groups move with the arrow keys
      $(`#${id}`).addEventListener("keydown", (e) => {
        const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (!step) return;
        e.preventDefault();
        const bs = $$("button", e.currentTarget), b = bs[(bs.indexOf(document.activeElement) + step + bs.length) % bs.length];
        b.focus(); b.click();
      });
    }
    renderSettings();
    loadHealth();
    RW.on("fetch:done", async () => { await refreshRun(); loadHealth(); });
  }
  function show(name, opts) {
    if (name === "digest") prepDigest(opts);
    else if (name === "sources") { loadHealth().then(() => opts?.failing && filterFailing(true)); }
    else if (name === "settings") { renderSettings(); loadFirm(); loadBackupSize(); markSection(); }
  }
  function refresh() {
    if (!S.boot) return;
    renderSources();
    renderSettings();
  }
  return { init, show, refresh, practice };
})();
