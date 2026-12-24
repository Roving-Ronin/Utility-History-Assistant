# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Reading, matching and joining history. Pure Python: nothing here imports Home Assistant."""

from .joining import balance, build_timelines
from .matching import KNOWN, assign_roles
from .meterdata import is_meter_data
from .model import KeyNeeded, Options, Source, SourceError
from .reading import add_statistics, load
from .report import make_report, to_json

__all__ = [
    "KNOWN", "KeyNeeded", "Options", "Source", "SourceError", "add_statistics", "assign_roles", "balance",
    "build_timelines", "is_meter_data", "load", "make_report", "to_json",
]
