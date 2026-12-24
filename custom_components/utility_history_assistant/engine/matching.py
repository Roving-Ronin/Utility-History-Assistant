# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Working out which meter each sensor measured."""

from __future__ import annotations

import re

from .model import Source

# Known integrations. Patterns run against the statistic id without its domain.
# First match wins; role None means "recognised, but not a whole-home meter".
PROFILES = [
    {
        "name": "Huawei Solar (WLCRS)",
        "platforms": {"huawei_solar"},
        "hint": r"sun2000|luna2000|huawei",
        "rules": [
            (r"mppt|pack_\d|_unit_\d|hourly|monthly|yearly|dc_input|absorbed", None),
            (r"(total_yield|accumulated_yield_energy)(_\d+)?$", "solar"),
            (r"(daily_yield|daily_yield_energy)(_\d+)?$", "solar"),
            (r"(grid_exported_energy|(^|_)exported)(_\d+)?$", "export"),
            (r"(grid_accumulated_energy|(^|_)meter_consumption|^consumption)(_\d+)?$", "import"),
            (r"((total|day)_discharge)(_\d+)?$", "discharge"),
            (r"((total|day)_charge)(_\d+)?$", "charge"),
        ],
    },
    {
        "name": "Sigenergy",
        "platforms": {"sigen", "sigenergy", "sigenergy2mqtt"},
        "hint": r"(^|_)sigen",
        "rules": [
            (r"phase_[abc]|module_\d|self_consumption", None),
            (r"third_party|evdc|evac|ac_charger|dc_charger|smart_load|generator"
             r"|available|rated|capacity|previous_day|pv_?\d|string", None),
            (r"(load|consumed|consumption)", "house"),
            (r"import", "import"),
            (r"export", "export"),
            (r"discharge", "discharge"),
            (r"charge", "charge"),
            (r"pv|solar", "solar"),
        ],
    },
    {
        # v1 / v3 are PVOutput's generation and consumption (the README of ha-pvoutput-uploader), read back from PVOutput
        "name": "PVOutput Uploader",
        "platforms": {"pvoutput_uploader"},
        "hint": r"^$",
        "copy": True,
        "rules": [(r"^\d+_v1$", "solar"), (r"^\d+_v3$", "house"), (r"", None)],
    },
]

# Integrations whose energy sensors split up or re-count the home's meters
NOT_METERS = {
    "battery_ledger", "home_energy_advisor", "utility_bill_assistant", "utility_tariff_assistant",
}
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


def assign_roles(src: Source, chosen: dict[str, str | None] | None = None) -> None:
    """Give each series a role. chosen: the user's own choices by statistic id (None = not used)."""
    chosen = chosen or {}
    for s in src.series:
        s.role = s.profile = None
        s.confidence = s.why = ""
        s.dashboard = s.manual = s.copy = False
    dash = dashboard_roles(src.energy)
    for s in src.series:
        name = re.split(r"[.:]", s.sid, maxsplit=1)[-1].lower()
        profile = None
        for p in PROFILES:
            if s.platform in p["platforms"] or re.search(p["hint"], name):
                profile = p
                break
        by_name = None
        if s.kind == "energy" and profile and s.platform not in DERIVED:
            s.profile = profile["name"]
            s.copy = profile.get("copy", False)
            for pattern, role in profile["rules"]:
                if re.search(pattern, name):
                    by_name = (role, "high" if role else "", f"{profile['name']} sensor")
                    break
        if s.sid in chosen:
            s.role, s.confidence, s.why, s.manual = chosen[s.sid], "certain", "chosen by you", True
            s.dashboard = dash.get(s.sid) == s.role
        elif s.sid in dash:
            s.role, s.confidence, s.why = dash[s.sid], "certain", "in the Energy dashboard"
            s.dashboard = True
        elif by_name:
            s.role, s.confidence, s.why = by_name
        elif s.kind != "cost" and not profile and s.platform not in NOT_METERS and not PART.search(name):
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
