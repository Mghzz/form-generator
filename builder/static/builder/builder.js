/* No-code form builder. Builds a schema and POSTs it to the JSON API. */
(function () {
  "use strict";

  const boot = JSON.parse(document.getElementById("bootstrap").textContent);
  const PRESETS = boot.presets || {};
  const URLS = window.BUILDER_URLS;

  const TEXT_TYPES = new Set(["short_text", "long_text"]);
  const CHOICE_TYPES = new Set(["single_choice", "multi_choice", "dropdown"]);

  let uidCounter = 1;
  let state = []; // array of question objects (with internal _uid)

  const $ = (sel, root) => (root || document).querySelector(sel);
  const el = (tag, attrs, html) => {
    const n = document.createElement(tag);
    if (attrs) for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (html != null) n.innerHTML = html;
    return n;
  };

  // ---- bootstrap existing form ------------------------------------------
  function init() {
    if (boot.form) {
      $("#formTitle").value = boot.form.title || "";
      $("#formDesc").value = boot.form.description || "";
      const qs = (boot.form.schema && boot.form.schema.questions) || [];
      qs.forEach((q) => state.push(Object.assign({ _uid: uidCounter++ }, q)));
    }
    render();
    $("#addBtn").addEventListener("click", onAdd);
    $("#saveBtn").addEventListener("click", () => save(false));
    $("#previewBtn").addEventListener("click", () => save(true));
  }

  function onAdd() {
    syncFromDom();
    const type = $("#newType").value;
    const q = newQuestion(type);
    state.push(q);
    render();
    // focus the new question's label
    const card = document.querySelector(`[data-uid="${q._uid}"] .q-label`);
    if (card) card.focus();
  }

  function newQuestion(type) {
    const q = {
      _uid: uidCounter++,
      id: "q" + Date.now().toString(36) + Math.floor(Math.random() * 1000),
      type: type,
      label: "",
      help: "",
      required: false,
      pattern: "",
      pattern_label: "",
      min_length: null,
      max_length: null,
      min: null,
      max: null,
      options: [],
    };
    if (CHOICE_TYPES.has(type)) q.options = ["Option 1", "Option 2"];
    return q;
  }

  // ---- render -----------------------------------------------------------
  function render() {
    const wrap = $("#questions");
    wrap.innerHTML = "";
    if (state.length === 0) {
      wrap.appendChild(
        el("div", { class: "empty" },
          "No questions yet. Pick a type below and click <strong>Add</strong>.")
      );
    }
    state.forEach((q, i) => wrap.appendChild(renderCard(q, i)));
    const n = state.length;
    $("#qcount").textContent = n + " question" + (n === 1 ? "" : "s");
    $("#previewBtn").disabled = n === 0;
  }

  function renderCard(q, index) {
    const typeLabel = $("#newType").querySelector(`option[value="${q.type}"]`).textContent;
    const card = el("div", { class: "q-card", "data-uid": q._uid });

    const head = el("div", { class: "q-head" });
    head.appendChild(el("span", { class: "q-num" }, `Q${index + 1} · ${typeLabel}`));
    const tools = el("div", { class: "q-tools" });
    const up = el("button", { class: "icon-btn", title: "Move up", type: "button" }, "▲");
    const down = el("button", { class: "icon-btn", title: "Move down", type: "button" }, "▼");
    const dup = el("button", { class: "icon-btn", title: "Duplicate", type: "button" }, "⧉");
    const del = el("button", { class: "icon-btn", title: "Delete", type: "button" }, "🗑");
    if (index === 0) up.disabled = true;
    if (index === state.length - 1) down.disabled = true;
    up.onclick = () => move(q._uid, -1);
    down.onclick = () => move(q._uid, 1);
    dup.onclick = () => duplicate(q._uid);
    del.onclick = () => remove(q._uid);
    tools.append(up, down, dup, del);
    head.appendChild(tools);
    card.appendChild(head);

    // label
    card.appendChild(el("label", { class: "field-label" }, "Question label"));
    const label = el("input", { class: "input q-label", placeholder: "What do you want to ask?" });
    label.value = q.label || "";
    card.appendChild(label);

    // help + required
    const grid = el("div", { class: "row2", style: "margin-top:10px" });
    const helpWrap = el("div");
    helpWrap.appendChild(el("label", { class: "field-label" }, "Help text (optional)"));
    const help = el("input", { class: "input q-help", placeholder: "Shown under the question" });
    help.value = q.help || "";
    helpWrap.appendChild(help);
    grid.appendChild(helpWrap);

    const reqWrap = el("div", { style: "display:flex;align-items:flex-end" });
    const reqLine = el("label", { class: "checkbox-line", style: "margin-bottom:9px" });
    const req = el("input", { type: "checkbox", class: "q-required" });
    if (q.required) req.checked = true;
    reqLine.appendChild(req);
    reqLine.appendChild(document.createTextNode(" Required"));
    reqWrap.appendChild(reqLine);
    grid.appendChild(reqWrap);
    card.appendChild(grid);

    // type-specific
    if (TEXT_TYPES.has(q.type)) card.appendChild(renderTextOpts(q));
    if (q.type === "number") card.appendChild(renderNumberOpts(q));
    if (CHOICE_TYPES.has(q.type)) card.appendChild(renderOptions(q));
    if (q.type === "date")
      card.appendChild(el("div", { class: "hint" }, "Validated as a date in YYYY-MM-DD format."));

    return card;
  }

  function renderTextOpts(q) {
    const box = el("div", { style: "margin-top:12px" });
    box.appendChild(el("label", { class: "field-label" }, "Pattern / format check"));
    const sel = el("select", { class: "select q-preset" });
    sel.appendChild(el("option", { value: "" }, "No pattern"));
    for (const key in PRESETS)
      sel.appendChild(el("option", { value: key }, PRESETS[key].label));
    sel.appendChild(el("option", { value: "custom" }, "Custom regex…"));

    // determine current selection
    let current = "";
    for (const key in PRESETS) if (PRESETS[key].pattern === q.pattern) current = key;
    if (q.pattern && current === "") current = "custom";
    sel.value = current;
    box.appendChild(sel);

    const customWrap = el("div", { class: "row2 q-custom", style: "margin-top:10px" });
    const patWrap = el("div");
    patWrap.appendChild(el("label", { class: "field-label" }, "Regex pattern"));
    const pat = el("input", { class: "input q-pattern", placeholder: "e.g. ^[A-Z]{3}\\d+$" });
    pat.value = q.pattern || "";
    patWrap.appendChild(pat);
    const labWrap = el("div");
    labWrap.appendChild(el("label", { class: "field-label" }, "Describe the format (for errors)"));
    const lab = el("input", { class: "input q-patternlabel", placeholder: "e.g. 3 letters then digits" });
    lab.value = q.pattern_label || "";
    labWrap.appendChild(lab);
    customWrap.append(patWrap, labWrap);
    box.appendChild(customWrap);
    customWrap.style.display = current === "custom" ? "" : "none";

    sel.onchange = () => {
      customWrap.style.display = sel.value === "custom" ? "" : "none";
      if (sel.value === "custom") { pat.focus(); }
    };

    const lenRow = el("div", { class: "row2", style: "margin-top:10px" });
    const minW = el("div");
    minW.appendChild(el("label", { class: "field-label" }, "Min length"));
    const minI = el("input", { class: "input q-minlen", type: "number", min: "0", placeholder: "—" });
    if (q.min_length != null) minI.value = q.min_length;
    minW.appendChild(minI);
    const maxW = el("div");
    maxW.appendChild(el("label", { class: "field-label" }, "Max length"));
    const maxI = el("input", { class: "input q-maxlen", type: "number", min: "0", placeholder: "—" });
    if (q.max_length != null) maxI.value = q.max_length;
    maxW.appendChild(maxI);
    lenRow.append(minW, maxW);
    box.appendChild(lenRow);
    return box;
  }

  function renderNumberOpts(q) {
    const row = el("div", { class: "row2", style: "margin-top:12px" });
    const minW = el("div");
    minW.appendChild(el("label", { class: "field-label" }, "Minimum value"));
    const minI = el("input", { class: "input q-min", type: "number", placeholder: "—" });
    if (q.min != null) minI.value = q.min;
    minW.appendChild(minI);
    const maxW = el("div");
    maxW.appendChild(el("label", { class: "field-label" }, "Maximum value"));
    const maxI = el("input", { class: "input q-max", type: "number", placeholder: "—" });
    if (q.max != null) maxI.value = q.max;
    maxW.appendChild(maxI);
    row.append(minW, maxW);
    return row;
  }

  function renderOptions(q) {
    const box = el("div", { class: "opts-wrap" });
    box.appendChild(el("label", { class: "field-label" }, "Options"));
    const list = el("div", { class: "q-options" });
    (q.options || []).forEach((opt) => list.appendChild(optionRow(opt)));
    box.appendChild(list);
    const add = el("button", { class: "btn btn-sm", type: "button", style: "margin-top:6px" }, "+ Add option");
    add.onclick = () => {
      list.appendChild(optionRow(""));
      const inputs = list.querySelectorAll(".opt-input");
      inputs[inputs.length - 1].focus();
    };
    box.appendChild(add);
    return box;
  }

  function optionRow(value) {
    const row = el("div", { class: "opt-row" });
    const inp = el("input", { class: "input opt-input", placeholder: "Option text" });
    inp.value = value || "";
    const rm = el("button", { class: "icon-btn", title: "Remove", type: "button" }, "✕");
    rm.onclick = () => row.remove();
    row.append(inp, rm);
    return row;
  }

  // ---- structural ops ---------------------------------------------------
  function findIndex(uid) {
    return state.findIndex((q) => q._uid === uid);
  }
  function move(uid, dir) {
    syncFromDom();
    const i = findIndex(uid);
    const j = i + dir;
    if (j < 0 || j >= state.length) return;
    [state[i], state[j]] = [state[j], state[i]];
    render();
  }
  function remove(uid) {
    syncFromDom();
    state = state.filter((q) => q._uid !== uid);
    render();
  }
  function duplicate(uid) {
    syncFromDom();
    const i = findIndex(uid);
    const copy = JSON.parse(JSON.stringify(state[i]));
    copy._uid = uidCounter++;
    copy.id = "q" + Date.now().toString(36) + Math.floor(Math.random() * 1000);
    state.splice(i + 1, 0, copy);
    render();
  }

  // ---- read DOM into state ---------------------------------------------
  function syncFromDom() {
    document.querySelectorAll(".q-card").forEach((card) => {
      const uid = parseInt(card.getAttribute("data-uid"), 10);
      const q = state[findIndex(uid)];
      if (!q) return;
      q.label = val(card, ".q-label");
      q.help = val(card, ".q-help");
      q.required = !!$(".q-required", card).checked;
      if (TEXT_TYPES.has(q.type)) {
        const preset = val(card, ".q-preset");
        if (preset && preset !== "custom" && PRESETS[preset]) {
          q.pattern = PRESETS[preset].pattern;
          q.pattern_label = PRESETS[preset].label;
        } else if (preset === "custom") {
          q.pattern = val(card, ".q-pattern");
          q.pattern_label = val(card, ".q-patternlabel");
        } else {
          q.pattern = "";
          q.pattern_label = "";
        }
        q.min_length = numOrNull(val(card, ".q-minlen"));
        q.max_length = numOrNull(val(card, ".q-maxlen"));
      }
      if (q.type === "number") {
        q.min = numOrNull(val(card, ".q-min"));
        q.max = numOrNull(val(card, ".q-max"));
      }
      if (CHOICE_TYPES.has(q.type)) {
        q.options = Array.from(card.querySelectorAll(".opt-input"))
          .map((i) => i.value.trim())
          .filter((v) => v.length > 0);
      }
    });
  }

  const val = (root, sel) => { const n = $(sel, root); return n ? n.value.trim() : ""; };
  const numOrNull = (v) => (v === "" || v == null ? null : Number(v));

  // ---- serialize + validate locally ------------------------------------
  function buildSchema() {
    syncFromDom();
    const errs = [];
    const questions = state.map((q, i) => {
      const out = {
        id: q.id,
        type: q.type,
        label: q.label,
        help: q.help,
        required: q.required,
        pattern: q.pattern,
        pattern_label: q.pattern_label,
        min_length: q.min_length,
        max_length: q.max_length,
        min: q.min,
        max: q.max,
        options: q.options,
      };
      if (!out.label) errs.push(`Question ${i + 1} needs a label.`);
      if (CHOICE_TYPES.has(q.type) && (!q.options || q.options.length === 0))
        errs.push(`Question ${i + 1} ("${q.label || "untitled"}") needs at least one option.`);
      return out;
    });
    if (state.length === 0) errs.push("Add at least one question.");
    return { errs, payload: {
      title: $("#formTitle").value.trim() || "Untitled form",
      description: $("#formDesc").value.trim(),
      schema: { questions },
    }};
  }

  // ---- save -------------------------------------------------------------
  let saving = false;
  function save(thenPdf) {
    if (saving) return;
    const { errs, payload } = buildSchema();
    if (errs.length) { toast(errs[0], true); return; }
    saving = true;
    const url = URLS.update || URLS.create;
    const method = URLS.update ? "PUT" : "POST";
    fetch(url, {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then((r) => r.json().then((d) => ({ ok: r.ok, d })))
      .then(({ ok, d }) => {
        saving = false;
        if (!ok) { toast(d.error || "Save failed", true); return; }
        toast("Saved ✓");
        const id = d.id;
        if (thenPdf) {
          window.location.href = `/forms/${id}/pdf/`;
          setTimeout(() => { window.location.href = `/forms/${id}/`; }, 800);
        } else {
          window.location.href = `/forms/${id}/`;
        }
      })
      .catch((e) => { saving = false; toast("Network error: " + e, true); });
  }

  // ---- toast ------------------------------------------------------------
  let toastTimer;
  function toast(msg, isError) {
    const t = $("#toast");
    t.textContent = msg;
    t.className = "toast show" + (isError ? " error" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.className = "toast"; }, 2800);
  }

  init();
})();
