// Copyright (C) 2026 Roving Ronin
// SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
// What both pages share. Text always goes in as text, never as HTML.

export const REPO = "https://github.com/Roving-Ronin/Utility-History-Assistant";
export const FOLDER = "custom_components/utility_history_assistant/integrations";

export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === false || value == null) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(3).filter((c) => c != null && c !== false));
  return node;
}

export const link = (href, ...text) => h("a", { href }, ...text);

export function meter(data, role) {
  return h("span", { class: `meter ${role}` }, data.meters[role]);
}

export function date(text) {
  return new Date(text).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export async function load() {
  const answer = await fetch("data.json");
  if (!answer.ok) throw new Error(`data.json: ${answer.status}`);
  return answer.json();
}

export function failed(where, error) {
  console.error(error);
  where.replaceChildren(h("p", { class: "error" }, "The integrations couldn't be loaded. Reload the page, or see them ",
    link(`${REPO}/tree/main/${FOLDER}`, "on GitHub"), "."));
}
