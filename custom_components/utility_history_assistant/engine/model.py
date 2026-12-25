# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""What the engine passes round: sources, their series, units and roles."""

from __future__ import annotations

from array import array
from collections import Counter
from dataclasses import dataclass, field

HOUR = 3600

# --- Units -----------------------------------------------------------------

ENERGY = {  # to kWh
    "Wh": 1e-3, "kWh": 1.0, "MWh": 1e3, "GWh": 1e6, "TWh": 1e9, "mWh": 1e-6,
    "J": 1 / 3.6e6, "kJ": 1 / 3600, "MJ": 1 / 3.6, "GJ": 1000 / 3.6,
    "cal": 4.184 / 3.6e6, "kcal": 4.184 / 3600, "Mcal": 4.184 / 3.6,
    "Gcal": 4184 / 3.6,
}
VOLUME = {  # to m³
    "m³": 1.0, "m3": 1.0, "L": 1e-3, "l": 1e-3, "mL": 1e-6,
    "ft³": 0.028316846592, "CCF": 2.8316846592, "MCF": 28.316846592,
    "gal": 0.003785411784, "fl. oz.": 2.95735295625e-5,
}


# --- Roles -----------------------------------------------------------------

ROLE_NAMES = {
    "solar": "Solar production",
    "import": "Grid import",
    "export": "Grid export",
    "charge": "Battery charge",
    "discharge": "Battery discharge",
    "gas": "Gas",
    "water": "Water",
    "import_cost": "Grid import cost",
    "export_comp": "Grid export compensation",
    "gas_cost": "Gas cost",
    "water_cost": "Water cost",
    "house": "House consumption (reference only)",
    "device": "Individual devices",
}
MAIN_ROLES = ["solar", "import", "export", "charge", "discharge", "gas", "water",
              "import_cost", "export_comp", "gas_cost", "water_cost"]
COST_ROLES = {"import_cost", "export_comp", "gas_cost", "water_cost"}


#: What a symbol can stand for. A cost in "$" is taken to be in this Home Assistant's currency when that's one of these
SYMBOLS = {
    "$": {"AUD", "USD", "NZD", "CAD", "SGD", "HKD", "TWD", "MXN"}, "€": {"EUR"}, "£": {"GBP"}, "¥": {"JPY", "CNY"},
}


class SourceError(Exception):
    """A source that can't be read, with a message fit for the user."""


class KeyNeeded(SourceError):
    """An encrypted backup, and no key (or the wrong one) was given."""


@dataclass(frozen=True)
class Options:
    """What counts as a gap, a spike, or enough history to use."""

    gap_hours: int = 24  # report gaps at least this long
    min_days: float = 2  # a sensor must add this much new history to be used beside a better one
    max_kwh: float = 100  # more in one hour is a glitch, not energy ...
    max_kwh_catch_up: float = 10  # ... allowing this much for each hour since the total last changed
    stuck_hours: int = 48  # a total unchanged this long was probably frozen
    max_lines: int = 8  # of one sensor's problems in the text report
    max_loose: int = 40  # sensors without a role in the text report


@dataclass
class Series:
    source: str
    sid: str
    unit: str
    kind: str  # energy, volume, cost
    platform: str | None = None
    profile: str | None = None
    role: str | None = None
    confidence: str = ""
    why: str = ""
    dashboard: bool = False
    manual: bool = False  # the user chose the role
    daily: bool = False  # starts again every day, week, month ...
    derived: bool = False  # worked out from other sensors: used after the meter's own
    copy: bool = False  # sent back from another service: fills in where nothing here recorded
    hours: array = field(default_factory=lambda: array("q"))
    use: array = field(default_factory=lambda: array("d"))
    gaps: list = field(default_factory=list)
    short_gaps: int = 0
    after_gaps: list = field(default_factory=list)  # (last hour before, first after) for every gap, however short
    resets: list = field(default_factory=list)
    backwards: list = field(default_factory=list)
    restarts: list = field(default_factory=list)  # (when Home Assistant's running total began again from zero, total before)
    spikes: list = field(default_factory=list)  # impossible hours: left out of hours and use
    stuck: list = field(default_factory=list)  # (last change, next change, amount then)
    duplicates: int = 0
    ended: int | None = None  # rows went on to this hour, but nothing changed any more: those are left out
    live: bool = False  # this Home Assistant's own
    currency: str | None = None  # of a cost recorded with only a symbol, such as $
    meter: str | None = None  # import or export, when it's the electricity meter's own data and not a sensor
    sensor: str | None = None  # which of its integration's sensors it is, when that's certain

    @property
    def total(self):
        return sum(self.use)

    @property
    def first(self):
        return self.hours[0]

    @property
    def last(self):
        return self.hours[-1]

    @property
    def base_unit(self):
        return {"energy": "kWh", "volume": "m³"}.get(self.kind, self.currency or self.unit)


@dataclass
class Source:
    label: str
    file: str
    version: str | None = None
    schema: int | None = None
    tz: str | None = None
    energy: dict | None = None
    registry: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    series: list = field(default_factory=list)
    ignored: Counter = field(default_factory=Counter)
    no_rows: int = 0
    live: bool = False  # this Home Assistant, not a backup
    meter: bool = False  # electricity meter data, not a Home Assistant
