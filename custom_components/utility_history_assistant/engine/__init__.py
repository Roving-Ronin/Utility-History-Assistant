# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Reading, matching and joining history. Pure Python: nothing here imports Home Assistant."""

from .joining import Timeline, balance, build_timelines
from .matching import KNOWN, assign_roles
from .meterdata import is_meter_data
from .model import COST_ROLES, HOUR, KeyNeeded, Options, Source, SourceError
from .reading import add_statistics, load
from .report import make_report, to_json
from .writing import SEPARATE, SKIP, Plan, live_meter, make_plan, others, ranges, steps

__all__ = [
    "COST_ROLES", "HOUR", "KNOWN", "KeyNeeded", "Options", "Plan", "SEPARATE", "SKIP", "Source", "SourceError", "Timeline", "add_statistics",
    "assign_roles", "balance", "build_timelines", "is_meter_data", "live_meter", "load", "make_plan", "make_report",
    "others", "ranges", "steps", "to_json",
]
