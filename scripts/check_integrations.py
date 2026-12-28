#!/usr/bin/env python3
# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Check the known integrations (one file each) against their latest source, and add what's new.

    python scripts/check_integrations.py                    # say what changed
    python scripts/check_integrations.py --write            # and update their files
    python scripts/check_integrations.py --write --report changes.md --only energy-manager

Reads each repository's latest commit with git, without running any of it, and collects the names of its energy sensors. A new sensor gets the role the integration's rules give it. One no rule
covers is listed as undecided, for a person: it's never guessed. A sensor that's gone stays in the file, because old
backups still have it. A role already in the file is never changed. Exit code 1: something couldn't be checked.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from fnmatch import fnmatch
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "custom_components" / "utility_history_assistant"))

from engine.matching import KNOWN_FOLDER, canonical, load_known, rule_role  # noqa: E402  (needs the path above)

MAX_FILE = 5 * 1024**2
NAME = re.compile(r"[a-z0-9_]{1,120}")
#: Fewer than this share of the sensors known before means the reader no longer understands the source
ENOUGH = 0.5
#: Where fetch() puts the release tags, for a project whose files don't say its version
TAGS = "refs/tags"
NOT_SENSORS = ("manifest", "version", "releases")


class CheckFailed(Exception):
    """An integration that couldn't be checked, and why."""


# --- Fetching

def _git(*args: str) -> bytes:
    """Run git, asking nobody for a password."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    try:
        return subprocess.run(["git", *args], env=env, check=True, capture_output=True, timeout=600).stdout  # noqa: S603, S607
    except subprocess.CalledProcessError as err:
        raise CheckFailed(f"git {args[0]}: {err.stderr.decode('utf-8', 'replace').strip()[-200:]}") from err
    except subprocess.TimeoutExpired as err:
        raise CheckFailed(f"git {args[0]} took too long") from err


def fetch(known: dict) -> tuple[str, dict[str, str]]:
    """The latest commit, and the text of the files this integration is read from. Nothing is checked out."""
    url = known["repository"]
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", url) or not re.fullmatch(r"\w[\w./-]*", known["branch"]):
        raise CheckFailed(f"not a GitHub repository and branch: {url} {known['branch']}")
    with tempfile.TemporaryDirectory() as folder:
        _git("clone", "--quiet", "--bare", "--depth", "1", "--filter=blob:none",
             "--branch", known["branch"], "--", url, folder)
        commit = _git("-C", folder, "rev-parse", "HEAD").decode().strip()
        listing = []  # sizes would download every file, so they're checked on reading
        for line in _git("-C", folder, "ls-tree", "-r", "-z", "HEAD").decode("utf-8", "replace").split("\0"):
            about, _, name = line.partition("\t")
            if about.startswith("100"):  # a plain file, not a link or a submodule
                blob = about.split()[2]
                listing.append((name, lambda blob=blob: _git("-C", folder, "cat-file", "blob", blob)))
        files = pick(known, listing)
        if any(how["as"] == "releases" for how in known["read"]):
            files[TAGS] = _git("ls-remote", "--tags", "--refs", "--", url).decode("utf-8", "replace")
        return commit, files


def from_folder(known: dict, folder: Path) -> tuple[str, dict[str, str]]:
    """The same from a checkout on disk (for trying a reader, and the tests)."""
    return "0" * 40, pick(known, ((p.relative_to(folder).as_posix(), p.read_bytes)
                                  for p in sorted(folder.rglob("*")) if p.is_file() and ".git" not in p.parts))


def pick(known: dict, files) -> dict[str, str]:
    """Only the files named in the integration's "read"."""
    wanted = [g for how in known["read"] for g in (*how["files"], *filter(None, [how.get("names_from"), how.get("values_from")]))]
    picked = {}
    for name, read in files:
        if any(fnmatch(name, glob) and name.count("/") == glob.count("/") for glob in wanted):
            if len(data := read()) > MAX_FILE:
                raise CheckFailed(f"{name} is bigger than expected")
            picked[name] = data.decode("utf-8", "replace")
    return picked


# --- Readers: each takes the files' text and returns sensor names. Nothing is ever run.

def slug(text: str) -> str:
    """As Home Assistant makes an entity ID from a name (plain letters are all these projects use)."""
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", text.lower())).strip("_")


def _word(node: ast.AST | None) -> str | None:
    """SensorDeviceClass.ENERGY -> ENERGY, rn.DAILY_YIELD -> DAILY_YIELD, "text" -> text."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _calls(text: str):
    """Every call's keyword arguments."""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call):
            yield {k.arg: k.value for k in node.keywords if k.arg}


def _counts_energy(call: dict) -> bool:
    if (_word(call.get("device_class")) or "").upper() != "ENERGY":
        return False
    if "state_class" not in call:
        return True
    return (_word(call["state_class"]) or "").upper().startswith("TOTAL")


def descriptions(files: dict[str, str], how: dict) -> set[str]:
    """Entity descriptions: the entity's own name, after its device's (plant, inverter ...) when its key has one.

    by: another argument to read the name from (key, legacy_name ...). values_from: the file with the class of
    constants its names are in.
    """
    names, values = {}, {}
    if source := how.get("values_from"):
        values = {t.id: _word(node.value) for node in ast.walk(ast.parse(files[source]))
                  if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}
    if source := how.get("names_from"):
        names = {k: v.get("name", "") for k, v in json.loads(files[source])["entity"]["sensor"].items()}
        for key, text in names.items():  # "[%key:component::x::entity::sensor::other::name%]": the same as another
            if same := re.fullmatch(r"\[%key:component::\w+::entity::sensor::(\w+)::name%\]", text):
                names[key] = names.get(same[1], "")
    found = set()
    for text in _texts(files, how):
        for call in _calls(text):
            if not _counts_energy(call):
                continue
            if by := how.get("by"):
                found.add(slug(_word(call.get(by)) or ""))
                continue
            key = (_word(call.get("key")) or "").lower()
            own = _word(call.get("name"))
            own = values.get(own, own) or names.get((_word(call.get("translation_key")) or key).lower()) or key
            device = re.match(r"(plant|inverter|ac_charger|dc_charger|pv_string)_", key)
            found.add(slug(f"{device[1]} {own}" if device and not names else own))
    return found


def object_ids(files: dict[str, str], how: dict) -> set[str]:
    """object_id=f"{prefix}_{plant}_name": sigen, then n for every other number."""
    found = set()
    for text in _texts(files, how):
        for call in _calls(text):
            value = call.get("object_id")
            if not isinstance(value, ast.JoinedStr):
                continue
            name = "".join(str(p.value) if isinstance(p, ast.Constant) else "\0" for p in value.values)
            name = name.replace("\0", "sigen", 1).replace("\0", "n")
            if _counts_energy(call) or ("device_class" not in call and re.search(r"_(energy|generation|production|consumption)$", name)):
                found.add(name)
    return found


class _Loader(yaml.SafeLoader):
    """Home Assistant's own tags (!secret, !include ...) read as nothing."""


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _yaml(text: str):
    """Read YAML as data. Home Assistant accepts tabs before a comment; this parser doesn't."""
    return yaml.load(text.expandtabs(), Loader=_Loader)  # noqa: S506 a SafeLoader


def ha_yaml(files: dict[str, str], how: dict) -> set[str]:
    """YAML: Home Assistant's modbus, MQTT and template sensors of energy, integral helpers, and Solarman's definitions."""
    found = set()

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        if not isinstance(node, dict):
            return
        energy = (node.get("device_class") or node.get("class")) == "energy" and str(node.get("state_class", "")).startswith("total")
        integral = node.get("platform") == "integration" and "source" in node
        if node.get("name") and (energy or integral):
            entity = node.get("default_entity_id")
            found.add(str(entity).partition(".")[2] if entity else slug(str(node["name"])))
        for item in node.values():
            walk(item)

    for text in _texts(files, how):
        walk(_yaml(text))
    return found


def utility_meters(files: dict[str, str], how: dict) -> set[str]:
    """Utility meters, less those that count money."""
    return {
        str(key) for text in _texts(files, how) for key in (_yaml(text) or {})
        if not re.search(r"cost|profit|price", str(key))
    }


def constant(files: dict[str, str], how: dict) -> set[str]:
    """A list of names in one constant."""
    for text in _texts(files, how):
        for node in ast.parse(text).body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == how["constant"] for t in node.targets):
                return {str(v) for v in ast.literal_eval(node.value)}
    return set()


def calls(files: dict[str, str], how: dict) -> set[str]:
    """The name at one position in every call of a kind: Energy4("e_total", 35191, "Total PV Generation", ...)."""
    found = set()
    for text in _texts(files, how):
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "").startswith(how["call"]) \
                    and len(node.args) > how["at"] and (name := _word(node.args[how["at"]])):
                found.add(slug(name))
    return found


def translations(files: dict[str, str], how: dict) -> set[str]:
    """The English names of the sensors whose translation key matches."""
    return {
        slug(value["name"]) for text in _texts(files, how)
        for key, value in json.loads(text)["entity"]["sensor"].items() if re.search(how["match"], key) and "name" in value
    }


READERS = {f.__name__: f for f in (descriptions, object_ids, ha_yaml, utility_meters, constant, calls, translations)}


def newest_release(tags: str) -> str | None:
    """The newest full release among git's tags: not betas, or tags for something else."""
    found = re.findall(r"refs/tags/(v\d+|v?\d+(?:\.\d+)+)$", tags, re.MULTILINE)
    return max(found, key=lambda tag: [int(n) for n in tag.lstrip("v").split(".")], default=None)


def _texts(files: dict[str, str], how: dict) -> list[str]:
    return [text for name, text in files.items() if any(fnmatch(name, glob) for glob in how["files"])]


def version_in(files: dict[str, str], known: dict) -> str | None:
    """Its version: the newest release tag when it's read that way, or what its files say."""
    for how in known["read"]:
        if how["as"] == "releases" and (release := newest_release(files.get(TAGS, ""))):
            return release
    for how in known["read"]:
        if how["as"] in ("manifest", "version") and (texts := _texts(files, how)) and "version" in (data := json.loads(texts[0])):
            return str(data["version"])[:40]
    return None


# --- Comparing

def check(known: dict, commit: str, files: dict[str, str], today: str) -> list[str]:
    """Bring one integration up to date. Returns what changed, as Markdown lines."""
    found, version, released = set(), None, None
    for how in known["read"]:
        if how["as"] == "releases":
            released = newest_release(files.get(TAGS, ""))
            continue
        texts = _texts(files, how)
        if not texts:
            raise CheckFailed(f"no {', '.join(how['files'])} in the repository any more")
        if how["as"] == "manifest":
            manifest = json.loads(texts[0])
            version = str(manifest["version"])[:40] if "version" in manifest else None
            if manifest.get("domain") not in known["platforms"]:
                raise CheckFailed(f"its domain is now {str(manifest.get('domain'))[:60]!r}")
        elif how["as"] == "version":
            version = str(json.loads(texts[0])["version"])[:40]
        else:
            found |= READERS[how["as"]](files, how)
    lines = []
    # Without a reader for its sensors, only its version is followed
    reads_sensors = any(how["as"] not in NOT_SENSORS for how in known["read"])
    if reads_sensors:
        found = {canonical(name) for name in found if NAME.fullmatch(name)}
        now = {n for n in known["sensors"] if n not in known["gone"]}
        if not found or len(found & now) < ENOUGH * len(now):
            raise CheckFailed(f"only {len(found & now)} of its {len(now)} known sensors were found: "
                              "its source changed shape, so scripts/check_integrations.py needs a look")
        for name in list(known["undecided"]):  # a rule added since then may cover it
            covered, role = rule_role(known, name)
            if covered:
                known["sensors"][name] = role
                known["undecided"].remove(name)
                lines.append(f"- Decided: `{name}` → {f'**{role}**' if role else 'not a whole-home meter'}")
        for name in sorted(found - set(known["sensors"])):
            covered, role = rule_role(known, name)
            known["sensors"][name] = role
            if not covered:
                known["undecided"].append(name)
            lines.append(f"- New: `{name}` → " + (
                "**undecided: no rule covers it**" if not covered else f"**{role}**" if role else "not a whole-home meter"))
        lines += [f"- Gone, kept for old backups: `{name}`" for name in sorted(now - found)]
        lines += [f"- Back: `{name}`" for name in sorted(found & set(known["gone"]))]
        known["gone"] = sorted(set(known["sensors"]) - found)
        known["sensors"] = dict(sorted(known["sensors"].items()))
        known["undecided"].sort()
    before = known["checked"] or {}
    # The file changes only when its sensors did, as each change to a file is a pull request to read
    if lines or not before:
        version = released or version
        known["checked"] = {"date": today, "commit": commit, **({"version": version} if version is not None else {})}
    elif not reads_sensors and version is not None and not released and version != before.get("version"):
        # Nobody has looked at its sensors: the website says so, until someone runs this with --only and --write
        lines.append(f"- Version `{slug_version(before.get('version'))}` → `{slug_version(version)}`: its sensors aren't read")
    return lines


def slug_version(text: str | None) -> str:
    """A version safe to show."""
    return re.sub(r"[^\w.+-]", "", text or "unknown")


def as_json(data: dict) -> str:
    """JSON a person can read and edit: short lists (a rule, the file names) stay on one line."""
    def one_line(match):
        short = " ".join(match[0].split()).replace("[ ", "[").replace(" ]", "]")
        return short if len(short) <= 110 else match[0]

    text = json.dumps(data, indent=2, ensure_ascii=False)
    # Lists of plain values only: strings with brackets in them (patterns) are matched whole
    item = r'(?:"(?:[^"\\]|\\.)*"|null|true|false|-?\d+)'
    return re.sub(rf"\[\s*{item}(?:\s*,\s*{item})*\s*\]", one_line, text) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Check every integration, or the ones asked for."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--write", action="store_true", help="update the files of those that changed")
    parser.add_argument("--tidy", action="store_true", help="only lay out the files as this script writes them")
    parser.add_argument("--only", nargs="+", metavar="NAME", help="check only these (their file names, without .json)")
    parser.add_argument("--report", type=Path, help="write what changed to this Markdown file")
    parser.add_argument("--status", type=Path, help="write how each one compares to this JSON file, for the website")
    parser.add_argument("--folder", type=Path, help="read a checkout instead of GitHub (with one --only)")
    parser.add_argument("--known", type=Path, default=KNOWN_FOLDER, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    integrations = load_known(args.known)
    if unknown := set(args.only or []) - {k["id"] for k in integrations}:
        parser.error(f"not in index.json: {', '.join(sorted(unknown))}")
    if args.folder and len(args.only or []) != 1:
        parser.error("--folder needs one --only")
    if args.tidy:
        for known in integrations:
            path = args.known / f"{known.pop('id')}.json"
            path.write_text(as_json(known), encoding="utf-8")
        return 0
    today = datetime.now(UTC).date().isoformat()
    report, failed, status = [], 0, {}
    for known in integrations:
        if args.only and known["id"] not in args.only:
            continue
        fresh = json.loads(json.dumps(known))
        try:
            commit, files = from_folder(fresh, args.folder) if args.folder else fetch(fresh)
            lines = check(fresh, commit, files, today)
        except (CheckFailed, SyntaxError, ValueError, KeyError, yaml.YAMLError) as err:
            failed += 1
            status[known["id"]] = {"state": "failed"}
            print(f"::warning::{known['name']}: {" ".join(str(err).split())[:300]}")
            report += [f"### {known['name']}", "", "Couldn't be checked: see the workflow's log.", ""]
            continue
        version = version_in(files, fresh) or (fresh["checked"] or {}).get("version")
        status[known["id"]] = {"state": "changed" if lines else "current", "commit": commit, "version": version,
                               "changes": [re.sub(r"^- |[`*]", "", line) for line in lines]}
        print(f"{known['name']}: {len(lines)} change(s), {len(fresh.get('sensors', {}))} sensors known")
        if lines:
            print("\n".join(lines))
        if lines and args.only and fresh == known:  # a person looked at this one
            fresh["checked"] = {**fresh["checked"], "date": today, "commit": commit, "version": version}
        if lines and fresh != known:
            report += [f"### [{known['name']}]({known['repository']})", "", *lines, ""]
        if args.write and fresh != known:
            (args.known / f"{fresh.pop('id')}.json").write_text(as_json(fresh), encoding="utf-8")
    if args.status:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        args.status.write_text(json.dumps({"checked": now, "integrations": status}, indent=2), encoding="utf-8")
    if args.report:
        args.report.write_text("\n".join(report), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
