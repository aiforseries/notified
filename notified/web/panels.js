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
    return `<div class="src${bad ? " is-failing" : part ? " is-partial" : ""}${s.on ? "" : " is-off"}" style="--tab:${tabColor(s.regulator)};--lines:${1 + (bad || part) + !!s.note}">
      <span class="tab"></span>
      <label class="name" for="s_${esc(s.id)}"><span>${esc(srcLabel(s))}</span><small>${esc(s.regulator)}${via ? `<i>, via ${esc(via[1])}</i>` : ""}</small>${s.highVolume ? `<span class="hv">High volume</span>` : ""}</label>
      <span class="when">${checked}</span>
      <span class="when">${h.lastItem ? when(h.lastItem) : never ? "–" : "None yet"}</span>
      <span class="site">${s.homepage ? `<button type="button" class="linkish" data-site="${esc(s.id)}" aria-label="Open site: ${esc(s.name)}">Open site</button>` : ""}</span>
      <input type="checkbox" class="switch" id="s_${esc(s.id)}" data-src="${esc(s.id)}" ${s.on ? "checked" : ""}>
      ${bad ? `<p class="src-err" title="${esc(h.lastError)}">Failed ${esc(when(h.lastErrorAt).replace(/^[TY]/, (c) => c.toLowerCase()))}. ${reason(h.lastError)}</p>`
        : part ? `<p class="src-err" title="${esc(h.lastError)}">Partly read at the last check. New entries were kept, but some may be missing.</p>` : ""}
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
    box.innerHTML = html || `<div class="src-empty"><h3>${q ? "No source matches" : "Nothing needs attention"}</h3><p>${
      q ? `Nothing here is called “${esc(q)}”.` : checked ? "Every source that is switched on was read at its last check."
        : "Sources have not been checked yet. Fetch updates to see how each one is doing."}</p></div>`;
    $("#srcCols").hidden = !html;
    $$(".is-mixed", box).forEach((el) => (el.indeterminate = true));  // the look alone would be read out as "off"
    if (mark) $$(`[data-${mark[0]}]`, box).find((el) => el.dataset[mark[0]] === mark[1])?.focus({ preventScroll: true });

    const nav = $("#navSources");
    nav.textContent = failing.length ? `${failing.length} failing` : `${nOn}/${all.length}`;
    nav.classList.toggle("is-bad", failing.length > 0);
    nav.title = failing.length ? `${plural(failing.length, "source")} could not be read at the last check` : `${nOn} of ${all.length} sources switched on`;
    $("#srcFailing").textContent = `Needs attention${look.length ? ` ${look.length}` : ""}`;
    check($("#srcSeg"), (b) => (b.dataset.show === "failing") === onlyFailing);
    $("#srcSub").textContent = `${nOn} of ${all.length} sources switched on.` +
      (S.boot.pdfRegulators.length ? ` PDFs are saved for ${S.boot.pdfRegulators.join(", ")}.` : " No PDFs are being saved.");
  }

  function saveSources() {
    S.api.save_selection(allSources().filter((s) => s.on).map((s) => s.id), S.boot.pdfRegulators);
    renderSources();
    renderLastRun();
  }
  function switchAll(on) {
    const was = new Set(allSources().filter((s) => s.on).map((s) => s.id));
    allSources().forEach((s) => (s.on = on));
    saveSources();
    toast(`Every source is switched ${on ? "on" : "off"}.`, 8000, { label: "Undo", fn: () => {
      allSources().forEach((s) => (s.on = was.has(s.id)));
      saveSources();
    } });
  }
  function filterFailing(on) {
    onlyFailing = on;
    kept = new Set(on ? allSources().filter(needsLook).map((s) => s.id) : []);  // switching one off must not make it vanish
    $("#sources").scrollTop = 0;
    renderSources();
  }

  function bindSources() {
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
  let preset = "", only = "all", previewNo = 0, creating = false, canCreate = false;
  const PRESETS = {
    week: () => [addDays(today(), -7), today()],
    month: () => [new Date(today().getFullYear(), today().getMonth(), 1), today()],
    lastMonth: () => [new Date(today().getFullYear(), today().getMonth() - 1, 1), new Date(today().getFullYear(), today().getMonth(), 0)],
    fy: () => [new Date(today().getFullYear() - (today().getMonth() < 3 ? 1 : 0), 3, 1), today()],
  };
  const pickedRegs = () => $$("#dRegs .chip[aria-pressed='true']").map((b) => b.dataset.r);

  function setPreset(name) {
    preset = name;
    if (name) { const [a, b] = PRESETS[name](); $("#dFrom").value = iso(a); $("#dTo").value = iso(b); }
    check($("#dPreset"), (b) => b.dataset.p === name);
  }
  function setOnly(v) { only = v; check($("#dOnly"), (b) => b.dataset.only === v); preview(); }
  function syncGo() { $("#dGo").disabled = creating || !canCreate; }

  function prepDigest() {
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
    const problem = !from || !to ? "Pick a start and an end date." : oddDate($("#dFrom")) || oddDate($("#dTo")) ? "Check the year." : from > to ? "The start date is after the end date." : "";
    if (problem) {
      canCreate = false; syncGo();
      box.innerHTML = `<h2>Check the period</h2><p>${problem}</p>`;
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
      if (creating || !canCreate || oddDate($("#dFrom")) || oddDate($("#dTo"))) return;
      creating = true; syncGo();
      const status = $("#dStatus");
      status.textContent = "Creating the digest…";
      try {
        const res = await S.api.make_digest($("#dFrom").value, $("#dTo").value, $("#dTitle").value, $("#dSub").value, pickedRegs(), only, $("#dWithNotes").checked);
        status.textContent = res.ok ? `Saved ${res.path.split(/[\\/]/).pop()}` : res.cancelled ? "" : res.error;
      } catch (err) { status.textContent = `The digest could not be created. ${err.message}`; }
      creating = false; syncGo();
    });
  }

  /* ---------------- settings ---------------- */
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

  function renderSettings() {
    const s = S.boot.settings;
    $("#outDir").textContent = $("#outDir").title = s.outputDir;
    check($("#themeSeg"), (b) => b.dataset.theme === s.theme);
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
      toast(added.length ? `${plural(added.length, "term")} added to the watchlist.` : "Removed from the watchlist.", 8000,
        { label: "Undo", fn: () => saveWatch(was, "Undone.", false) });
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

  function bindSettings() {
    $("#outChange").onclick = async () => {
      const p = await S.api.pick_folder();
      if (!p) return;
      S.boot.settings.outputDir = p;
      await refreshRun();  // another folder has its own history
      renderSettings();
      loadHealth();
      loadRegister();
    };
    $("#outOpen").onclick = () => S.api.open_folder();
    $$("#themeSeg button").forEach((b) => (b.onclick = () => { setSetting("theme", b.dataset.theme); applyTheme(b.dataset.theme); renderSettings(); }));
    $$("#autoSeg button").forEach((b) => (b.onclick = async () => { await setSetting("autoCheck", b.dataset.auto); renderSettings(); }));
    $("#autoDay").onchange = (e) => setSetting("autoWeekday", Number(e.target.value));
    $("#autoTime").onchange = (e) => setSetting("autoTime", e.target.value);
    $$("[data-setting]").forEach((el) => (el.onchange = () => setSetting(el.dataset.setting, el.checked)));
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
    for (const id of ["srcSeg", "dPreset", "dOnly", "themeSeg", "autoSeg"]) {  // radio groups move with the arrow keys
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
  function show(name) {
    if (name === "digest") prepDigest();
    else if (name === "sources") loadHealth();
    else if (name === "settings") renderSettings();
  }
  function refresh() {
    if (!S.boot) return;
    renderSources();
    renderSettings();
  }
  return { init, show, refresh };
})();
