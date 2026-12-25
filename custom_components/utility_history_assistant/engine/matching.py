# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Working out which meter each sensor measured."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .model import SYMBOLS, Source

#: The integrations this knows, where their source is, and what each of their sensors measures: see integrations/README.md
KNOWN_FOLDER = Path(__file__).parent.parent / "integrations"


def load_known(folder: Path = KNOWN_FOLDER) -> list[dict]:
    """Read the known integrations, in index.json's order: one file each, whose name is its id."""
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    return [
        {"id": Path(entry["file"]).stem, **json.loads((folder / entry["file"]).read_text(encoding="utf-8"))}
        for entry in index["integrations"]
    ]


KNOWN = load_known()

#: Count what other sensors already counted (each device's share, a battery's life, bills), so never a meter
NOT_METERS = {"battery_ledger", "home_energy_advisor", "utility_bill_assistant", "utility_history_assistant", "utility_tariff_assistant"}


def canonical(name: str) -> str:
    """A sensor name with the numbers inside it (which plant, which inverter) as n, as the file has them."""
    return re.sub(r"\d+(?=_)", "n", name)


def rule_role(known: dict, name: str) -> tuple[bool, str | None]:
    """Whether a rule covers this name, and the role it gives (None: not a whole-home meter)."""
    for pattern, role in known["rules"]:
        if re.search(pattern, name):
            return True, role
    return False, None


def listed(known: dict, name: str) -> str | None:
    """The sensor in the file that this is, if any. Home Assistant adds _2 to a name already taken."""
    sensors = known.get("sensors") or {}
    for text in (canonical(name), re.sub(r"_\d$", "", canonical(name))):
        if text in sensors:
            return text
        if known.get("names") == "ending":
            parts = text.split("_")
            for start in range(1, len(parts)):  # longest first
                if (ending := "_".join(parts[start:])) in sensors:
                    return ending
    return None


def find_known(platform: str | None, name: str) -> dict | None:
    """The integration a sensor belongs to: by its platform, then its exact name, then what its names look like."""
    same = [known for known in KNOWN if platform in known["platforms"]]  # two can share one, such as Solarman's
    if same:
        return next((known for known in same if listed(known, name)), same[0])
    for known in KNOWN:
        if known["names"] == "whole" and listed(known, name):
            return known
    for known in KNOWN:
        if known.get("hint") and re.search(known["hint"], name):
            return known
    return None


def known_role(known: dict, name: str, platform: str | None) -> tuple[bool, str | None, bool]:
    """As rule_role, with the file's own answer for a sensor it lists first, and whether that's only usually right.

    An ending ("consumption") only says which sensor it is when the integration is certain.
    """
    certain = known.get("names") == "whole" or platform in known["platforms"]
    if certain and (found := listed(known, name)) and found not in known["undecided"]:
        return True, known["sensors"][found], found in known.get("usually", ())
    return *rule_role(known, name), False


#: One phase, battery module or short interval is never the whole meter
PART = re.compile(r"phase_?[abc123](_|$)|module_\d|_\d+_minutes|hourly|self_consumption|untracked")

GENERIC = [
    (r"(power_)?meter_exported(_\d+)?$", "export", "energy"),
    (r"(power_)?meter_consumption(_\d+)?$", "import", "energy"),
    (r"(?<![a-z])gas(_|$)", "gas", "any"),
    (r"water|irrigation", "water", "volume"),
    (r"(battery|ess|bms|powerwall).*(discharg|_out(_|$))", "discharge", "energy"),
    (r"(battery|ess|bms|powerwall).*(charg|_in(_|$))", "charge", "energy"),
    (r"grid.*(export|return|feed|sold|_out(_|$))|export(ed)?_energy|energy_export|feed_?in|return_to_grid", "export", "energy"),
    (r"grid.*(import|consum|bought|purchas|_in(_|$))|import(ed)?_energy|energy_import", "import", "energy"),
    (r"(solar|pv|photovoltaic).*(energy|yield|generation|production|total)|total_yield", "solar", "energy"),
    (r"(house|home|total)_(load|consum)|load_(energy|consum)", "house", "energy"),
]

DERIVED = {"utility_meter", "template", "integration", "min_max", "group", "derivative"}


# --- Working out roles -----------------------------------------------------

def dashboard_roles(prefs: dict | None) -> dict[str, str]:
    """Map statistic ids to roles from the Energy dashboard settings."""
    roles: dict[str, str] = {}

    def add(sid, role):
        if sid:
            roles.setdefault(sid, role)

    def grid_import(flow):
        sid = flow.get("stat_energy_from")
        add(sid, "import")
        add(flow.get("stat_cost") or (sid and f"{sid}_cost"), "import_cost")

    def grid_export(flow):
        sid = flow.get("stat_energy_to")
        add(sid, "export")
        add(flow.get("stat_compensation") or (sid and f"{sid}_compensation"), "export_comp")

    for source in (prefs or {}).get("energy_sources") or []:
        kind = source.get("type")
        if kind == "grid":
            # flow_from/flow_to is the older layout, flat keys the newer one
            for flow in source.get("flow_from") or []:
                grid_import(flow)
            for flow in source.get("flow_to") or []:
                grid_export(flow)
            grid_import(source)
            grid_export(source)
        elif kind == "solar":
            add(source.get("stat_energy_from"), "solar")
        elif kind == "battery":
            for key in ("stat_energy_from", "stat_energy_to_home", "stat_energy_to_grid"):
                add(source.get(key), "discharge")
            for key in ("stat_energy_to", "stat_energy_from_grid", "stat_energy_from_solar"):
                add(source.get(key), "charge")
        elif kind in ("gas", "water"):
            sid = source.get("stat_energy_from")
            add(sid, kind)
            add(source.get("stat_cost") or (sid and f"{sid}_cost"), f"{kind}_cost")
        elif kind == "home":
            add(source.get("stat_energy_to"), "house")
    for key in ("device_consumption", "device_consumption_water", "device_consumption_gas"):
        for dev in (prefs or {}).get(key) or []:
            add(dev.get("stat_consumption"), "device")
    return roles


def assign_roles(src: Source, chosen: dict[str, str | None] | None = None, currency: str | None = None) -> None:
    """Give each series a role. chosen: the user's own choices by statistic id (None = not used)."""
    chosen = chosen or {}
    for s in src.series:
        s.role = s.profile = None
        s.confidence = s.why = ""
        s.dashboard = s.manual = s.copy = False
        s.sensor = None
        s.currency = currency if s.kind == "cost" and currency in SYMBOLS.get(s.unit, ()) else None
        s.derived = s.platform in DERIVED
    dash = dashboard_roles(src.energy)
    for s in src.series:
        if s.meter:
            s.role, s.confidence, s.why, s.profile = s.meter, "high", "the electricity meter's own data", "Electricity meter data"
            if s.sid in chosen:
                s.role, s.confidence, s.why, s.manual = chosen[s.sid], "certain", "chosen by you", True
            continue
        name = re.split(r"[.:]", s.sid, maxsplit=1)[-1].lower()
        known = find_known(s.platform, name)
        by_name = None
        # A helper someone made from an integration's sensor isn't that sensor. One with a listed name is.
        exact = bool(known and known["names"] == "whole" and listed(known, name))
        if s.kind == "energy" and known and (exact or s.platform not in DERIVED):
            s.profile = known["name"]
            s.copy = known.get("copy", False)
            s.derived = bool(known.get("derived") and re.search(known["derived"], name))
            covered, role, usually = known_role(known, name, s.platform)
            if role and not usually and known["names"] == "ending" and s.platform in known["platforms"] \
                    and (sensor := listed(known, name)):
                s.sensor = f"{known['id']} {sensor}"
            if covered:
                by_name = (role, "" if not role else "low" if usually else "high",
                           f"{known['name']} sensor, usually this meter: check it" if usually else f"{known['name']} sensor")
        if s.sid in chosen:
            s.role, s.confidence, s.why, s.manual = chosen[s.sid], "certain", "chosen by you", True
            s.dashboard = dash.get(s.sid) == s.role
        elif s.sid in dash:
            s.role, s.confidence, s.why = dash[s.sid], "certain", "in the Energy dashboard"
            s.dashboard = True
        elif by_name:
            s.role, s.confidence, s.why = by_name
        elif s.kind != "cost" and not known and s.platform not in NOT_METERS and not PART.search(name):
            for pattern, role, kind in GENERIC:
                if kind in ("any", s.kind) and re.search(pattern, name):
                    s.role, s.confidence, s.why = role, "low", "guessed from the name"
                    break
    # Cost sensors follow the meter they were made from.
    by_sid = {s.sid: s for s in src.series}
    for s in src.series:
        if s.kind != "cost" or s.role or s.manual:
            continue
        m = re.match(r"(.+)_(cost|compensation)(_\d+)?$", s.sid)
        parent = by_sid.get(m.group(1)) if m else None
        role = {"import": "import_cost", "export": "export_comp",
                "gas": "gas_cost", "water": "water_cost"}.get(parent.role if parent else "")
        if role:
            s.role, s.confidence, s.why = role, parent.confidence, f"cost of {parent.sid}"
            # Home Assistant only makes these for what's in its Energy dashboard, so it isn't a guess that it was
            if src.live and s.platform == "energy" and s.confidence == "low":
                s.confidence, s.why = "high", f"cost of {parent.sid}, which was in the Energy dashboard"
