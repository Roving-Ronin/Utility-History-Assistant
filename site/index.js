// Copyright (C) 2026 Roving Ronin
// SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
import { match } from "./match.js";
import { FOLDER, REPO, date, failed, h, link, load, meter } from "./page.js";

const MAIN = ["solar", "import", "export", "charge", "discharge", "house"];
const $ = (id) => document.getElementById(id);

function answer(data, name, platform) {
  const volume = /water|irrigation/.test(name) && !/energy|kwh/.test(name);
  const { role, sure, known } = match(data, name, platform || null, volume ? "volume" : "energy");
  if (role) return [meter(data, role), sure === "high" ? `Recognised: ${known.name}` : known ? `Usually this, with ${known.name}: check it` : "A guess from its name"];
  if (known) return ["Not a whole-home meter", known.name];
  return ["Not recognised", "You'd choose its meter on UHA's page"];
}

function tester(data) {
  const names = $("names"), from = $("from"), result = $("result");
  // Two can share a domain (Solarman's): one entry for both
  const domains = Object.fromEntries([...data.sorted].reverse().filter((k) => k.platforms.length).map((k) => [k.platforms[0], k.name]));
  for (const [domain, name] of Object.entries(domains).reverse()) from.append(h("option", { value: domain }, name));
  const update = () => {
    const lines = [...new Set(names.value.split(/[\s,;]+/).filter(Boolean))].slice(0, 500);
    result.replaceChildren(lines.length ? h("table", {},
      h("thead", {}, h("tr", {}, ["Sensor", "Meter", "Why"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", {}, lines.map((name) => {
        const [what, why] = answer(data, name.toLowerCase(), from.value);
        return h("tr", {}, h("td", { class: "id" }, name), h("td", {}, what), h("td", { class: "quiet" }, why));
      }))) : h("p", { class: "quiet" }, "Paste sensor names, and each one's meter shows here."));
  };
  names.addEventListener("input", update);
  from.addEventListener("change", update);
  update();
}

// Not an integration: files from the network or retailer, read by engine/meterdata.py
const METER_DATA = { id: "meter-data", name: "Electricity meter data (NEM12), Australia", platforms: [], sensors: { grid_import: "import", grid_export: "export" }, files: true };

function meterData() {
  return h("div", { class: "more" },
    h("p", {}, "Grid import and export for times no Home Assistant recorded, from the meter you're billed on. It's also a check on what your sensors recorded."),
    h("h4", {}, "How to get it"),
    h("p", {}, "Ask your electricity network (the company that owns the poles and wires, or DNSP) or your retailer for your interval meter data. Many have an online form or a download in your account. Ask soon: it often goes back only about two years."),
    h("h4", {}, "What it reads"),
    h("ul", {}, h("li", {}, "NEM12 files, with 5, 15 or 30-minute readings"), h("li", {}, "The detailed .csv some networks offer beside it, with an Interval column and one for each register, such as E1 (kWh)")),
    h("h4", {}, "What it doesn't have"),
    h("p", {}, "Solar production, batteries and house use aren't in it: the meter only sees what crosses the grid connection. A meter read every few months (NEM13) can't be used."),
    h("p", { class: "quiet" }, "Add the file on the Utility History page in Home Assistant, not here. It holds your NMI and when you're home, so never post it publicly."));
}

function state(data, known) {
  if (known.files) return [h("span", { class: "state good" }, "Built in")];
  const now = data.status?.integrations[known.id];
  if (!now) return [h("span", { class: "quiet" }, "Not checked yet")];
  if (now.state === "failed") return [h("span", { class: "state bad" }, "Couldn't be read"), " UHA uses what it knew before"];
  if (now.state === "changed") return [h("span", { class: "state new" }, "Changes waiting"), " to be reviewed"];
  if (known.undecided?.length) return [h("span", { class: "state new" }, `${known.undecided.length} undecided`)];
  return [h("span", { class: "state good" }, "Up to date")];
}

function details(data, known) {
  const now = data.status?.integrations[known.id];
  const commit = now?.commit || known.checked?.commit;
  const groups = [...MAIN, null].map((role) => [
    role, Object.keys(known.sensors).filter((n) => known.sensors[n] === role && !known.undecided.includes(n))])
    .concat([["undecided", known.undecided]]).filter(([, names]) => names.length);
  return h("div", { class: "more" },
    known.notes && h("p", {}, known.notes),
    h("p", {}, link(known.repository, "Its source"), commit && ["Checked against ", link(`${known.repository}/commit/${commit}`, commit.slice(0, 7))],
      link(`${REPO}/blob/main/${FOLDER}/${known.id}.json`, "Its file in UHA"), h("span", {}, `Licence: ${known.licence}`)),
    now?.changes?.length > 0 && [h("h4", {}, "Waiting to be reviewed"), h("ul", {}, now.changes.map((c) => h("li", {}, c)))],
    h("div", { class: "groups" }, groups.map(([role, names]) => h("section", {},
      h("h4", {}, role === "undecided" ? "Undecided: its source doesn't say" : role ? meter(data, role) : "Not whole-home meters"),
      h("ul", { class: "names" }, names.map((n) => h("li", { class: known.gone.includes(n) && "gone" }, n,
        (known.usually || []).includes(n) && " (usually)", known.gone.includes(n) && " (older versions)")))))),
    known.names === "ending" && h("p", { class: "quiet" }, "The device's name comes before each of these."),
    h("p", { class: "quiet" }, "An n stands for a number, such as which inverter."));
}

function row(data, known) {
  const open = () => {
    const now = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", now);
    more.hidden = !now;
    if (now && !more.firstChild.firstChild) more.firstChild.append(known.files ? meterData() : details(data, known));
  };
  const button = h("button", { type: "button", "aria-expanded": "false", "aria-controls": `${known.id}-more`, onclick: open }, known.name);
  const more = h("tr", { id: `${known.id}-more`, hidden: true }, h("td", { colspan: MAIN.length + 3 }));
  const count = (role) => Object.values(known.sensors).filter((r) => r === role).length;
  const cells = MAIN.map((role) => count(role)
      ? h("td", { class: "count" }, h("span", { class: `dot ${role}`, title: known.files ? data.meters[role] : `${data.meters[role]}: ${count(role)} sensors` }, known.files ? "✓" : count(role)))
      : h("td", { class: "count quiet" }, h("span", { "aria-label": "none" }, "–")));
  const version = data.status?.integrations[known.id]?.version || known.checked?.version;
  return [h("tr", { id: known.id }, h("th", { scope: "row" }, button), h("td", { class: "quiet" }, version && version !== "0.0.0" ? version : "–"), cells, h("td", {}, state(data, known))), more];
}

function integrations(data) {
  $("integrations").replaceChildren(h("table", { class: "matrix" },
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Integration"), h("th", { scope: "col" }, "Version"),
      MAIN.map((r) => h("th", { scope: "col", class: "count" }, data.meters[r])), h("th", { scope: "col" }, "Status"))),
    h("tbody", {}, data.listed.map((k) => row(data, k)))));
  $("checked").textContent = data.status ? `Last checked against each project's source on ${date(data.status.checked)}.` : "";
  const wanted = document.getElementById(location.hash.slice(1));
  if (wanted?.matches("tr")) { wanted.querySelector("button")?.click(); wanted.scrollIntoView(); }
}

try {
  const data = await load();
  // Sigenergy first (maintainer, 2026-12-25), then by name. The file's own order decides which one is matched
  const sigenergy = (k) => /^sigenergy/i.test(k.name);
  const order = (list) => list.sort((a, b) => sigenergy(b) - sigenergy(a) || a.name.localeCompare(b.name, "en", { sensitivity: "base" }));
  data.sorted = order([...data.integrations]);
  data.listed = order([...data.integrations, METER_DATA]);
  tester(data);
  integrations(data);
} catch (error) {
  failed($("integrations"), error);
}
