// Copyright (C) 2026 Roving Ronin
// SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
import { asJson, canonical, match } from "./match.js";
import { FOLDER, REPO, failed, h, link, load } from "./page.js";

const form = document.getElementById("form");
const out = document.getElementById("out");
const meters = document.getElementById("meters");
const chosen = new Map(); // sensor name -> meter, kept while the names above are edited
const get = (name) => form.elements[name].value.trim();

function sensorNames() {
  return [...new Set(get("sensors").toLowerCase().split(/[\s,;]+/).filter(Boolean).map((n) => canonical(n.replace(/^sensor\./, ""))))];
}

function drawMeters(data) {
  meters.replaceChildren(...sensorNames().map((name) => {
    const guess = match(data, name).role;
    const select = h("select", { "aria-label": `Meter for ${name}`, onchange: () => { chosen.set(name, select.value); draw(data); } },
      h("option", { value: "" }, "Choose"), Object.entries(data.meters).map(([role, text]) => h("option", { value: role }, text)),
      h("option", { value: "none" }, "Not a whole-home meter"));
    select.value = chosen.get(name) || "";
    return h("div", { class: "pick" }, h("span", { class: "id" }, name), select,
      h("small", { class: "quiet" }, guess ? `Its name suggests ${data.meters[guess].toLowerCase()}` : ""));
  }));
}

function build(data) {
  const problems = [];
  const need = (ok, text) => { if (!ok) problems.push(text); };
  const kind = get("kind"), repository = get("repository").replace(/(\.git)?\/*$/, "");
  const domain = get("domain"), file = get("file");
  const names = kind === "meter" ? sensorNames() : [];
  need(get("name"), "Give the integration's name.");
  need(/^[a-z0-9]+(-[a-z0-9]+)*$/.test(file) && file !== "index", "Name the file with small letters, numbers and hyphens, such as solar-edge.");
  need(/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/.test(repository), "Give the repository's GitHub address, such as https://github.com/owner/project.");
  need(/^\w[\w./-]*$/.test(get("branch")), "Give the repository's main branch.");
  need(!domain || /^[a-z0-9_]+$/.test(domain), "A domain has only small letters, numbers and underscores.");
  need(kind === "meter" || domain, "Give its domain: it's how these sensors are recognised.");
  if (kind === "meter") {
    need(names.length, "List its energy sensors.");
    const bad = names.filter((n) => !/^[a-z0-9_]{1,120}$/.test(n));
    need(!bad.length, `These aren't sensor names: ${bad.slice(0, 3).join(", ")}.`);
    const left = names.filter((n) => !chosen.get(n)).length;
    need(!left, `Choose a meter for ${left === 1 ? "1 more sensor" : `${left} more sensors`}.`);
    need(domain || get("names") === "whole", "Without a domain, only whole names can be recognised.");
    need(get("reader") === "" || get("path"), "Say which file lists its sensors, or choose \"I'm not sure\".");
  }
  const twin = data.integrations.find((k) => k.id === file || (domain && k.platforms.includes(domain)));
  const read = [];
  if (kind === "meter" && get("reader") && get("path")) read.push({ files: [get("path")], as: get("reader") });
  if (domain && get("manifest")) read.push({ files: [get("manifest")], as: "manifest" });
  const entry = { name: get("name"), repository, branch: get("branch"), licence: get("licence") || "Unknown" };
  if (get("notes")) entry.notes = get("notes").replace(/\s+/g, " ");
  Object.assign(entry, { kind, platforms: domain ? [domain] : [] });
  if (kind === "meter") Object.assign(entry, { names: get("names"), rules: [] });
  Object.assign(entry, { read, checked: null });
  if (kind === "meter") {
    Object.assign(entry, { undecided: [], gone: [],
      sensors: Object.fromEntries(names.toSorted().map((n) => [n, chosen.get(n) === "none" ? null : chosen.get(n) || null])) });
  }
  return { problems, twin, file: `${file || "new"}.json`, text: asJson(entry),
    index: JSON.stringify({ file: `${file}.json`, name: entry.name, repository }, null, 2) };
}

function copy(text) {
  const button = h("button", { type: "button", class: "second", onclick: async () => {
    try { await navigator.clipboard.writeText(text); button.textContent = "Copied"; } catch { button.textContent = "Select the text and copy it"; }
  } }, "Copy");
  return button;
}

function draw(data) {
  const made = build(data);
  const url = `${REPO}/new/main/${FOLDER}?filename=${encodeURIComponent(made.file)}&value=${encodeURIComponent(made.text)}`;
  const long = url.length > 7500; // GitHub refuses longer addresses
  out.replaceChildren(...[
    made.twin && h("p", { class: "error" }, `UHA already knows this one: ${made.twin.name}. `, link(`${REPO}/edit/main/${FOLDER}/${made.twin.id}.json`, "Change its file"), " instead."),
    made.problems.length > 0 && h("div", {}, h("h3", {}, "Still needed"), h("ul", {}, made.problems.map((p) => h("li", {}, p)))),
    !made.problems.length && !made.twin && h("ol", {},
      h("li", {}, h("p", {}, "Open the new file on GitHub, check it, then choose “Propose changes”. GitHub makes your own copy of the repository for it."),
        h("p", {}, h("a", { class: "button", href: long ? `${REPO}/new/main/${FOLDER}?filename=${encodeURIComponent(made.file)}` : url }, "Open the file on GitHub")),
        long && h("p", {}, "This one is too long to fill in for you: copy the file below and paste it there.")),
      h("li", {}, h("p", {}, "On the same branch, add this to index.json, or say in the pull request that you haven't and the maintainer will. Until then its tests fail."),
        h("pre", { tabindex: "0" }, made.index), copy(made.index))),
    h("h3", {}, made.file), h("pre", { tabindex: "0" }, made.text), !made.problems.length && copy(made.text),
  ].filter(Boolean));
}

const copyButton = document.getElementById("copy");
copyButton.addEventListener("click", async () => {
  try {
    const answer = await fetch("add-integration.md");
    if (!answer.ok) throw new Error(answer.status);
    // Without the lines that only mean something to a skill
    const text = (await answer.text()).replace(/^---\n[\s\S]*?\n---\n+/, "");
    const wanted = `${text}\n## The integration to add\n\nIts GitHub address: `;
    try {
      await navigator.clipboard.writeText(wanted);
      copyButton.textContent = "Copied: paste it into Claude";
    } catch { // no clipboard: show it instead
      const box = document.getElementById("instructions");
      box.value = wanted;
      box.hidden = false;
      box.select();
      copyButton.textContent = "Copy the selected text";
    }
  } catch (error) {
    console.error(error);
    copyButton.textContent = "Couldn't load them: use Download";
  }
});

try {
  const data = await load();
  const refresh = (event) => {
    const { name } = event?.target || {};
    if (name === "domain") form.elements.manifest.value = get("domain") && `custom_components/${get("domain")}/manifest.json`;
    if (name === "name" && !form.elements.file.dataset.typed) {
      form.elements.file.value = get("name").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    }
    if (name === "file") form.elements.file.dataset.typed = "yes";
    for (const part of form.querySelectorAll("[data-for=meter]")) part.hidden = get("kind") !== "meter";
    form.querySelector("[data-for=path]").hidden = !get("reader");
    if (!event || name === "sensors") drawMeters(data);
    draw(data);
  };
  form.addEventListener("input", refresh);
  form.addEventListener("submit", (event) => event.preventDefault());
  refresh();
} catch (error) {
  failed(out, error);
}
