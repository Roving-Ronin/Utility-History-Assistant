// Copyright (C) 2026 Roving Ronin
// SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
// Which meter a sensor was, by the same steps as engine/matching.py (tests/test_site.py compares the two), and the
// integration files laid out as scripts/check_integrations.py writes them.

export const canonical = (name) => name.replace(/\d+(?=_)/g, "n");

function listed(known, name) {
  const sensors = known.sensors || {};
  for (const text of [canonical(name), canonical(name).replace(/_\d$/, "")]) {
    if (Object.hasOwn(sensors, text)) return text;
    if (known.names === "ending") {
      const parts = text.split("_");
      for (let start = 1; start < parts.length; start++) {
        const ending = parts.slice(start).join("_");
        if (Object.hasOwn(sensors, ending)) return ending;
      }
    }
  }
  return null;
}

function findKnown(all, platform, name) {
  const same = all.filter((k) => platform && k.platforms.includes(platform));
  return same.find((k) => listed(k, name)) || same[0]
    || all.find((k) => k.names === "whole" && listed(k, name))
    || all.find((k) => k.hint && new RegExp(k.hint).test(name))
    || null;
}

function knownRole(known, name, platform) {
  const certain = known.names === "whole" || known.platforms.includes(platform);
  const found = certain && listed(known, name);
  if (found && !known.undecided.includes(found)) return [true, known.sensors[found], (known.usually || []).includes(found)];
  for (const [pattern, role] of known.rules) if (new RegExp(pattern).test(name)) return [true, role, false];
  return [false, null, false];
}

/** {role, sure: "high" | "low" | "", known}: what the page says without the Energy dashboard's settings. */
export function match(data, sensor, platform = null, kind = "energy") {
  const name = sensor.replace(/^[^.:]*[.:]/, "").toLowerCase();
  const known = findKnown(data.integrations, platform, name);
  const exact = known?.names === "whole" && Boolean(listed(known, name));
  if (kind === "energy" && known && (exact || !data.derived.includes(platform))) {
    const [covered, role, usually] = knownRole(known, name, platform);
    if (covered) return { role, sure: !role ? "" : usually ? "low" : "high", known };
  }
  if (!known && !data.skip.includes(platform) && !new RegExp(data.part).test(name)) {
    for (const [pattern, role, of] of data.generic) {
      if ((of === "any" || of === kind) && new RegExp(pattern).test(name)) return { role, sure: "low", known };
    }
  }
  return { role: null, sure: "", known };
}

/** As as_json in scripts/check_integrations.py: short lists stay on one line. */
export function asJson(value) {
  const item = String.raw`(?:"(?:[^"\\]|\\.)*"|null|true|false|-?\d+)`;
  const list = new RegExp(String.raw`\[\s*${item}(?:\s*,\s*${item})*\s*\]`, "g");
  return JSON.stringify(value, null, 2).replace(list, (text) => {
    const short = text.trim().split(/\s+/).join(" ").replaceAll("[ ", "[").replaceAll(" ]", "]");
    return [...short].length <= 110 ? short : text;
  }) + "\n";
}
