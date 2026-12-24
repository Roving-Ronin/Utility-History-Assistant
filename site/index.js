// Copyright (C) 2026 Roving Ronin
// SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
import { match } from "./match.js";
import { FOLDER, REPO, date, failed, h, link, load, meter } from "./page.js";

const MAIN = ["solar", "import", "export", "charge", "discharge", "house"];
const $ = (id) => document.getElementById(id);

function answer(data, name, platform) {
  const volume = /water|irrigation/.test(name) && !/energy|kwh/.test(name);
  const { role, sure, known } = match(data, name, platform || null, volume ? "volume" : "energy");
  if (role) return [meter(data, role), sure === "high" ? `Recognised: ${known.name}` : "A guess from its name"];
  if (known?.kind === "not_a_meter") return ["Not used", `${known.name} counts other sensors again`];
  if (known?.kind === "circuits") return ["You choose", `${known.name}: its circuits have your names`];
  if (known) return ["Not a whole-home meter", known.name];
  return ["Not recognised", "You'd choose its meter on UHA's page"];
}

function tester(data) {
  const names = $("names"), from = $("from"), result = $("result");
  for (const k of data.integrations) {
    if (k.platforms.length) from.append(h("option", { value: k.platforms[0] }, k.name));
  }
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

function state(data, known) {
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
  const groups = known.kind !== "meter" ? [] : [...MAIN, null].map((role) => [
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
        known.gone.includes(n) && " (older versions)")))))),
    known.kind === "meter" && known.names === "ending" && h("p", { class: "quiet" }, "The device's name comes before each of these."),
    known.kind === "meter" && h("p", { class: "quiet" }, "An n stands for a number, such as which inverter."));
}

function row(data, known) {
  const open = () => {
    const now = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", now);
    more.hidden = !now;
    if (now && !more.firstChild.firstChild) more.firstChild.append(details(data, known));
  };
  const button = h("button", { type: "button", "aria-expanded": "false", "aria-controls": `${known.id}-more`, onclick: open }, known.name);
  const more = h("tr", { id: `${known.id}-more`, hidden: true }, h("td", { colspan: MAIN.length + 3 }));
  const count = (role) => Object.values(known.sensors).filter((r) => r === role).length;
  const cells = known.kind === "meter"
    ? MAIN.map((role) => count(role)
      ? h("td", { class: "count" }, h("span", { class: `dot ${role}`, title: `${data.meters[role]}: ${count(role)} sensors` }, count(role)))
      : h("td", { class: "count quiet" }, h("span", { "aria-label": "none" }, "–")))
    : [h("td", { colspan: MAIN.length, class: "quiet" }, known.kind === "circuits"
      ? "You name its circuits, so the Energy dashboard or you say what they measure" : "Counts other sensors again, so UHA never uses it")];
  const version = data.status?.integrations[known.id]?.version || known.checked?.version;
  return [h("tr", { id: known.id }, h("th", { scope: "row" }, button), h("td", { class: "quiet" }, version && version !== "0.0.0" ? version : "–"), cells, h("td", {}, state(data, known))), more];
}

function integrations(data) {
  $("integrations").replaceChildren(h("table", { class: "matrix" },
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Integration"), h("th", { scope: "col" }, "Version"),
      MAIN.map((r) => h("th", { scope: "col", class: "count" }, data.meters[r])), h("th", { scope: "col" }, "Status"))),
    h("tbody", {}, data.integrations.map((k) => row(data, k)))));
  $("checked").textContent = data.status ? `Last checked against each project's source on ${date(data.status.checked)}.` : "";
  const wanted = document.getElementById(location.hash.slice(1));
  if (wanted?.matches("tr")) { wanted.querySelector("button")?.click(); wanted.scrollIntoView(); }
}

try {
  const data = await load();
  tester(data);
  integrations(data);
} catch (error) {
  failed($("integrations"), error);
}
