# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Working out what to write so a sensor's running total has the whole history, and how to go back.

A plan says what every hourly total should be afterwards, and what it was. `steps` compares either with what's there now,
so writing and undoing are the same thing, and both can be repeated safely after an interruption.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from itertools import pairwise

from .joining import Meter, Timeline, compare, rank
from .model import COST_ROLES, ENERGY, HOUR, VOLUME, Series

SEPARATE = "separate"
SKIP = "none"
#: Totals closer than this are the same (floating point)
SAME = 1e-5
#: This much or more in one hour, after a day or longer without readings, is worth pointing out (kWh, m³)
LUMP = 20


@dataclass
class Plan:
    """What one meter's statistic should become. Totals are in the statistic's own unit."""

    role: str
    statistic_id: str | None  # None: separate statistics
    unit: str  # of the amounts below
    after: dict[int, float] = field(default_factory=dict)  # hour -> running total, for every known hour
    before: dict[int, float] = field(default_factory=dict)  # the same as it was; an added hour has the total before it
    written: list[int] = field(default_factory=list)  # hours added or replaced, in order
    added: list[int] = field(default_factory=list)  # those with no row before
    parts: list = field(default_factory=list)  # [series, first hour, last hour, amount], in order
    lowered: float = 0.0  # what the target caught up on after gaps that are now filled in
    months: dict = field(default_factory=dict)  # "2025-06" -> [amount before, after]
    notes: list[str] = field(default_factory=list)

    @property
    def amount(self) -> float:
        return sum(p[3] for p in self.parts)


def ranges(hours) -> list[list[int]]:
    """Hours as [first, last + 1] stretches."""
    out: list[list[int]] = []
    for h in sorted(hours):
        if out and out[-1][1] == h:
            out[-1][1] = h + 1
        else:
            out.append([h, h + 1])
    return out


def live_meter(tl: Timeline) -> Meter | None:
    """The meter new history can go into: this Home Assistant's sensors for it in the Energy dashboard, or its best known."""
    for wanted in (lambda s: s.dashboard, lambda s: s.manual or (s.confidence in ("certain", "high") and not s.copy)):
        for meter in tl.meters:
            # "integration:name" belongs to the integration that added it: only a sensor's history can be added to
            if meter.first.live and ":" not in meter.first.sid and wanted(meter.first):
                return meter
    return None


@dataclass
class Other:
    """Another sensor here that could hold a meter's whole history too."""

    series: Series
    usual: bool = False  # the same meter from the same integration as the dashboard's: included unless the user says no
    why_not: str | None = None  # why it can't be


def others(role: str, tl: Timeline, target: Series, series: list[Series]) -> list[Other]:
    """This Home Assistant's other sensors for a meter: lifetime, daily, weekly ... The Energy dashboard doesn't count them.

    Home Assistant keeps one running total for each, whatever it starts again after, so the same hours fit them all.
    """
    home = live_meter(tl)
    if home is None:
        return []
    whole = Meter(home.members)
    out = []
    for s in sorted(series, key=rank):
        if s.role != role or not s.live or s in home.members or ":" in s.sid:
            continue
        if s.dashboard:  # it would count twice
            out.append(Other(s, why_not="it's in your Energy dashboard too"))
            continue
        if s.base_unit != target.base_unit:
            out.append(Other(s, why_not=f"it's recorded in {s.base_unit}"))
            continue
        both = compare(whole, Meter([s]))
        if s.last < target.last - 24 * 7:
            why = "it no longer records"
        elif both is None or both.hours < 24 or not max(abs(both.use_a), abs(both.use_b)):
            why = "there's too little to compare it by"
        elif not both.same:
            why = "its amounts don't match"
        else:
            why = None
        same = s.sensor and s.platform == target.platform and s.profile == target.profile and s.confidence == "high" \
            and not (s.copy or s.derived) and ("plant" in s.sid or "inverter" not in s.sid)
        out.append(Other(s, bool(same and not why), why))
    return out


def fill(tl: Timeline, target: Series) -> tuple[set[int], dict[int, float]]:
    """The hours another sensor is missing, and how much of what it caught up on afterwards they already hold."""
    own = set(target.hours)
    wanted = {h for h in tl.use if h < target.last and h not in own}
    missed = [(a, b) for a, b in target.after_gaps]
    for a, b, _ in target.stuck:
        hours = [h for h in range(a + 1, b) if h in tl.use]
        if sum(tl.use[h] for h in hours) > 0.5 * len(hours) / 24:
            wanted.update(hours)
            missed.append((a, b))
    lowered: dict = defaultdict(float)
    for a, b in missed:
        lowered[b] = max(lowered[b], sum(tl.use[h] for h in range(a + 1, b) if h in wanted))
    return wanted, lowered


def lumps(tl: Timeline, wanted: set[int], unit: str, tz) -> list[str]:
    """Days nothing recorded, whose use would be written as a single hour."""
    found = {}
    for meter in tl.meters:
        for s in meter.members:
            for last, after, _ in s.gaps + s.stuck:
                if after - last > 24 and after in wanted and tl.owner[after] is meter.first and tl.use[after] >= LUMP:
                    found[after] = last
    out = []
    for after, last in sorted(found.items()):
        a, b = (datetime.fromtimestamp(h * HOUR, tz) for h in (last, after))
        out.append(f"{tl.use[after]:,.0f} {unit} would go into a single hour, {b.day} {b:%b %Y} at {b:%H:%M}: nothing here has the hours from "
                   f"{a.day} {a:%b %Y} until then. Another backup may")
    return out


def make_plan(role: str, tl: Timeline, target: Series | None, rows: dict[int, tuple], tz) -> Plan:
    """Fit the joined timeline into a sensor's running total, or into separate statistics (target None).

    The target can be one of the dashboard's sensors for this meter, or one of its `others`.

    rows: the target's hourly rows now, {hour: (state, sum)}. The hours it recorded itself keep their amounts.
    """
    home = live_meter(tl)
    unit = tl.chosen[0][0].base_unit
    plan = Plan(role, target.sid if target else None, unit)
    beside = target is not None and home is not None and target not in home.members
    new_hours = {h for h, s in tl.owner.items() if home is None or s is not home.first}
    # The dashboard adds up all its sensors, so hours another one of them already has would count twice
    shown = [x.first for x in tl.meters if x is not home and x.first.live and x.first.dashboard and not beside]
    new_hours -= {h for h in new_hours if any(tl.owner[h] is s for s in shown)}
    for s in shown:
        if any(o is s for o in tl.owner.values()):
            plan.notes.append(f"What {s.sid} has is already in your Energy dashboard, so it isn't added again")
    lowered = tl.lowered
    if beside:
        wanted, lowered = fill(tl, target)
    elif target is None:
        # Only what's before the sensors here: what they caught up on after a gap can't be lowered from outside
        limit = home.first.first if home else None
        wanted = {h for h in new_hours if limit is None or h < limit}
        factor = 1.0
    else:
        wanted = {h for h in new_hours if h < target.last}
    if target is not None:
        factor = ENERGY.get(target.unit) or VOLUME.get(target.unit) or 1.0
    months: dict = defaultdict(lambda: [0.0, 0.0])

    def month(h):
        return datetime.fromtimestamp(h * HOUR, tz).strftime("%Y-%m")

    raw = new = 0.0
    odd = 0
    restarts = {h for h, _ in target.restarts} if target else set()
    repaired: list[int] = []
    spikes = {t for t, _ in target.spikes} if target else set()
    recorded = dict(zip(target.hours, target.use, strict=True)) if target else {}
    # Hours it already has, with the same amount: nothing to write, such as after they've been added
    raws = dict(zip(sorted(rows), pairwise([0.0, *(rows[h][1] for h in sorted(rows))]), strict=True))
    wanted -= {h for h in wanted if h in recorded and h in raws
               and abs(raws[h][1] - raws[h][0] - tl.use[h] / factor) <= SAME and not lowered.get(h)}
    for h in sorted(wanted | rows.keys()):
        was = 0.0
        if h in rows:
            was = rows[h][1] - raw
            raw = rows[h][1]
        if h in wanted:
            now = tl.use[h] / factor
            plan.written.append(h)
            if h not in rows:
                plan.added.append(h)
            s = tl.owner[h]
            if plan.parts and plan.parts[-1][0] is s:
                plan.parts[-1][2] = h
                plan.parts[-1][3] += tl.use[h]
            else:
                plan.parts.append([s, h, h, tl.use[h]])
        else:
            # What it caught up on after a gap, less what now fills that gap
            own = was
            if wanted and h in restarts and h in recorded and was < 0:
                # Home Assistant began the total again at 0, which took everything before it away
                own = recorded[h] / factor
                repaired.append(h)
            now = max(own - lowered.get(h, 0.0) / factor, min(own, 0.0)) if wanted else own
            plan.lowered += (own - now) * factor
            odd += h not in repaired and target is not None and abs(was * factor - recorded.get(h, was * factor)) > 1
        new += now
        plan.after[h], plan.before[h] = new, raw
        if was or now:
            m = months[month(h)]
            m[0] += was * factor
            m[1] += now * factor
    if home and not beside:
        for s in home.members:
            if s is not target:
                for h, u in zip(s.hours, s.use, strict=True):
                    m = months[month(h)]
                    m[0] += u
                    m[1] += u
    plan.months = {k: v for k, v in sorted(months.items())}
    if replaced := len(spikes & wanted):
        plan.notes.append(f"{replaced} impossible hour(s) in this sensor are replaced by what another source recorded")
    for h in repaired:
        at = datetime.fromtimestamp(h * HOUR, tz)
        plan.notes.append(f"Home Assistant started this sensor's total again at 0 on {at.day} {at:%b %Y} at {at:%H:%M}, which took away "
                          "everything before it. That's put right too")
    if odd:
        plan.notes.append(f"{odd} hour(s) this sensor recorded look wrong, such as a total that restarted. They're left as they are")
    guessed: dict = {}
    for s, _, _, amount in plan.parts:
        if s.confidence == "low":
            guessed[s.sid] = guessed.get(s.sid, 0.0) + amount
    plan.notes += [f"{sid} is only a guess for this meter ({n:,.0f} {unit}): check it's the right sensor" for sid, n in guessed.items()
                   if n >= 1]
    if role not in COST_ROLES:
        plan.notes += lumps(tl, wanted, unit, tz)
    if target and not target.dashboard and not beside:
        plan.notes.append("This sensor isn't in your Energy dashboard")
    return plan


def steps(now: dict[int, tuple], wanted: dict[int, float], written: list[list[int]], recent: int):
    """What turns the rows there now, {hour: (state, sum)}, into the wanted totals.

    Returns ([(hour, amount)] to shift that hour and everything after it, [(hour, state, sum)] rows to write), to be done
    in that order. Nothing left to do gives two empty lists.

    Shifting also reaches the 5-minute statistics Home Assistant carries on from, and hours recorded since the plan was
    made. So everything from `recent` on is shifted. Older rows are written as they should be.
    """
    if not wanted:
        return [], []
    explicit = {h for a, b in written for h in range(a, b)}
    kept = [h for h in wanted if h in now and h not in explicit]
    if kept:
        recent = min(recent, max(kept))
    shifts, shifted = [], 0.0
    for h in sorted(h for h in now if h >= recent):
        if h in explicit or h not in wanted:
            continue
        need = wanted[h] - now[h][1]
        if abs(need - shifted) > SAME:
            shifts.append((h, need - shifted))
            shifted = need
    rows = [(h, now[h][0] if h in now else None, total) for h, total in sorted(wanted.items())
            if (h not in now or ((h < recent or h in explicit) and abs(total - now[h][1]) > SAME))]
    return shifts, rows
