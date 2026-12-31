/* Clients: the list, the add/edit form, the import, a client's page, "What applies to your clients" (window.Questions)
   and the "Record an event" sheet.
   Also window.Filings: the filing rows and the filing panel, which Calendar uses too.
   Loaded after app.js (which owns N, S and the helpers) and before calendar.js. */
"use strict";

/* ================ filings: rows and panel, shared with calendar.js ================ */
window.Filings = (() => {
  const REG_OF = { MCA: "MCA", SEBI: "SEBI", GST: "CBIC", "Income tax": "CBDT", TDS: "CBDT", "PF and ESI": "EPFO" };
  const tabs = (f) => S.boot.fileTabs[REG_OF[f.area]] || S.boot.fileTabs[f.regulator];
  /** Colour of an area: as text or a tab in this theme, or (solid) as a fill under white text. */
  const color = (f, solid = false) => { const t = tabs(f); return t ? t[!solid && isDark() ? 1 : 0] : solid ? "var(--none)" : "var(--ink-3)"; };
  const isClosed = (f) => f.state === "filed" || f.state === "na";
  const asks = (f) => !isClosed(f) && (f.maybe || []).length > 0;
  /** "GSTR-9 / GSTR-9C" are two forms: each is said once in a list of them. */
  const formsOf = (f) => (f.form ? f.form.split(" / ") : [f.name]);
  const days = (f) => daysUntil(f.due);
  const idOf = (f) => `${f.clientId}~${f.key}`;
  const areaAt = (f) => { const i = S.boot.areas.indexOf(f.area); return i < 0 ? 99 : i; };
  /** Earliest first and, on one day, the user's own work first. */
  const byDue = (a, b) => a.due.localeCompare(b.due) || areaAt(a) - areaAt(b);
  const find = (list, id) => list.find((f) => idOf(f) === id);
  const formPeriod = (f) => N.unsaid(f, f.form, f.period).join(", ");
  /** Some of the work is done rather than filed: a meeting held, a notice sent, a certificate given. */
  const verb = (f) => (f.task ? "Mark done" : "Mark filed");
  /** A notice that asks for a reply: it can be worked on step by step. */
  const isNotice = (f) => !!f.jobId || /\|(gst_notice_reply|it_notice_reply|it_defective|it_adjustment)$/.test(f.key);
  const stampOf = (f, now = false) => N.stamp(f.task && f.state === "filed" ? "done" : f.state, now);
  let added = new Set();  // filings an event has just brought
  let fresh = "";  // the filing whose stamp was pressed a moment ago
  let here = new Set();  // closed on the page now open: they stay in their place there, stamped
  const press = (ids) => { ids.forEach((id) => here.add(id)); if (ids.length === 1) { fresh = ids[0]; setTimeout(() => (fresh = ""), 800); } };

  /** Paint without losing the place: focus and scroll come back to the same control. */
  function keepPlace(root, paint) {
    const at = root.contains(document.activeElement) ? document.activeElement : null, mark = at?.closest("[data-f]")?.dataset.f, act = at?.dataset.act;
    const v = at?.dataset.v, tops = $$("[data-keep]", root).map((el) => [el.dataset.keep, el.scrollTop]);
    paint();
    tops.forEach(([k, top]) => { const el = $(`[data-keep="${k}"]`, root); if (el) el.scrollTop = top; });
    if (!at || root.contains(document.activeElement)) return;
    const back = (at.id && document.getElementById(at.id))
      || (act && $$(`[data-act="${act}"]`, root).find((el) => el.closest("[data-f]")?.dataset.f === mark && el.dataset.v === v))
      || (mark && $$("[data-f]", root).find((el) => el.dataset.f === mark)?.querySelector("button")) || $("[data-home]", root);
    back?.focus({ preventScroll: true });
  }

  const rel = (f) => { const n = days(f); return `<small class="${n < 0 && !isClosed(f) ? "is-bad" : ""}">${esc(isClosed(f) ? "" : N.relDay(n))}</small>`; };
  /** What a button in a row does, for who hears it without seeing the row. one: it is about this client alone. */
  const tells = (label, f, one = true) => ` aria-label="${esc(`${label}: ${N.withPeriod(f)}${one ? `, ${f.clientName}` : ""}`)}"`;
  /** One filing as a ledger row. who: show the client. tick: a checkbox in front, checked or not. */
  function row(f, { who = false, tick = null, gap = false } = {}) {
    const done = isClosed(f);
    return `<div class="row fl-row${done ? " is-done" : ""}${cur?.f && !cur.host && idOf(cur.f) === idOf(f) ? " is-cur" : ""}${tick === null && !gap ? "" : " has-tick"}" data-f="${esc(idOf(f))}" style="--c:${color(f)}">
      ${tick === null ? gap ? "<span></span>" : "" : `<input type="checkbox" data-act="tick" ${tick ? "checked" : ""} aria-label="Select ${esc(f.name)}, ${esc(f.clientName)}">`}<i></i>
      <div class="a">${esc(N.fmtDate(f.due, "short"))}${rel(f)}</div>
      <div><button class="t" data-act="open">${esc(f.name)}</button>
        <div class="s">${who ? `<button class="cl" data-act="client">${N.monogram({ id: f.clientId, name: f.clientName })}${esc(f.clientName)}</button>` : ""}${formPeriod(f) ? `<span>${esc(formPeriod(f))}</span>` : ""}${added.has(idOf(f)) ? `<span class="fl-new">Just added</span>` : ""}${
          asks(f) ? `<span class="fl-ask">Check if this applies</span>` : ""}${f.estimated && !done ? "<span>Estimated date</span>" : ""}${f.moved ? "<span>Date changed</span>" : ""}${f.confidence === "check" && !done ? `<span class="fl-ask">Confirm this date</span>` : ""}${
          f.state === "filed" ? `<span>${f.task ? "Done" : "Filed"} ${esc(N.fmtDate(f.filedOn, "short"))}${f.ack ? `, ${esc(f.ack)}` : ""}</span>` : f.state === "na" && f.reason ? `<span>${esc(f.reason)}</span>` : ""}</div></div>
      <div class="r">${done ? stampOf(f, fresh === idOf(f)) : asks(f) ? `<button class="btn btn-quiet btn-small" data-act="open"${tells("Check", f)}>Check</button>` : f.jobId ? Work.goBtn(f.jobId, tells("Continue", f)) : `<button class="btn btn-quiet btn-small" data-act="file"${tells(verb(f), f)}>${verb(f)}</button>`}</div>
    </div>`;
  }

  /** Save a change to one filing, say so and offer to put it back. Throws if it could not be saved. */
  async function change(f, what, said) {
    const res = await N.call("set_filing", f.clientId, f.key, what);
    if (what.state && what.state !== "open") press([idOf(f)]);
    if (said) N.toast(said, { undo: res.undo });
    N.changed();
    return res.filing;
  }
  /** Ask for the date and number, for one filing or several. */
  async function file(list, opts = {}) {
    return (await N.markFiled(list, { ...opts, done: (saved) => { press(saved.map(idOf)); opts.done?.(saved); } })) || null;
  }
  /** Focus something after a repaint and bring it into view, no further than needed. */
  function land(el) {
    if (!el) return;
    if (!el.matches("button, input, select, a, [tabindex]")) el.tabIndex = -1;
    el.focus({ preventScroll: true });
    el.scrollIntoView({ block: "nearest" });
  }

  /* ---------------- the panel ---------------- */
  /* One panel at a time. It sits in `host`, or slides over the right of the window when there is none. */
  let cur = null;  // {f, host, back, form, from, onClose}
  function overlayHost() {
    let el = $("#filingPane");
    if (!el) {
      el = document.createElement("aside");
      el.id = "filingPane"; el.className = "pane"; el.inert = true;
      el.setAttribute("aria-label", "Filing");
      $(".app").append(el);
    }
    return el;
  }
  async function options() { return (options.v ||= await N.call("client_options")); }
  /** A question about the client: {text, help, choices: [[value, label]]}. null: it is about the event, or needs the form. */
  function question(k) {
    const o = options.v, f = o?.facts.find((x) => x.key === k);
    if (k === "gst_scheme" && o) return { text: o.questions[k], help: "", choices: o.schemes.map((s) => [s.key, s.key === "qrmp" ? "Quarterly (QRMP)" : "Monthly"]) };
    return f ? { text: `${f.question}?`, help: f.help || "", choices: [["yes", "Yes"], ["no", "No"]] } : null;
  }
  /** The key of one of the questions of a recorded event, which belongs to that event and not to the client. */
  const ofEvent = (f, k) => f.kind === "event" && k !== "type" && !question(k);
  /** Answer one of them for a recorded event. Its open filings are worked out again. */
  async function setEvent(clientId, rowId, key, yes) {
    const e = (await N.call("questions")).events.find((x) => x.rowId === rowId && x.key === key && x.clientId === clientId);
    if (!e) throw new Error("This has been answered already.");
    const { undo } = await N.call("edit_event", rowId, e.date, { ...e.extra, [key]: yes });
    N.toast(`${e.event}, ${e.clientName}: ${yes ? "Yes" : "No"}.`, { undo });
  }
  const answerButtons = (k, small = true) => question(k).choices.map(([v, l]) => `<button class="btn btn-quiet${small ? " btn-small" : ""}" data-act="fact" data-k="${esc(k)}" data-v="${esc(v)}">${esc(l)}</button>`).join("");

  async function open(f, { host = null, back = null, focus = true, onClose = null } = {}) {
    const from = cur?.from || (focus ? document.activeElement : null);
    if (cur && cur.f && idOf(cur.f) !== idOf(f)) await leave();
    if ((f.maybe || []).length) await options().catch(() => {});
    const same = cur?.f && idOf(cur.f) === idOf(f);
    cur = { f, host, back, form: same ? cur.form : "", from, onClose };
    const el = host || overlayHost();
    if (!host) { el.inert = false; el.classList.add("is-open"); }
    draw();
    if (!same) { const body = $("[data-keep=panel]", el); if (body) body.scrollTop = 0; }
    if (focus) $("[data-home]", el)?.focus({ preventScroll: true });
  }
  /** Any other content for the side pane: a day, or one filing for several clients. */
  function custom(html, { focus = true, bind, onClose = null } = {}) {
    const el = overlayHost();
    cur = { f: null, host: null, from: cur?.from || (focus ? document.activeElement : null), onClose };
    el.inert = false; el.classList.add("is-open");
    keepPlace(el, () => (el.innerHTML = html));
    bind?.(el);
    if (focus) $("[data-home]", el)?.focus({ preventScroll: true });
  }
  function close({ focus = true } = {}) {
    if (!cur) return;
    leave();
    const { from, host, onClose } = cur, el = $("#filingPane"), had = el?.contains(document.activeElement);
    cur = null;
    markRow();
    if (el) { el.classList.remove("is-open"); el.inert = true; if (!host) el.innerHTML = ""; }
    if (focus && had && from?.isConnected) from.focus({ preventScroll: true });
    onClose?.(focus);
  }
  /** After a reload: show the filing as it is now, unless something is half typed. */
  function refresh(list) {
    if (!cur?.f) return;
    const now = find(list, idOf(cur.f));
    if (!now) {  // answered: it doesn't apply to this client
      if (cur.answered && !cur.host) { close({ focus: false }); $(`#view-${N.view} [data-home]`)?.focus({ preventScroll: true }); }
      return;
    }
    cur.f = now;
    draw();
  }
  /** A note being typed is saved before the panel shows something else. */
  function leave() { const el = $("#fpNote"); return el && cur.f ? saveNote(el, cur.f) : null; }
  const unsaved = new Map();  // notes that could not be saved: they are there again when the filing is opened, and tried again when it is left
  async function saveNote(el, f) {
    const said = $("#fpNoteSaid"), text = el.value, id = idOf(f);
    if (text === (f.note || "")) { unsaved.delete(id); return; }
    unsaved.set(id, text);
    try {
      f.note = (await N.call("set_filing", f.clientId, f.key, { note: text })).filing?.note ?? text;
      if (unsaved.get(id) === text) unsaved.delete(id);
      if (said?.isConnected) { said.textContent = "Note saved."; said.classList.remove("is-bad"); }
    } catch (e) {
      if (said?.isConnected) { said.textContent = `Note not saved. ${e.message.replace(/[^.!?]$/, "$&.")} Your text is still here.`; said.classList.add("is-bad"); }
      else N.toast(`Note not saved. ${e.message.replace(/[^.!?]$/, "$&.")} Open ${f.name} for ${f.clientName} again: your text is still there.`, { bad: true, ms: 15000 });
    }
  }

  /* Ticked steps are kept with the filing when the engine stores them (stepsDone); otherwise until the app closes. */
  const ticked = new Map(), stored = (f) => Array.isArray(f.stepsDone), ticksOf = (f) => (stored(f) ? f.stepsDone : ticked.get(idOf(f)) || []);
  const FORMS = {
    filed: (f) => `<form class="fp-form" data-form="filed"><label class="field"><span>${f.task ? "Done on" : "Filed on"}</span><input type="date" id="fpFiled" max="${N.today}" value="${esc(f.filedOn)}"></label>${f.task ? "" : `<label class="field"><span>SRN or acknowledgement number</span><input id="fpAck" value="${esc(f.ack)}" autocomplete="off" spellcheck="false"></label>`}`,
    na: (f) => `<form class="fp-form" data-form="na"><label class="field"><span>Why does it not apply?</span><input id="fpReason" value="${esc(f.reason || "")}" autocomplete="off" maxlength="300"></label>`,
    due: (f) => `<form class="fp-form" data-form="due"><label class="field"><span>New due date</span><input type="date" id="fpDue" value="${esc(f.due)}"></label>`,
    agm: () => `<form class="fp-form" data-form="agm"><label class="field"><span>Date the AGM was held</span><input type="date" id="fpAgm"></label>`,
  };
  const formEnd = (label) => `<p class="form-error" role="alert" hidden></p><div class="fp-acts"><button class="btn btn-small">${label}</button><button type="button" class="linkish" data-act="cancel">Cancel</button></div></form>`;

  function html() {
    const { f, form, back } = cur, done = isClosed(f), n = days(f), late = n < 0 && !done;
    const unsure = f.confidence === "check" && !done;
    const why = [f.why === "Check if this applies" ? f.who : f.why, f.estimated || unsure ? "" : f.ruleNote].filter(Boolean).map((t) => `<p>${esc(t)}</p>`).join("");
    const ticks = new Set(ticksOf(f));
    const ask = done ? "" : (f.maybe || []).map((k, i) => {
      const q = question(k), text = q?.text || f.questions?.[i] || k;
      return `<div class="fp-ask"><b>${esc(text)}</b>${q?.help ? `<p>${esc(q.help)}</p>` : ""}<div class="fp-acts">${q ? answerButtons(k) : ofEvent(f, k) ? [["yes", "Yes"], ["no", "No"]].map(([v, l]) => `<button class="btn btn-quiet btn-small" data-act="evfact" data-k="${esc(k)}" data-v="${v}">${l}</button>`).join("") : `<button class="btn btn-quiet btn-small" data-act="profile">Answer</button>`}</div></div>`;
    }).join("");
    return `<div class="fp-bar">${back ? `<button class="linkish" data-act="back">${esc(back.label)}</button>` : "<span></span>"}${cur.host ? "" : closeBtn()}</div>
    <div class="fp" data-keep="panel" data-f="${esc(idOf(f))}">
      <p class="fp-date${late ? " is-late" : ""}">${esc(N.fmtDate(f.due, "short"))}</p>
      <p class="fp-rel${late ? " is-late" : ""}">${done ? "Due date" : esc(N.relDay(n))}${f.moved ? `. Changed from ${esc(N.fmtDate(f.origDue, "short"))}` : ""}${f.estimated && !done ? ". Estimated" : ""}</p>
      <h2 tabindex="-1" data-home>${esc(f.name)}</h2>
      <p class="fp-meta">${esc(N.unsaid(f, f.period, f.form).concat(f.regulator || []).join(", "))}</p>
      <button class="cl" data-act="client">${N.monogram({ id: f.clientId, name: f.clientName })}${esc(f.clientName)}</button>
      ${ask ? `<div class="fp-box"><h3>Check if this applies</h3>${ask}</div>` : ""}
      ${f.estimated && !done ? `<div class="fp-box"><h3>This date is an estimate</h3><p>${esc(f.ruleNote || "It depends on when the AGM is held.")}</p>${
        form === "agm" ? FORMS.agm(f) + formEnd("Save AGM date") : `<button class="btn btn-quiet btn-small" data-act="form" data-form="agm">Enter the AGM date</button>`}</div>` : ""}
      ${unsure ? `<div class="fp-box"><h3>Confirm this date</h3>${f.ruleNote && !f.estimated ? `<p>${esc(f.ruleNote)}</p>` : ""}<p>This rule is changing or could not be fully confirmed. Check it on the official site before you rely on it.</p>${f.source ? `<button class="linkish" data-act="source">Open the source</button>` : ""}</div>` : ""}
      ${form === "filed" ? FORMS.filed(f) + formEnd("Save") : done ? `<div class="fp-done">${stampOf(f, fresh === idOf(f))}<div>${f.state === "filed" ? `<b>${f.task ? "Done" : "Filed"} ${esc(N.fmtDate(f.filedOn, "short"))}</b><span>${f.task ? "" : f.ack ? `SRN or acknowledgement: ${esc(f.ack)}` : "No SRN or acknowledgement number entered"}</span>` : `<b>Not applicable</b><span>${esc(f.reason || "")}</span>`}</div></div>
        <div class="fp-acts">${f.jobId ? `<button class="btn btn-quiet btn-small" data-act="reply">Open the notice</button>` : ""}${f.state === "filed" ? `<button class="btn btn-quiet btn-small" data-act="form" data-form="filed">${f.task ? "Change date" : "Change date or number"}</button>` : ""}<button class="btn btn-quiet btn-small" data-act="reopen">Mark as not done</button></div>`
      : `<div class="fp-main">${isNotice(f) ? `<button class="btn" data-act="reply">${f.jobId ? "Continue the reply" : "Set up the reply"}</button>` : ""}<button class="btn${isNotice(f) ? " btn-quiet" : ""}" data-act="file">${verb(f)}</button>${f.portal ? `<button class="btn btn-quiet" data-act="portal">Open the portal</button>` : ""}</div>`}
      ${form === "na" || form === "due" ? FORMS[form](f) + formEnd(form === "na" ? "Mark not applicable" : "Save new date")
        : done ? "" : `<div class="fp-acts fp-more">${f.manual ? "" : `<button class="linkish" data-act="form" data-form="na">Doesn't apply</button>`}<button class="linkish" data-act="form" data-form="due">Change date</button>${f.manual ? `<button class="linkish" data-act="drop">Delete</button>` : ""}${f.moved ? `<button class="linkish" data-act="undue">Put back ${esc(N.fmtDate(f.origDue, "short"))}</button>` : ""}</div>`}
      ${N.view === "calendar" ? "" : `<button class="linkish fp-cal" data-act="calendar">Show in Calendar</button>`}
      ${(f.steps || []).length ? `<section><h3>Steps</h3><ul class="fp-steps">${f.steps.map((s, i) => `<li><label><input type="checkbox" data-act="step" data-i="${i}" ${ticks.has(i) ? "checked" : ""}><span>${esc(s)}</span></label></li>`).join("")}</ul>${stored(f) ? "" : `<p class="hint">Ticks last until you close Notified. To keep your place, write it in the note.</p>`}</section>` : ""}
      ${(f.keepReady || []).length ? `<section><h3>Keep ready</h3><ul class="fp-list">${f.keepReady.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></section>` : ""}
      <section><h3><label for="fpNote">Note</label></h3><textarea id="fpNote" rows="2" placeholder="Only your team sees this">${esc(unsaved.get(idOf(f)) ?? (f.note || ""))}</textarea><p class="saved${unsaved.has(idOf(f)) ? " is-bad" : ""}" id="fpNoteSaid" role="status">${unsaved.has(idOf(f)) ? "This note is not saved yet. It is tried again when you leave it." : ""}</p></section>
      ${why ? `<section><h3>Why this is here</h3>${why}</section>` : ""}
      <p class="fp-law">${f.law ? `${esc(f.law)}. ` : ""}${f.manual ? "You added this date." : `Dates are a guide; confirm on the official site.${f.checked ? ` Rule checked ${esc(N.fmtDate(f.checked))}.` : ""}`}${f.source && f.confidence !== "check" ? ` <button class="linkish" data-act="source">Source</button>` : ""}</p>
    </div>`;
  }
  const closeBtn = () => `<button class="icon-btn" data-act="close" aria-label="Close" title="Close (Esc)"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15"/></svg></button>`;

  /** Mark the row the panel belongs to. */
  function markRow() { const id = cur?.f && !cur.host ? idOf(cur.f) : ""; $$(".fl-row").forEach((el) => el.classList.toggle("is-cur", el.dataset.f === id)); }
  function draw() {
    markRow();
    const el = cur.host || overlayHost(), note = $("#fpNote", el), typed = note && el.contains(note) && $(".fp", el)?.dataset.f === idOf(cur.f) ? note.value : null;
    const half = $$(".fp-form input", el).map((i) => [i.id, i.value]);  // a half-filled form outlives a repaint
    keepPlace(el, () => (el.innerHTML = html()));
    if (typed !== null && typed !== (cur.f.note || "")) $("#fpNote", el).value = typed;
    half.forEach(([id, v]) => { const i = document.getElementById(id); if (i) i.value = v; });
    el.onclick = onClick; el.onchange = onChange; el.onsubmit = onSubmit;
  }
  function showForm(name, back) {
    cur.form = name;
    draw();
    const el = cur.host || overlayHost();
    if (name) { const i = $(".fp-form input", el); i?.focus(); i?.scrollIntoView({ block: "nearest" }); }
    else $(`[data-act=form][data-form=${back}]`, el)?.focus();
  }
  async function onClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b || !cur) return;
    const { f, back, form } = cur, act = b.dataset.act;
    if (act === "close") close();
    else if (act === "back") { await leave(); cur = { ...cur, f: null }; back.fn(); }
    else if (act === "profile") { close({ focus: false }); N.go("clients", { id: f.clientId, edit: true }); }
    else if (act === "calendar") { close({ focus: false }); N.go("calendar", { key: f.key, clientId: f.clientId, date: f.due }); }
    else if (act === "client") { close({ focus: false }); N.go("clients", { id: f.clientId }); }
    else if (act === "reply") { close({ focus: false }); N.go("work", f.jobId ? { id: f.jobId } : { from: f }); }
    else if (act === "portal") N.api.open_url(f.portal);
    else if (act === "source") N.api.open_url(f.source);
    else if (act === "form") showForm(b.dataset.form);
    else if (act === "cancel") showForm("", form);
    else if (act === "file") { await leave(); file([f]); }
    else if (act === "reopen" || act === "undue" || act === "fact" || act === "evfact" || act === "drop") {
      const free = N.hold(b);
      try {
        if (act === "reopen") await change(f, { state: "open", filedOn: "", ack: "", reason: "" }, `${f.name} is open again.`);
        else if (act === "undue") await change(f, { due: "" }, `Due date is ${N.fmtDate(f.origDue, "short")} again.`);
        else if (act === "drop") { const { undo } = await N.call("delete_manual", f.clientId, f.key); close(); N.toast(`${f.name} deleted.`, { undo }); N.changed(); }
        else if (act === "evfact") { cur.answered = true; await setEvent(f.clientId, f.eventRowId, b.dataset.k, b.dataset.v === "yes"); N.changed(); }
        else { cur.answered = true; await setFact(f.clientId, b.dataset.k, b.dataset.v); }
      } catch (err) { free(); N.toast(`Not saved. ${err.message}`, { bad: true }); }
    }
  }
  async function onChange(e) {
    const el = e.target, f = cur?.f;
    if (!f) return;
    if (el.id === "fpNote") saveNote(el, f);
    else if (el.dataset.act === "step") {
      const ticks = $$("[data-act=step]:checked", cur.host || overlayHost()).map((x) => Number(x.dataset.i));
      if (!stored(f)) { ticked.set(idOf(f), ticks); return; }
      try { f.stepsDone = (await N.call("set_filing", f.clientId, f.key, { stepsDone: ticks })).filing?.stepsDone ?? ticks; }
      catch (err) { el.checked = !el.checked; N.toast(`Step not saved. ${err.message}`, { bad: true }); }
    }
  }
  async function onSubmit(e) {
    e.preventDefault();
    const form = e.target, kind = form.dataset.form, f = cur.f, input = $("input", form), err = $(".form-error", form), go = $("button", form);
    const say = (t) => { err.textContent = t; err.hidden = !t; if (t) input.focus(); };
    if (input.type === "date") { fixYear(input); if (!input.value || oddDate(input)) return say("Enter the full date."); }
    else if (!input.value.trim()) return say("Say why in a few words, so it is clear later.");
    say("");
    const free = N.hold(go);
    try {
      if (kind === "agm") { const { undo } = await N.call("set_agm", f.clientId, agmYear(f), input.value); N.toast("AGM date saved. Due dates that depend on it are worked out again.", { undo }); }
      else if (kind === "filed") await change(f, { state: "filed", filedOn: input.value, ack: $("#fpAck", form)?.value.trim() ?? f.ack }, "Saved.");
      else if (kind === "na") await change(f, { state: "na", reason: input.value.trim() }, `${f.name} marked not applicable.`);
      else await change(f, { due: input.value }, `Due date changed to ${N.fmtDate(input.value, "short")}.`);
      if (cur) { cur.form = ""; if (kind === "agm") N.changed(); }
    } catch (x) { free(); say(`Not saved. ${x.message}`); }
  }
  const agmYear = (f) => f.fy || f.key.split("|")[1];

  /** Answer one question about a client: filings that depend on it appear or go away. */
  async function setFact(clientId, key, value, tell = true) {
    await options();
    const { undo } = await N.call("save_client", { id: clientId, ...(key === "gst_scheme" ? { gst_scheme: value } : { facts: { [key]: value } }) }), q = question(key);
    N.toast(`${q.text} ${q.choices.find(([v]) => v === value)[1]}.`, { undo });
    if (tell) N.changed();
  }

  /* ---------------- one filing for several clients, in Calendar and on Today ---------------- */
  const dateHead = (date, done) => { const n = daysUntil(date), late = n < 0 && !done; return `<p class="fp-date${late ? " is-late" : ""}">${esc(N.fmtDate(date, "short"))}</p><p class="fp-rel${late ? " is-late" : ""}">${esc(done ? "Done" : N.relDay(n))}</p>`; };
  const FIND_FROM = 12;
  let who = { id: "", q: "", done: false };  // the group in the panel: what is typed in its find box, and whether its done ones are shown
  const whoHit = (name) => !who.q.trim() || name.toLowerCase().includes(who.q.trim().toLowerCase());
  /** Those still open come first; those done are folded under their number. */
  function groupHtml(id, filings) {
    if (who.id !== id) who = { id, q: "", done: false };
    const f = filings[0], open = filings.filter((x) => !isClosed(x)), done = filings.filter(isClosed);
    const line = (x) => `<li data-f="${esc(idOf(x))}" data-name="${esc(x.clientName)}"${whoHit(x.clientName) ? "" : " hidden"}><button class="cl" data-act="one">${N.monogram({ id: x.clientId, name: x.clientName })}<span>${esc(x.clientName)}</span></button>${isClosed(x) ? stampOf(x) : x.jobId ? `<button class="linkish" data-act="one"${tells("Notice", x)}>Notice</button>` : `<button class="linkish" data-act="file-one"${tells(verb(x), x)}>${verb(x)}</button>`}</li>`;
    return `<div class="fp" data-keep="panel" data-f="${esc(id)}">${dateHead(f.due, !open.length)}<h2 tabindex="-1" data-home>${esc(f.name)}</h2>
      <p class="fp-meta">${esc([...N.unsaid(f, f.period, f.form), f.regulator || f.area, open.length && done.length ? `${open.length} of ${filings.length} clients still open` : `${filings.length} clients`].filter(Boolean).join(", "))}</p>
      ${open.length ? `<div class="fp-main"><button class="btn" data-act="file-all">${open.length > 1 ? `Mark several ${f.task ? "done" : "filed"}` : verb(f)}</button></div>` : ""}
      ${filings.length > FIND_FROM ? `<input type="search" class="who-find" id="whoFind" placeholder="Find a client" aria-label="Find a client" autocomplete="off" value="${esc(who.q)}">` : ""}
      <ul class="cal-who">${open.map(line).join("")}</ul>
      ${done.length && open.length ? `<button class="fp-fold" data-act="who-done" aria-expanded="${who.done}"><svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m8 5 5 5-5 5"/></svg>${f.task ? "Done" : "Filed or closed"}: ${done.length}</button>` : ""}${done.length && (who.done || !open.length) ? `<ul class="cal-who">${done.map(line).join("")}</ul>` : ""}
      <p class="fp-meta">Pick a client for the steps, the portal and notes.</p></div>`;
  }
  const foldDone = () => (who.done = !who.done);
  document.addEventListener("input", (e) => {
    if (e.target.id !== "whoFind") return;
    who.q = e.target.value;
    $$("li[data-name]", e.target.closest(".fp")).forEach((li) => (li.hidden = !whoHit(li.dataset.name)));
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.defaultPrevented || !cur || $("dialog[open]") || drawerOpen()) return;
    const el = cur.host || overlayHost();
    if (!el.contains(document.activeElement) && cur.host) return;
    e.preventDefault();
    if (cur.form) showForm("", cur.form);
    else if (cur.f && cur.back) $("[data-act=back]", el).click();
    else if (!cur.host) close();
  });
  const isOpen = () => !!cur, current = () => cur?.f || null;
  const justAdded = (list) => (added = new Set(list.map(idOf)));
  return { dateHead, groupHtml, foldDone, setEvent, ofEvent, land, closedHere: (f) => here.has(idOf(f)), forgetHere: () => (here = new Set()), row, tells, verb, stampOf, areaAt, byDue, justAdded, open, custom, close, refresh, change, file, setFact, options, question, answerButtons, color, isClosed, asks, formsOf, days, idOf, find, keepPlace, closeBtn, isOpen, current, isNotice };
})();

/* ================ clients ================ */
window.Clients = (() => {
  const F = window.Filings;
  let mode = "list", list = [], page = null, opts = null, q = "", owner = null, only = "", sort = null, no = 0, loading = null, slow = 0, added = null, moreDue = false, moreUps = false, showDone = false, moreAsks = false, earlier = false, showIds = false, turn = 0;  // turn: pages asked for so far
  let importing = null, freshUid = "";  // importing: what the import calls answered, with {picked:Set, types:{row: type}, step}
  let picks = new Set(), lastPick = null, barUp = false, waiting = [];  // picks: ids of the ticked clients. waiting: open questions of this client's recorded events
  const root = () => $("#view-clients");
  const fail = (what, e) => N.toast(`${what} ${e.message}`, { bad: true });
  const options = F.options;
  const SHORT_TYPE = { private: "Private", public: "Public", listed: "Listed", opc: "One person", partnership: "Partnership", trust: "Trust" };
  const typeName = (t) => options.v?.types.find((x) => x.key === t)?.label || "Type not set";
  const factsFor = (type) => options.v.facts.filter((f) => !f.types || f.types.includes(type));

  const head = (title, sub, tools = "", before = "") => `${before}<header class="head"><div><h1 tabindex="-1" data-home>${esc(title)}</h1>${sub ? `<p class="head-sub">${esc(sub)}</p>` : ""}</div><div class="head-tools">${tools}</div></header>`;
  /** The same with html in its line. */
  const headHtml = (title, sub, tools = "") => `<header class="head"><div><h1 tabindex="-1" data-home>${esc(title)}</h1><p class="head-sub">${sub}</p></div><div class="head-tools">${tools}</div></header>`;
  const btn = (act, label, quiet = true) => `<button class="btn${quiet ? " btn-quiet" : ""}" data-act="${act}">${label}</button>`;

  /* ---------------- which page ---------------- */
  /** False when another page was asked for before this one was ready: whoever waits must then leave the page and the focus alone. */
  async function show(o) {
    const me = ++turn;
    if (o) added = null;
    window.Questions.off();
    if (o?.questions) { F.close({ focus: false }); mode = "ask"; opts = o; no++; clearTimeout(slow); try { await options(); } catch (e) { return paintError(e); } return me === turn && window.Questions.show(o); }
    if (!o?.added) F.justAdded([]);
    opts = o || null;
    F.forgetHere();
    const toList = !o?.add && !o?.import && o?.id == null;
    if (toList) { mode = "list"; if (list.length && options.v) paintList(); }  // what is known already shows at once
    waitFor(() => toList || o?.id != null && !o.edit ? (toList ? !list.length && listGhost() : clientGhost(o.id)) : null, toList && !root().childElementCount);
    try { await options(); } catch (e) { return paintError(e); }
    if (me !== turn) return false;
    if (o?.add) return form(null);
    if (o?.import) return paintImport();
    if (o?.id != null && o.edit) return form(o.id);
    if (o?.id != null) { mode = "client"; moreAsks = moreDue = moreUps = showDone = earlier = showIds = false; page = null; await load(); }
    else { mode = "list"; page = null; const fresh = load(); if (!list.length) await fresh; }  // the list as last read can be used meanwhile
    if (me !== turn) return false;
    if (o?.event) Events.open({ clientId: o.id ?? null, eventId: typeof o.event === "string" ? o.event : null });
    if (o?.added && page) { moreDue = true; paintClient(); showAdded(); }
    if (o?.key && page) { const f = page.filings.find((x) => x.key === o.key); if (f) F.open(f); }
    return true;
  }
  /** After an event is recorded: the new filing and the first question about it, both in view, or the filing when both don't fit. */
  function showAdded() {
    const s = $(".scroll", root()), row = $(".fl-new", root())?.closest(".row"), yes = $('#clAsks [data-act="evfact"]', root()), ask = yes?.closest(".ask");
    if (!row && !ask) return;
    const box = s.getBoundingClientRect(), [a, b] = [row, ask].map((x) => x?.getBoundingClientRect());
    const top = Math.min(a?.top ?? Infinity, b?.top ?? Infinity), end = Math.max(a?.bottom ?? 0, b?.bottom ?? 0), both = end - top <= box.height - 24, first = both ? top : (a || b).top;
    if (first < box.top || (both ? end : (a || b).bottom) > box.bottom) s.scrollTop += first - box.top - 12;
    (yes && (both || !row) ? yes : $("button.t, button", row)).focus({ preventScroll: true });
  }
  /** Show a stand-in when an answer takes long enough to be noticed. now: the heading and its buttons need no answer. */
  function waitFor(ghost, now = false) {
    clearTimeout(slow);
    if (now) root().innerHTML = head("Clients", "", listTools());
    slow = setTimeout(ghost, 150);
  }
  const listTools = () => btn("import", "Import from Excel") + btn("event", "Record an event") + btn("add", "Add a client", false);
  const listGhost = () => { root().innerHTML = `${head("Clients", "", listTools())}<div class="scroll" aria-busy="true">${N.ghost(9)}</div>`; };
  function clientGhost(id) {
    const c = list.find((x) => x.id === id);
    root().innerHTML = `<header class="hero cl-hero"><button class="linkish cl-back" data-act="back">All clients</button><div class="cl-who">${c ? N.monogram(c, true) : ""}<div><h1 tabindex="-1" data-home>${esc(c?.name || "")}&nbsp;</h1></div></div></header><div class="scroll" aria-busy="true">${N.ghost(6)}</div>`;
  }
  async function load() {
    const me = ++no, on = turn, wanted = () => me === no && on === turn;
    try {
      if (mode === "client") {
        const id = opts?.id ?? page.client.id, [p, q] = await Promise.all([N.call("client", id, earlier), N.call("questions").catch(() => ({ events: [] }))]);
        if (wanted()) { clearTimeout(slow); page = p; waiting = q.events.filter((e) => e.clientId === id); paintClient(); }
      }
      else if (mode === "list") { const [r] = await Promise.all([N.call("clients"), Whose.load()]); if (wanted()) { clearTimeout(slow); list = r.clients; paintList(); } }
    } catch (e) {
      if (!wanted()) return;
      const id = mode === "client" && page?.client.id;  // shown a moment ago and gone now: its adding was undone
      if (id && !(await N.call("clients").catch(() => ({ clients: [{ id }] }))).clients.some((c) => c.id === id)) { if (wanted()) N.go("clients"); return; }
      paintError(e);
    }
  }
  function paintError(e) {
    clearTimeout(slow);
    root().innerHTML = `${head("Clients", "")}<div class="cl-empty"><h2>Clients couldn't be read</h2><p>${esc(e.message)}</p><button class="btn" data-act="retry">Try again</button></div>`;
  }

  /* ---------------- the list ---------------- */
  function paintList() {
    if (!list.length) {
      root().innerHTML = `${head("Clients", "")}<div class="cl-empty"><h2>Add your first client</h2>
        <p>Enter a name, pick the type and answer a few yes or no questions. Notified then works out what has to be filed and by when.</p>
        <div class="cl-acts">${btn("add", "Add a client", false)}${btn("import", "Import from Excel")}</div></div>`;
      return;
    }
    const mine = list.filter((c) => Whose.is(c.owner)), late = mine.reduce((n, c) => n + (c.overdue || 0), 0), many = list.length > 8, open = mine.filter((c) => c.toAsk?.length).length;
    const lone = list.some((c) => c.owner) && list.some((c) => !c.owner), byOwner = Whose.owners.length > 1 || lone;
    if (owner !== null && !lone) owner = null;
    picks = new Set(list.filter((c) => picks.has(c.id)).map((c) => c.id));
    const near = mine.filter((c) => (!q || `${c.name} ${c.industry || ""} ${c.owner || ""} ${typeName(c.type)}`.toLowerCase().includes(q.trim().toLowerCase())) && (owner === null || !c.owner));
    if (!many) only = "";
    const shown = near.filter(ONLY.find(([k]) => k === only)[2]);
    if (sort) { const [k, up] = sort; shown.sort((a, b) => cmp(key(a, k), key(b, k), up) || a.name.localeCompare(b.name)); }
    seen = shown.map((c) => c.id);
    const th = (k, label, cls = "", tip = "") => `<th${cls ? ` class="${cls}"` : ""}${tip ? ` title="${tip}"` : ""}${sort?.[0] === k ? ` aria-sort="${sort[1] > 0 ? "ascending" : "descending"}"` : ""}><button data-act="sort" data-v="${k}">${label}<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4-4 4 4M6 12l4 4 4-4"/></svg></button></th>`;
    const who = Whose.name ? `${Whose.name}'s ${plural(mine.length, "client")}` : plural(list.length, "client");
    const sub = `${esc(who)}${late ? `, ${plural(late, "filing")} overdue` : ""}${open ? `. <button class="linkish" data-act="ask-all">Answer questions for ${open === mine.length && open > 1 ? `all ${open}` : plural(open, "client")}</button>` : late ? "" : ", nothing overdue"}${Whose.name ? ` ${Whose.allBtn()}` : ""}`;
    const find = $("#clQ"), caret = find && find === document.activeElement ? find.selectionStart : null;
    F.keepPlace(root(), () => {
      root().innerHTML = headHtml("Clients", sub, listTools())
        + `${many || byOwner ? `<div class="filters cl-bar">${many ? `<div class="search search-small"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5"/><path d="m13 13 4 4"/></svg><input id="clQ" type="search" placeholder="Find a client" aria-label="Find a client" autocomplete="off" value="${esc(q)}"></div>` : ""}${
          byOwner ? `<select id="clOwner" aria-label="Whose clients"><option value="*">Everyone</option>${Whose.owners.map((o) => `<option value="=${esc(o)}"${owner === null && o === Whose.name ? " selected" : ""}>${esc(o)}</option>`).join("")}${lone ? `<option value=""${owner === null ? "" : " selected"}>Nobody yet</option>` : ""}</select>` : ""}${
          many ? `<div class="chips" role="group" aria-label="Show">${ONLY.map(([k, label, fits]) => `<button class="chip" data-act="only" data-v="${k}" aria-pressed="${only === k}">${label} <b>${near.filter(fits).length}</b></button>`).join("")}</div>` : ""}</div>` : ""}
        <div class="scroll" data-keep="list">${shown.length ? `<table class="cl-table cl-list"><thead><tr><th class="cl-t"><input type="checkbox" id="clAll" aria-label="Tick all ${shown.length} shown"></th>${th("name", "Client")}${th("owner", "Handled by")}${th("due", "Next due")}${th("late", "Late", "n")}${th("ask", "To answer", "n", "Questions that decide which filings apply")}</tr></thead><tbody>${shown.map(clientRow).join("")}</tbody></table>`
          : `<div class="card no-match"><h3>No clients match</h3><p>${esc(nothing(near.length))}</p><button class="btn btn-quiet" data-act="all">Clear filters</button></div>`}</div><div id="clBar"></div>`;
      paintPicks();
    });
    if (caret != null) $("#clQ")?.setSelectionRange(caret, caret);
  }
  let seen = [];  // ids of the clients shown, in their order
  /** What is ticked, brought up to date in place: the page isn't painted again for a tick. */
  function paintPicks() {
    const n = picks.size, here = seen.filter((id) => picks.has(id)).length, all = $("#clAll"), bar = $("#clBar");
    $$("[data-act=take]", root()).forEach((b) => { b.checked = picks.has(idNum(b.dataset.id)); b.closest("tr").classList.toggle("is-picked", b.checked); });
    if (all) { all.checked = here > 0 && here === seen.length; all.indeterminate = here > 0 && here < seen.length; }
    if (!bar) return;
    if (!n) { bar.innerHTML = ""; barUp = false; return; }
    const say = `${n} ticked${here < n ? `<small>${n - here} not shown</small>` : ""}`;
    if ($("b", bar)) $("b", bar).innerHTML = say;
    else bar.innerHTML = `<div class="act-bar cl-bulk${barUp ? "" : " is-up"}" role="group" aria-label="Ticked clients"><b role="status">${say}</b><button class="linkish" data-act="pick-none">Clear</button>
      <span class="end">${btn("bulk-owner", "Set who handles them")}${btn("bulk-event", "Record an event")}${btn("bulk-digest", "Create digests")}${btn("bulk-ask", "Answer questions")}</span></div>`;
    barUp = true;
  }
  const ticked = () => list.filter((c) => picks.has(c.id));
  /** Who looks after the ticked clients: one press on a name, or a new one typed. */
  function ownerSheet() {
    const cs = ticked(), ids = cs.map((c) => c.id), what = cs.length === 1 ? cs[0].name : `these ${cs.length} clients`;
    const names = [...new Map(list.map((c) => c.owner).filter(Boolean).map((o) => [o.toLowerCase(), o])).values()].sort((a, b) => a.localeCompare(b));
    const give = async (dlg, name) => {
      let res;
      try { res = await N.call("set_owner", ids, name); } catch (e) { throw new Error(`Not saved. ${e.message}`); }
      dlg.close();
      N.toast(name ? `${name} looks after ${plural(res.changed, "client")} now.` : `Nobody is set for ${plural(res.changed, "client")} now.`, { undo: res.undo });
      N.changed();
    };
    N.sheet(`<h2 id="shHead">Who looks after ${esc(what)}?</h2><p>Today, Calendar and Clients can then show one person's work.</p>
      ${names.length ? `<div class="chips own-chips">${names.map((o) => `<button type="button" class="chip" data-own="${esc(o)}">${esc(o)}</button>`).join("")}<button type="button" class="chip" data-own="">Nobody</button></div>` : ""}
      <label class="field"><span>${names.length ? "Someone else" : "Name"}</span><input id="ownName" maxlength="120" autocomplete="off"></label>
      <p class="form-error" role="alert" hidden></p><div class="sheet-actions"><button type="button" class="btn btn-quiet" data-close>Cancel</button><button class="btn">Save</button></div>`, {
      submit: async (dlg) => { const name = $("#ownName", dlg).value.trim(); if (!name) { $("#ownName", dlg).focus(); throw new Error("Type a name, or press one above."); } await give(dlg, name); },
      bind: (dlg) => dlg.addEventListener("click", async (e) => { const b = e.target.closest("[data-own]"); if (!b) return; try { await give(dlg, b.dataset.own); } catch (x) { const p = $(".form-error", dlg); p.textContent = x.message; p.hidden = false; } }),
    });
  }
  const inWeek = (c) => { const n = c.next ? F.days(c.next) : -1; return n >= 0 && n <= 7; };
  const ONLY = [["", "All", () => true], ["late", "Overdue", (c) => c.overdue > 0], ["week", "Due this week", inWeek], ["ask", "To answer", (c) => c.toAsk?.length > 0], ["match", "Updates to confirm", (c) => c.toConfirm > 0]];
  const most = (n) => (n ? String(99999 - n) : "");  // the most first
  const key = (c, k) => (k === "name" ? c.name : k === "owner" ? c.owner || "" : k === "late" ? most(c.overdue) : k === "ask" ? most(c.toAsk?.length) : c.next?.due || "");
  /** Those without an owner or a date stay last, whichever way it is sorted. */
  const cmp = (a, b, up) => (!a - !b) || a.localeCompare(b) * up;
  function nothing(some) {
    const what = { late: "has anything overdue", week: "has a filing due this week", ask: "has questions to answer", match: "has updates to confirm" }[only], who = owner === null ? Whose.name ? ` of ${Whose.name}` : "" : " that nobody handles yet";
    return some || !q ? `No client${who}${q ? ` matching “${q}”` : ""} ${what || "is here"}.` : `No client${who} matches “${q}”.`;
  }
  function clientRow(c) {
    const asks = c.toAsk?.length || 0, type = typeName(c.type), next = c.next;
    return `<tr data-id="${esc(c.id)}" data-f="${esc(c.id)}"><td class="cl-t"><input type="checkbox" data-act="take" data-id="${esc(c.id)}" aria-label="Tick ${esc(c.name)}"></td>
    <td><span class="cl-name">${N.monogram(c)}<button class="one-line" data-act="client" title="${esc(c.name)}, ${esc(type)}">${esc(c.name)}</button><small>${esc(SHORT_TYPE[c.type] || type)}</small></span></td><td class="one-line" title="${esc(c.owner || "")}">${esc(c.owner || "")}</td>
    <td class="cl-next">${next ? `<span title="${esc(next.name)}"><b>${esc(N.fmtDate(next.due, "short"))}</b><span class="one-line">${esc(next.name)}</span></span>` : `<span class="dim">${asks ? `${asks} to answer first` : c.overdue ? "Nothing further" : "Nothing due"}</span>`}</td><td class="n">${c.overdue ? `<b class="is-bad">${c.overdue}</b>` : ""}</td>
    <td class="n">${asks ? `<button class="cl-asks" data-act="ask-one" data-k="${esc(c.toAsk[0])}" title="${plural(asks, "question")} about ${esc(c.name)}">${asks}</button>` : ""}</td></tr>`;
  }

  /* ---------------- one client ---------------- */
  function questions(p) {
    const asked = new Map();
    p.filings.filter(F.asks).forEach((f) => f.maybe.forEach((k) => { if (!asked.has(k)) asked.set(k, new Set()); F.formsOf(f).forEach((x) => asked.get(k).add(x)); }));
    return [...asked].sort(([a], [b]) => (b === "type") - (a === "type") || (a === "gst_scheme") - (b === "gst_scheme")).map(([k, names]) => {
      const o = F.question(k), all = [...names], some = all.slice(0, 4).join(", ") + (all.length > 4 ? ` and ${all.length - 4} more` : "");
      if (!o) return k === "type" ? `<div class="ask" data-f="ask-type"><div><b>${esc(options.v.questions.type)}</b><p>The type decides which filings apply.</p></div><div class="cl-acts"><button class="btn btn-quiet btn-small" data-act="edit">Choose the type</button></div></div>` : "";
      return `<div class="ask" data-f="ask-${esc(k)}"><div><b>${esc(o.text)}</b><p>${o.help ? `${esc(o.help)} ` : ""}Decides ${esc(some)}.</p></div><div class="cl-acts">${F.answerButtons(k)}</div></div>`;
    }).filter(Boolean);
  }
  /** What a recorded event still asks: whether one of its forms has to be filed depends on it. */
  const eventAsks = () => waiting.map((e) => {
    const depends = [...new Set(page.filings.filter((f) => f.eventRowId === e.rowId && !F.isClosed(f) && (f.maybe || []).includes(e.key)).flatMap(F.formsOf))].join(", ");
    return `<div class="ask" data-f="ask-e${e.rowId}-${esc(e.key)}"><div><b>${esc(e.text)}</b><p>${esc(e.event)}, ${esc(N.fmtDate(e.date, "short"))}.${depends ? ` Decides ${esc(depends)}.` : ""}</p></div><div class="cl-acts">${[["yes", "Yes"], ["no", "No"]].map(([v, l]) => `<button class="btn btn-quiet btn-small" data-act="evfact" data-e="${e.rowId}" data-k="${esc(e.key)}" data-v="${v}">${l}</button>`).join("")}</div></div>`;
  });
  const sec = (title, note, body, late = false) => `<section class="sec"><div class="sec-h${late ? " is-late" : ""}"><h2>${title}</h2><span>${note}</span></div>${body}</section>`;
  function updateRow(u) {
    return `<div class="row is-update" data-f="u-${esc(u.uid)}" data-uid="${esc(u.uid)}" style="--c:${tabColor(u.regulator)}"><i></i><div class="a">${esc(u.regulator)}<small>${esc(u.date ? N.fmtDate(u.date, "short") : u.type || "")}</small></div>
      <div><button class="t" data-act="update">${esc(u.title)}</button><div class="s"><span>${u.why ? `Matched because: ${esc(u.why)}` : esc(u.type || "")}</span></div></div>
      <div class="r">${u.state === "yes" ? `${N.stamp("action", freshUid === u.uid)}<button class="linkish" data-act="match" data-v="">Undo</button>` : `<button class="btn btn-quiet btn-small" data-act="match" data-v="yes">Affects them</button><button class="btn btn-quiet btn-small" data-act="match" data-v="no">Doesn't</button>`}</div></div>`;
  }
  const ASKS = 3;  // questions shown before the rest is asked for
  const jump = (id, n, label) => `<button data-act="jump" data-to="${id}"${n ? "" : " disabled"}><b>${n}</b><span>${label}</span></button>`;
  function paintClient() {
    const c = page.client, isOpen = (f) => !F.isClosed(f), stays = (f) => isOpen(f) || F.closedHere(f);  // what was marked here stays where it was
    const rowsHere = page.filings.filter(stays).sort(F.byDue), done = page.filings.filter((f) => !stays(f)).sort((a, b) => b.due.localeCompare(a.due)), n = (l) => l.filter(isOpen).length;
    const jobs = page.work || [], onPage = new Set(jobs.filter((j) => j.state === "open").map((j) => j.id));
    const above = (f) => isOpen(f) && onPage.has(f.jobId);  // the notice at the top has that one
    const sure = rowsHere.filter((f) => !F.asks(f)), late = sure.filter((f) => F.days(f) < 0 && !above(f)), later = sure.filter((f) => F.days(f) > 30);
    const soon = sure.filter((f) => F.days(f) >= 0 && F.days(f) <= 30 && !above(f));
    const asks = [...eventAsks(), ...questions(page)], ups = page.updates.filter((u) => u.state !== "no"), rows = (l) => l.map((f) => F.row(f)).join("");
    const note = (l, text = "") => (n(l) ? text || n(l) : N.stamp("done"));
    const askSec = asks.length ? `<div id="clAsks" tabindex="-1">${sec("Check if this applies", plural(asks.length, "question"), (moreAsks ? asks : asks.slice(0, ASKS)).join("") + (!moreAsks && asks.length > ASKS ? `<button class="linkish cl-more" data-act="more-asks">${plural(asks.length - ASKS, "more question")}</button>` : ""))}</div>` : "";
    const confirm = ups.filter((u) => u.state !== "yes"), shownUps = moreUps || ups.length < 7 ? ups : [...confirm.slice(0, 5), ...ups.filter((u) => u.state === "yes").slice(0, 5)], shownLater = moreDue ? later : later.slice(0, 5), next = [...soon, ...later].find(isOpen), first = sure.find(isOpen);
    const nLate = n(late), welcome = added === c.id ? `<div class="cl-welcome" role="status"><p><b>${esc(c.name)} is added.</b> ${nLate ? `${plural(nLate, "filing")} may already be late. Mark what is done.` : next ? `First to do: ${esc(next.name)}, due ${esc(N.fmtDate(next.due, "short"))}. Press ${F.verb(next)} once it is done.` : asks.length ? "Answer the questions below to see what has to be done." : "Nothing regular was found for this client."}</p><button class="linkish" data-act="add">Add another client</button></div>` : "";
    F.keepPlace(root(), () => {
      root().innerHTML = `<header class="hero cl-hero"><button class="linkish cl-back" data-act="back">All clients</button>
        <div class="cl-top"><div class="cl-who">${N.monogram(c, true)}<div><h1 tabindex="-1" data-home>${esc(c.name)}</h1><p>${esc([typeName(c.type), c.industry, c.owner].filter(Boolean).join(", "))}</p></div></div>${first ? leaf(first) : ""}</div>
        <div class="cl-under"><div class="cl-figs">${jump("clSoon", n(soon), "Due in 30 days")}${jump("clWork", onPage.size, "Open notices")}${jump("clUps", confirm.length, "Updates to confirm")}</div>
          <div class="head-tools">${btn("edit", "Edit")}${btn("pending", `<span class="cl-wide">Copy what is pending</span><span class="cl-brief">Copy pending</span>`)}${btn("digest", `<span class="cl-wide">Create digest</span><span class="cl-brief">Digest</span>`)}<button class="btn btn-gold" data-act="event">Record an event</button></div></div></header>
      <div class="scroll" data-keep="client">${welcome}<div class="two"><div>
        ${jobs.length ? `<div id="clWork">${notices(jobs, c)}</div>` : ""}
        ${late.length ? sec("Overdue", note(late, nLate > 1 ? `<button class="linkish" data-act="late-file">Mark several done</button>` : ""), rows(late), true) : ""}
        ${asks.length && !late.length && !soon.length ? askSec : ""}
        <div id="clSoon">${sec("Due in the next 30 days", asks.length && (late.length || soon.length) ? `<button class="linkish" data-act="to-asks">${plural(asks.length, "question")} below may add more</button>` : soon.length ? note(soon) : "", rows(soon) || `<p class="note">${asks.length ? `${late.length ? "Nothing else is" : "Nothing"} confirmed yet for the next 30 days: answer the questions ${late.length ? "below" : "above"}.` : `${late.length || onPage.size ? "Nothing else is due" : "Nothing is due"} in the next 30 days.`}</p>`)}</div>
        ${asks.length && (late.length || soon.length) ? askSec : ""}
        ${later.length ? sec("Later", note(later), rows(shownLater) + (later.length > shownLater.length ? `<button class="linkish cl-more" data-act="more">Show all ${later.length}</button>` : "")) : ""}
        ${ups.length ? `<div id="clUps">${sec("Updates that may affect them", confirm.length ? `${confirm.length} to confirm` : "All confirmed", shownUps.map(updateRow).join("")
          + (ups.length > shownUps.length ? `<button class="linkish cl-more" data-act="more-ups">Show all ${ups.length}</button>` : confirm.length > 2 ? `<button class="linkish cl-more" data-act="none-affect">None of the ${confirm.length} to confirm affect them</button>` : ""))}</div>` : ""}
        ${page.hiddenEarlier || earlier ? `<p class="note">${earlier ? "Older dates, from before the client was added or more than six months old, are shown too. Some may not apply." : `${page.hiddenEarlier === 1 ? "1 older date is not shown: it is" : `${page.hiddenEarlier.toLocaleString("en-IN")} older dates are not shown: they are`} from before the client was added, or more than six months old. Some may not apply.`} <button class="linkish" data-act="earlier">${earlier ? "Hide them" : "Show them"}</button></p>` : ""}
        ${done.length ? sec("Done", done.length, showDone ? rows(done) : `<button class="linkish cl-more" data-act="done">Show filed and not applicable</button>`) : ""}
      </div><aside>${profile(c)}${agm()}${history()}</aside></div></div>`;
    });
    freshUid = "";
    F.refresh(page.filings);
  }
  /** The next open date, large, as on a notice. */
  function leaf(f) {
    const d = F.days(f);
    return `<div class="cl-leaf${d < 0 ? " is-late" : ""}"><b>${esc(N.fmtDate(f.due, "short"))}</b><span><strong>${esc(N.relDay(d))}</strong><em class="one-line" title="${esc(f.name)}">${esc(f.name)}</em></span></div>`;
  }
  /** Open notices, and the last few that are finished. */
  function notices(jobs, c) {
    if (!jobs.length) return "";
    const live = jobs.filter((j) => j.state === "open"), rest = jobs.filter((j) => j.state !== "open").slice(0, live.length ? 2 : 4);
    return sec("Notices", `<button class="linkish" data-work="new" data-client="${esc(c.id)}">Add a notice</button>`, [...live, ...rest].map((j) => Work.row(j, { who: false })).join(""));
  }
  /** PAN and GSTIN stay covered until asked for: the page may be open in front of others. */
  function idRows(c) {
    const cover = (v) => (showIds ? v : `ends ${v.slice(-4)}`), rows = [["PAN", c.pan && cover(c.pan)], ["GSTIN", (c.gstin || []).map(cover).join(", ")]].filter(([, v]) => v);
    return rows.map(([k, v], i) => `<dt>${k}</dt><dd>${esc(v)}${i === rows.length - 1 ? ` <button class="linkish" data-act="ids" aria-pressed="${showIds}">${showIds ? "Hide" : "Show"}</button>` : ""}</dd>`).join("");
  }
  function profile(c) {
    const facts = factsFor(c.type), yes = facts.filter((f) => c.facts[f.key] === "yes").map((f) => (f.key === "gst" && c.gst_scheme ? `GST ${c.gst_scheme === "qrmp" ? "quarterly" : "monthly"}` : FACT[f.key] || f.label)), no = facts.filter((f) => c.facts[f.key] === "no").map((f) => FACT[f.key] || f.label);
    const dl = [["Handled by", c.owner], [c.type === "llp" ? "LLPIN" : "CIN", c.cin], ["Incorporated", c.incorporated && N.fmtDate(c.incorporated)], ["Watch terms", (c.watch || []).join(", ")],
      ["Answered no", no.join(", ")], ["Address", c.address], ["Notes", c.notes]].filter(([, v]) => v), ids = idRows(c);
    return sec("Profile", `<button class="linkish" data-act="edit">Edit</button>`, `${yes.length ? `<div class="cl-facts">${yes.map((t) => `<span class="pill">${esc(t)}</span>`).join("")}</div>` : ""}${dl.length || ids ? `<dl class="facts">${ids}${dl.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : yes.length ? "" : `<p class="note">Nothing entered beyond the name and type.</p>`}`);
  }
  /** What applies, in the word people use for it. */
  const FACT = { gst: "GST", gst_annual: "GST over Rs 2 crore", tds: "TDS", tds_salary: "TDS on salaries", tds_nonresident: "TDS on non-residents", tcs: "TCS", pf: "PF", esi: "ESI", tax_audit: "Tax audit", advance_tax: "Advance tax", trust_audit: "Trust audit report", donations_80g: "80G", has_msme_dues: "MSME dues over 45 days", has_deposits_or_loans: "Deposits or loans", csr: "CSR", foreign_investment: "Foreign investment", sme_exchange: "SME exchange", governance_exempt: "Governance exempt" };
  function agm() {
    if (!page.agm?.length) return "";
    return sec("AGM dates", "", page.agm.map((y) => `<label class="field cl-agm"><span>For FY ${esc(y.fy)}</span><input type="date" data-act="agm" data-fy="${esc(y.fy)}" value="${esc(y.date)}"></label>`).join("") + `<p class="hint">Annual filings are counted from the AGM.</p>`);
  }
  function history() {
    if (!page.events?.length) return "";
    return sec("Recorded events", "", `<ul class="cl-events">${page.events.map((e) => `<li data-f="e-${e.id}" data-id="${e.id}"><b>${esc(e.name)}</b><span>${esc([e.dateIs ? `${e.dateIs[0].toUpperCase()}${e.dateIs.slice(1)} ${N.fmtDate(e.date)}` : N.fmtDate(e.date), e.extra?.ref].filter(Boolean).join(", "))}</span><span class="cl-acts">${e.askHeld ? `<button class="btn btn-quiet btn-small" data-act="event-held">It was held</button><button class="linkish" data-act="event-edit">On another day</button>` : `<button class="linkish" data-act="event-edit" aria-label="Change ${esc(e.name)}">Change</button>`}<button class="linkish" data-act="event-del" aria-label="Remove ${esc(e.name)}">Remove</button></span></li>`).join("")}</ul>`);
  }

  /* ---------------- add and edit ---------------- */
  let editing = null, saving = false, folded = true;
  const unsaved = new Map(), formKey = () => editing.id ?? "new";   // forms that were left before they were saved, by client
  const FIRST = ["gst", "tds", "pf", "esi"];  // nearly every client is asked these
  async function form(id) {
    const me = ++turn;
    clearTimeout(slow); mode = "form"; F.close({ focus: false });
    try {
      const c = id == null ? { type: "", facts: {} } : (await N.call("client", id)).client;
      if (me !== turn) return;
      editing = c;
    } catch (e) { if (me === turn) paintError(e); return; }
    folded = true;
    const left = unsaved.get(formKey()), c = { ...editing, ...left, facts: { ...editing.facts, ...left?.facts } }, extra = c.industry || c.owner || c.cin || c.incorporated || c.notes || c.pan || c.address || (c.gstin || []).length || (c.watch || []).length;
    root().innerHTML = `<button class="linkish cl-back" data-act="leave">${id == null ? "All clients" : esc(editing.name)}</button>${head(id == null ? "Add a client" : "Edit client", "")}
    <div class="scroll"><form class="cl-form" id="clForm" novalidate>${left ? `<p class="hint">What you typed earlier is still here. <button type="button" class="linkish" data-act="afresh">Start again</button></p>` : ""}
      <label class="field"><span>Name</span><input id="cfName" value="${esc(c.name || "")}" autocomplete="off" maxlength="200"></label>
      <fieldset class="field"><legend>Type</legend><div class="chips" id="cfType">${options.v.types.map((t) => `<label class="chip-r"><input type="radio" name="cfType" value="${esc(t.key)}" ${c.type === t.key ? "checked" : ""}><span>${esc(t.label)}</span></label>`).join("")}</div></fieldset>
      <div id="cfFacts"></div>
      <details class="cl-extra" ${extra ? "open" : ""}><summary>More details <em>optional</em></summary>
        <div class="row2"><label class="field"><span>Industry</span><input id="cfIndustry" value="${esc(c.industry || "")}" placeholder="e.g. Auto parts manufacturing" autocomplete="off"></label>
        <label class="field"><span>Handled by <em>who looks after them</em></span><input id="cfOwner" list="ownerList" value="${esc(c.owner || "")}" autocomplete="off"></label></div>
        <div class="row2"><label class="field"><span>CIN or LLPIN</span><input id="cfCin" value="${esc(c.cin || "")}" autocomplete="off"></label>
        <label class="field"><span>Date of incorporation</span><input id="cfInc" type="date" value="${esc(c.incorporated || "")}"></label></div>
        <div class="row2"><label class="field"><span>GSTIN <em>separate several with commas</em></span><input id="cfGstin" value="${esc((c.gstin || []).join(", "))}" autocomplete="off" spellcheck="false"></label>
        <label class="field"><span>PAN <em>filled from the GSTIN if blank</em></span><input id="cfPan" value="${esc(c.pan || "")}" maxlength="10" autocomplete="off" spellcheck="false"></label></div>
        <label class="field"><span>Address <em>printed at the top of their letters</em></span><textarea id="cfAddress" rows="2" maxlength="400">${esc(c.address || "")}</textarea></label>
        <label class="field"><span>Words to watch for in updates <em>separate with commas</em></span><input id="cfWatch" value="${esc((c.watch || []).join(", "))}" placeholder="e.g. related party, export, RoDTEP" autocomplete="off"></label>
        <label class="field"><span>Notes</span><textarea id="cfNotes" rows="2">${esc(c.notes || "")}</textarea></label></details>
      <div class="form-actions cl-save"><p class="form-error" id="cfError" role="alert" hidden></p><button class="btn" id="cfSave">${id == null ? "Add client" : "Save"}</button><button type="button" class="btn btn-quiet" data-act="cancel">Cancel</button>${id == null ? "" : `<button type="button" class="linkish cl-delete" data-act="delete">Delete this client</button>`}</div>
    </form></div>`;
    paintFacts({ ...c.facts, gst_scheme: c.gst_scheme });
    $("#cfName").focus();
  }
  /** What the form says now. */
  function formSays() {
    const { gst_scheme = "", ...facts } = answers(), text = (id) => $(id).value.trim();
    return { name: text("#cfName"), type: $("#cfType input:checked")?.value || "", facts, gst_scheme: facts.gst === "yes" ? gst_scheme : "", industry: text("#cfIndustry"), owner: text("#cfOwner"), cin: text("#cfCin"), incorporated: $("#cfInc").value,
      watch: splitWatch(text("#cfWatch")), notes: text("#cfNotes"), gstin: splitWatch(text("#cfGstin").toUpperCase()), pan: text("#cfPan").toUpperCase(), address: text("#cfAddress") };
  }
  /** What was changed in the form, and nothing else: laid over the client as it is when the form is opened again. */
  function changedHere() {
    const says = formSays(), same = (a, b) => [a ?? ""].flat().join("\n") === [b ?? ""].flat().join("\n"), out = {};
    for (const k in says) if (k !== "facts" && !same(says[k], editing[k])) out[k] = says[k];
    const facts = Object.entries(says.facts).filter(([k, v]) => !same(v, editing.facts?.[k]));
    if (facts.length) out.facts = Object.fromEntries(facts);
    return Object.keys(out).length ? out : null;
  }
  const answers = () => Object.fromEntries($$("#cfFacts input:checked").map((i) => [i.name.slice(2), i.value]));
  function paintFacts(had = answers()) {
    const type = $("#cfType input:checked")?.value, now = { ...editing.facts, gst_scheme: editing.gst_scheme, ...had };
    const kids = (key) => all.filter((f) => f.needs === key), all = type ? factsFor(type) : [];
    const three = (name, label, help, choices) => `<fieldset class="cf-q"><legend><b>${esc(label)}</b>${help ? `<small>${esc(help)}</small>` : ""}</legend><div class="seg-r">${choices.map(([v, l]) => `<label><input type="radio" name="f_${esc(name)}" value="${esc(v)}" ${(now[name] || "") === v ? "checked" : ""}><span>${esc(l)}</span></label>`).join("")}</div></fieldset>`;
    const ask = (f) => three(f.key, f.label, f.help, [["yes", "Yes"], ["no", "No"], ["", "Not sure"]]);
    const at = document.activeElement, back = at?.name?.startsWith("f_") ? [at.name, at.value] : null;
    const block = (f) => ask(f) + (now[f.key] === "yes" && (f.key === "gst" || kids(f.key).length) ? `<div class="cf-sub">${
      f.key === "gst" ? three("gst_scheme", options.v.questions.gst_scheme, "", [...F.question("gst_scheme").choices, ["", "Not sure"]]) : ""}${kids(f.key).map(ask).join("")}</div>` : "");
    const tops = all.filter((f) => !all.some((p) => p.key === f.needs)), first = FIRST.map((k) => tops.find((f) => f.key === k)).filter(Boolean), rest = tops.filter((f) => !first.includes(f));
    if ($(".cf-rest")) folded = !$(".cf-rest").open;
    else if (rest.some((f) => now[f.key])) folded = false;  // an answer given is not hidden
    $("#cfFacts").innerHTML = !type ? `<p class="hint">Pick the type to see the questions that decide what has to be filed.</p>` : `<h2>What applies to them?</h2><p class="hint">Answer what you know. Leave the rest on Not sure and Notified will ask when a filing depends on it.</p>${
      first.map(block).join("")}${rest.length ? `<details class="cf-rest"${folded ? "" : " open"}><summary>More questions, ${rest.length}</summary>${rest.map(block).join("")}</details>` : ""}`;
    if (back) $$("#cfFacts input").find((i) => i.name === back[0] && i.value === back[1])?.focus();
  }
  async function save() {
    const err = $("#cfError"), say = (t, el) => { err.textContent = t; err.hidden = !t; el?.focus(); };
    const inc = $("#cfInc");
    fixYear(inc);
    const says = formSays(), { name, type } = says;
    say("");
    if (oddDate(inc)) $(".cl-extra").open = true;
    if (!N.invalid($("#clForm"), [!name && [$("#cfName"), "Enter the client's name."], !type && [$("#cfType"), "Pick the type of client."], oddDate(inc) && [inc, "Check the date of incorporation."]].filter(Boolean))) {
      if (name) (type ? inc : $("#cfType input")).focus();
      return;
    }
    if (saving) return;
    saving = true;
    const free = N.hold($("#cfSave")), isNew = editing.id == null, kept = formKey();
    try {
      const { client, undo } = await N.call("save_client", { ...editing, ...says });
      unsaved.delete(kept);
      N.changed();
      const here = await show({ id: client.id });
      if (isNew && here) { added = client.id; paintClient(); }
      N.toast(isNew ? `${client.name} added.` : "Client saved.", { undo });
      home(here);
    } catch (e) { say(`Not saved. ${e.message.replace(/[^.!?]$/, "$&.")} Nothing you typed was lost.`); free(); }
    saving = false;
  }
  const splitWatch = (t) => t.split(/[,;\n]+/).map((x) => x.trim()).filter(Boolean);

  /* ---------------- import ---------------- */
  const failed = (text) => (text ? `<p class="form-error imp-err" role="alert">${esc(text)}</p>` : "");
  /** message: what went wrong. It stands beside the button that was pressed. */
  function paintImport(message = "") {
    turn++; clearTimeout(slow); mode = "import"; F.close({ focus: false });
    const I = importing, back = `<button class="linkish cl-back" data-act="back">All clients</button>`;
    if (!I) {
      root().innerHTML = `${back}${head("Import clients", "From an Excel or CSV file, one client on each row.")}
      <div class="scroll"><div class="card imp-start"><h2>Use the list you already have</h2><p>Your office's own client list will do. Notified finds the columns with the name, GSTIN, PAN, type and staff, and shows you every client before anything is added.</p>
        <div class="cl-acts">${btn("pick", "Choose your list", false)}${btn("template", "Open an empty template")}</div>${failed(message)}<p class="hint">No list yet? The template opens in Excel with a column for each detail. A name and a type are enough to start.</p></div></div>`;
      return;
    }
    if (I.step === "columns") return paintColumns(message);
    F.keepPlace(root(), () => {
      root().innerHTML = `${back}${head("Import clients", I.file ? `${I.file}. Nothing is added until you press the button.` : "Nothing is added until you press the button.", btn("pick", "Choose another file"))}
      <div class="scroll" data-keep="import"><p class="imp-read">${readAs(I)} <button class="linkish" data-act="imp-columns">Change</button></p>${rowsHtml(I)}</div>
      ${I.rows.length ? `<div class="cl-foot">${failed(message)}<span id="impSay" role="status">${esc(impSay(I))}</span><button class="btn" id="impGo" data-act="import-go"${I.picked.size ? "" : " disabled"}>Add ${I.picked.size ? plural(I.picked.size, "client") : "clients"}</button></div>` : failed(message)}`;
    });
    $$("[data-impall]", root()).forEach((all) => {  // each table's own box ticks that table
      const can = boxesOf(all).filter((b) => !b.disabled), on = can.filter((b) => b.checked).length;
      all.disabled = !can.length; all.checked = on > 0 && on === can.length; all.indeterminate = on > 0 && on < can.length;
    });
  }
  const boxesOf = (all) => $$("[data-imp]", all.closest("table"));
  const impSay = (I) => { const left = I.rows.length - I.picked.size; return left ? `${left} of ${plural(I.rows.length, "row")} left out` : ""; };
  /** "Read: Name, GSTIN, Staff as Handled by. Not used: Mobile." */
  function readAs(I) {
    const name = (x) => x.heading || `column ${colName(x.index)}`, label = (k) => I.choices.find((x) => x.key === k)?.label || k;
    const used = I.columns.filter((x) => x.use), not = I.columns.filter((x) => !x.use);
    return `Read: ${used.map((x) => (sameText(name(x), label(x.use)) ? `<b>${esc(name(x))}</b>` : `<b>${esc(name(x))}</b> as ${esc(label(x.use))}`)).join(", ") || "nothing"}.${not.length ? ` Not used: ${esc(not.map(name).join(", "))}.` : ""}`;
  }
  const colName = (i) => { let s = ""; for (let n = i + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s; return s; };
  /** Rows without a type can be added once they have one. */
  const canAdd = (r, i) => !!r.data.name && (r.canAdd !== false || (r.needsType && !r.repeats && !r.duplicate && !!importing.types[i]));
  function rowsHtml(I) {
    if (!I.rows.length) return `<p class="note">No clients were found under these headings. Press Change and say which column has the names.</p>`;
    const at = I.rows.map((r, i) => [r, i]), look = at.filter(([r]) => r.needsType || r.repeats || r.duplicate || r.problems?.length || !canAdd(r)), ready = at.filter((x) => !look.includes(x));
    const ids = [["GSTIN", (d) => (d.gstin || []).join(", ")], ["PAN", (d) => d.pan || ""], ["Handled by", (d) => d.owner || ""]].filter(([label, of]) => I.rows.some((r) => of(r.data) || (r.problems || []).some((t) => t.includes(`${label} `) && label !== "Handled by")));
    const cell = ([label, of], r) => { const v = of(r.data), bad = !v && label !== "Handled by" && (r.problems || []).some((t) => t.startsWith(`${label} `) || t.startsWith("The GSTIN and the PAN")); return `<td class="imp-id imp-${label.split(" ")[0].toLowerCase()}">${bad ? `<span class="imp-p">Not used</span>` : `<span class="one-line" title="${esc(v)}">${esc(v)}</span>`}</td>`; };
    const need = at.filter(([r, i]) => r.needsType && !I.types[i]).length, types = (v = "") => options.v.types.map((t) => `<option value="${esc(t.key)}"${t.key === v ? " selected" : ""}>${esc(t.label)}</option>`).join("");
    const line = ([r, i]) => { const can = canAdd(r, i), notes = [r.repeats ? `Listed twice in this file: also in row ${r.repeats}` : r.duplicate ? "Already in your clients" : "", ...(r.problems || []).filter((t) => !(r.needsType && /^(No type given|Type )/.test(t) && I.types[i]))].filter(Boolean);
      return `<tr class="${can || r.needsType ? "" : "is-off"}"><td><input type="checkbox" data-imp="${i}"${I.picked.has(i) ? " checked" : ""}${can ? "" : " disabled"} aria-label="Add ${esc(r.data.name || `row ${i + 1}`)}"></td><td>${esc(r.data.name || "No name")}</td>
        <td>${r.needsType && r.data.name ? `<select data-imptype="${i}" aria-label="Type of ${esc(r.data.name)}"><option value="">Pick the type</option>${types(I.types[i])}</select>` : `${esc(typeName(r.data.type))}${r.typeFrom ? `<small>from the ${esc(r.typeFrom)}</small>` : ""}`}</td>
        ${ids.map((x) => cell(x, r)).join("")}<td>${notes.map((t) => `<span class="imp-p">${esc(t.replace(/^No type given.*/, "No type in the file. Pick one here."))}</span>`).join("") || "Ready"}</td></tr>`; };
    const table = (rows, id) => `<table class="cl-table is-import"><thead><tr><th><input type="checkbox" id="imp-${id}" data-impall aria-label="Tick all that can be added here"></th><th>Client</th><th>Type</th>${ids.map(([label]) => `<th class="imp-id imp-${label.split(" ")[0].toLowerCase()}">${label}</th>`).join("")}<th>Check</th></tr></thead><tbody>${rows.map(line).join("")}</tbody></table>`;
    const open = I.open ?? (!look.length || ready.length <= 12);
    return `${need > 1 ? `<div class="imp-set"><label for="impSet">Set the ${need} without a type to</label><select id="impSet"><option value="">Pick the type</option>${types()}</select></div>` : ""}
      ${look.length ? `<h2 class="imp-h">To look at: ${look.length}</h2>${table(look, "look")}` : ""}
      ${ready.length ? look.length ? `<details class="imp-ready" id="impReady"${open ? " open" : ""}><summary>Ready: ${ready.length}</summary>${table(ready, "ready")}</details>` : table(ready, "ready") : ""}`;
  }
  /** What each column holds: asked when the names were not found, and to change what was read. */
  function paintColumns(message) {
    const I = importing, first = !I.token;
    root().innerHTML = `<button class="linkish cl-back" data-act="${first ? "back" : "imp-rows"}">${first ? "All clients" : "Back to the clients read"}</button>${head(first ? "Which column has the clients' names?" : "What is in each column?", I.file || "", btn("pick", "Choose another file"))}
      <div class="scroll" data-keep="columns"><label class="imp-top"><input type="checkbox" id="impHead"${I.headings ? " checked" : ""}><span>The first row has the headings</span></label>
      <table class="cl-table is-cols"><thead><tr><th>Column</th><th>For example</th><th>Holds</th></tr></thead><tbody>${I.columns.map((x) => `<tr><td><b>${esc(x.heading || `Column ${colName(x.index)}`)}</b></td><td class="dim one-line" title="${esc(x.example)}">${esc(x.example)}</td>
        <td><select data-col="${x.index}" aria-label="What ${esc(x.heading || `column ${colName(x.index)}`)} holds"><option value="">Not used</option>${I.choices.map((k) => `<option value="${esc(k.key)}"${k.key === x.use ? " selected" : ""}>${esc(k.label)}</option>`).join("")}</select></td></tr>`).join("")}</tbody></table></div>
      <div class="cl-foot">${failed(message)}<button class="btn" data-act="imp-read">Continue</button></div>`;
  }
  /** Take in an answer of the import calls. */
  function taken(res, had = null) {
    importing = { ...res, step: res.needsColumns ? "columns" : "rows", types: {}, picked: new Set() };
    importing.rows.forEach((r, i) => { if (had?.get(r.data.name) && r.needsType) importing.types[i] = had.get(r.data.name); });  // types picked before the columns were changed
    importing.rows.forEach((r, i) => canAdd(r, i) && !r.duplicate && importing.picked.add(i));
    paintImport();
    (importing.step === "columns" ? $("[data-col]", root()) : $("#impSet") || $("[data-imptype]", root()) || $("#impGo") || $("[data-home]", root()))?.focus({ preventScroll: true });
  }
  async function pickFile() {
    try {
      const res = await N.call("import_clients_pick");
      if (res.cancelled || !res.sheet && !res.rows) return;
      taken(res);
    } catch (e) { const had = importing; paintImport(`The file couldn't be read. ${e.message}`); if (!had) $("[data-act=pick]", root())?.focus(); }
  }
  async function readColumns() {
    const I = importing, cols = $$("[data-col]", root()).map((s) => ({ index: Number(s.dataset.col), use: s.value }));
    I.columns = I.columns.map((x) => ({ ...x, use: cols.find((k) => k.index === x.index)?.use ?? x.use })); I.headings = $("#impHead").checked;
    if (!cols.some((k) => k.use === "name")) return paintImport("Say which column has the clients' names.");
    const b = $("[data-act=imp-read]", root()), had = new Map(Object.entries(I.types).map(([i, t]) => [I.rows[i]?.data.name, t]));
    b.disabled = true;
    try { taken(await N.call("import_clients_columns", I.sheet, cols.filter((k) => k.use), I.headings), had); } catch (e) { paintImport(e.message); $("[data-act=imp-read]", root())?.focus({ preventScroll: true }); }
  }
  function importClick(act) {
    if (act === "imp-columns") { importing.step = "columns"; paintImport(); $("[data-col]", root())?.focus({ preventScroll: true }); }
    else if (act === "imp-rows") { importing.step = "rows"; paintImport(); home(); }
    else if (act === "imp-read") readColumns();
  }
  function setType(i, t) { if (t) { importing.types[i] = t; if (canAdd(importing.rows[i], i)) importing.picked.add(i); } else { delete importing.types[i]; importing.picked.delete(i); } }
  async function importGo(b) {
    b.disabled = true;
    try {
      const I = importing, res = await N.call("import_clients", I.token, [...I.picked].sort((a, z) => a - z), I.types);
      importing = null;
      N.toast(`${plural(res.added, "client")} added.`, { undo: res.undo });
      N.changed();
      N.go("clients", { questions: true, note: `${plural(res.added, "client")} added. Next: what applies to them.` });
    } catch (e) { paintImport(`Nothing was added. ${e.message}`); $("#impGo")?.focus({ preventScroll: true }); }
  }

  /* ---------------- clicks ---------------- */
  async function remove() {
    const c = editing, dlg = $("#delDlg"), err = $("#delError"), go = $("#delGo");
    let r;
    try { r = await N.call("client_record", c.id); } catch (e) { return fail("The client's record couldn't be read.", e); }
    const parts = [r.filed && plural(r.filed, "filing marked done or filed", "filings marked done or filed"), r.events && plural(r.events, "recorded event"), r.jobs && plural(r.jobs, "notice"), r.dates && plural(r.dates, "date you added", "dates you added")].filter(Boolean);
    $("#delHead").textContent = `Delete ${c.name}?`;
    $("#delText").textContent = `This also deletes ${parts.length ? `${parts.join(", ").replace(/, ([^,]*)$/, " and $1")}, with their dates, numbers and notes` : "their answers and notes"}. You can undo it from the message that follows.${r.jobs ? " Their papers stay in the Papers folder." : ""}`;
    err.hidden = true;
    $("#delNo").onclick = () => dlg.close();
    go.onclick = async () => {
      const free = N.hold(go);
      try {
        const { undo } = await N.call("delete_client", c.id);
        unsaved.delete(c.id);
        dlg.close();
        N.toast(`${c.name} deleted, with their filing record.`, { undo, ms: 20000 });
        N.changed();
        show({}).then(home);
      } catch (e) { err.textContent = `Not deleted. ${e.message}`; err.hidden = false; }
      free();
    };
    dlg.showModal();
  }
  async function noneAffect() {
    const uids = page.updates.filter((u) => !u.state).map((u) => u.uid);
    try { const { undo } = await N.call("match", page.client.id, uids, "no"); N.toast(`${plural(uids.length, "update")} removed from this client.`, { undo }); N.changed(); }
    catch (e) { fail("Not saved.", e); }
  }
  /** Only the page's own part scrolls, never the window around it. */
  const toTop = (el) => { const s = el.closest(".scroll"); s.scrollTop += el.getBoundingClientRect().top - s.getBoundingClientRect().top - 8; };
  async function showEarlier() {
    earlier = !earlier;
    await load();
    const late = earlier && $(".sec-h.is-late", root());
    if (late) { toTop(late); ($("button", late) || $("button", late.parentElement)).focus({ preventScroll: true }); }
  }
  async function match(uid, v) {
    try {
      const { undo } = await N.call("match", page.client.id, uid, v);
      N.toast(v === "yes" ? "Confirmed. It goes into this client's digest." : v === "no" ? "Removed from this client." : "Waiting to be confirmed again.", { undo });
      if (v === "yes") freshUid = uid;
      N.changed();
    } catch (e) { fail("Not saved.", e); }
  }
  async function onClick(e) {
    const b = e.target.closest("[data-act]"), tr = e.target.closest("tr[data-id]");
    if (mode === "ask") return;  // Questions looks after its own page
    if (!b) { if (tr && !e.target.closest(".cl-t") && !e.target.closest("input, select, label")) show({ id: idNum(tr.dataset.id) }).then(home); return; }
    const act = b.dataset.act, fid = b.closest("[data-f]")?.dataset.f, f = page && F.find(page.filings, fid);
    if (act === "tick" || act === "agm") return;
    if (act === "client") show({ id: idNum(tr.dataset.id) }).then(home);
    else if (act === "add") form(null);
    else if (act === "import") { importing = null; paintImport(); home(); }
    else if (act === "template") { try { await N.call("client_template"); } catch (x) { paintImport(`The template couldn't be opened. ${x.message}`); } }
    else if (act === "pick") pickFile();
    else if (act === "import-go") importGo(b);
    else if (act === "event") Events.open(mode === "client" ? { clientId: page.client.id } : picks.size ? { clientIds: ticked().map((c) => c.id) } : {});
    else if (act === "back") { F.close({ focus: false }); show({}).then(home); }
    else if (act === "afresh") { const key = formKey(), id = editing.id ?? null, was = unsaved.get(key); unsaved.delete(key); form(id); N.toast("Started again.", { undo: () => { unsaved.set(key, was); if (N.view === "clients" && mode === "form" && formKey() === key) form(id); } }); }
    else if (act === "leave") show(editing.id == null ? {} : { id: editing.id }).then(home);  // what is typed stays, as when the menu is used
    else if (act === "cancel") {
      const key = formKey(), id = editing.id ?? null, was = unsaved.get(key);
      unsaved.delete(key);
      show(id == null ? {} : { id }).then(home);
      if (was) N.toast("What you typed was not saved.", { undo: () => { unsaved.set(key, was); N.go("clients", id == null ? { add: true } : { id, edit: true }); } });
    }
    else if (act === "retry") show(opts);
    else if (act === "edit") form(page.client.id);
    else if (act === "delete") remove();
    else if (act === "digest") N.go("digest", { clientId: page.client.id });
    else if (act === "more") { moreDue = true; paintClient(); }
    else if (act === "done") { showDone = true; paintClient(); }
    else if (act === "ids") { showIds = !showIds; paintClient(); }
    else if (act === "sort") { const k = b.dataset.v; sort = sort?.[0] !== k ? [k, 1] : sort[1] > 0 ? [k, -1] : null; paintList(); }
    else if (act === "only") { only = b.dataset.v; paintList(); }
    else if (act === "all") { q = ""; owner = null; only = ""; if (Whose.name) Whose.set(""); paintList(); ($("#clQ") || $("[data-home]", root())).focus(); }
    else if (act === "jump") { const el = document.getElementById(b.dataset.to); toTop(el); $("button", el)?.focus({ preventScroll: true }); }
    else if (act === "more-asks") { const n = $$(".ask", root()).length; moreAsks = true; paintClient(); F.land($("button", $$("#clAsks .ask", root())[n])); }
    else if (act === "to-asks") { const el = $("#clAsks"); toTop(el); $("button", el).focus({ preventScroll: true }); }
    else if (act === "earlier") showEarlier();
    else if (act === "more-ups") { moreUps = true; paintClient(); }
    else if (act === "none-affect") noneAffect();
    else if (act === "late-file") fileHere(b, page.filings.filter((x) => !F.isClosed(x) && !F.asks(x) && F.days(x) < 0), { ticked: false });
    else if (act === "open" && f) F.open(f);
    else if (act === "file" && f) fileHere(b, [f]);
    else if (act === "update") N.openUpdate(b.closest("[data-uid]").dataset.uid);
    else if (act === "match") match(b.closest("[data-uid]").dataset.uid, b.dataset.v);
    else if (act === "fact" || act === "evfact") answer(b, act);
    else if (act === "pending") pending();
    else if (act === "take") pickOne(b, e.shiftKey);
    else if (act === "pick-none") { picks.clear(); paintPicks(); ($("#clAll") || $("[data-home]", root())).focus({ preventScroll: true }); }
    else if (act === "ask-all") N.go("clients", { questions: true });
    else if (act === "ask-one") N.go("clients", { questions: b.dataset.k, client: idNum(tr.dataset.id) });
    else if (act === "bulk-ask") N.go("clients", { questions: true, ids: [...picks] });
    else if (act === "bulk-owner") ownerSheet();
    else if (act === "bulk-event") Events.open({ clientIds: ticked().map((c) => c.id) });
    else if (act === "bulk-digest") N.go("digest", picks.size === 1 ? { clientId: [...picks][0] } : { clientIds: [...picks] });
    else if (mode === "import" && act.startsWith("imp-")) importClick(act);
    else if (/^event-(edit|del|held)$/.test(act)) {
      const ev = page.events.find((x) => String(x.id) === b.closest("li").dataset.id);
      if (act === "event-edit") Events.open({ clientId: page.client.id, edit: ev });
      else if (act === "event-held") try { const { undo } = await N.call("edit_event", ev.id, ev.date, ev.extra); N.toast(`${ev.name}: held on ${N.fmtDate(ev.date)}.`, { undo }); N.changed(); } catch (x) { fail("Not saved.", x); }
      else try { const { undo, filed } = await N.call("delete_event", ev.id); N.toast(`${ev.name} removed, with its filings.${filed ? ` ${plural(filed, "of them was", "of them were")} marked filed.` : ""}`, { undo }); N.changed(); } catch (x) { fail("Not removed.", x); }
    }
  }
  /** After saving, on to the next filing that is still open; after Cancel, back to the button. */
  async function fileHere(b, filings, opts) {
    const id = b.closest("[data-f]")?.dataset.f, at = $$(".fl-row", root()).findIndex((r) => r.dataset.f === (id || F.idOf(filings[0]))), client = page.client.id;
    if (!(await F.file(filings, opts))) return F.land(b.isConnected ? b : $$(".fl-row", root())[at]?.querySelector(".r button"));
    await loading;
    if (N.view !== "clients" || mode !== "client" || page?.client.id !== client) return;
    const rows = $$(".fl-row", root());
    F.land([...rows.slice(at), ...rows.slice(0, at)].map((r) => $(".r [data-act=file]", r)).find(Boolean) || $(".sec-h h2", rows[at]?.closest(".sec") || root()));
  }
  /** The word chosen stays for a moment, then the question folds away. The next one has the focus by then. */
  async function answer(b, act) {
    const row = b.closest(".ask"), id = page.client.id, bs = $$("button", b.parentElement), v = b.dataset.v, all = $$("#clAsks .ask", root()), at = all.indexOf(row);
    const free = N.hold(...bs);
    try { await (act === "evfact" ? F.setEvent(id, Number(b.dataset.e), b.dataset.k, v === "yes") : F.setFact(id, b.dataset.k, v, false)); }
    catch (x) { free(); return fail("Not saved.", x); }
    const same = (el) => el && ($(`button[data-v="${v}"]:not(:disabled)`, el) || $("button:not(:disabled)", el));
    if (row.isConnected) {
      b.parentElement.innerHTML = `<span class="pill is-on">${esc(b.textContent)}</span>`;
      F.land(same(all[at + 1]));
      await new Promise((done) => setTimeout(done, 700));
      if (row.isConnected && !matchMedia("(prefers-reduced-motion: reduce)").matches)
        await row.animate([{ height: `${row.offsetHeight}px`, opacity: 1 }, { height: 0, paddingBlock: 0, opacity: 0 }], { duration: 200, easing: "ease-out", fill: "forwards" }).finished.catch(() => {});
    }
    N.changed();
    await loading;
    const at2 = document.activeElement;
    if (N.view === "clients" && mode === "client" && page?.client.id === id && (at2 === document.body || at2?.dataset?.home !== undefined)) F.land(same($$("#clAsks .ask", root())[at]) || same($("#clAsks .ask", root())) || $("#clSoon h2", root()));
  }
  /** Tick or untick one; with Shift, everything from the last one to here. */
  function pickOne(b, range) {
    const id = idNum(b.dataset.id), on = b.checked, a = seen.indexOf(lastPick), z = seen.indexOf(id);
    (range && a >= 0 ? seen.slice(Math.min(a, z), Math.max(a, z) + 1) : [id]).forEach((x) => (on ? picks.add(x) : picks.delete(x)));
    lastPick = id;
    getSelection().removeAllRanges();
    paintPicks();
  }
  const typed = new Map();  // the messages changed by hand, by client, as long as the app is open
  /** What is pending, as a message to copy. A text the user has changed is not replaced without asking. */
  function pending() {
    const c = page.client;
    const had = typed.get(c.id);  // changed here earlier and not thrown away
    let { days, late, awaited, text } = had || { days: 30, late: null, awaited: true, text: "" }, me = 0;  // late: null until it is answered
    const dlg = N.sheet(`<h2 id="shHead">What is pending</h2><p>For ${esc(c.name)}. Nothing is sent: copy it into your own mail or message.</p>
      <div class="pd-top"><div class="seg" role="radiogroup" aria-label="How far ahead">${[15, 30, 60].map((n) => `<button type="button" role="radio" data-days="${n}" aria-checked="${n === days}">${n} days</button>`).join("")}</div>
      <label class="pd-tick" hidden><input type="checkbox" id="pdPapers" checked><span></span></label><label class="pd-tick" hidden><input type="checkbox" id="pdLate"><span></span></label></div>
      <div class="pd-ask" id="pdLateAsk" role="group" aria-label="What is overdue" hidden><span></span><button type="button" class="btn btn-quiet btn-small" data-late="yes">Yes, put it in</button><button type="button" class="btn btn-quiet btn-small" data-late="no">No</button></div>
      <div class="pd-ask" id="pdOpen" hidden><span></span><button type="button" class="btn btn-quiet btn-small" data-pd="answer"></button></div>
      <textarea id="pdText" rows="13" aria-label="The message" spellcheck="true"></textarea>
      <div class="pd-ask" id="pdAsk" role="alert" hidden><span></span><button type="button" class="btn btn-quiet btn-small" data-pd="keep">Keep mine</button><button type="button" class="btn btn-quiet btn-small" data-pd="new">Write it again</button></div>
      <p class="form-error" role="alert" hidden></p><div class="sheet-actions"><button type="button" class="btn btn-quiet" data-close>Close</button><button class="btn" id="pdGo">Copy</button></div>`, {
      cls: "pd-sheet",
      submit: async () => {
        if (!(await copyText(box.value))) { box.select(); throw new Error("It couldn't be copied. The text is selected: press Ctrl+C."); }
        dlg.close();
        N.toast("Copied. Paste it into your mail or message.");
      },
    });
    const box = $("#pdText", dlg), ask = $("#pdAsk", dlg), lateAsk = $("#pdLateAsk", dlg), lateBox = $("#pdLate", dlg), papers = $("#pdPapers", dlg);
    const paint = () => { $$("[data-days]", dlg).forEach((b) => b.setAttribute("aria-checked", String(Number(b.dataset.days) === days))); lateBox.checked = !!late; papers.checked = awaited; };
    const askAgain = (say) => { $("span", ask).textContent = say; ask.hidden = false; };
    const remember = () => (box.value !== text ? typed.set(c.id, { days, late, awaited, text, mine: box.value }) : typed.delete(c.id));
    async function write(keep = false) {
      const no = ++me;
      try {
        const r = await N.call("pending_text", c.id, !!late, days, awaited);
        if (no !== me) return;
        if (!keep) { text = box.value = r.text; box.scrollTop = 0; remember(); }
        const wait = !!r.late && late === null;  // a message that leaves out what is late is only sent on purpose
        lateAsk.hidden = !wait; $("#pdGo", dlg).disabled = wait;
        $("span", lateAsk).textContent = `${r.late === 1 ? "1 is overdue. Put it" : `${r.late} are overdue. Put them`} in the message?`;
        $("#pdOpen", dlg).hidden = !r.asks; $("#pdOpen span", dlg).textContent = `${plural(r.asks, "open question decides", "open questions decide")} what else is due in these ${days} days.`;
        $("#pdOpen button", dlg).textContent = r.asks === 1 ? "Answer it" : "Answer them";
        lateBox.parentElement.hidden = !r.late || wait; $("span", lateBox.parentElement).textContent = `Also what is overdue (${r.late})`;
        papers.parentElement.hidden = !r.awaited; $("span", papers.parentElement).textContent = `Papers we are waiting for (${r.awaited})`;
      } catch (e) { const p = $(".form-error", dlg); p.textContent = e.message; p.hidden = false; }
    }
    let wish = null;
    const change = (next) => {
      if (box.value !== text) { wish = next; askAgain("You have changed the text. Write it again without your changes?"); paint(); $("[data-pd=keep]", ask).focus(); return; }
      ({ days, late, awaited } = { days, late, awaited, ...next }); ask.hidden = true; paint(); return write();
    };
    dlg.addEventListener("click", (e) => {
      const b = e.target.closest("[data-days], [data-pd], [data-late]");
      if (!b) return;
      if (b.dataset.late) { change({ late: b.dataset.late === "yes" })?.then(() => box.focus()); return; }
      if (b.dataset.days) { if (Number(b.dataset.days) !== days) change({ days: Number(b.dataset.days) }); return; }
      if (b.dataset.pd === "answer") { dlg.close(); const at = $("#clAsks", root()); if (at) { at.scrollIntoView({ block: "start" }); at.focus({ preventScroll: true }); } else N.go("clients", { questions: true, ids: [c.id] }); return; }
      ask.hidden = true;
      if (b.dataset.pd === "new") { text = box.value; change(wish || {}); }
      wish = null;
      box.focus();
    });
    lateBox.onchange = () => change({ late: lateBox.checked });
    papers.onchange = () => change({ awaited: papers.checked });
    box.addEventListener("input", remember);
    paint();
    if (had) { box.value = had.mine; askAgain("This is the text as you changed it earlier."); }
    write(!!had).then(() => (lateAsk.hidden ? box : $("[data-late]", lateAsk)).focus());
  }
  const home = (here = true) => { if (here) $("[data-home]", root())?.focus({ preventScroll: true }); };  // here: what show() answered
  const idNum = (s) => (/^\d+$/.test(s) ? Number(s) : s);

  async function saveAgm(el) {
    fixYear(el);
    if (oddDate(el)) return;
    const fy = el.dataset.fy;
    if (el.value === (page.agm.find((y) => y.fy === fy)?.date || "")) return;
    try { const { undo } = await N.call("set_agm", page.client.id, fy, el.value); N.toast(el.value ? "AGM date saved. Annual filings are worked out again." : "AGM date cleared.", { undo }); N.changed(); }
    catch (e) { fail("AGM date not saved.", e); }
  }

  const el = root();
  el.addEventListener("click", onClick);
  el.addEventListener("mousedown", (e) => { if (e.shiftKey && mode === "list") e.preventDefault(); });  // a range is ticked, no text selected
  const keepTyped = () => { const left = changedHere(); left ? unsaved.set(formKey(), left) : unsaved.delete(formKey()); };
  el.addEventListener("input", (e) => { if (e.target.id === "clQ") { q = e.target.value; paintList(); } else if (e.target.form?.id === "clForm") keepTyped(); });
  el.addEventListener("change", (e) => {
    const t = e.target;
    if (mode === "ask") return;
    if (t.id === "clOwner") {
      owner = t.value === "" ? "" : null;
      const name = t.value.startsWith("=") ? t.value.slice(1) : "";
      if (name !== Whose.name) Whose.set(name); else paintList();
    }
    else if (t.id === "clAll") { seen.forEach((id) => (t.checked ? picks.add(id) : picks.delete(id))); paintPicks(); }
    else if (t.name === "cfType" || t.name === "f_gst" || options.v.facts.some((f) => t.name === `f_${f.needs}`)) { paintFacts(); keepTyped(); }
    else if (t.dataset.impall !== undefined) { boxesOf(t).forEach((b) => { if (!b.disabled) t.checked ? importing.picked.add(Number(b.dataset.imp)) : importing.picked.delete(Number(b.dataset.imp)); }); paintImport(); document.getElementById(t.id)?.focus({ preventScroll: true }); }
    else if (t.dataset.imp) { const i = Number(t.dataset.imp); t.checked ? importing.picked.add(i) : importing.picked.delete(i); paintImport(); $(`[data-imp="${i}"]`).focus({ preventScroll: true }); }
    else if (t.dataset.imptype) { const i = Number(t.dataset.imptype); setType(i, t.value); paintImport(); $(`[data-imptype="${i}"]`).focus({ preventScroll: true }); }
    else if (t.id === "impSet" && t.value) { importing.rows.forEach((r, i) => r.needsType && !importing.types[i] && setType(i, t.value)); paintImport(); ($("#impSet") || $("#impGo")).focus({ preventScroll: true }); }
    else if (t.dataset.col !== undefined && t.value) $$("[data-col]", el).forEach((s) => { if (s !== t && s.value === t.value) s.value = ""; });  // one column holds the names
  });
  el.addEventListener("toggle", (e) => { if (e.target.id === "impReady" && importing) importing.open = e.target.open; }, true);
  el.addEventListener("focusout", (e) => { if (e.target.dataset?.act === "agm" && page) saveAgm(e.target); });
  el.addEventListener("submit", (e) => { e.preventDefault(); if (e.target.id === "clForm") save(); });
  N.on("changed", () => { if (N.view === "clients" && (mode === "client" || mode === "list")) loading = load(); });
  return { show, forget: () => unsaved.clear() };
})();

/* ================ what applies: one question for all clients ================ */
/* Lives on the Clients page. Answers are ticked for as many clients as needed and saved together: Python keeps them and gives
   one undo. Until then they stay in `said`, also while another question is looked at. */
window.Questions = (() => {
  const F = window.Filings, FIND_FROM = 12, END = "end";
  let on = false, data = null, at = "", ids = null, q = "", note = "", said = new Map(), visited = new Set(), no = 0, busy = false, mineNow = false, leftWas = null;
  const root = () => $("#view-clients");
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const tag = (k, id) => `${k}|${id}`;
  const whose = (c) => c.clientId ?? c.id;  // a line about a recorded event has the event's own number
  const fits = (c) => (ids ? ids.has(whose(c)) : Whose.is(c.owner));
  /** The same question about the same kind of event is one question, with a line for each event. */
  function aboutEvents(events) {
    const m = new Map();
    for (const e of events) {
      const name = e.event.replace(/ \(listed company\)$/, ""), key = `ev|${e.key}|${e.text}`;
      if (!m.has(key)) m.set(key, { key, extra: e.key, about: new Set(), text: e.text, help: "", choices: [{ value: "yes", label: "Yes" }, { value: "no", label: "No" }], decides: [], clients: [] });
      const x = m.get(key);
      x.about.add(name); x.decides = [...new Set([...x.decides, ...e.decides])];
      x.clients.push({ id: e.rowId, clientId: e.clientId, name: e.clientName, owner: e.owner, typeLabel: e.typeLabel, date: e.date });
    }
    return [...m.values()].map((x) => ({ ...x, about: [...x.about].join(", "), clients: x.clients.sort((a, b) => a.name.localeCompare(b.name) || a.date.localeCompare(b.date)) }));
  }
  const every = () => [...data.questions, ...data.about];
  /** The questions as they concern the clients in view. */
  const list = () => every().map((x) => ({ ...x, clients: x.clients.filter(fits) })).filter((x) => x.clients.length);
  const cur = () => list().find((x) => x.key === at);
  const labels = (x) => Object.fromEntries(x.choices.map((k) => [k.value, k.label]));
  const shown = (x) => x.clients.filter((c) => !q.trim() || c.name.toLowerCase().includes(q.trim().toLowerCase()));
  const given = (x) => x.clients.filter((c) => said.has(tag(x.key, c.id))).length;

  /** o: {questions: true, a key, or "events" for the first about a recorded event, ids, client, note} */
  async function show(o) {
    on = true; ids = o.ids?.length ? new Set(o.ids) : null; note = o.note || ""; q = ""; visited = new Set(); leftWas = null;
    if (typeof o.questions === "string") at = o.questions;
    else if (!said.size) at = "";
    if (!data) root().innerHTML = `${top("&nbsp;")}<div class="scroll" aria-busy="true"></div>`;
    if (!(await load())) return;
    showCurrent();
    const row = o.client != null && $(`.qp-row[data-c="${o.client}"]`, root());
    if (row) focusRow(row); else $("[data-home]", root())?.focus({ preventScroll: true });
  }
  async function load() {
    const me = ++no;
    try {
      const [res] = await Promise.all([N.call("questions"), Whose.load()]);
      if (me !== no || !on) return false;
      data = { ...res, about: aboutEvents(res.events) };
    } catch (e) {
      if (me === no && on) root().innerHTML = `${top("")}<div class="cl-empty"><h2>The questions couldn't be read</h2><p>${esc(e.message)}</p><button class="btn" data-q-act="retry">Try again</button></div>`;
      return false;
    }
    const open = new Set(every().flatMap((x) => x.clients.map((c) => tag(x.key, c.id))));
    [...said.keys()].forEach((k) => open.has(k) || said.delete(k));  // answered elsewhere meanwhile, or the client is gone
    const qs = list();
    if (at !== END && !qs.some((x) => x.key === at)) at = (qs.find((x) => x.about && (at === "events" || x.extra === at)) || qs[0])?.key || END;
    paint();
    return true;
  }

  const top = (sub) => `<button class="linkish cl-back" data-act="back">All clients</button><header class="head"><div><h1 tabindex="-1" data-home>What applies to your clients</h1><p class="head-sub">${sub}</p></div><div class="head-tools">${Whose.html("whoseAsk")}</div></header>`;
  function subline(qs) {
    const n = new Set(qs.flatMap((x) => x.clients.map(whose))).size;
    const who = ids ? `Only the ${plural(ids.size, "client")} you ticked. <button class="linkish" data-q-act="everyone">Show all clients</button>` : Whose.name ? `${esc(Whose.name)}'s clients. ${Whose.allBtn()}` : "";
    return `${note ? `<b>${esc(note)}</b>` : n ? `${plural(qs.length, "question")} still open, for ${plural(n, "client")}. The answers decide what each one files.` : "The answers decide what each client files."} ${who}`;
  }
  function paint() {
    const qs = list(), item = (x) => { const n = given(x); return `<button data-q-act="go" data-act="q" data-v="${esc(x.key)}" data-key="${esc(x.key)}"${x.about ? ` title="${esc(x.about)}"` : ""}${x.key === at ? ` aria-current="true"` : ""}><span>${N.whole(x.text)}<small>${n ? `${n} not saved` : ""}</small></span><b>${x.clients.length - n}</b></button>`; };
    const about = qs.filter((x) => x.about);
    F.keepPlace(root(), () => {
      root().innerHTML = `${top(subline(qs))}<div class="qp">
        <nav class="qp-list" aria-label="Questions" data-keep="qlist">${qs.filter((x) => !x.about).map(item).join("")}
          ${about.length ? `<h2 class="qp-ev">About recorded events</h2>${about.map(item).join("")}` : ""}
          ${!qs.length ? `<p class="note">Nothing is open.</p>` : ""}</nav>
        <section class="qp-sheet" id="qpSheet" aria-live="off">${at === END ? endHtml(qs) : sheetHtml(qs.find((x) => x.key === at))}</section></div>`;
    });
    if (cur()) { tally(); rove(); }
  }
  /** One question, large, and a ruled line for every client it is open for. */
  function sheetHtml(x) {
    const rows = shown(x), kinds = new Map(), n = rows.length, many = x.clients.length > FIND_FROM, people = Whose.owners.length > 1 && !Whose.name;
    rows.forEach((c) => { if (!kinds.has(c.typeLabel)) kinds.set(c.typeLabel, []); kinds.get(c.typeLabel).push(c); });
    const all = (list, k, small) => `<button class="${small ? "linkish" : "btn btn-quiet"}" data-q-act="all" data-v="${k.value}"${small ? ` data-kind="${esc(list[0].typeLabel)}" aria-label="${esc(k.label)} for all ${list.length}: ${esc(list[0].typeLabel)}"` : ""}>${small ? esc(k.label) : `${esc(k.label)} for ${n === 1 ? "this one" : q.trim() ? `these ${n}` : `all ${n}`}`}</button>`;
    return `<div class="qp-scroll" data-keep="qsheet"><div class="qp-h"><div><h2 id="qpText" tabindex="-1">${N.whole(x.text)}</h2>${x.help ? `<p>${N.whole(x.help)}</p>` : ""}<p class="qp-for">${x.about ? `${esc(x.about)}. ` : ""}Decides ${N.whole(x.decides.slice(0, 5).join(", "))}${x.decides.length > 5 ? " and more" : ""}</p></div>
        <div class="qp-left"><b id="qpLeft">${leftWas ?? x.clients.length - given(x)}</b><span>to answer</span></div></div>
      <div class="qp-bar">${n ? x.choices.map((k) => all(rows, k)).join("") : ""}<span class="qp-hint">${n > 1 ? "Then change the few that differ." : ""}</span>${many ? `<input type="search" id="qpFind" placeholder="Find a client" aria-label="Find a client" autocomplete="off" value="${esc(q)}">` : ""}</div>
      ${[...kinds].map(([kind, cs]) => `<h3 class="qp-kind"><span>${esc(kind)} <small>${cs.length}</small></span>${kinds.size > 1 && cs.length > 1 ? `<span class="qp-kall">All: ${x.choices.map((k) => all(cs, k, true)).join("")}</span>` : ""}</h3>${cs.map((c) => { const v = said.get(tag(x.key, c.id));
        return `<div class="qp-row" data-c="${esc(c.id)}"><span class="cl-name">${N.monogram({ ...c, id: whose(c) })}<span class="one-line" title="${esc(c.name)}">${esc(c.name)}</span>${c.date ? `<small>${esc(N.fmtDate(c.date, "short"))}</small>` : people && c.owner ? `<small>${esc(c.owner)}</small>` : ""}</span><span class="seg is-small" role="radiogroup" aria-label="${esc(c.name)}">${x.choices.map((k) => `<button role="radio" data-q-act="one" data-v="${k.value}" tabindex="-1" aria-checked="${v === k.value}">${esc(k.label)}</button>`).join("")}</span></div>`; }).join("")}`).join("") || `<p class="note">No client matches “${esc(q)}”.</p>`}</div>
      <footer class="qp-foot"><span id="qpSaid" role="status"></span><button class="btn btn-quiet" data-q-act="skip">Next question</button><button class="btn" id="qpSave" data-q-act="save"></button></footer>`;
  }
  function endHtml(qs) {
    const n = qs.reduce((sum, x) => sum + x.clients.length, 0), all = !n;
    return `<div class="qp-end">${all ? N.stamp("done", leftWas !== null) : ""}<h2 id="qpText" tabindex="-1">${all ? `Everything is answered${Whose.name && !ids ? ` for ${esc(Whose.name)}` : ""}` : "That was the last question"}</h2><p>${all ? "What each client files, and by when, is on Today and in the Calendar." : `${plural(n, "answer")} ${n === 1 ? "is" : "are"} still open. Pick a question on the left, or come back when you know more.`}</p>
      <div class="cl-acts"><button class="btn" data-q-act="today">See what is due</button><button class="btn btn-quiet" data-act="back">All clients</button></div></div>`;
  }

  /* ---------- answering ---------- */
  /** A number that goes down as answers come in. */
  function roll(el, to) {
    const from = Number(el.textContent) || 0, start = performance.now();
    if (from === to || calm()) { el.textContent = to; return; }
    const run = (el.dataset.run = String(start)), step = (t) => {
      if (el.dataset.run !== run) return;
      const p = Math.min(1, Math.max(0, (t - start) / 320));
      el.textContent = Math.round(from + (to - from) * (1 - (1 - p) ** 3));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  /** What is ticked, brought up to date in place. */
  function tally() {
    const x = cur(), names = labels(x), by = { yes: 0, no: 0 };
    x.clients.forEach((c) => { const v = said.get(tag(x.key, c.id)); if (v) by[v]++; });
    const n = by.yes + by.no, few = by.yes && by.no && by.yes !== by.no ? (by.yes < by.no ? "yes" : "no") : "";  // the exceptions stand out
    $$(".qp-row", root()).forEach((r) => { const v = said.get(tag(x.key, idOf(r))) || ""; $$("[role=radio]", r).forEach((b) => b.setAttribute("aria-checked", String(b.dataset.v === v))); r.classList.toggle("is-odd", !!few && v === few); });
    roll($("#qpLeft"), x.clients.length - n); leftWas = null;
    const item = $(`.qp-list [data-key="${CSS.escape(x.key)}"]`, root());
    if (item) { $("b", item).textContent = x.clients.length - n; $("small", item).textContent = n ? `${n} not saved` : ""; }
    $("#qpSaid").innerHTML = n ? `<b>${by.yes}</b> ${esc(names.yes)}, <b>${by.no}</b> ${esc(names.no)}${n < x.clients.length ? `, ${x.clients.length - n} not sure` : ""}` : `Leave out the ones you are not sure of.`;
    const go = $("#qpSave");
    go.disabled = !said.size || busy;
    go.textContent = said.size ? `Save ${plural(said.size, "answer")}` : "Save answers";
    item?.scrollIntoView({ block: "nearest" });
  }
  const idOf = (row) => (/^\d+$/.test(row.dataset.c) ? Number(row.dataset.c) : row.dataset.c);
  /** One stop for the Tab key in the whole list; the arrows move inside it. */
  function rove(row = null) {
    const rows = $$(".qp-row", root()), to = row || rows[0];
    $$(".qp-row [tabindex='0']", root()).forEach((b) => (b.tabIndex = -1));
    if (to) ($("[aria-checked=true]", to) || $("[role=radio]", to)).tabIndex = 0;
  }
  function focusRow(row, v = "") {
    rove(row);
    const b = (v && $(`[data-v="${v}"]`, row)) || $("[tabindex='0']", row);
    b.focus({ preventScroll: true });
    const s = $(".qp-scroll", root()), r = row.getBoundingClientRect(), a = $(".qp-bar", root()).getBoundingClientRect().bottom + 40, z = s.getBoundingClientRect().bottom;
    if (r.top < a) s.scrollTop -= a - r.top; else if (r.bottom > z) s.scrollTop += r.bottom - z + 4;
  }
  function set(row, v) { const k = tag(at, idOf(row)); v ? said.set(k, v) : said.delete(k); tally(); }
  /** The next question: one that the answers have just opened, then the best one not looked at yet. */
  function next(from) {
    const qs = list(), i = qs.findIndex((x) => x.key === from), after = [...qs.slice(i + 1), ...qs.slice(0, Math.max(i, 0))].filter((x) => !visited.has(x.key));
    at = (qs.find((x) => x.needs === from && !visited.has(x.key)) || after[0])?.key || END;
    q = ""; note = "";
  }
  const showCurrent = () => $(".qp-list [aria-current]", root())?.scrollIntoView({ block: "nearest" });
  function turn() {
    paint();
    const s = $(".qp-scroll, .qp-end", root());
    s.scrollTop = 0;
    showCurrent();
    if (!calm()) s.animate([{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 180, easing: "ease-out" });
    $("#qpText")?.focus({ preventScroll: true });
  }
  /** only: the answers to save, where it isn't all of them. */
  async function save(only = said) {
    if (busy || !said.size) return false;
    busy = true;
    const free = $("#qpSave") ? N.hold($("#qpSave")) : () => {};
    const was = new Map([...said].filter(([k]) => only.has(k))), from = at, items = [...was].map(([k, value]) => { const i = k.lastIndexOf("|"), id = Number(k.slice(i + 1)), key = k.slice(0, i); return key.startsWith("ev|") ? { rowId: id, key: key.split("|")[1], value } : { clientId: id, key, value }; });
    let res;
    try { res = await N.call("set_facts", items); }
    catch (e) { busy = false; free(); N.toast(`Not saved. ${e.message} Your answers are still here.`, { bad: true }); if (on && cur()) tally(); return false; }
    busy = false; leftWas = null;
    for (const [k, v] of was) if (said.get(k) === v) said.delete(k);   // what was ticked meanwhile is still to be saved
    N.toast(`${plural(res.changed, "client")} answered.`, { keep: true, ms: 12000, undo: async () => {
      await N.call("undo", res.undo);
      if (on) { said = new Map([...was, ...said]); at = from; q = ""; visited.delete(from); }  // back as they were ticked, to put right and save again
      N.toast(on ? "Undone. Your answers are ticked again, but not saved." : "Undone.", { ms: 5000 });
      N.changed();
    } });
    mineNow = true; N.changed(); mineNow = false;
    const again = new Set([...was.keys()].filter((k) => said.has(k)));   // changed while it was being saved: the last word counts
    if (again.size) return save(again);
    if (!on) return true;
    const me = ++no;
    try { const fresh = await N.call("questions"); if (me !== no || !on) return true; data = { ...fresh, about: aboutEvents(fresh.events) };
      const x = cur();
      if (x && x.clients.some((c) => said.has(tag(x.key, c.id)))) return paint(), true;
      visited.add(from); next(from); turn();
    } catch { load(); }
    return true;
  }
  /* ---------- leaving with answers that are not saved ---------- */
  /** true: the user is being asked first; `then` is run once that is settled. */
  function stay(then) {
    if (!on || !said.size) return false;
    if ($("dialog.qp-leave[open]")) return true;
    const dlg = N.sheet(`<h2 id="shHead">Save ${plural(said.size, "answer")} first?</h2><p>They are ticked, but not saved yet.</p><p class="form-error" role="alert" hidden></p>
      <div class="sheet-actions"><button type="button" class="linkish qp-drop" data-drop>Leave without saving</button><button type="button" class="btn btn-quiet" data-close>Stay here</button><button class="btn">Save and go on</button></div>`, {
      cls: "qp-leave",
      submit: async () => { on = false; if (!(await save())) { on = true; dlg.close(); return; } dlg.close(); then(); },
    });
    $("[data-drop]", dlg).onclick = () => { said.clear(); dlg.close(); then(); };
    $(".btn:not(.btn-quiet)", dlg).focus();
    return true;
  }
  /** The app is quitting: nobody can be asked any more. */
  const flush = () => (said.size ? save() : null);
  /** Another page is shown in this place. */
  function off() { on = false; no++; }

  /* ---------- clicks and keys ---------- */
  const el = root();
  el.addEventListener("click", (e) => {
    if (!on) return;
    const back = e.target.closest("[data-act=back]");
    if (back) return N.go("clients");
    const b = e.target.closest("[data-q-act]"), row = e.target.closest(".qp-row");
    if (!b) return;
    const act = b.dataset.qAct;
    if (act === "one") { set(row, b.getAttribute("aria-checked") === "true" ? "" : b.dataset.v); rove(row); b.tabIndex = 0; }
    else if (act === "all") { const x = cur(); shown(x).filter((c) => !b.dataset.kind || c.typeLabel === b.dataset.kind).forEach((c) => said.set(tag(x.key, c.id), b.dataset.v)); tally(); rove(); }
    else if (act === "go") { if (b.dataset.key !== at) { at = b.dataset.key; q = ""; turn(); } else $("#qpText")?.focus({ preventScroll: true }); }
    else if (act === "skip") { visited.add(at); next(at); turn(); }
    else if (act === "save") save();
    else if (act === "everyone") { ids = null; paint(); $("[data-home]", el).focus({ preventScroll: true }); }
    else if (act === "today") N.go("today");
    else if (act === "retry") load();
  });
  el.addEventListener("input", (e) => {
    if (!on || e.target.id !== "qpFind") return;
    q = e.target.value;
    const pos = e.target.selectionStart;
    paint();
    $("#qpFind")?.setSelectionRange(pos, pos);
  });
  el.addEventListener("keydown", (e) => {
    if (!on || at === END || e.altKey || e.ctrlKey || e.metaKey || e.target.closest(".qp-list, .head")) return;
    const find = e.target.id === "qpFind", rows = $$(".qp-row", el), row = e.target.closest(".qp-row"), i = rows.indexOf(row), x = cur();
    if (!x) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const to = i < 0 ? (e.key === "ArrowDown" ? rows[0] : null) : rows[i + (e.key === "ArrowDown" ? 1 : -1)];
      e.preventDefault();
      if (to) focusRow(to, e.target.dataset.v); else if (i === 0) ($("#qpFind") || $("#qpText")).focus({ preventScroll: true });
    } else if (row && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
      e.preventDefault();
      const v = e.target.dataset.v === "yes" ? "no" : "yes";
      set(row, v); focusRow(row, v);
    } else if (!find && row && e.key.length === 1) {
      const k = e.key.toLowerCase(), v = k === "y" ? "yes" : k === "n" ? "no" : x.choices.find((c) => c.label[0].toLowerCase() === k)?.value;
      if (!v) return;
      e.preventDefault();
      set(row, v);
      focusRow(rows[i + 1] || row, v);
    } else if (row && (e.key === "Delete" || e.key === "Backspace")) { e.preventDefault(); set(row, ""); }
    else if (find && e.key === "Enter" && rows[0]) { e.preventDefault(); focusRow(rows[0]); }
  });
  N.on("changed", () => { if (on && !mineNow && N.view === "clients") load(); });
  return { show, stay, flush, off };
})();

/* ================ record an event ================ */
window.Events = (() => {
  let dlg, all = [], clients = [], st = null, no = 0, preview = null, already = false, info = {};  // info: {agmYear, agmYears, follows}
  const allowed = (ev, type) => !ev.applies || ((!ev.applies.types || ev.applies.types.includes(type)) && !(ev.applies.not_types || []).includes(type));
  const isAgm = () => /^agm_held/.test(st.eventId || "");
  /** The list has some events twice, for listed companies and for others. Once the client is known, saying which is noise. */
  const nameFor = (e, c, name = e.name) => (c?.type === "listed" ? name.replace(/ \(listed company\)$/, "") : name);
  /** In the list, and until there is a date: it may have been held, or be planned. */
  const pickName = (e, c) => nameFor(e, c, e.planned?.pick);
  const ev = () => all.find((e) => e.id === st.eventId);
  /** A meeting that is still to come is planned: its name, and who does what, say so. */
  const saysOf = (e) => (e.planned && st.date > N.today ? e.planned : e);
  const client = () => clients.find((c) => String(c.id) === String(st.clientId));
  /* Several clients at once: the plain event is picked, and a listed company gets its listed form where there is one. */
  const many = () => st.clientIds?.length > 1;
  const formFor = (e, c) => { const l = c.type === "listed" && all.find((x) => x.id === `${e.id}_listed`); return l && allowed(l, c.type) ? l : allowed(e, c.type) ? e : null; };
  const group = () => st.clientIds.map((id) => clients.find((c) => c.id === id)).filter(Boolean);
  const takes = () => group().filter((c) => !ev() || formFor(ev(), c));
  const without = () => (ev() ? group().filter((c) => !formFor(ev(), c)) : []);
  const listOf = (cs) => cs.map((c) => c.name).join(", ").replace(/, ([^,]*)$/, " and $1");
  const whoHtml = () => { const cs = takes(), out = without(); return `<div class="ev-who"><b>For ${plural(cs.length, "client")}</b><div class="ev-names">${cs.map((c) => `<span class="ev-name">${N.monogram(c)}<span class="one-line">${esc(c.name)}</span>${st.clientIds.length > 2 ? `<button type="button" data-ev="off" data-id="${esc(c.id)}" aria-label="Take off ${esc(c.name)}" title="Take off"><svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 6 8 8M14 6l-8 8"/></svg></button>` : ""}</span>`).join("")}</div>${out.length ? `<p class="ev-out">Left out, because this does not apply to ${out.length === 1 ? "that kind of client" : "their kind of client"}: ${esc(listOf(out))}.</p>` : ""}</div>`; };

  /** edit: a recorded event {id, eventId, date, extra} to change. */
  async function open({ clientId = null, clientIds = null, eventId = null, edit = null } = {}) {
    if (clientIds?.length === 1) clientId = clientIds[0];
    if (!dlg) {
      dlg = document.createElement("dialog");
      dlg.className = "sheet ev-sheet"; dlg.setAttribute("aria-labelledby", "evHead");
      document.body.append(dlg);
      dlg.addEventListener("click", onClick);
      dlg.addEventListener("input", onInput);
      dlg.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.id === "evQ") { e.preventDefault(); if (e.target.value.trim()) $("#evList [data-ev=pick]")?.click(); } });
      dlg.addEventListener("submit", (e) => { e.preventDefault(); add(); });
    }
    try { [{ events: all }, { clients }] = await Promise.all([N.call("events"), N.call("client_names")]); }
    catch (e) { N.toast(`Events couldn't be read. ${e.message}`, { bad: true }); return; }
    if (!clients.length) { N.toast("Add a client first. Then record what happened to them."); N.go("clients", { add: true }); return; }
    st = { clientIds: clientIds?.length > 1 ? clientIds : null, clientId: clientId ?? (clients.length === 1 ? clients[0].id : null), fixed: clientId != null, eventId: edit?.eventId || eventId, date: edit?.date || "", extra: { ...edit?.extra }, edit };
    preview = null; info = {};
    st.eventId ? paintForm() : paintPick();
    if (!dlg.open) dlg.showModal();
    (st.eventId ? $("#evDate", dlg) : $("#evQ", dlg)).focus();
    if (st.eventId) look();
  }
  function paintPick() {
    const c = st.fixed ? client() : null;
    dlg.innerHTML = `<h2 id="evHead">Record an event</h2><p>${c ? `At ${esc(c.name)}. ` : ""}Pick what happened to see the forms it needs.</p>${many() ? whoHtml() : ""}
      <input id="evQ" type="search" placeholder="Find: ${S.boot.settings.practice === "cs" ? "director, shares, charge, auditor" : "GST notice, TDS, provident fund, auditor"}" aria-label="Find an event" autocomplete="off"><div class="ev-list" id="evList"></div>
      <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-ev="close">Cancel</button></div>`;
    paintEvents();
  }
  function paintEvents() {
    const words = $("#evQ").value.toLowerCase().split(/\s+/).filter(Boolean), c = st.fixed ? client() : null;
    const starts = (text, w) => { for (let i = text.indexOf(w); i >= 0; i = text.indexOf(w, i + 1)) if (!i || !/[\p{L}\p{N}]/u.test(text[i - 1])) return true; return false; };  // "ESI" is not in "resigned"
    const plain = (e) => !(/_listed$/.test(e.id) && all.some((x) => `${x.id}_listed` === e.id));  // for several, each event once
    const formsOf = (e) => e.forms.filter((f) => !c || allowed(f, c.type));
    const fits = (e) => { const text = `${pickName(e)} ${e.keywords || ""} ${e.who || ""} ${formsOf(e).map((f) => `${f.form} ${f.name}`).join(" ")}`.toLowerCase(), flat = text.replace(/-/g, ""); return words.every((w) => starts(text, w) || starts(flat, w.replace(/-/g, "") || w)); };
    const shown = all.filter((e) => (many() ? plain(e) && group().some((x) => formFor(e, x)) : !c || allowed(e, c.type)) && fits(e));
    const rank = (e) => { const n = pickName(e, c).toLowerCase(); return !words.length || `${n} `.startsWith(`${words[0]} `) && words.every((w) => starts(n, w)) ? 0 : words.every((w) => starts(n, w)) ? 1 : words.every((w) => starts(`${n} ${(e.keywords || "").toLowerCase()}`, w)) ? 2 : 3; };  // the name before the forms
    shown.sort((a, b) => rank(a) - rank(b));
    const audit = /\btax audit|\b44ab\b/.test(words.join(" ")) ? `<p class="note">Did turnover cross the tax audit limit? That is an answer about the client, not an event: open the client, press Edit and set “Needs a tax audit” to Yes. The audit report and the later return date then show up.</p>` : "";
    $("#evList").innerHTML = audit + shown.map((e) => `<button type="button" data-ev="pick" data-id="${esc(e.id)}"><b>${esc(pickName(e, c))}</b><span>${esc([...new Set(formsOf(e).map((f) => f.form))].join(", "))}</span></button>`).join("")
      || (audit ? "" : `<p class="note">${c && !words.length ? "No event forms apply to this type of client." : "No event matches. Try another word, or a form number."}</p>`);
  }
  function paintForm() {
    const e = ev(), c = client();
    const pick = clients.filter((x) => allowed(e, x.type) || x === c), dateBox = `<label class="field"><span>${esc(e.ask || "Date it happened")}</span><input type="date" id="evDate" value="${esc(st.date)}">${/reply/i.test(e.ask || "") ? "" : `<span class="ev-days"><button type="button" class="linkish" data-ev="day" data-n="0">Today</button><button type="button" class="linkish" data-ev="day" data-n="-1">Yesterday</button></span>`}</label>`;
    dlg.innerHTML = `<form novalidate>${st.edit ? "" : `<button type="button" class="linkish" data-ev="back">Other events</button>`}<h2 id="evHead"></h2><p id="evFor"></p>
      ${many() ? `<div id="evWho">${whoHtml()}</div><div class="row2">${dateBox}<span></span></div>` : !pick.length ? `<p class="form-error">None of your clients is a type this applies to.</p>` : `<div class="row2"><label class="field"><span>Client</span><select id="evClient" ${st.fixed || st.edit ? "disabled" : ""}>${c ? "" : `<option value="">Pick a client</option>`}${pick.map((x) => `<option value="${esc(x.id)}" ${x === c ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      ${dateBox}</div>`}
      ${(e.extra || []).map((x) => `<fieldset class="cf-q"><legend><b>${esc(x.label)}</b>${many() ? `<small>Your answer counts for all ${takes().length}. On Not sure you can answer for each one afterwards.</small>` : ""}</legend><div class="seg-r">${[["yes", "Yes", true], ["no", "No", false], ["", "Not sure"]].map(([v, l, is]) => `<label><input type="radio" name="x_${esc(x.key)}" value="${v}" ${st.extra[x.key] === is ? "checked" : ""}><span>${l}</span></label>`).join("")}</div></fieldset>`).join("")}
      ${e.ref ? `<label class="field ev-ref"><span>Its reference number <em>optional, it tells two notices apart</em></span><input id="evRef" value="${esc(st.extra.ref || "")}" maxlength="80" autocomplete="off" spellcheck="false"></label>` : ""}
      <div id="evYear"></div><div id="evPreview" aria-live="polite"></div><p class="form-error" id="evError" role="alert" hidden></p>
      <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-ev="close">Cancel</button><button class="btn" id="evGo" disabled></button></div></form>`;
    paintPreview();
  }
  const missing = () => (many() ? (takes().length ? (st.date ? "" : "date") : "client") : !st.clientId ? "client" : !st.date ? "date" : "");
  function paintPreview(error = "") {
    const box = $("#evPreview"), go = $("#evGo"), need = missing();
    if (!box) return;
    const either = ev().planned && !st.date, about = either ? "Enter a past or a coming date." : saysOf(ev()).who || "";
    $("#evHead").textContent = either ? pickName(ev(), client()) : nameFor(saysOf(ev()), client()); $("#evFor").textContent = about; $("#evFor").hidden = !about;
    const same = (f) => (st.edit?.filings || []).find((x) => x.state !== "open" && x.key.split("|")[1] === f.key.split("|")[1]);  // filed before: a new date leaves it alone
    const todo = (preview || []).filter((f) => !same(f)), n = todo.length, open = todo.filter(F.asks).length, tasks = todo.filter((f) => f.task).length, follows = (preview && info.follows) || [];
    const what = (k) => (tasks === n ? plural(k, "thing to do", "things to do") : tasks ? plural(k, "form or task", "forms and tasks") : plural(k, "form to file", "forms to file"));
    const extras = new Set((ev().extra || []).map((x) => x.key));
    const cond = (f) => [(f.maybe || []).some((k) => extras.has(k)) && "Depends on the answer above.", ...(f.maybe || []).filter((k) => !extras.has(k)).map((k) => `Depends on the client: ${F.question(k)?.text || "answer it on the client's page."}`)].filter(Boolean).join(" ");
    const years = info.agmYears || [], yearBox = $("#evYear"), yearKey = need || years.length < 2 ? "" : `${st.clientId}|${years.join()}|${info.agmYear}`;
    if (yearBox.dataset.for !== yearKey) {
      yearBox.dataset.for = yearKey;
      yearBox.innerHTML = yearKey ? `<fieldset class="cf-q"><legend><b>Which year's AGM was this?</b><small>The accounts it adopted. An AGM held late can still be for the year before.</small></legend><div class="seg-r">${years.map((y) => `<label><input type="radio" name="agm_fy" value="${esc(y)}" ${y === info.agmYear ? "checked" : ""}><span>FY ${esc(y)}</span></label>`).join("")}</div></fieldset>` : "";
    }
    box.innerHTML = need ? `<p class="hint">${{ client: "Pick the client", date: "Enter the date" }[need]} to see the forms and their due dates.</p>`
      : error ? `<p class="form-error">${esc(error)}</p>` : !preview ? "" : preview.length || follows.length ? `${preview.length ? `<h3>${n > open ? `${what(n - open)}${open ? `, ${open} to decide` : ""}` : n ? `${plural(n, "form")} to decide` : "Everything is filed already"}</h3>` : ""}<ul class="ev-forms">${preview.map((f) => { const d = F.days(f), was = same(f);
        if (was) return `<li><b>${esc(N.fmtDate(was.due, "short"))}</b><span>${esc(f.name)}<small>${was.state === "na" ? "Marked not applicable" : was.task ? "Already done" : "Already filed"}. It stays as it is.</small></span></li>`;
        return `<li><b class="${d < 0 ? "is-bad" : ""}">${esc(N.fmtDate(f.due, "short"))}<small>${esc(N.relDay(d))}</small></b><span>${esc(f.name)}<small>${N.unsaid(f, f.form).map((t) => `${esc(t)}. `).join("")}${f.confidence === "check" ? `<em>Confirm this date on the official site.</em>` : ""}${F.asks(f) ? ` <em>${esc(cond(f))}</em>` : ""}${f.ruleNote ? ` ${esc(f.ruleNote)}` : ""}</small></span></li>`; }).join("")}</ul>${follows.length ? `<h3 class="ev-then">Annual dates that follow from it</h3><ul class="ev-forms">${follows.map((f) => `<li><b>${esc(N.fmtDate(f.due, "short"))}</b><span>${esc(f.name)}<small>${esc([...N.unsaid(f, f.form), f.was && f.was !== f.due && `was ${N.fmtDate(f.was, "short")}`].filter(Boolean).join(", "))}</small></span></li>`).join("")}</ul>` : ""}`
      : `<p class="hint">With these answers there is nothing to file or do.</p>`;
    if (already && preview && !need) box.insertAdjacentHTML("afterbegin", `<p class="form-error">This event is already recorded for this client on this date.</p>`);
    go.disabled = !$("#evDate", dlg) || !need && (!preview || (!n && !follows.length && !st.edit));  // pressed too early, it says what is missing
    go.textContent = st.edit ? "Save changes" : n > open ? `Add ${plural(n - open, tasks ? "item" : "filing")}${open ? `, ${open} to decide` : ""}` : n ? "Record" : "Add";
    if (many()) {
      const cs = takes(), first = lead();
      go.textContent = cs.length ? `Record for ${plural(cs.length, "client")}` : "Record";
      if (!need && !error && preview) { const other = cs.length - 1; $("h3", box)?.insertAdjacentHTML("beforebegin", `<p class="ev-same">For <b>${esc(first.name)}</b>.${other > 0 ? ` The same for the ${other === 1 ? "other one" : `${other} others`}${cs.some((x) => x.type === "listed") && first.type !== "listed" ? ", with the listed company's own forms where they differ" : ""}.` : ""}</p>`); }
    }
  }
  const F = window.Filings;
  /** Whose forms stand in the preview. */
  const lead = () => (many() ? takes().find((c) => c.type !== "listed") || takes()[0] : client());
  /** The years an AGM on this day can be for, as filings.agm_years() has them. */
  const agmYears = (on) => { const y = Number(on.slice(0, 4)) - (on.slice(5, 7) < "04"); return [1, 2].map((n) => `${y - n}-${String(y - n + 1).slice(-2)}`); };
  async function look() {
    const me = ++no;
    preview = null;
    paintPreview();
    if (missing()) return;
    if (isAgm() && st.date > N.today) return paintPreview("This date is in the future. Add the AGM once it has been held, or check the year.");
    try { const r = await N.call("preview_event", lead().id, many() ? formFor(ev(), lead()).id : st.eventId, st.date, st.extra, st.edit?.id ?? null); if (me === no) { preview = r.filings; info = r; already = r.already && !st.edit; paintPreview(); } }
    catch (e) { if (me === no) paintPreview(e.message); }
  }
  function onInput(e) {
    const t = e.target;
    if (t.id === "evQ") return paintEvents();
    if (t.id === "evRef") { st.extra.ref = t.value; return; }
    if (t.id === "evClient") st.clientId = t.value ? clients.find((c) => String(c.id) === t.value).id : null;
    else if (t.id === "evDate") st.date = oddDate(t) ? "" : t.value;
    else if (t.name?.startsWith("x_")) { const k = t.name.slice(2); if (t.value) st.extra[k] = t.value === "yes"; else delete st.extra[k]; }
    else if (t.name === "agm_fy") st.extra.agm_fy = t.value;
    if (t.id === "evClient" || t.id === "evDate" && st.date && !agmYears(st.date).includes(st.extra.agm_fy)) delete st.extra.agm_fy;  // the year picked stays while the new day can still be for it
    look();
  }
  function onClick(e) {
    if (e.target === dlg) { const r = dlg.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dlg.close(); return; }
    const b = e.target.closest("[data-ev]");
    if (!b) return;
    if (b.dataset.ev === "close") dlg.close();
    else if (b.dataset.ev === "day") { e.preventDefault(); const d = parseISO(N.today), el = $("#evDate"); d.setDate(d.getDate() + Number(b.dataset.n)); el.value = iso(d); el.dispatchEvent(new Event("input", { bubbles: true })); el.focus(); }
    else if (b.dataset.ev === "off") {
      st.clientIds = st.clientIds.filter((id) => String(id) !== b.dataset.id);
      const box = $(".ev-who", dlg);
      box.outerHTML = whoHtml();
      ($("[data-ev=off]", dlg) || $("#evDate", dlg) || $("#evQ", dlg)).focus();
      st.eventId ? look() : paintEvents();
    }
    else if (b.dataset.ev === "back") { st.eventId = null; paintPick(); $("#evQ").focus(); }
    else { st.eventId = b.dataset.id; st.extra = {}; info = {}; if (!many() && client() && !st.fixed && !allowed(ev(), client().type)) st.clientId = null; paintForm(); (st.clientId ? $("#evDate") : $("#evClient") || $("[data-ev=close]", dlg)).focus(); look(); }
  }
  /** "1 filing added. 2 more depend on one question." Only what is certain counts as added. */
  function saidOf(sure, asks, keys, tasks) {
    const what = sure ? `${plural(sure, tasks ? "item" : "filing")} added` : asks ? "Recorded" : "Recorded. Nothing has to be filed";
    return `${what}.${asks ? ` ${sure ? `${asks} more ${asks === 1 ? "depends" : "depend"}` : `${plural(asks, "filing")} ${asks === 1 ? "depends" : "depend"}`} on ${keys === 1 ? "one question" : keys ? `${keys} questions` : "a yes or no"}.` : ""}`;
  }
  async function addMany(go) {
    const ids = takes().map((c) => c.id);
    if (!N.invalid(dlg, st.date ? [] : [[$("#evDate"), "Enter the date."]])) return;
    if (!ids.length) return;
    const free = N.hold(go);
    try {
      const res = await N.call("add_events", ids, st.eventId, st.date, st.extra), sure = res.rows.reduce((n, r) => n + r.filings, 0), asks = res.rows.reduce((n, r) => n + r.toAsk, 0);
      dlg.close();
      N.toast(`Recorded for ${plural(res.added, "client")}. ${sure ? `${plural(sure, "filing")} added.` : ""}${asks ? ` ${asks}${sure ? " more" : ""} ${asks === 1 ? "depends" : "depend"} on a yes or no.` : ""}`, { undo: res.undo, ms: 12000 });
      N.changed();
      if (asks) N.go("clients", { questions: "events", ids });
    } catch (e) { const p = $("#evError"); p.textContent = `Not saved for any of them. ${e.message}`; p.hidden = false; p.scrollIntoView({ block: "nearest" }); free(); }
  }
  async function add() {
    const go = $("#evGo");
    if (go.disabled) return;
    if (many()) return addMany(go);
    if (!N.invalid(dlg, [!st.clientId && [$("#evClient"), "Pick the client."], !st.date && [$("#evDate"), "Enter the date."]].filter(Boolean))) return;
    const free = N.hold(go);
    try {
      const id = client().id, name = client().name, res = st.edit ? await N.call("edit_event", st.edit.id, st.date, st.extra) : await N.call("add_event", id, st.eventId, st.date, st.extra);
      dlg.close();
      const asks = (res.filings || []).filter(F.asks), sure = (res.filings || []).filter((f) => !F.asks(f)), moved = (res.follows || []).length, then = moved ? ` ${plural(moved, "annual date")} worked out from it.` : "";
      N.toast(st.edit ? `Changed. Open filings are worked out again; filed ones stay as they are.${then}` : `${name}: ${saidOf(sure.length, asks.length, new Set(asks.flatMap((f) => f.maybe)).size, sure.some((f) => f.task))}${then}`, { undo: res.undo });
      if (!st.edit) F.justAdded([...res.filings, ...(res.follows || [])]);
      N.changed();
      const notice = !st.edit && res.filings.find(F.isNotice);  // its panel opens, with "Set up the reply"
      if (notice && N.view !== "calendar") N.go("clients", { id, added: true, key: notice.key });
      else if (N.view !== "calendar" && !st.edit) N.go("clients", { id, added: true });
      else if (!st.edit && res.filings[0]) { const f = asks[0] || res.filings[0]; N.go("calendar", { clientId: id, key: f.key, date: f.due }); }  // its panel asks the question there and then
    } catch (e) { const p = $("#evError"); p.textContent = `Not saved. ${e.message}`; p.hidden = false; p.scrollIntoView({ block: "nearest" }); free(); }
  }
  return { open };
})();
