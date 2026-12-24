# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Reading electricity meter data from an Australian network or retailer: grid import and export only.

Two layouts: NEM12 (AEMO's Meter Data File Format), and the plain table networks offer beside it, with a column for each
register. AEMO names directions from the market's side: "Export" is what the home bought, and "Import" what it sold.
"""

from __future__ import annotations

import csv
import re
from array import array
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .model import ENERGY, HOUR, Options, Series, Source, SourceError

#: First letter of a register's suffix (AEMO's National Metering Identifier Procedure, Table 1). Master registers, and
#: the averages used in their place. Check meters (C, F) repeat the master. Net (N) can't be split into two directions.
MASTER = {"E": "import", "B": "export"}
AVERAGE = {"D": "import", "A": "export"}
UNITS = {unit.lower(): factor for unit, factor in ENERGY.items() if unit in ("Wh", "kWh", "MWh")}
ESTIMATED = ("E", "F", "S")
COLUMN = re.compile(r"\b([A-Z][0-9A-Z])\s*\((\w+)\)\s*$")
WESTERN = re.compile(r"WAAA|80[01]\d{7}|8021\d{6}")


def is_meter_data(path: Path) -> bool:
    """Whether a file starts like one of the layouts read here."""
    try:
        with open(path, "rb") as file:
            start = file.read(400)
    except OSError:
        return False
    first = start.removeprefix(b"\xef\xbb\xbf").split(b"\n", 1)[0].decode("latin-1").strip()
    cells = [cell.strip(' "') for cell in first.split(",")]
    return cells[:2] == ["100", "NEM12"] or (cells[0].lower() == "interval" and any(map(COLUMN.search, cells[1:])))


class Register:
    """One register's energy, in intervals counted from midnight of each day."""

    def __init__(self) -> None:
        self.days: dict[datetime, tuple[str, int, list]] = {}  # day -> (version, minutes, [(kWh or None, estimated)])

    def add(self, day: datetime, version: str, minutes: int, values: list) -> None:
        """Keep a day, or the newer of two versions of it."""
        if day not in self.days or version >= self.days[day][0]:
            self.days[day] = (version, minutes, values)


def number(text: str, factor: float) -> float | None:
    text = text.strip()
    return float(text) * factor if text else None


def read_nem12(rows: Iterable[list[str]]) -> dict[tuple[str, str, str], Register]:
    """Registers by (NMI, suffix, meter serial number)."""
    registers: dict = defaultdict(Register)
    register = values = None
    minutes, factor = 30, 1.0
    for row in rows:
        kind = row[0].strip() if row else ""
        if kind == "200":
            register = values = None
            if (unit := row[7].strip().lower()) in UNITS:  # reactive power, volts and so on aren't energy used
                minutes, factor = int(row[8]), UNITS[unit]
                if minutes not in (5, 15, 30):
                    raise ValueError(f"{minutes}-minute intervals")
                register = registers[row[1].strip().upper(), row[4].strip().upper(), row[6].strip()]
        elif kind == "300" and register is not None:
            count = 1440 // minutes
            flag = row[2 + count].strip()[:1].upper()
            values = [(None if flag == "N" else number(v, factor), flag in ESTIMATED) for v in row[2:2 + count]]
            version = row[5 + count].strip() if len(row) > 5 + count else ""
            register.add(datetime.strptime(row[1].strip(), "%Y%m%d"), version, minutes, values)
        elif kind == "400" and values is not None:  # the quality of part of the day above
            flag = row[3].strip()[:1].upper()
            for i in range(int(row[1]) - 1, min(int(row[2]), len(values))):
                values[i] = (None if flag == "N" else values[i][0], flag in ESTIMATED)
    return registers


def read_table(rows: Iterable[list[str]]) -> dict[tuple[str, str, str], Register]:
    """The plain table: a row for each interval, by the time it ended, and a column for each register."""
    rows = iter(rows)
    columns = []
    for i, name in enumerate(next(rows)):
        if (found := COLUMN.search(name.strip())) and (factor := UNITS.get(found[2].lower())):
            columns.append((i, found[1], name[:found.start()].strip(), factor))
    data = {}
    for row in rows:
        if not row or not row[0].strip():
            continue
        end = datetime.strptime(row[0].strip(), "%d/%m/%Y %H:%M")
        if end in data:
            # Market time has no daylight saving, so a time never comes twice
            raise SourceError(f"The time {row[0].strip()} is in this file twice, so its hours can't be placed for certain.")
        data[end] = row
    ends = sorted(data)
    if len(ends) < 2:
        raise SourceError("There are no readings in this file.")
    steps = [int((b - a).total_seconds() // 60) for a, b in zip(ends, ends[1:], strict=False)]
    minutes = min(steps)
    if minutes not in (5, 15, 30):
        raise ValueError(f"{minutes}-minute intervals")
    registers: dict = defaultdict(Register)
    for column, suffix, serial, factor in columns:
        days: dict = defaultdict(lambda: [(None, False)] * (1440 // minutes))
        for end in ends:
            start = end - timedelta(minutes=minutes)
            day = start.replace(hour=0, minute=0)
            row = data[end]
            days[day][int((start - day).total_seconds() // 60) // minutes] = (
                number(row[column], factor) if column < len(row) else None, False)
        for day, values in days.items():
            registers["", suffix, serial].add(day, "", minutes, values)
    return registers


def hourly(register: Register, offset: int) -> dict[int, tuple[float, bool]]:
    """kWh in each whole hour (UTC), and whether any of it was estimated. An hour with a part missing is left out."""
    out = {}
    for day, (_, minutes, values) in register.days.items():
        first = int(day.replace(tzinfo=UTC).timestamp()) // HOUR - offset
        size = 60 // minutes
        for i in range(0, len(values), size):
            part = values[i:i + size]
            if all(v is not None for v, _ in part):
                out[first + i // size] = (sum(v for v, _ in part), any(e for _, e in part))
    return out


def load_meter_data(src: Source, path: Path, options: Options) -> None:
    """Add a file's grid import and export to a source."""
    src.meter = True
    try:
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as file:
            rows = csv.reader(file)
            nem12 = file.read(4) == "100,"
            file.seek(0)
            registers = read_nem12(rows) if nem12 else read_table(rows)
    except (ValueError, IndexError, csv.Error) as err:
        raise SourceError(f"This meter data file can't be read ({err}). It may be damaged or cut short.") from err

    for nmi in sorted({key[0] for key in registers}):
        mine = {key: r for key, r in registers.items() if key[0] == nmi and r.days}
        letters = {key[1][:1] for key in mine}
        # The National Electricity Market runs on UTC+10 all year, in every state. Western Australia is UTC+8
        offset = 8 if WESTERN.match(nmi) else 10
        # Never the whole NMI: with an address, it's enough to ask for someone's meter data
        meter = f"electricity_meter_{nmi[-4:].lower()}" if nmi else "electricity_meter"
        for role in ("import", "export"):
            letter = next((x for kind in (MASTER, AVERAGE) for x, r in kind.items() if r == role and x in letters), None)
            if letter is None:
                continue
            use: dict = defaultdict(float)
            estimated = set()
            for (_, suffix, _), register in mine.items():
                if suffix[:1] == letter:
                    for hour, (amount, guess) in hourly(register, offset).items():
                        use[hour] += amount
                        if guess:
                            estimated.add(hour)
            if not use:
                continue
            s = Series(src.label, f"{meter}:grid_{role}", "kWh", "energy", meter=role)
            hours = sorted(use)
            s.hours, s.use = array("q", hours), array("d", (use[h] for h in hours))
            for a, b in zip(hours, hours[1:], strict=False):
                if b - a - 1 >= options.gap_hours:
                    s.gaps.append((a, b, 0.0))
                elif b - a > 1:
                    s.short_gaps += 1
            src.series.append(s)
            suffixes = ", ".join(sorted({key[1] for key in mine if key[1][:1] == letter}))
            src.notes.append(f"Grid {role} is register {suffixes}"
                             + (f"; {len(estimated):,} hours were estimated by the network" if estimated else ""))
        if "N" in letters:
            src.notes.append("Net registers (N) were left out: they can't be split into import and export")
    if not src.series:
        raise SourceError("There is no grid import or export in this file that can be used.")
