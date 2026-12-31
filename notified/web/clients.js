/* Clients: the list, the add/edit form, the import, a client's page and the "Record an event" sheet.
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
      <div class="r">${done ? stampOf(f, fresh === idOf(f)) : asks(f) ? `<button class="btn btn-quiet btn-small" data-act="open">Check</button>` : f.jobId ? Work.goBtn(f.jobId) : `<button class="btn btn-quiet btn-small" data-act="file">${verb(f)}</button>`}</div>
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
  function custom(html, { focus = true, bind } = {}) {
    const el = overlayHost();
    cur = { f: null, host: null, from: cur?.from || (focus ? document.activeElement : null) };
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
    onClose?.();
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
      return `<div class="fp-ask"><b>${esc(text)}</b>${q?.help ? `<p>${esc(q.help)}</p>` : ""}<div class="fp-acts">${q ? answerButtons(k) : `<button class="btn btn-quiet btn-small" data-act="${f.kind === "event" && k !== "type" ? "event" : "profile"}">Answer</button>`}</div></div>`;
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
    else if (act === "event") {
      try { const ev = (await N.call("client", f.clientId)).events.find((x) => x.id === f.eventRowId); window.Events.open({ clientId: f.clientId, edit: ev }); } catch (err) { N.toast(`The event couldn't be opened. ${err.message}`, { bad: true }); }
    }
    else if (act === "client") { close({ focus: false }); N.go("clients", { id: f.clientId }); }
    else if (act === "reply") { close({ focus: false }); N.go("work", f.jobId ? { id: f.jobId } : { from: f }); }
    else if (act === "portal") N.api.open_url(f.portal);
    else if (act === "source") N.api.open_url(f.source);
    else if (act === "form") showForm(b.dataset.form);
    else if (act === "cancel") showForm("", form);
    else if (act === "file") { await leave(); file([f]); }
    else if (act === "reopen" || act === "undue" || act === "fact" || act === "drop") {
      b.disabled = true;
      try {
        if (act === "reopen") await change(f, { state: "open", filedOn: "", ack: "", reason: "" }, `${f.name} is open again.`);
        else if (act === "undue") await change(f, { due: "" }, `Due date is ${N.fmtDate(f.origDue, "short")} again.`);
        else if (act === "drop") { const { undo } = await N.call("delete_manual", f.clientId, f.key); close(); N.toast(`${f.name} deleted.`, { undo }); N.changed(); }
        else { cur.answered = true; await setFact(f.clientId, b.dataset.k, b.dataset.v); }
      } catch (err) { b.disabled = false; N.toast(`Not saved. ${err.message}`, { bad: true }); }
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
    say(""); go.disabled = true;
    try {
      if (kind === "agm") { const { undo } = await N.call("set_agm", f.clientId, agmYear(f), input.value); N.toast("AGM date saved. Due dates that depend on it are worked out again.", { undo }); }
      else if (kind === "filed") await change(f, { state: "filed", filedOn: input.value, ack: $("#fpAck", form)?.value.trim() ?? f.ack }, "Saved.");
      else if (kind === "na") await change(f, { state: "na", reason: input.value.trim() }, `${f.name} marked not applicable.`);
      else await change(f, { due: input.value }, `Due date changed to ${N.fmtDate(input.value, "short")}.`);
      if (cur) { cur.form = ""; if (kind === "agm") N.changed(); }
    } catch (x) { go.disabled = false; say(`Not saved. ${x.message}`); }
  }
  const agmYear = (f) => f.fy || f.key.split("|")[1];

  /** Answer one question about a client: filings that depend on it appear or go away. */
  async function setFact(clientId, key, value, tell = true) {
    await options();
    const { undo } = await N.call("save_client", { id: clientId, ...(key === "gst_scheme" ? { gst_scheme: value } : { facts: { [key]: value } }) }), q = question(key);
    N.toast(`${q.text} ${q.choices.find(([v]) => v === value)[1]}.`, { undo });
    if (tell) N.changed();
  }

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
  return { land, closedHere: (f) => here.has(idOf(f)), forgetHere: () => (here = new Set()), row, verb, stampOf, areaAt, byDue, justAdded, open, custom, close, refresh, change, file, setFact, options, question, answerButtons, color, isClosed, asks, days, idOf, find, keepPlace, closeBtn, isOpen, current, isNotice };
})();

/* ================ clients ================ */
window.Clients = (() => {
  const F = window.Filings;
  let mode = "list", list = [], page = null, opts = null, q = "", owner = null, only = "", sort = null, no = 0, loading = null, slow = 0, added = null, moreDue = false, moreUps = false, showDone = false, moreAsks = false, earlier = false, showIds = false, turn = 0;  // turn: pages asked for so far
  let importing = null, freshUid = "";  // importing: {token, rows, picked:Set}
  const root = () => $("#view-clients");
  const fail = (what, e) => N.toast(`${what} ${e.message}`, { bad: true });
  const options = F.options;
  const SHORT_TYPE = { private: "Private", public: "Public", listed: "Listed", opc: "One person", partnership: "Partnership", trust: "Trust" };
  const typeName = (t) => options.v?.types.find((x) => x.key === t)?.label || "Type not set";
  const factsFor = (type) => options.v.facts.filter((f) => !f.types || f.types.includes(type));

  const head = (title, sub, tools = "", before = "") => `${before}<header class="head"><div><h1 tabindex="-1" data-home>${esc(title)}</h1>${sub ? `<p class="head-sub">${esc(sub)}</p>` : ""}</div><div class="head-tools">${tools}</div></header>`;
  const btn = (act, label, quiet = true) => `<button class="btn${quiet ? " btn-quiet" : ""}" data-act="${act}">${label}</button>`;

  /* ---------------- which page ---------------- */
  /** False when another page was asked for before this one was ready: whoever waits must then leave the page and the focus alone. */
  async function show(o) {
    const me = ++turn;
    if (o) added = null;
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
    if (o?.added && page) { moreDue = true; paintClient(); $(".fl-new", root())?.closest(".row").scrollIntoView({ block: "center" }); }
    if (o?.key && page) { const f = page.filings.find((x) => x.key === o.key); if (f) F.open(f); }
    return true;
  }
  /** Show a stand-in when an answer takes long enough to be noticed. now: the heading and its buttons need no answer. */
  function waitFor(ghost, now = false) {
    clearTimeout(slow);
    if (now) root().innerHTML = head("Clients", "", listTools());
    slow = setTimeout(ghost, 150);
  }
  const listTools = () => btn("import", "Import from Excel") + btn("event", "Record an event") + btn("add", "Add client", false);
  const listGhost = () => { root().innerHTML = `${head("Clients", "", listTools())}<div class="scroll" aria-busy="true">${N.ghost(9)}</div>`; };
  function clientGhost(id) {
    const c = list.find((x) => x.id === id);
    root().innerHTML = `<header class="hero cl-hero"><button class="linkish cl-back" data-act="back">All clients</button><div class="cl-who">${c ? N.monogram(c, true) : ""}<div><h1 tabindex="-1" data-home>${esc(c?.name || "")}&nbsp;</h1></div></div></header><div class="scroll" aria-busy="true">${N.ghost(6)}</div>`;
  }
  async function load() {
    const me = ++no, on = turn, wanted = () => me === no && on === turn;
    try {
      if (mode === "client") { const p = await N.call("client", opts?.id ?? page.client.id, earlier); if (wanted()) { clearTimeout(slow); page = p; paintClient(); } }
      else if (mode === "list") { const r = await N.call("clients"); if (wanted()) { clearTimeout(slow); list = r.clients; paintList(); } }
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
        <div class="cl-acts">${btn("add", "Add client", false)}${btn("import", "Import from Excel")}</div></div>`;
      return;
    }
    const late = list.reduce((n, c) => n + (c.overdue || 0), 0), many = list.length > 8;
    const owners = [...new Set(list.map((c) => c.owner || ""))].sort((a, b) => !a - !b || a.localeCompare(b));
    if (owner !== null && !owners.includes(owner)) owner = null;
    const near = list.filter((c) => (!q || `${c.name} ${c.industry || ""} ${c.owner || ""} ${typeName(c.type)}`.toLowerCase().includes(q.toLowerCase())) && (owner === null || (c.owner || "") === owner));
    if (!many) only = "";
    const shown = near.filter(ONLY.find(([k]) => k === only)[2]);
    if (sort) { const [k, up] = sort; shown.sort((a, b) => cmp(key(a, k), key(b, k), up) || a.name.localeCompare(b.name)); }
    const th = (k, label) => `<th${sort?.[0] === k ? ` aria-sort="${sort[1] > 0 ? "ascending" : "descending"}"` : ""}><button data-act="sort" data-v="${k}">${label}<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4-4 4 4M6 12l4 4 4-4"/></svg></button></th>`;
    const find = $("#clQ"), caret = find && find === document.activeElement ? find.selectionStart : null;
    F.keepPlace(root(), () => {
      root().innerHTML = head("Clients", `${plural(list.length, "client")}${late ? `, ${plural(late, "filing")} overdue` : ", nothing overdue"}`, listTools())
        + `${many || owners.length > 1 ? `<div class="filters cl-bar">${many ? `<div class="search search-small"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5"/><path d="m13 13 4 4"/></svg><input id="clQ" type="search" placeholder="Find a client" aria-label="Find a client" autocomplete="off" value="${esc(q)}"></div>` : ""}${
          owners.length > 1 ? `<select id="clOwner" aria-label="Owner"><option value="*">Everyone</option>${owners.map((o) => `<option value="${esc(o)}" ${o === owner ? "selected" : ""}>${esc(o || "No owner")}</option>`).join("")}</select>` : ""}${
          many ? `<div class="chips" role="group" aria-label="Show">${ONLY.map(([k, label, fits]) => `<button class="chip" data-act="only" data-v="${k}" aria-pressed="${only === k}">${label} <b>${near.filter(fits).length}</b></button>`).join("")}</div>` : ""}</div>` : ""}
        <div class="scroll" data-keep="list">${shown.length ? `<table class="cl-table cl-list"><thead><tr>${th("name", "Client")}<th>Type</th>${th("owner", "Owner")}${th("due", "Next due")}<th class="n">Date</th><th class="n" title="Updates that may affect them, waiting for a yes or no">To confirm</th><th class="n" title="Questions about the client that decide which filings apply">Questions</th></tr></thead><tbody>${shown.map(clientRow).join("")}</tbody></table>`
          : `<div class="card cl-nothing"><p>${esc(nothing(near.length))}</p><button class="btn btn-quiet" data-act="all">Show all clients</button></div>`}</div>`;
    });
    if (caret != null) $("#clQ")?.setSelectionRange(caret, caret);
  }
  const inWeek = (c) => { const n = c.next ? F.days(c.next) : -1; return n >= 0 && n <= 7; };
  const ONLY = [["", "All", () => true], ["late", "Overdue", (c) => c.overdue > 0], ["week", "Due this week", inWeek], ["ask", "Questions", (c) => c.toAsk?.length > 0]];
  const key = (c, k) => (k === "name" ? c.name : k === "owner" ? c.owner || "" : c.overdue ? "0" : c.next?.due || "");
  /** Those without an owner or a date stay last, whichever way it is sorted. */
  const cmp = (a, b, up) => (!a - !b) || a.localeCompare(b) * up;
  function nothing(some) {
    const what = { late: "has anything overdue", week: "has a filing due this week", ask: "has questions to answer" }[only], who = owner === null ? "" : owner ? ` of ${owner}` : " without an owner";
    return some || !q ? `No client${who}${q ? ` matching “${q}”` : ""} ${what || "is here"}.` : `No client${who} matches “${q}”.`;
  }
  function clientRow(c) {
    const asks = c.toAsk?.length || 0, sure = c.overdue || c.next, type = typeName(c.type);
    return `<tr data-id="${esc(c.id)}" data-f="${esc(c.id)}"><td><span class="cl-name">${N.monogram(c)}<button class="one-line" data-act="client" title="${esc(c.name)}">${esc(c.name)}</button></span></td><td class="dim one-line" title="${esc(type)}">${esc(SHORT_TYPE[c.type] || type)}</td><td class="one-line" title="${esc(c.owner || "")}">${esc(c.owner || "")}</td>
    <td class="one-line${c.next ? "" : " dim"}" title="${esc(c.next?.name || "")}">${esc(c.next ? c.next.name : c.overdue ? "" : asks ? "Nothing confirmed yet" : "Nothing due")}</td><td class="n">${c.overdue ? `<span class="pill is-bad">${c.overdue} overdue</span>` : c.next ? esc(N.fmtDate(c.next.due, "short")) : ""}</td>
    <td class="n">${c.toConfirm ? `<span class="pill">${c.toConfirm}</span>` : ""}</td><td class="n dim">${asks ? sure ? asks : `<span class="pill is-warn">${asks}</span>` : ""}</td></tr>`;
  }

  /* ---------------- one client ---------------- */
  function questions(p) {
    const asked = new Map();
    p.filings.filter(F.asks).forEach((f) => f.maybe.forEach((k) => { if (!asked.has(k)) asked.set(k, new Set()); asked.get(k).add(f.form || f.name); }));
    return [...asked].sort(([a], [b]) => (b === "type") - (a === "type") || (a === "gst_scheme") - (b === "gst_scheme")).map(([k, names]) => {
      const o = F.question(k), all = [...names], some = all.slice(0, 4).join(", ") + (all.length > 4 ? ` and ${all.length - 4} more` : "");
      if (!o) return k === "type" ? `<div class="ask" data-f="ask-type"><div><b>${esc(options.v.questions.type)}</b><p>The type decides which filings apply.</p></div><div class="cl-acts"><button class="btn btn-quiet btn-small" data-act="edit">Choose the type</button></div></div>` : "";
      return `<div class="ask" data-f="ask-${esc(k)}"><div><b>${esc(o.text)}</b><p>${o.help ? `${esc(o.help)} ` : ""}Decides ${esc(some)}.</p></div><div class="cl-acts">${F.answerButtons(k)}</div></div>`;
    }).filter(Boolean);
  }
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
    const sure = rowsHere.filter((f) => !F.asks(f)), late = sure.filter((f) => F.days(f) < 0), later = sure.filter((f) => F.days(f) > 30);
    const soon = sure.filter((f) => F.days(f) >= 0 && F.days(f) <= 30 && !(isOpen(f) && onPage.has(f.jobId)));  // the notice above has that one
    const asks = questions(page), ups = page.updates.filter((u) => u.state !== "no"), rows = (l) => l.map((f) => F.row(f)).join("");
    const note = (l, text = "") => (n(l) ? text || n(l) : N.stamp("done"));
    const askSec = asks.length ? `<div id="clAsks" tabindex="-1">${sec("Check if this applies", plural(asks.length, "question"), (moreAsks ? asks : asks.slice(0, ASKS)).join("") + (!moreAsks && asks.length > ASKS ? `<button class="linkish cl-more" data-act="more-asks">${plural(asks.length - ASKS, "more question")}</button>` : ""))}</div>` : "";
    const confirm = ups.filter((u) => u.state !== "yes"), shownUps = moreUps || ups.length < 7 ? ups : [...confirm.slice(0, 5), ...ups.filter((u) => u.state === "yes").slice(0, 5)], shownLater = moreDue ? later : later.slice(0, 5), next = [...soon, ...later].find(isOpen), first = sure.find(isOpen);
    const nLate = n(late), welcome = added === c.id ? `<div class="cl-welcome" role="status"><p><b>${esc(c.name)} is added.</b> ${nLate ? `${plural(nLate, "filing")} may already be late. Mark what is done.` : next ? `First to do: ${esc(next.name)}, due ${esc(N.fmtDate(next.due, "short"))}. Press ${F.verb(next)} once it is done.` : asks.length ? "Answer the questions below to see what has to be done." : "Nothing regular was found for this client."}</p><button class="linkish" data-act="add">Add another client</button></div>` : "";
    F.keepPlace(root(), () => {
      root().innerHTML = `<header class="hero cl-hero"><button class="linkish cl-back" data-act="back">All clients</button>
        <div class="cl-top"><div class="cl-who">${N.monogram(c, true)}<div><h1 tabindex="-1" data-home>${esc(c.name)}</h1><p>${esc([typeName(c.type), c.industry, c.owner].filter(Boolean).join(", "))}</p></div></div>${first ? leaf(first) : ""}</div>
        <div class="cl-under"><div class="cl-figs">${jump("clSoon", n(soon), "Due in 30 days")}${jump("clWork", onPage.size, "Open notices")}${jump("clUps", confirm.length, "Updates to confirm")}</div>
          <div class="head-tools">${btn("edit", "Edit")}${btn("digest", "Create digest")}<button class="btn btn-gold" data-act="event">Record an event</button></div></div></header>
      <div class="scroll" data-keep="client">${welcome}<div class="two"><div>
        ${jobs.length ? `<div id="clWork">${notices(jobs, c)}</div>` : ""}
        ${late.length ? sec("Overdue", note(late, nLate > 1 ? `<button class="linkish" data-act="late-file">Mark several done</button>` : ""), rows(late), true) : ""}
        ${asks.length && !late.length && !soon.length ? askSec : ""}
        <div id="clSoon">${sec("Due in the next 30 days", asks.length && (late.length || soon.length) ? `<button class="linkish" data-act="to-asks">${plural(asks.length, "question")} below may add more</button>` : soon.length ? note(soon) : "", rows(soon) || `<p class="note">${asks.length ? `${late.length ? "Nothing else is" : "Nothing"} confirmed yet for the next 30 days: answer the questions ${late.length ? "below" : "above"}.` : `${late.length || onPage.size ? "Nothing else is due" : "Nothing is due"} in the next 30 days.`}</p>`)}</div>
        ${asks.length && (late.length || soon.length) ? askSec : ""}
        ${later.length ? sec("Later", note(later), rows(shownLater) + (later.length > shownLater.length ? `<button class="linkish cl-more" data-act="more">Show all ${later.length}</button>` : "")) : ""}
        ${ups.length ? `<div id="clUps">${sec("Updates that may affect them", confirm.length ? `${confirm.length} to confirm` : "All confirmed", shownUps.map(updateRow).join("")
          + (ups.length > shownUps.length ? `<button class="linkish cl-more" data-act="more-ups">Show all ${ups.length}</button>` : confirm.length > 2 ? `<button class="linkish cl-more" data-act="none-affect">None of the ${confirm.length} to confirm affect them</button>` : ""))}</div>` : ""}
        ${page.hiddenEarlier || earlier ? `<p class="note">${earlier ? "Filings that fell due before the client was added, or more than six months ago, are shown too." : `${plural(page.hiddenEarlier, "open filing")} not shown: ${page.hiddenEarlier === 1 ? "it" : "they"} fell due before the client was added, or more than six months ago.`} <button class="linkish" data-act="earlier">${earlier ? "Hide them" : "Show them"}</button></p>` : ""}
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
    const dl = [["Owner", c.owner], [c.type === "llp" ? "LLPIN" : "CIN", c.cin], ["Incorporated", c.incorporated && N.fmtDate(c.incorporated)], ["Watch terms", (c.watch || []).join(", ")],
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
    return sec("Recorded events", "", `<ul class="cl-events">${page.events.map((e) => `<li data-f="e-${e.id}" data-id="${e.id}"><b>${esc(e.name)}</b><span>${esc([e.dateIs ? `${e.dateIs[0].toUpperCase()}${e.dateIs.slice(1)} ${N.fmtDate(e.date)}` : N.fmtDate(e.date), e.extra?.ref].filter(Boolean).join(", "))}</span><span class="cl-acts"><button class="linkish" data-act="event-edit" aria-label="Change ${esc(e.name)}">Change</button><button class="linkish" data-act="event-del" aria-label="Remove ${esc(e.name)}">Remove</button></span></li>`).join("")}</ul>`);
  }

  /* ---------------- add and edit ---------------- */
  let editing = null, saving = false, folded = true;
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
    const c = editing, extra = c.industry || c.owner || c.cin || c.incorporated || c.notes || c.pan || c.address || (c.gstin || []).length || (c.watch || []).length;
    root().innerHTML = `<button class="linkish cl-back" data-act="cancel">${id == null ? "All clients" : esc(c.name)}</button>${head(id == null ? "Add a client" : "Edit client", "")}
    <div class="scroll"><form class="cl-form" id="clForm" novalidate>
      <label class="field"><span>Name</span><input id="cfName" value="${esc(c.name || "")}" autocomplete="off" maxlength="200"></label>
      <fieldset class="field"><legend>Type</legend><div class="chips" id="cfType">${options.v.types.map((t) => `<label class="chip-r"><input type="radio" name="cfType" value="${esc(t.key)}" ${c.type === t.key ? "checked" : ""}><span>${esc(t.label)}</span></label>`).join("")}</div></fieldset>
      <div id="cfFacts"></div>
      <details class="cl-extra" ${extra ? "open" : ""}><summary>More details <em>optional</em></summary>
        <div class="row2"><label class="field"><span>Industry</span><input id="cfIndustry" value="${esc(c.industry || "")}" placeholder="e.g. Auto parts manufacturing" autocomplete="off"></label>
        <label class="field"><span>Owner <em>who looks after them</em></span><input id="cfOwner" list="ownerList" value="${esc(c.owner || "")}" autocomplete="off"></label></div>
        <div class="row2"><label class="field"><span>CIN or LLPIN</span><input id="cfCin" value="${esc(c.cin || "")}" autocomplete="off"></label>
        <label class="field"><span>Date of incorporation</span><input id="cfInc" type="date" value="${esc(c.incorporated || "")}"></label></div>
        <div class="row2"><label class="field"><span>GSTIN <em>separate several with commas</em></span><input id="cfGstin" value="${esc((c.gstin || []).join(", "))}" autocomplete="off" spellcheck="false"></label>
        <label class="field"><span>PAN <em>filled from the GSTIN if blank</em></span><input id="cfPan" value="${esc(c.pan || "")}" maxlength="10" autocomplete="off" spellcheck="false"></label></div>
        <label class="field"><span>Address <em>printed at the top of their letters</em></span><textarea id="cfAddress" rows="2" maxlength="400">${esc(c.address || "")}</textarea></label>
        <label class="field"><span>Words to watch for in updates <em>separate with commas</em></span><input id="cfWatch" value="${esc((c.watch || []).join(", "))}" placeholder="e.g. related party, export, RoDTEP" autocomplete="off"></label>
        <label class="field"><span>Notes</span><textarea id="cfNotes" rows="2">${esc(c.notes || "")}</textarea></label></details>
      <div class="form-actions cl-save"><p class="form-error" id="cfError" role="alert" hidden></p><button class="btn" id="cfSave">${id == null ? "Add client" : "Save"}</button><button type="button" class="btn btn-quiet" data-act="cancel">Cancel</button>${id == null ? "" : `<button type="button" class="linkish cl-delete" data-act="delete">Delete this client</button>`}</div>
    </form></div>`;
    paintFacts();
    $("#cfName").focus();
  }
  const answers = () => Object.fromEntries($$("#cfFacts input:checked").map((i) => [i.name.slice(2), i.value]));
  function paintFacts() {
    const type = $("#cfType input:checked")?.value, now = { ...editing.facts, gst_scheme: editing.gst_scheme, ...answers() };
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
    const name = $("#cfName").value.trim(), type = $("#cfType input:checked")?.value, inc = $("#cfInc");
    fixYear(inc);
    say("");
    if (oddDate(inc)) $(".cl-extra").open = true;
    if (!N.invalid($("#clForm"), [!name && [$("#cfName"), "Enter the client's name."], !type && [$("#cfType"), "Pick the type of client."], oddDate(inc) && [inc, "Check the date of incorporation."]].filter(Boolean))) {
      if (name) (type ? inc : $("#cfType input")).focus();
      return;
    }
    if (saving) return;
    saving = true; $("#cfSave").disabled = true;
    const { gst_scheme = "", ...facts } = answers(), isNew = editing.id == null;
    try {
      const { client, undo } = await N.call("save_client", { ...editing, name, type, facts, gst_scheme: facts.gst === "yes" ? gst_scheme : "", industry: $("#cfIndustry").value.trim(), owner: $("#cfOwner").value.trim(),
        cin: $("#cfCin").value.trim(), incorporated: inc.value, watch: splitWatch($("#cfWatch").value), notes: $("#cfNotes").value.trim(),
        gstin: splitWatch($("#cfGstin").value.toUpperCase()), pan: $("#cfPan").value.trim().toUpperCase(), address: $("#cfAddress").value.trim() });
      N.changed();
      const here = await show({ id: client.id });
      if (isNew && here) { added = client.id; paintClient(); }
      N.toast(isNew ? `${client.name} added.` : "Client saved.", { undo });
      home(here);
    } catch (e) { say(`Not saved. ${e.message.replace(/[^.!?]$/, "$&.")} Nothing you typed was lost.`); $("#cfSave") && ($("#cfSave").disabled = false); }
    saving = false;
  }
  const splitWatch = (t) => t.split(/[,;\n]+/).map((x) => x.trim()).filter(Boolean);

  /* ---------------- import ---------------- */
  function paintImport(message = "") {
    turn++; clearTimeout(slow); mode = "import"; F.close({ focus: false });
    const rows = importing?.rows, n = importing?.picked.size;
    root().innerHTML = `<button class="linkish cl-back" data-act="back">All clients</button>${head("Import clients", rows ? "Nothing is added until you press the button." : "From an Excel or CSV file, one client on each row.", rows ? btn("pick", "Choose another file") : "")}
    <div class="scroll" data-keep="import">${!rows ? `<ol class="cl-steps"><li><b>Get the template</b><p>It opens in Excel, with a column for each detail. The name and type are enough to start.</p>${btn("template", "Open the template")}</li>
      <li><b>Fill it in and save it</b><p>Your own list works too, if its first row has the column names.</p></li><li><b>Choose the file</b><p>You see every client before anything is added.</p>${btn("pick", "Choose file", false)}</li></ol>`
      : !rows.length ? `<p class="note">No clients were found in this file. The first row needs column names, such as Name and Type.</p>`
      : `<table class="cl-table is-import"><thead><tr><th><input type="checkbox" id="impAll" aria-label="Select all" ${n === rows.filter(canAdd).length ? "checked" : ""}></th><th>Client</th><th>Type</th><th>Check</th></tr></thead><tbody>${rows.map((r, i) =>
        `<tr class="${canAdd(r) ? "" : "is-off"}"><td><input type="checkbox" data-imp="${i}" ${importing.picked.has(i) ? "checked" : ""} ${canAdd(r) ? "" : "disabled"} aria-label="Add ${esc(r.data.name || `row ${i + 1}`)}"></td><td>${esc(r.data.name || "No name")}</td><td>${esc(typeName(r.data.type))}</td>
        <td>${[r.repeats ? `Listed twice in this file: also in row ${r.repeats}` : r.duplicate ? "Already in your clients" : "", ...(r.problems || [])].filter(Boolean).map((t) => `<span class="imp-p">${esc(t)}</span>`).join("") || "Ready"}</td></tr>`).join("")}</tbody></table>`}</div>
    ${rows?.length ? `<div class="cl-foot"><span class="form-error" id="impSay" role="alert">${esc(message)}</span><button class="btn" data-act="import-go" ${n ? "" : "disabled"}>Add ${n ? plural(n, "client") : "clients"}</button></div>` : message ? `<p class="form-error" role="alert">${esc(message)}</p>` : ""}`;
  }
  const canAdd = (r) => r.canAdd !== false && !!r.data.name;
  async function pickFile() {
    try {
      const res = await N.call("import_clients_pick");
      if (res.cancelled || !res.rows) return;
      importing = { token: res.token, rows: res.rows, picked: new Set(res.rows.map((r, i) => (canAdd(r) && !r.duplicate ? i : -1)).filter((i) => i >= 0)) };
      paintImport();
      $("[data-act=import-go]")?.focus();
    } catch (e) { paintImport(`The file couldn't be read. ${e.message}`); }
  }
  async function importGo(b) {
    b.disabled = true;
    try {
      const res = await N.call("import_clients", importing.token, [...importing.picked].sort((a, z) => a - z));
      importing = null;
      N.toast(`${plural(res.added, "client")} added.`, { undo: res.undo });
      N.changed();
      show({});
    } catch (e) { paintImport(`Nothing was added. ${e.message}`); }
  }

  /* ---------------- clicks ---------------- */
  async function remove() {
    const c = editing, dlg = $("#delDlg"), err = $("#delError"), go = $("#delGo");
    let r;
    try { r = await N.call("client_record", c.id); } catch (e) { return fail("The client's record couldn't be read.", e); }
    const parts = [r.filed && plural(r.filed, "filing marked done or filed", "filings marked done or filed"), r.events && plural(r.events, "recorded event"), r.jobs && plural(r.jobs, "notice"), r.dates && plural(r.dates, "date you added", "dates you added")].filter(Boolean);
    $("#delHead").textContent = `Delete ${c.name}?`;
    $("#delText").textContent = `This also deletes ${parts.length ? `${parts.join(", ").replace(/, ([^,]*)$/, " and $1")}, with their dates, numbers and notes` : "their answers and notes"}. You can undo it from the message that follows.${r.jobs ? " Their papers stay in the Papers folder." : ""}`;
    err.hidden = true; go.disabled = false;
    $("#delNo").onclick = () => dlg.close();
    go.onclick = async () => {
      go.disabled = true;
      try {
        const { undo } = await N.call("delete_client", c.id);
        dlg.close();
        N.toast(`${c.name} deleted, with their filing record.`, { undo, ms: 20000 });
        N.changed();
        show({}).then(home);
      } catch (e) { err.textContent = `Not deleted. ${e.message}`; err.hidden = false; go.disabled = false; }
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
    if (!b) { if (tr) { show({ id: idNum(tr.dataset.id) }); } return; }
    const act = b.dataset.act, fid = b.closest("[data-f]")?.dataset.f, f = page && F.find(page.filings, fid);
    if (act === "tick" || act === "agm") return;
    if (act === "client") show({ id: idNum(tr.dataset.id) }).then(home);
    else if (act === "add") form(null);
    else if (act === "import") { importing = null; paintImport(); home(); }
    else if (act === "template") { try { await N.call("client_template"); } catch (x) { paintImport(`The template couldn't be opened. ${x.message}`); } }
    else if (act === "pick") pickFile();
    else if (act === "import-go") importGo(b);
    else if (act === "event") Events.open({ clientId: mode === "client" ? page.client.id : null });
    else if (act === "back") { F.close({ focus: false }); show({}).then(home); }
    else if (act === "cancel") show(editing?.id == null ? {} : { id: editing.id }).then(home);
    else if (act === "retry") show(opts);
    else if (act === "edit") form(page.client.id);
    else if (act === "delete") remove();
    else if (act === "digest") N.go("digest", { clientId: page.client.id });
    else if (act === "more") { moreDue = true; paintClient(); }
    else if (act === "done") { showDone = true; paintClient(); }
    else if (act === "ids") { showIds = !showIds; paintClient(); }
    else if (act === "sort") { const k = b.dataset.v; sort = sort?.[0] !== k ? [k, 1] : sort[1] > 0 ? [k, -1] : null; paintList(); }
    else if (act === "only") { only = b.dataset.v; paintList(); }
    else if (act === "all") { q = ""; owner = null; only = ""; paintList(); ($("#clQ") || $("[data-home]", root())).focus(); }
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
    else if (act === "fact") answer(b);
    else if (act === "event-edit" || act === "event-del") {
      const ev = page.events.find((x) => String(x.id) === b.closest("li").dataset.id);
      if (act === "event-edit") Events.open({ clientId: page.client.id, edit: ev });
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
  async function answer(b) {
    const row = b.closest(".ask"), id = page.client.id, bs = $$("button", b.parentElement), v = b.dataset.v, all = $$("#clAsks .ask", root()), at = all.indexOf(row);
    bs.forEach((x) => (x.disabled = true));
    try { await F.setFact(id, b.dataset.k, v, false); }
    catch (x) { bs.forEach((y) => (y.disabled = false)); return fail("Not saved.", x); }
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
  el.addEventListener("input", (e) => { if (e.target.id === "clQ") { q = e.target.value; paintList(); } });
  el.addEventListener("change", (e) => {
    const t = e.target;
    if (t.id === "clOwner") { owner = t.value === "*" ? null : t.value; paintList(); }
    else if (t.name === "cfType" || t.name === "f_gst" || options.v.facts.some((f) => t.name === `f_${f.needs}`)) paintFacts();
    else if (t.id === "impAll") { importing.picked = new Set(t.checked ? importing.rows.map((r, i) => (canAdd(r) ? i : -1)).filter((i) => i >= 0) : []); paintImport(); $("#impAll").focus(); }
    else if (t.dataset.imp) { const i = Number(t.dataset.imp); t.checked ? importing.picked.add(i) : importing.picked.delete(i); F.keepPlace(el, () => paintImport()); $(`[data-imp="${i}"]`).focus({ preventScroll: true }); }
  });
  el.addEventListener("focusout", (e) => { if (e.target.dataset?.act === "agm" && page) saveAgm(e.target); });
  el.addEventListener("submit", (e) => { e.preventDefault(); if (e.target.id === "clForm") save(); });
  N.on("changed", () => { if (N.view === "clients" && (mode === "client" || mode === "list")) loading = load(); });
  return { show };
})();

/* ================ record an event ================ */
window.Events = (() => {
  let dlg, all = [], clients = [], st = null, no = 0, preview = null, already = false, info = {};  // info: {agmYear, agmYears, follows}
  const allowed = (ev, type) => !ev.applies || ((!ev.applies.types || ev.applies.types.includes(type)) && !(ev.applies.not_types || []).includes(type));
  const isAgm = () => /^agm_held/.test(st.eventId || "");
  /** The list has some events twice, for listed companies and for others. Once the client is known, saying which is noise. */
  const nameFor = (e, c) => (c?.type === "listed" ? e.name.replace(/ \(listed company\)$/, "") : e.name);
  const ev = () => all.find((e) => e.id === st.eventId);
  const client = () => clients.find((c) => String(c.id) === String(st.clientId));

  /** edit: a recorded event {id, eventId, date, extra} to change. */
  async function open({ clientId = null, eventId = null, edit = null } = {}) {
    if (!dlg) {
      dlg = document.createElement("dialog");
      dlg.className = "sheet ev-sheet"; dlg.setAttribute("aria-labelledby", "evHead");
      document.body.append(dlg);
      dlg.addEventListener("click", onClick);
      dlg.addEventListener("input", onInput);
      dlg.addEventListener("submit", (e) => { e.preventDefault(); add(); });
    }
    try { [{ events: all }, { clients }] = await Promise.all([N.call("events"), N.call("client_names")]); }
    catch (e) { N.toast(`Events couldn't be read. ${e.message}`, { bad: true }); return; }
    if (!clients.length) { N.toast("Add a client first. Then record what happened to them."); N.go("clients", { add: true }); return; }
    st = { clientId: clientId ?? (clients.length === 1 ? clients[0].id : null), fixed: clientId != null, eventId: edit?.eventId || eventId, date: edit?.date || "", extra: { ...edit?.extra }, edit };
    preview = null; info = {};
    st.eventId ? paintForm() : paintPick();
    if (!dlg.open) dlg.showModal();
    (st.eventId ? $("#evDate", dlg) : $("#evQ", dlg)).focus();
    if (st.eventId) look();
  }
  function paintPick() {
    const c = st.fixed ? client() : null;
    dlg.innerHTML = `<h2 id="evHead">Record an event</h2><p>${c ? `At ${esc(c.name)}. ` : ""}Pick what happened to see the forms it needs.</p>
      <input id="evQ" type="search" placeholder="Find: ${S.boot.settings.practice === "cs" ? "director, shares, charge, auditor" : "GST notice, TDS, provident fund, auditor"}" aria-label="Find an event" autocomplete="off"><div class="ev-list" id="evList"></div>
      <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-ev="close">Cancel</button></div>`;
    paintEvents();
  }
  function paintEvents() {
    const words = $("#evQ").value.toLowerCase().split(/\s+/).filter(Boolean), c = st.fixed ? client() : null;
    const starts = (text, w) => { for (let i = text.indexOf(w); i >= 0; i = text.indexOf(w, i + 1)) if (!i || !/[\p{L}\p{N}]/u.test(text[i - 1])) return true; return false; };  // "ESI" is not in "resigned"
    const formsOf = (e) => e.forms.filter((f) => !c || allowed(f, c.type));
    const fits = (e) => { const text = `${e.name} ${e.keywords || ""} ${e.who || ""} ${formsOf(e).map((f) => `${f.form} ${f.name}`).join(" ")}`.toLowerCase(), flat = text.replace(/-/g, ""); return words.every((w) => starts(text, w) || starts(flat, w.replace(/-/g, "") || w)); };
    const shown = all.filter((e) => (!c || allowed(e, c.type)) && fits(e));
    const rank = (e) => { const n = nameFor(e, c).toLowerCase(); return !words.length || `${n} `.startsWith(`${words[0]} `) && words.every((w) => starts(n, w)) ? 0 : words.every((w) => starts(n, w)) ? 1 : words.every((w) => starts(`${n} ${(e.keywords || "").toLowerCase()}`, w)) ? 2 : 3; };  // the name before the forms
    shown.sort((a, b) => rank(a) - rank(b));
    const audit = /\btax audit|\b44ab\b/.test(words.join(" ")) ? `<p class="note">Did turnover cross the tax audit limit? That is an answer about the client, not an event: open the client, press Edit and set “Needs a tax audit” to Yes. The audit report and the later return date then show up.</p>` : "";
    $("#evList").innerHTML = audit + shown.map((e) => `<button type="button" data-ev="pick" data-id="${esc(e.id)}"><b>${esc(nameFor(e, c))}</b><span>${esc([...new Set(formsOf(e).map((f) => f.form))].join(", "))}</span></button>`).join("")
      || (audit ? "" : `<p class="note">${c && !words.length ? "No event forms apply to this type of client." : "No event matches. Try another word, or a form number."}</p>`);
  }
  function paintForm() {
    const e = ev(), c = client();
    const pick = clients.filter((x) => allowed(e, x.type) || x === c);
    dlg.innerHTML = `<form novalidate>${st.edit ? "" : `<button type="button" class="linkish" data-ev="back">Other events</button>`}<h2 id="evHead">${esc(nameFor(e, c))}</h2>${e.who ? `<p>${esc(e.who)}</p>` : ""}
      ${!pick.length ? `<p class="form-error">None of your clients is a type this applies to.</p>` : `<div class="row2"><label class="field"><span>Client</span><select id="evClient" ${st.fixed || st.edit ? "disabled" : ""}>${c ? "" : `<option value="">Pick a client</option>`}${pick.map((x) => `<option value="${esc(x.id)}" ${x === c ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      <label class="field"><span>${esc(e.ask || "Date it happened")}</span><input type="date" id="evDate" value="${esc(st.date)}">${/reply/i.test(e.ask || "") ? "" : `<span class="ev-days"><button type="button" class="linkish" data-ev="day" data-n="0">Today</button><button type="button" class="linkish" data-ev="day" data-n="-1">Yesterday</button></span>`}</label></div>`}
      ${(e.extra || []).map((x) => `<fieldset class="cf-q"><legend><b>${esc(x.label)}</b></legend><div class="seg-r">${[["yes", "Yes", true], ["no", "No", false], ["", "Not sure"]].map(([v, l, is]) => `<label><input type="radio" name="x_${esc(x.key)}" value="${v}" ${st.extra[x.key] === is ? "checked" : ""}><span>${l}</span></label>`).join("")}</div></fieldset>`).join("")}
      ${e.ref ? `<label class="field ev-ref"><span>Its reference number <em>optional, it tells two notices apart</em></span><input id="evRef" value="${esc(st.extra.ref || "")}" maxlength="80" autocomplete="off" spellcheck="false"></label>` : ""}
      <div id="evYear"></div><div id="evPreview" aria-live="polite"></div><p class="form-error" id="evError" role="alert" hidden></p>
      <div class="sheet-actions"><button type="button" class="btn btn-quiet" data-ev="close">Cancel</button><button class="btn" id="evGo" disabled></button></div></form>`;
    paintPreview();
  }
  const missing = () => (!st.clientId ? "client" : !st.date ? "date" : "");
  function paintPreview(error = "") {
    const box = $("#evPreview"), go = $("#evGo"), need = missing();
    if (!box) return;
    const same = (f) => (st.edit?.filings || []).find((x) => x.state !== "open" && x.key.split("|")[1] === f.key.split("|")[1]);  // filed before: a new date leaves it alone
    const todo = (preview || []).filter((f) => !same(f)), n = todo.length, tasks = todo.filter((f) => f.task).length, follows = (preview && info.follows) || [];
    const what = (k) => (tasks === n ? plural(k, "thing to do", "things to do") : tasks ? plural(k, "form or task", "forms and tasks") : plural(k, "form to file", "forms to file"));
    const extras = new Set((ev().extra || []).map((x) => x.key));
    const cond = (f) => [(f.maybe || []).some((k) => extras.has(k)) && "Depends on the answer above.", ...(f.maybe || []).filter((k) => !extras.has(k)).map((k) => `Depends on the client: ${F.question(k)?.text || "answer it on the client's page."}`)].filter(Boolean).join(" ");
    const years = info.agmYears || [], yearBox = $("#evYear"), yearKey = need || years.length < 2 ? "" : `${st.clientId}|${years.join()}|${info.agmYear}`;
    if (yearBox.dataset.for !== yearKey) {
      yearBox.dataset.for = yearKey;
      yearBox.innerHTML = yearKey ? `<fieldset class="cf-q"><legend><b>Which year's AGM was this?</b><small>The accounts it adopted. An AGM held late can still be for the year before.</small></legend><div class="seg-r">${years.map((y) => `<label><input type="radio" name="agm_fy" value="${esc(y)}" ${y === info.agmYear ? "checked" : ""}><span>FY ${esc(y)}</span></label>`).join("")}</div></fieldset>` : "";
    }
    box.innerHTML = need ? `<p class="hint">${{ client: "Pick the client", date: "Enter the date" }[need]} to see the forms and their due dates.</p>`
      : error ? `<p class="form-error">${esc(error)}</p>` : !preview ? "" : preview.length || follows.length ? `${preview.length ? `<h3>${n ? what(n) : "Everything is filed already"}</h3>` : ""}<ul class="ev-forms">${preview.map((f) => { const d = F.days(f), was = same(f);
        if (was) return `<li><b>${esc(N.fmtDate(was.due, "short"))}</b><span>${esc(f.name)}<small>${was.state === "na" ? "Marked not applicable" : was.task ? "Already done" : "Already filed"}. It stays as it is.</small></span></li>`;
        return `<li><b class="${d < 0 ? "is-bad" : ""}">${esc(N.fmtDate(f.due, "short"))}<small>${esc(N.relDay(d))}</small></b><span>${esc(f.name)}<small>${N.unsaid(f, f.form).map((t) => `${esc(t)}. `).join("")}${f.confidence === "check" ? `<em>Confirm this date on the official site.</em>` : ""}${F.asks(f) ? ` <em>${esc(cond(f))}</em>` : ""}${f.ruleNote ? ` ${esc(f.ruleNote)}` : ""}</small></span></li>`; }).join("")}</ul>${follows.length ? `<h3 class="ev-then">Annual dates that follow from it</h3><ul class="ev-forms">${follows.map((f) => `<li><b>${esc(N.fmtDate(f.due, "short"))}</b><span>${esc(f.name)}<small>${esc([...N.unsaid(f, f.form), f.was && f.was !== f.due && `was ${N.fmtDate(f.was, "short")}`].filter(Boolean).join(", "))}</small></span></li>`).join("")}</ul>` : ""}`
      : `<p class="hint">With these answers there is nothing to file or do.</p>`;
    if (already && preview && !need) box.insertAdjacentHTML("afterbegin", `<p class="form-error">This event is already recorded for this client on this date.</p>`);
    go.disabled = !$("#evDate", dlg) || !need && (!preview || (!n && !follows.length && !st.edit));  // pressed too early, it says what is missing
    go.textContent = st.edit ? "Save changes" : n ? `Add ${tasks ? plural(n, "item") : plural(n, "filing")}` : "Add";
  }
  const F = window.Filings;
  /** The years an AGM on this day can be for, as filings.agm_years() has them. */
  const agmYears = (on) => { const y = Number(on.slice(0, 4)) - (on.slice(5, 7) < "04"); return [1, 2].map((n) => `${y - n}-${String(y - n + 1).slice(-2)}`); };
  async function look() {
    const me = ++no;
    preview = null;
    paintPreview();
    if (missing()) return;
    if (isAgm() && st.date > N.today) return paintPreview("This date is in the future. Add the AGM once it has been held, or check the year.");
    try { const r = await N.call("preview_event", client().id, st.eventId, st.date, st.extra, st.edit?.id ?? null); if (me === no) { preview = r.filings; info = r; already = r.already && !st.edit; paintPreview(); } }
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
    else if (b.dataset.ev === "back") { st.eventId = null; paintPick(); $("#evQ").focus(); }
    else { st.eventId = b.dataset.id; st.extra = {}; info = {}; if (client() && !st.fixed && !allowed(ev(), client().type)) st.clientId = null; paintForm(); (st.clientId ? $("#evDate") : $("#evClient") || $("[data-ev=close]", dlg)).focus(); look(); }
  }
  async function add() {
    const go = $("#evGo");
    if (go.disabled) return;
    if (!N.invalid(dlg, [!st.clientId && [$("#evClient"), "Pick the client."], !st.date && [$("#evDate"), "Enter the date."]].filter(Boolean))) return;
    go.disabled = true;
    try {
      const id = client().id, name = client().name, res = st.edit ? await N.call("edit_event", st.edit.id, st.date, st.extra) : await N.call("add_event", id, st.eventId, st.date, st.extra);
      dlg.close();
      const moved = (res.follows || []).length, then = moved ? ` ${plural(moved, "annual date")} worked out from it.` : "";
      N.toast(st.edit ? `Changed. Open filings are worked out again; filed ones stay as they are.${then}` : `${plural(res.filings.length, res.filings.some((f) => f.task) ? "item" : "filing")} added for ${name}.${then}`, { undo: res.undo });
      if (!st.edit) F.justAdded([...res.filings, ...(res.follows || [])]);
      N.changed();
      const notice = !st.edit && res.filings.find(F.isNotice);  // its panel opens, with "Set up the reply"
      if (notice && N.view !== "calendar") N.go("clients", { id, added: true, key: notice.key });
      else if (N.view !== "calendar" && !st.edit) N.go("clients", { id, added: true });
      else if (!st.edit && res.filings[0]) N.go("calendar", { clientId: id, key: res.filings[0].key, date: res.filings[0].due });
    } catch (e) { const p = $("#evError"); p.textContent = `Not saved. ${e.message}`; p.hidden = false; go.disabled = false; }
  }
  return { open };
})();
