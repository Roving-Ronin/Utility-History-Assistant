// Copyright (C) 2026 Roving Ronin
// SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
//
// The Utility History page. Everything from a backup (sensor and file names) reaches the page as text nodes
// through h(), never as HTML.

const DOMAIN = "utility_history_assistant";

const ROLES = {
  solar: "Solar production",
  import: "Grid import",
  export: "Grid export",
  charge: "Battery charge",
  discharge: "Battery discharge",
  gas: "Gas",
  water: "Water",
  import_cost: "Grid import cost",
  export_comp: "Grid export compensation",
  gas_cost: "Gas cost",
  water_cost: "Water cost",
  house: "House consumption",
  device: "Individual device",
};
const MAIN = Object.keys(ROLES).filter((r) => r !== "house" && r !== "device");
const ROLES_FOR = {
  energy: ["solar", "import", "export", "charge", "discharge", "gas", "house", "device"],
  volume: ["gas", "water", "device"],
  cost: ["import_cost", "export_comp", "gas_cost", "water_cost"],
};
// Names for the rest; the inverters and batteries this page knows come with the state (integrations/)
const INTEGRATIONS = {
  utility_meter: "Utility meter helper",
  template: "Template",
  integration: "Integral helper",
  mqtt: "MQTT",
  energy: "Energy dashboard",
  esphome: "ESPHome",
  shelly: "Shelly",
  iotawatt: "IoTaWatt",
  home_energy_advisor: "Home Energy Advisor",
  battery_ledger: "BatteryLedger",
  utility_bill_assistant: "Utility Bill Assistant",
  utility_tariff_assistant: "Utility Tariff Assistant",
};
const CONFIDENCE = {
  certain: "From the Energy dashboard",
  high: "Recognised integration",
  low: "Guessed from the name: please check",
};

const CSS = `
:host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color);
  font-family: var(--ha-font-family-body, Roboto, sans-serif); font-size: 14px; line-height: 1.45;
  --bar: #1b64be; --column: #257de0; --bad: var(--error-color, #dc3c3d); --warn: var(--warning-color, #b26a00);
  --c0: #257de0; --c1: #f47230; --c2: #00b894; --c3: #f2a600;
  --c4: #ee7fac; --c5: #008a17; --c6: #6a4ce2; --c7: #ec4647; --light-ink: #fff; }
:host([dark]) { --bar: #1b64be; --column: #338ced;
  --c0: #338ced; --c1: #e76624; --c2: #00a888; --c3: #d28e05;
  --c4: #e24d8b; --c5: #0aac23; --c6: #9887ef; --c7: #eb6263; --light-ink: #111; }
* { box-sizing: border-box; }
header { position: sticky; top: 0; z-index: 3; display: flex; align-items: center; height: var(--header-height, 56px);
  padding: 0 12px; background: var(--app-header-background-color, var(--primary-color));
  color: var(--app-header-text-color, #fff); }
header h1 { font-size: 20px; font-weight: 400; margin: 0 12px; }
main { max-width: 1640px; margin: 0 auto; padding: 16px; display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); }
section { background: var(--card-background-color, #fff); border: 1px solid var(--divider-color); border-radius: 12px;
  padding: 16px 20px; min-width: 0; }
h2 { font-size: 18px; font-weight: 500; margin: 0 0 4px; } h3 { font-size: 15px; font-weight: 500; margin: 20px 0 4px; }
p { margin: 4px 0 12px; } p.quiet, .quiet { color: var(--secondary-text-color); }
.two { display: grid; gap: 16px; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); }
@media (max-width: 1000px) { .two { grid-template-columns: minmax(0, 1fr); } }
button, select, input { font: inherit; color: var(--primary-text-color); }
button { cursor: pointer; border-radius: 8px; padding: 8px 14px; border: 1px solid var(--divider-color);
  background: var(--card-background-color, #fff); }
button.main { background: var(--bar); border-color: var(--bar); color: #fff; }
button:disabled { opacity: .5; cursor: default; }
button:hover:not(:disabled) { filter: brightness(1.08); }
button.plain { border: 0; background: none; padding: 6px 8px; color: var(--secondary-text-color); }
:focus-visible { outline: 2px solid var(--column); outline-offset: 2px; }
select, input { padding: 7px 8px; border-radius: 8px; border: 1px solid var(--divider-color);
  background: var(--card-background-color, #fff); max-width: 100%; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.grow { flex: 1; min-width: 0; }
.source { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; padding: 10px 0;
  border-top: 1px solid var(--divider-color); }
.source strong { font-weight: 500; overflow-wrap: anywhere; }
.drop { margin-top: 12px; border: 2px dashed var(--divider-color); border-radius: 12px; padding: 18px; text-align: center; }
.drop.over { border-color: var(--column); }
progress { width: 160px; accent-color: var(--column); }
.bad { color: var(--bad); }
.tl { display: grid; grid-template-columns: 190px minmax(0, 1fr); align-items: center; row-gap: 8px; margin-top: 12px; }
.tl .name small { display: block; color: var(--secondary-text-color); }
.track { position: relative; height: 30px; background: var(--secondary-background-color); border-radius: 4px; }
.span, .gap { position: absolute; top: 0; bottom: 0; border-radius: 4px; }
.span { color: #111; font-size: 12px; line-height: 30px; padding: 0 8px; overflow: hidden;
  white-space: nowrap; text-overflow: ellipsis; border-right: 2px solid var(--card-background-color, #fff); }
/* One for each source, in an order checked for colour blindness. Labels are black, or white where that reads better */
.c0 { background: var(--c0); }
.c1 { background: var(--c1); }
.c2 { background: var(--c2); }
.c3 { background: var(--c3); }
.c4 { background: var(--c4); }
.c5 { background: var(--c5); }
.c6 { background: var(--c6); }
.c7 { background: var(--c7); }
.cx { background: #8f8f8f; } .c5, .c6 { color: var(--light-ink); }
.dot { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 8px; vertical-align: -1px; }
.gap { background: repeating-linear-gradient(45deg, var(--card-background-color, #fff) 0 4px, var(--secondary-text-color) 4px 6px);
  border-radius: 0; min-width: 3px; }
.axis { position: relative; height: 18px; font-size: 12px; color: var(--secondary-text-color); }
.axis span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
.axis span:first-child { transform: none; }
.key { display: inline-flex; align-items: center; gap: 6px; margin-right: 16px; font-size: 12px; }
.key i { width: 18px; height: 12px; position: relative; display: inline-block; }
svg { display: block; width: 100%; } svg text { fill: var(--secondary-text-color); font-size: 12px; }
svg .grid { stroke: var(--divider-color); } svg .col { fill: var(--column); } svg .hit { fill: transparent; }
svg g:hover .col, svg g:focus .col { filter: brightness(1.15); } svg g { outline: none; }
.tip { position: fixed; z-index: 9; pointer-events: none; max-width: 340px; padding: 8px 10px; border-radius: 8px; font-size: 13px;
  background: var(--card-background-color, #fff); color: var(--primary-text-color); border: 1px solid var(--divider-color);
  box-shadow: 0 4px 16px rgba(0, 0, 0, .3); overflow-wrap: anywhere; }
.tip b { display: block; font-weight: 500; }
ul.checks { list-style: none; margin: 8px 0 0; padding: 0; }
ul.checks li { padding: 9px 0; border-top: 1px solid var(--divider-color); overflow-wrap: anywhere; }
ul.checks b { font-weight: 500; }
ul.checks .mark { display: inline-block; font-size: 12px; font-weight: 500; margin-right: 6px; }
.mark .sign { color: var(--warn); } .mark.info { color: var(--secondary-text-color); }
.also { margin-top: 10px; } .also small { margin-top: 4px; overflow-wrap: anywhere; }
.tick { display: flex; align-items: flex-start; gap: 8px; margin-top: 6px; cursor: pointer; } .tick input { margin: 3px 0 0; flex: none; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-weight: 500; color: var(--secondary-text-color); font-size: 12px; }
th, td { padding: 8px 10px 8px 0; border-top: 1px solid var(--divider-color); vertical-align: top; }
td.num, th.num { text-align: right; padding-right: 28px; font-variant-numeric: tabular-nums; white-space: nowrap; }
td .id { overflow-wrap: anywhere; } td small { color: var(--secondary-text-color); display: block; }
details summary { cursor: pointer; padding: 8px 0; }
@media (max-width: 700px) {
  main { padding: 8px; } section { padding: 14px; }
  .tl { grid-template-columns: minmax(0, 1fr); row-gap: 2px; } .tl .name { margin-top: 8px; } .tl .name small { display: inline; margin-left: 6px; }
  table.sensors, table.sensors tbody, table.sensors tr, table.sensors td { display: block; border: 0; padding: 2px 0; text-align: left !important; }
  table.sensors thead { display: none; } table.sensors tr { border-top: 1px solid var(--divider-color); padding: 10px 0; }
}
`;

/** An element with attributes, listeners (on…) and children; strings become text. */
function h(tag, attrs, ...children) {
  const svg = ["svg", "g", "rect", "path", "line", "text"].includes(tag);
  const el = svg ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value" || k === "checked") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

const plural = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : many || one + "s"}`;

class UtilityHistoryPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._keys = {};
    this._uploads = [];
    this._role = null;
    this._filter = "";
    this._open = {};
  }

  set hass(hass) {
    this._hass = hass;
    this.toggleAttribute("dark", !!(hass.themes && hass.themes.darkMode));
    if (this._menu) this._menu.hass = hass;
    this._start();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (!this._menu) return;
    this._menu.narrow = narrow;
    if (this._state) this._renderResults();
  }

  connectedCallback() {
    this._start();
  }

  disconnectedCallback() {
    if (this._unsubscribe) this._unsubscribe.then((stop) => stop()).catch(() => {});
    this._unsubscribe = null;
    this._hideTip();
  }

  _start() {
    if (!this._hass || !this.isConnected || this._unsubscribe) return;
    if (!this._main) this._frame();
    this._unsubscribe = this._hass.connection.subscribeMessage((state) => {
      this._state = state;
      this._render();
    }, { type: `${DOMAIN}/subscribe` });
    this._unsubscribe.catch((err) => this._fail(err));
  }

  _call(type, data) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, ...data }).catch((err) => {
      this._fail(err);
      throw err;
    });
  }

  _fail(err) {
    this._error.replaceChildren(h("section", { role: "alert" }, h("span", { class: "bad" }, (err && err.message) || "Something went wrong."),
      " ", h("button", { class: "plain", onclick: () => this._error.replaceChildren() }, "Dismiss")));
  }

  // --- Formatting

  _date(iso) {
    return new Date(iso).toLocaleDateString(this._lang(), { day: "numeric", month: "short", year: "numeric", timeZone: this._state.time_zone });
  }

  _time(iso) {
    return new Date(iso).toLocaleString(this._lang(), { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: this._state.time_zone });
  }

  _month(key) {
    const [y, m] = key.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString(this._lang(), { month: "short", year: "numeric", timeZone: "UTC" });
  }

  _lang() {
    // Plain "en" means American dates to a browser: use the country Home Assistant is set to
    const lang = (this._hass.locale && this._hass.locale.language) || "en";
    const country = this._hass.config && this._hass.config.country;
    return lang === "en" && country ? `en-${country}` : lang;
  }

  _amount(value, unit) {
    const digits = Math.abs(value) >= 100 ? 0 : Math.abs(value) >= 10 ? 1 : 2;
    return `${value.toLocaleString(this._lang(), { maximumFractionDigits: digits, minimumFractionDigits: 0 })} ${unit}`;
  }

  _length(hours) {
    return hours >= 48 ? plural(Math.round(hours / 24), "day") : plural(hours, "hour");
  }

  _size(bytes) {
    if (bytes === null || bytes === undefined) return "";
    const units = ["B", "KB", "MB", "GB"];
    let i = 0;
    while (bytes >= 1000 && i < 3) { bytes /= 1000; i += 1; }
    return `${bytes.toFixed(bytes < 10 && i ? 1 : 0)} ${units[i]}`;
  }

  _integration(s) {
    // A recognised integration first: Energy Manager's sensors, for one, are YAML, MQTT and helpers
    return s.profile || this._state.integrations[s.integration] || INTEGRATIONS[s.integration] || s.integration || "Integration unknown";
  }

  // --- Page

  _frame() {
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this._error = h("div");
    this._sources = h("section");
    this._results = h("div", { style: "display:contents" });
    this._tip = h("div", { class: "tip", hidden: true });
    this._main = h("main", null, this._error, this._sources, this._results);
    this.shadowRoot.append(h("style", null, CSS), h("header", null, this._menu, h("h1", null, "Utility History")), this._main, this._tip);
  }

  _render() {
    this._hideTip();
    this._renderSources();
    this._renderResults();
  }

  _showTip(ev, title, ...lines) {
    this._tip.replaceChildren(h("b", null, title), ...lines.filter(Boolean).map((l) => h("div", null, l)));
    this._tip.hidden = false;
    const box = ev.currentTarget.getBoundingClientRect();
    const x = ev.type === "focus" ? box.left + box.width / 2 : ev.clientX;
    const y = ev.type === "focus" ? box.top : ev.clientY;
    const w = this._tip.offsetWidth, t = this._tip.offsetHeight;
    this._tip.style.left = `${Math.max(8, Math.min(x + 14, window.innerWidth - w - 8))}px`;
    this._tip.style.top = `${y + 18 + t > window.innerHeight ? y - t - 12 : y + 18}px`;
  }

  _hideTip() {
    if (this._tip) this._tip.hidden = true;
  }

  _tipped(title, ...lines) {
    const show = (ev) => this._showTip(ev, title, ...lines);
    return { tabindex: 0, role: "img", "aria-label": [title, ...lines].filter(Boolean).join(". "),
      onmousemove: show, onfocus: show, onmouseleave: () => this._hideTip(), onblur: () => this._hideTip() };
  }

  // --- Sources

  _renderSources() {
    const input = h("input", { type: "file", multiple: true, accept: ".tar,.db,.csv", hidden: true, onchange: (ev) => { this._upload([...ev.target.files]); ev.target.value = ""; } });
    const drop = h("div", { class: "drop",
      ondragover: (ev) => { ev.preventDefault(); drop.classList.add("over"); },
      ondragleave: () => drop.classList.remove("over"),
      ondrop: (ev) => { ev.preventDefault(); drop.classList.remove("over"); this._upload([...ev.dataTransfer.files]); } },
    h("div", { class: "row", style: "justify-content:center" },
      h("button", { class: "main", onclick: () => input.click() }, "Upload files"),
      h("button", { onclick: () => this._listFiles() }, "Use a file already on this system")),
    h("p", { class: "quiet", style: "margin:10px 0 0" }, "Or drop files here. Home Assistant backups (.tar), encrypted or not, home-assistant_v2.db files, and in Australia your electricity network or retailer's meter data (NEM12 or detailed .csv) for grid import and export. Uploads are deleted once they've been read, and restarting Home Assistant clears this list: add them again after an update."),
    input);
    this._files = h("div");
    this._sources.replaceChildren(
      h("h2", null, "Where your history is"),
      h("p", { class: "quiet" }, "Add backups from your old Home Assistants, and read this one, to see how they fit together. Nothing is changed until you say so."),
      ...this._state.sources.map((s) => this._source(s)),
      ...this._uploads.map((u) => u.el), drop, this._files);
  }

  _source(s) {
    const about = [s.size && this._size(s.size), s.version && `Home Assistant ${s.version}`, s.meter && "Electricity meter data", s.series !== null && (s.meter ? "" : plural(s.series, "usable sensor"))].filter(Boolean).join(" · ");
    const read = (key) => this._call("read", key ? { source: s.id, key } : { source: s.id });
    let action = null;
    if (s.status === "new") action = h("button", { class: "main", onclick: () => read() }, "Read its history");
    if (s.status === "done" && s.live) action = h("button", { onclick: () => read() }, "Read again");
    if (s.status === "error" && s.live) action = h("button", { onclick: () => read() }, "Try again");
    if (s.status === "reading") action = [h("progress", { "aria-label": `Reading ${s.name}` }), h("span", { class: "quiet" }, "Reading…")];
    if (s.status === "key") {
      const box = h("input", { type: "password", autocomplete: "off", placeholder: "Encryption key", "aria-label": `Encryption key for ${s.name}`,
        value: this._keys[s.id] || "", oninput: (ev) => { this._keys[s.id] = ev.target.value; } });
      action = h("form", { class: "row", onsubmit: (ev) => { ev.preventDefault(); if (!box.value) return; const key = box.value; delete this._keys[s.id]; read(key); } },
        box, h("button", { class: "main", type: "submit" }, "Open"));
    }
    return h("div", { class: "source" },
      h("div", { class: "grow" }, h("strong", null, s.status === "done" && this._state.sources.filter((x) => x.status === "done").length > 1 && h("i", { class: `dot ${this._colour(s)}`, "aria-hidden": "true" }), s.name), h("div", { class: "quiet" }, about),
        s.message && h("div", { class: s.status === "error" || s.message.startsWith("That key") ? "bad" : "" }, s.message)),
      action,
      (!s.live || s.status === "done") && s.status !== "reading" && h("button", { class: "plain", "aria-label": `Remove ${s.name}`, onclick: () => this._call("remove", { source: s.id }) }, "Remove"));
  }

  async _listFiles() {
    const files = await this._call("files");
    this._files.replaceChildren(files.length
      ? h("div", null, files.map((f) => h("div", { class: "source" }, h("div", { class: "grow" }, f.path, h("div", { class: "quiet" }, this._size(f.size))),
        h("button", { onclick: () => this._call("add_file", { path: f.path }) }, "Add"))))
      : h("p", { class: "quiet" }, "No backups, databases or meter data found. Copy one to the share or media folder, and it will show here. That's also the way to add a file too big to upload."));
  }

  async _upload(files) {
    if (this._hass.auth.expired) await this._hass.auth.refreshAccessToken();
    for (const file of files) {
      const bar = h("progress", { max: 1, value: 0, "aria-label": `Uploading ${file.name}` });
      const note = h("span", { class: "quiet" }, "Uploading…");
      const request = new XMLHttpRequest();
      const upload = {};
      const done = () => { this._uploads = this._uploads.filter((u) => u !== upload); upload.el.remove(); };
      upload.el = h("div", { class: "source" }, h("div", { class: "grow" }, h("strong", null, file.name), h("div", { class: "quiet" }, this._size(file.size))), bar, note,
        h("button", { class: "plain", onclick: () => { request.abort(); done(); } }, "Cancel"));
      const failed = (message) => { bar.remove(); note.className = "bad"; note.textContent = message; };
      request.upload.onprogress = (ev) => { if (ev.lengthComputable) { bar.value = ev.loaded / ev.total; note.textContent = `${Math.floor((100 * ev.loaded) / ev.total)}%`; } };
      request.onerror = () => failed("The upload was interrupted. Check the connection, or use a file already on this system.");
      request.onload = () => {
        if (request.status === 200) { done(); return; }
        let message = null;
        try { message = JSON.parse(request.responseText).message; } catch (err) { /* a proxy's own page */ }
        failed(message || (request.status === 413 ? "Your proxy refused a file this big. Open Home Assistant on its local address, or use a file already on this system." : `The upload failed (${request.status}).`));
      };
      request.open("POST", `/api/${DOMAIN}/upload?name=${encodeURIComponent(file.name)}`);
      request.setRequestHeader("Authorization", `Bearer ${this._hass.auth.data.access_token}`);
      request.send(file);
      this._uploads.push(upload);
    }
    this._renderSources();
  }

  _colour(source) {
    return source && source.colour !== null ? `c${source.colour}` : "cx";
  }

  // --- Results

  _renderResults() {
    const r = this._state.result;
    if (!r) { this._results.replaceChildren(this._state.writes.length || this._state.job ? this._writing() : ""); return; }
    this._byKey = {};
    for (const src of r.sources) for (const s of src.series) this._byKey[`${s.source}|${s.statistic_id}`] = Object.assign(s, { source_id: src.id });
    this._many = r.sources.length > 1;
    if (!Object.keys(r.timelines).length) {
      this._results.replaceChildren(h("section", null, h("h2", null, "No energy, gas or water history recognised"),
        h("p", { class: "quiet" }, "If you know which sensors were your meters, choose them below.")), this._sensors(r));
      return;
    }
    this._results.replaceChildren(this._timeline(r), h("div", { class: "two" }, this._monthly(r), this._checks(r)), this._sensors(r), this._writing());
  }

  _find(key) {
    return this._byKey[`${key.source}|${key.statistic_id}`];
  }

  _name(key) {
    return this._many ? `${key.statistic_id} (${key.source})` : key.statistic_id;
  }

  _timeline(r) {
    const roles = MAIN.filter((role) => r.timelines[role]);
    const all = roles.flatMap((role) => r.timelines[role].chosen);
    const start = Math.min(...all.map((c) => Date.parse(c.from)));
    const end = Math.max(...all.map((c) => Date.parse(c.to)), start + 86400000);
    const at = (iso) => (100 * (Date.parse(iso) - start)) / (end - start);
    const sources = Object.fromEntries(this._state.sources.map((s) => [s.id, s]));
    const keys = {};
    const rows = roles.map((role) => {
      const t = r.timelines[role];
      const spans = t.segments.map((c) => {
        const s = this._find(c);
        const left = at(c.from);
        const source = sources[s.source_id];
        const colour = this._colour(source);
        keys[colour] = colour === "cx" ? "Other files" : source.meter ? "Electricity meter data" : source.name;
        return h("div", { class: `span ${colour}`, style: `left:${left}%;width:${Math.max(at(c.to) - left, 0.3)}%`,
          ...this._tipped(this._integration(s), c.statistic_id, this._many && c.source, `${this._date(c.from)} to ${this._date(c.to)}`, this._amount(s.total, s.base_unit), CONFIDENCE[s.confidence]) },
        this._integration(s), this._many && !(source && source.meter) && ` · ${c.source}`);
      });
      const gaps = t.gaps.map((g) => h("div", { class: "gap", style: `left:${at(g.from)}%;width:${at(g.to) - at(g.from)}%`,
        ...this._tipped(`No history for ${this._length(g.hours)}`, `${this._time(g.from)} to ${this._time(g.to)}`) }));
      return [h("div", { class: "name" }, ROLES[role], h("small", null, this._amount(t.total, t.unit))), h("div", { class: "track" }, spans, gaps)];
    });
    return h("section", null, h("h2", null, "How it fits together"),
      h("p", { class: "quiet" }, "One line per meter, from every source. Where two sensors recorded the same hours, only the better match is used. Each colour is a place the history came from."),
      h("div", null, Object.keys(keys).sort().map((colour) => h("span", { class: "key" }, h("i", { class: `span ${colour}`, style: "padding:0;border:0;position:relative" }), keys[colour])),
        h("span", { class: "key" }, h("i", { class: "gap", style: "position:relative" }), "Gap of a day or more")),
      h("div", { class: "tl" }, rows, h("div"), this._axis(start, end)));
  }

  _axis(start, end) {
    const months = (end - start) / 2629800000;
    const step = [1, 2, 3, 6, 12, 24, 60].find((n) => months / n <= (this._narrow ? 4 : 10)) || 120;
    const ticks = [];
    const d = new Date(start);
    d.setUTCDate(1); d.setUTCHours(0, 0, 0, 0);
    for (; d.getTime() < end; d.setUTCMonth(d.getUTCMonth() + 1)) {
      const n = d.getUTCFullYear() * 12 + d.getUTCMonth();
      const x = (100 * (d.getTime() - start)) / (end - start);
      if (n % step === 0 && x >= 0 && x < 97) ticks.push(h("span", { style: `left:${x}%` }, d.toLocaleDateString(this._lang(), step >= 12 ? { year: "numeric", timeZone: "UTC" } : { month: "short", year: "numeric", timeZone: "UTC" })));
    }
    return h("div", { class: "axis" }, ticks);
  }

  _monthly(r) {
    const sets = {};
    for (const role of MAIN) if (r.timelines[role]) sets[role] = { name: ROLES[role], unit: r.timelines[role].unit, data: r.timelines[role].monthly };
    const house = r.months.filter((m) => m.used);
    if (house.length) sets.house = { name: "House use per day (worked out)", unit: "kWh", data: Object.fromEntries(house.map((m) => [m.month, m.house / m.used])) };
    if (!sets[this._role]) this._role = Object.keys(sets)[0];
    const section = h("section");
    const draw = () => {
      const set = sets[this._role];
      const pick = h("select", { "aria-label": "What to show", onchange: (ev) => { this._role = ev.target.value; draw(); } },
        Object.entries(sets).map(([k, s]) => h("option", { value: k, selected: k === this._role }, s.name)));
      const months = this._fill(Object.keys(set.data));
      section.replaceChildren(h("div", { class: "row" }, h("h2", { class: "grow" }, `By month, ${set.unit}`), pick),
        this._role !== "house" ? "" : h("p", { class: "quiet" }, "Solar + import + discharge − export − charge. It should look like your normal use: a sudden jump or a negative month points to a wrong sensor."),
        this._chart(months, set),
        h("details", { open: this._open.months, ontoggle: (ev) => { this._open.months = ev.target.open; } }, h("summary", { class: "quiet" }, "Show as a table"),
          h("div", { class: "scroll" }, h("table", null, h("thead", null, h("tr", null, h("th", null, "Month"), h("th", { class: "num" }, set.unit))),
            h("tbody", null, months.map((m) => h("tr", null, h("td", null, this._month(m)), h("td", { class: "num" }, m in set.data ? this._amount(set.data[m], "").trim() : "No data"))))))));
    };
    draw();
    return section;
  }

  /** Every month from the first to the last, so a gap shows as one. */
  _fill(keys) {
    const sorted = keys.slice().sort();
    const out = [];
    let [y, m] = sorted[0].split("-").map(Number);
    for (;;) {
      const key = `${y}-${String(m).padStart(2, "0")}`;
      out.push(key);
      if (key >= sorted[sorted.length - 1]) return out;
      m += 1;
      if (m > 12) { m = 1; y += 1; }
    }
  }

  _chart(months, set) {
    const W = this._narrow ? 380 : 900, H = this._narrow ? 260 : 300, L = 56, B = 26, T = 10;
    const values = months.map((m) => set.data[m] || 0);
    const top = Math.max(...values, 0), low = Math.min(...values, 0);
    const raw = (top - low) / 4 || 1;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((n) => n * mag).find((n) => n >= raw);
    const max = Math.ceil(top / step) * step || step, min = Math.floor(low / step) * step;
    const y = (v) => T + ((max - v) / (max - min)) * (H - T - B);
    const slot = (W - L) / months.length, w = Math.min(24, Math.max(2, slot - 2));
    const every = Math.ceil(months.length / (this._narrow ? 4 : 9));
    const grid = [];
    for (let v = min; v <= max + step / 2; v += step) grid.push(h("line", { class: "grid", x1: L, x2: W, y1: y(v), y2: y(v) }), h("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, Number(v.toPrecision(6)).toLocaleString(this._lang())));
    const cols = months.map((m, i) => {
      const x = L + slot * i + (slot - w) / 2, v = set.data[m];
      const has = v !== undefined, y0 = y(0), y1 = y(v || 0), r = Math.min(4, w / 2, Math.abs(y0 - y1));
      const s = y1 < y0 ? 1 : -1;
      return h("g", this._tipped(this._month(m), has ? this._amount(v, set.unit) : "No data"),
        h("rect", { class: "hit", x: L + slot * i, y: T, width: slot, height: H - T - B }),
        has && h("path", { class: "col", d: `M${x},${y0}V${y1 + s * r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 + s * r}V${y0}Z` }),
        i % every === 0 && h("text", { x: L + slot * (i + 0.5), y: H - 6, "text-anchor": "middle" }, this._month(m)));
    });
    return h("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": `${set.name} by month` }, grid, cols);
  }

  _checks(r) {
    const warn = [], info = [];
    const gaps = {}; // the same gap in several meters (an inverter swap) is one item
    for (const role of MAIN) for (const g of (r.timelines[role] || { gaps: [] }).gaps) {
      if (this._name(g.before) !== this._name(g.after) || g.before.source !== g.after.source) (gaps[`${g.from}|${g.to}`] ||= { ...g, roles: [] }).roles.push(ROLES[role]);
    }
    for (const g of Object.values(gaps)) warn.push([`No history for ${this._length(g.hours)}`, `${this._time(g.from)} to ${this._time(g.to)}, between one sensor and the next: ${g.roles.join(", ").toLowerCase()}.`]);
    // One outage or freeze usually hits every sensor of an integration: show it once
    const restarts = {};
    const pauses = {};
    const pause = (role, g, amount, stuck) => {
      const p = (pauses[`${stuck}|${this._date(g.from)}|${this._date(g.to)}`] ||= { ...g, stuck, amounts: [] });
      p.amounts.push(amount);
    };
    for (const role of MAIN) {
      const t = r.timelines[role];
      if (!t) continue;
      const same = new Set();
      for (const o of t.overlaps) {
        if (o.hours < 24) continue;
        const a = this._find(o.a), b = this._find(o.b), unit = this._find(o.a).base_unit;
        const more = (n) => (n ? ` and ${n} more` : "");
        const both = `${this._name(o.a)}${more(o.with_a)}: ${this._amount(o.use_a, unit)}. ${this._name(o.b)}${more(o.with_b)}: ${this._amount(o.use_b, unit)}.`;
        if (!!a.meter !== !!b.meter) {
          if ((a.meter ? b : a).confidence === "low") continue;
          const billed = a.meter ? o.use_a : o.use_b;
          const apart = billed ? `${(Math.abs(o.use_a - o.use_b) / billed * 100).toFixed(1)}% apart` : "nothing on the meter";
          (o.same ? info : warn).push([`${ROLES[role]}: ${o.same ? "matches" : "differs from"} the electricity meter (${apart})`, `${both} For the hours both have. ${a.meter ? "The electricity meter" : this._name(o.a)} is used.`]);
        } else if (o.same) same.add(`${o.b.source} ${this._name(o.b)}`);
        else if (b.confidence !== "low" && !b.copy && !b.derived) warn.push([`${ROLES[role]}: two sensors disagree`, `${both} The first is used. If that's wrong, change it in the list of sensors.`]);
      }
      for (const g of t.stuck) pause(role, g, `${this._amount(g.after, this._find(g).base_unit)} for ${ROLES[role].toLowerCase()}`, true);
      const added = t.chosen.filter((c, i) => c.additive || t.chosen[i + 1]?.additive);
      if (added.length) info.push([`${ROLES[role]}: ${added.length} sensors added together`, `${added.map((c) => this._name(c)).join(", ")}. They counted different things, such as a tariff or an inverter each. If one shouldn't be counted, choose Don't use for it.`]);
      if (same.size) info.push([`${ROLES[role]}: recorded more than once`, `${plural(same.size, "other sensor")} recorded the same amounts, so ${same.size === 1 ? "it isn't" : "they aren't"} counted twice.`]);
      for (const c of t.chosen) {
        const s = this._find(c), name = this._name(c);
        for (const g of s.gaps) if (t.gaps.some((x) => x.from === g.from && x.to === g.to)) {
          if (s.meter) warn.push([`${ROLES[role]}: no meter data for ${this._length(g.hours)}`, `${this._time(g.from)} to ${this._time(g.to)}.`]);
          else pause(role, g, `${this._amount(g.after, s.base_unit)} for ${ROLES[role].toLowerCase()}`, false);
        }
        if (s.spikes.length) warn.push([`${ROLES[role]}: ${plural(s.spikes.length, "impossible hour")} left out`, `${s.spikes.slice(0, 4).map((x) => `${this._time(x.at)}: ${this._amount(x.amount, s.base_unit)}`).join("; ")}${s.spikes.length > 4 ? "; and more" : ""}. ${name}`]);
        const back = s.backwards.filter((x) => x.amount < -0.05);
        if (back.length) info.push([`${ROLES[role]}: total went backwards`, `${back.slice(0, 4).map((x) => `${this._time(x.at)}: ${this._amount(x.amount, s.base_unit)}`).join("; ")}. ${name}`]);
        for (const x of s.restarts) (restarts[x.at] ||= new Set()).add(ROLES[role].toLowerCase());
        for (const x of s.resets) info.push([`${ROLES[role]}: counter started again`, `${this._time(x.at)}, from ${this._amount(x.before, s.base_unit)} to ${this._amount(x.after, s.base_unit)}. Home Assistant allows for this. ${name}`]);
      }
    }
    for (const p of Object.values(pauses)) {
      warn.push([p.stuck ? `Sensors didn't change for ${this._length(p.hours)}` : `No history for ${this._length(p.hours)}`,
        `${this._time(p.from)} to ${this._time(p.to)}. Recorded when they ${p.stuck ? "moved again" : "came back"}: ${p.amounts.join(", ")}.`]);
    }
    for (const [at, roles] of Object.entries(restarts)) {
      info.push(["Home Assistant started its totals again", `${this._time(at)}: ${[...roles].join(", ")}. It does this after being off for a week or more. Counted on from there, so nothing recorded is lost.`]);
    }
    const negative = r.months.filter((m) => m.negative);
    if (negative.length) warn.push(["House use comes out negative", `On ${plural(negative.reduce((n, m) => n + m.negative, 0), "day")}, in ${negative.slice(0, 4).map((m) => this._month(m.month)).join(", ")}${negative.length > 4 ? " and others" : ""}. A sensor may have the wrong role.`]);
    const item = (kind) => ([title, text]) => h("li", null, h("span", { class: `mark ${kind}` }, kind === "warn" ? [h("span", { class: "sign", "aria-hidden": "true" }, "⚠"), " Check"] : "Note"), h("b", null, title), h("div", { class: "quiet" }, text));
    const items = [...warn.map(item("warn")), ...info.map(item("info"))];
    return h("section", null, h("h2", null, "Things to check"),
      items.length ? h("ul", { class: "checks" }, items.slice(0, 6)) : h("p", { class: "quiet" }, "No gaps, resets or overlaps found."),
      items.length > 6 && h("details", { open: this._open.checks, ontoggle: (ev) => { this._open.checks = ev.target.open; } }, h("summary", null, `Show ${items.length - 6} more`), h("ul", { class: "checks" }, items.slice(6))));
  }

  // --- Sensors

  _sensors(r) {
    const used = new Set(), covered = {};
    for (const t of Object.values(r.timelines)) {
      for (const c of t.chosen) used.add(`${c.source}|${c.statistic_id}`);
      for (const c of t.skipped) covered[`${c.source}|${c.statistic_id}`] = c.reason;
    }
    const all = r.sources.flatMap((src) => src.series);
    // A sensor the user changed stays in this list, so the change is easy to undo
    const place = (s) => (MAIN.includes(s.role) ? MAIN.indexOf(s.role) : MAIN.length);
    const main = all.filter((s) => MAIN.includes(s.role) || s.chosen).sort((a, b) => place(a) - place(b) || a.first.localeCompare(b.first));
    const rest = all.filter((s) => !main.includes(s));
    const row = (s) => {
      const key = `${s.source}|${s.statistic_id}`;
      const state = used.has(key) ? "Used" : covered[key] ? `Not used: ${covered[key]}` : "Not used";
      const select = h("select", { "aria-label": `What ${s.statistic_id} measured`, onchange: (ev) => { ev.target.disabled = true; this._call("choose", { source: s.source_id, statistic_id: s.statistic_id, role: ev.target.value }).catch(() => { ev.target.disabled = false; }); } },
        s.chosen && h("option", { value: "automatic" }, "Match automatically"),
        ROLES_FOR[s.kind].map((role) => h("option", { value: role, selected: role === s.role }, ROLES[role])),
        h("option", { value: "none", selected: !s.role }, "Don't use"));
      return h("tr", null,
        h("td", null, h("div", { class: "id" }, s.statistic_id), h("small", null, [this._integration(s), this._many && s.source].filter(Boolean).join(" · "))),
        h("td", null, `${this._date(s.first)} to ${this._date(s.last)}`),
        h("td", { class: "num" }, this._amount(s.total, s.base_unit)),
        h("td", null, select, h("small", null, s.chosen ? "Chosen by you" : s.profile && s.confidence === "low" ? "Usually this: check it" : s.meter ? "The meter's own data" : CONFIDENCE[s.confidence] || "")),
        h("td", null, state));
    };
    const table = (list) => h("div", { class: "scroll" }, h("table", { class: "sensors" }, h("thead", null, h("tr", null, h("th", null, "Sensor"), h("th", null, "Recorded"), h("th", { class: "num" }, "Total"), h("th", null, "What it measured"), h("th", null, "In the result"))), h("tbody", null, list.map(row))));
    const others = h("div");
    const show = () => {
      const words = this._filter.toLowerCase();
      const found = rest.filter((s) => `${s.statistic_id} ${this._integration(s)}`.toLowerCase().includes(words));
      others.replaceChildren(table(found.slice(0, 100)), found.length > 100 ? h("p", { class: "quiet" }, `Showing 100 of ${found.length}. Search to narrow the list.`) : "");
    };
    show();
    return h("section", null,
      h("div", { class: "row" }, h("h2", { class: "grow" }, "Sensors"), h("button", { onclick: () => this._report() }, "Download the report")),
      h("p", { class: "quiet" }, "If a sensor is matched to the wrong meter, change it here and everything above updates."),
      main.length ? table(main) : "",
      rest.length ? h("details", { open: this._open.rest || !main.length, ontoggle: (ev) => { this._open.rest = ev.target.open; } },
        h("summary", null, `${plural(rest.length, "other sensor")}, not matched to a main meter`),
        h("input", { type: "search", placeholder: "Search sensors", "aria-label": "Search sensors", value: this._filter, oninput: (ev) => { this._filter = ev.target.value; show(); } }), others) : "");
  }

  // --- Writing it into Home Assistant

  _writing() {
    const { job, writes, sources } = this._state;
    const section = h("section", null, h("h2", null, "Add it to this Home Assistant"));
    if (job && job.running) {
      section.append(h("p", { role: "status" }, job.kind === "undo" ? "Undoing… " : "Writing your history… ", h("progress", { "aria-label": "Working" })),
        h("p", { class: "quiet" }, job.progress || "Starting"), h("p", { class: "quiet" }, "This can take several minutes. Home Assistant keeps recording meanwhile. Don't restart it until this is finished."));
      return section;
    }
    if (job && job.error) section.append(h("p", { class: "bad", role: "alert" }, job.error));
    const stopped = writes.find((w) => w.interrupted);
    if (stopped) {
      section.append(h("p", null, h("b", null, stopped.finish ? "The last write didn't finish." : "The last undo didn't finish."), " Nothing is lost: ", stopped.finish ? "finish it, or undo it." : "undo it again."),
        h("div", { class: "row" }, stopped.finish && h("button", { class: "main", onclick: () => this._call("finish", { write: stopped.id }) }, "Finish it"),
          h("button", { onclick: () => this._call("undo", { write: stopped.id }) }, "Undo it")));
      return section;
    }
    const live = sources.find((s) => s.live);
    if (this._state.result) {
      section.append(h("p", { class: "quiet" }, "Puts the older history into the sensors your Energy dashboard uses, and the same meters' other sensors you tick, so everything that reads their history sees all of it. What these sensors recorded themselves stays the same, unless the preview says a total started again at 0. It can all be undone."));
      if (live.status !== "done") section.append(h("p", null, live.status === "reading" ? "Reading this Home Assistant's own history…" : "Read this Home Assistant's own history first, at the top of the page."));
      else {
        this._previewBox = h("div");
        section.append(this._previewBox);
        if (this._preview && this._preview.state === this._state.result) this._drawPreview();
        else {
          this._preview = null;
          this._previewBox.append(h("button", { class: "main", onclick: (ev) => { ev.target.disabled = true; this._loadPreview({}, {}).catch(() => { ev.target.disabled = false; }); } }, "Show what would change"));
        }
      }
    }
    if (writes.length) section.append(h("h3", null, "Added before"), ...writes.map((w, i) => this._written(w, i === 0)));
    return section;
  }

  async _loadPreview(targets, also) {
    const state = this._state.result;
    const found = await this._call("preview", { targets, also });
    this._preview = { ...found, targets, also, state, agreed: false };
    if (this._state.result === state) this._drawPreview();
  }

  _drawPreview() {
    const p = this._preview;
    const target = (m) => h("select", { "aria-label": `Where to put ${ROLES[m.role].toLowerCase()}`, onchange: (ev) => {
      ev.target.disabled = true;
      this._loadPreview({ ...p.targets, [m.role]: ev.target.value }, p.also).catch(() => { ev.target.disabled = false; });
    } },
    m.sensors.map((s) => h("option", { value: s, selected: s === m.target }, s)),
    !m.cost && h("option", { value: "separate", selected: m.target === "separate" }, "Separate statistics"),
    h("option", { value: "none", selected: m.target === "none" }, m.sensors.length ? "Leave it out" : "Leave it out (no sensor here)"));
    // This meter's other sensors: lifetime, daily, weekly ... One history fits them all
    const beside = (m) => {
      if (m.target === "none" || !m.others.length) return null;
      const can = m.others.filter((o) => !o.why_not);
      const not = m.others.filter((o) => o.why_not);
      const tick = (o) => h("label", { class: "tick" }, h("input", { type: "checkbox", checked: o.ticked, onchange: (ev) => {
        this._previewBox.querySelectorAll("input, select, button").forEach((el) => { el.disabled = true; });
        const chosen = can.filter((x) => (x === o ? ev.target.checked : x.ticked)).map((x) => x.statistic_id);
        this._loadPreview(p.targets, { ...p.also, [m.role]: chosen }).catch(() => this._drawPreview());
      } }), h("span", { class: "id" }, o.statistic_id, o.ticked && h("small", null, o.hours ? `${this._amount(o.before, m.unit)} → ${this._amount(o.after, m.unit)}` : "Has it all already")));
      const key = `not_${m.role}`;
      return [can.length ? h("small", { class: "also" }, "Also add it to:") : null, can.map(tick),
        not.length ? h("details", { class: "also", open: this._open[key], ontoggle: (ev) => { this._open[key] = ev.target.open; } },
          h("summary", null, `${plural(not.length, "sensor")} left out`), not.map((o) => h("small", null, `${o.statistic_id}: ${o.why_not}`))) : null];
    };
    const what = (m) => {
      if (m.target === "none") return "Nothing is added";
      if (!m.hours) return "Nothing older found";
      return [`${this._date(m.from)} to ${this._date(m.to)}`, h("small", null, `${plural(m.hours, "hour")}, ${this._amount(m.amount, m.unit)}`),
        m.parts.map((x) => h("small", null, `${this._amount(x.amount, m.unit)} from ${x.statistic_id} (${x.source})`)),
        m.lowered >= 0.5 && h("small", null, `${this._amount(m.lowered, m.unit)} less where this sensor caught up after a gap, so it isn't counted twice`)];
    };
    const added = (m) => (m.target === "none" ? [] : [m, ...m.others].filter((x) => x.hours));
    const writes = p.meters.filter((m) => added(m).length);
    const into = writes.flatMap(added);
    const go = h("button", { class: "main", disabled: !p.agreed, onclick: () => { go.disabled = true; this._call("write", { preview: p.id }).catch(() => { this._preview = null; this._renderResults(); }); } },
      `Add the history to ${plural(into.length, "sensor")}`);
    const months = [...new Set(writes.flatMap((m) => m.months.map((x) => x.month)))].sort();
    const cell = (m, month) => {
      const x = m.months.find((y) => y.month === month);
      if (!x) return "–";
      const same = Math.abs(x.before - x.after) < 0.05;
      return same ? this._amount(x.after, "").trim() : h("b", null, `${this._amount(x.before, "").trim()} → ${this._amount(x.after, "").trim()}`);
    };
    const separate = writes.some((m) => m.target === "separate");
    const others = this._state.sources.filter((s) => !s.live && s.status === "done").length;
    const why = { reading: "still being read", new: "not read yet", key: "needs its encryption key", error: "couldn't be read" };
    const unread = this._state.sources.filter((s) => !s.live && why[s.status]);
    this._previewBox.replaceChildren(
      unread.length ? h("p", { role: "alert" }, h("b", null, "Not included below: "), unread.map((s) => `${s.name} (${why[s.status]})`).join(", "), ".") : "",
      others ? "" : h("p", null, h("b", null, "Only this Home Assistant has been read so far."), " Add your old backups and meter data first, at the top of the page: they may have more, and better, history than what's shown here."),
      h("div", { class: "scroll" }, h("table", { class: "sensors" }, h("thead", null, h("tr", null, ["Meter", "Goes into", "What's added"].map((t) => h("th", null, t)), h("th", { class: "num" }, "Total now"), h("th", { class: "num" }, "Total after"))),
        h("tbody", null, p.meters.map((m) => h("tr", null, h("td", null, ROLES[m.role]), h("td", null, target(m), beside(m)),
          h("td", null, what(m), m.notes.map((n) => h("small", null, h("span", { class: "sign", "aria-hidden": "true" }, "⚠ "), `${n}.`))),
          h("td", { class: "num" }, this._amount(m.before, m.unit)), h("td", { class: "num" }, this._amount(m.target === "none" ? m.before : m.after, m.unit))))))),
      writes.length ? h("details", { open: this._open.preview, ontoggle: (ev) => { this._open.preview = ev.target.open; } }, h("summary", null, "Every month, before → after"),
        h("div", { class: "scroll" }, h("table", null, h("thead", null, h("tr", null, h("th", null, "Month"), writes.map((m) => h("th", { class: "num" }, `${ROLES[m.role]}, ${m.unit}`)))),
          h("tbody", null, months.map((k) => h("tr", null, h("td", null, this._month(k)), writes.map((m) => h("td", { class: "num" }, cell(m, k))))))))) : "",
      separate ? h("p", null, "Separate statistics start with “utility_history_assistant:”. Afterwards, add them to your Energy dashboard yourself, beside your sensors.") : "",
      h("p", { class: "quiet" }, "Your sensors' current readings don't change, only their history. Your Energy dashboard counts only the sensors it's set to use, so adding the history to others here doesn't count it twice. Costs are what your old Home Assistants worked out at the time, not what you were billed."),
      into.length ? h("p", { class: "quiet" }, `${into.reduce((n, x) => n + x.hours, 0).toLocaleString(this._lang())} hourly rows in all. More sensors take longer to write, and make the database bigger.`) : "",
      writes.length ? h("div", { class: "row" }, h("label", { class: "row" }, h("input", { type: "checkbox", checked: p.agreed, onchange: (ev) => { p.agreed = ev.target.checked; go.disabled = !p.agreed; } }), "I've made a backup of this Home Assistant, with its history"), go)
        : h("p", null, "There's nothing to add."));
  }

  _written(w, newest) {
    const undo = h("button", { onclick: () => undo.replaceWith(h("span", { class: "row" }, "Take this history out again?",
      h("button", { class: "main", onclick: (ev) => { ev.target.disabled = true; this._call("undo", { write: w.id }); } }, "Undo it"), h("button", { class: "plain", onclick: () => this._renderResults() }, "Keep it"))) }, "Undo");
    return h("div", { class: "source" }, h("div", { class: "grow" }, h("strong", null, this._time(w.at)),
      [...new Set(w.meters.map((m) => m.role))].map((role) => {
        const list = w.meters.filter((x) => x.role === role);
        const m = list[0];
        return h("div", { class: "quiet" }, `${ROLES[m.role]}: ${this._amount(m.amount, m.unit)}, ${this._date(m.from)} to ${this._date(m.to)}, into ${list.map((x) => x.statistic_id).join(", ")}`);
      })),
    newest ? undo : h("span", { class: "quiet" }, "Undo the newer one first"));
  }

  async _report() {
    const { text } = await this._call("report");
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    h("a", { href: url, download: "utility-history-report.txt" }).click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }
}

if (!customElements.get("utility-history-panel")) customElements.define("utility-history-panel", UtilityHistoryPanel);
