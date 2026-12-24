# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Joining sensors into one timeline per meter, and checking the energy balance."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .model import HOUR, MAIN_ROLES, Options, Series, Source

# --- Building one timeline per role ----------------------------------------

@dataclass
class Overlap:
    a: Series
    b: Series
    hours: int
    use_a: float
    use_b: float
    start: int
    end: int

    @property
    def same(self) -> bool:
        big = max(abs(self.use_a), abs(self.use_b))
        return big == 0 or abs(self.use_a - self.use_b) <= 0.05 * big


def compare(a: Series, b: Series) -> Overlap | None:
    if a.last < b.first or b.last < a.first:
        return None
    ub = dict(zip(b.hours, b.use, strict=True))
    common = [(h, u, ub[h]) for h, u in zip(a.hours, a.use, strict=True) if h in ub]
    if not common:
        return None
    # The first shared hour can hold a counter's start-up value, and one after a gap everything a lifetime counter
    # counted meanwhile, which a daily one doesn't have. So skip those.
    caught_up = {after for s in (a, b) for _, after in s.after_gaps}
    body = [c for c in common[1:] if c[0] not in caught_up] or common
    return Overlap(a, b, len(common), sum(c[1] for c in body), sum(c[2] for c in body),
                   common[0][0], common[-1][0])


@dataclass
class Timeline:
    role: str
    chosen: list = field(default_factory=list)   # (series, hours it supplies)
    skipped: list = field(default_factory=list)  # (series, reason, overlap)
    overlaps: list = field(default_factory=list)
    gaps: list = field(default_factory=list)     # (end, start, before, after)
    use: dict = field(default_factory=dict)      # hour -> amount
    owner: dict = field(default_factory=dict)    # hour -> the series it came from
    spans: dict = field(default_factory=dict)    # id(series) -> first and last hour it supplies

    def span(self, s: Series, fmt) -> dict:
        """The part of the timeline a series supplies."""
        first, last = self.spans[id(s)]
        return {"from": fmt(first), "to": fmt(last + 1)}


    def stuck(self) -> list:
        """Freezes that show in the result: (series, last change, next change, amount then)."""
        return [(s, *freeze) for s, *_ in self.chosen for freeze in s.stuck if self.owner.get(freeze[1]) is s]

    def segments(self, shortest: int) -> list:
        """Which series supplies which stretch: [series, first hour, last hour]. Shorter fills are absorbed."""
        runs: list = []
        for h in sorted(self.owner):
            s = self.owner[h]
            if runs and runs[-1][0] is s:
                runs[-1][2] = h
            else:
                runs.append([s, h, h])
        out: list = []
        for s, first, last in runs:
            if out and (out[-1][0] is s or last - first + 1 < shortest):
                out[-1][2] = last
            else:
                out.append([s, first, last])
        return out


def rank(s: Series):
    conf = {"certain": 0, "high": 1, "low": 2}.get(s.confidence, 3)
    plant = 0 if "plant" in s.sid or "inverter" not in s.sid else 1
    return (0 if s.manual else 1, 0 if s.dashboard else 1, conf, s.copy, s.derived, s.daily, plant,
            -len(s.hours), s.source, s.sid)


def build_timeline(role: str, series: list, options: Options) -> Timeline:
    tl = Timeline(role)
    owner = tl.owner
    supplied: dict[int, int] = {}
    for s in sorted(series, key=rank):
        found = [o for c, _ in tl.chosen if (o := compare(c, s))]
        tl.overlaps += found
        # A guess that disagrees is most likely some other meter, and a derived sensor that does has gone wrong:
        # not worth a warning, or a place in the timeline
        if (s.confidence == "low" or (s.derived and s.confidence == "high")) \
                and any(not o.same and o.hours >= 24 for o in found):
            tl.skipped.append((s, "usually this meter, but its amounts don't match" if s.confidence == "low" and s.profile
                               else "guessed from its name, and its amounts don't match the meter's"
                               if s.confidence == "low" else
                               "worked out from other sensors, and its amounts don't match the meter's", found))
            continue
        # Two dashboard sources in one instance are added by HA, so add them too.
        additive = s.dashboard and found and all(
            o.a.dashboard and o.a.source == s.source and not o.same for o in found)
        new = [h for h in s.hours if h not in owner]
        if not additive and len(new) < options.min_days * 24:
            tl.skipped.append((s, "covers the same time as a better match", found))
            continue
        for h, u in zip(s.hours, s.use, strict=True):
            if h not in owner:
                owner[h] = s
                tl.use[h] = u
            elif additive:
                tl.use[h] += u
            else:
                continue
            supplied[id(s)] = supplied.get(id(s), 0) + 1
            tl.spans.setdefault(id(s), [h, h])[1] = h
        tl.chosen.append((s, additive))
    # A total that missed some hours adds them all to its next one. Where another sensor filled those hours in,
    # that would count them twice.
    if len(tl.chosen) > 1:
        for s, _ in tl.chosen:
            for before, after in s.after_gaps:
                if owner.get(after) is s:
                    filled = sum(tl.use.get(h, 0.0) for h in range(before + 1, after))
                    tl.use[after] = max(tl.use[after] - filled, min(tl.use[after], 0.0))
    tl.chosen = sorted(((s, supplied[id(s)], add) for s, add in tl.chosen), key=lambda c: tl.spans[id(c[0])][0])
    hours = sorted(owner)
    for a, b in zip(hours, hours[1:], strict=False):
        if b - a - 1 >= options.gap_hours:
            tl.gaps.append((a, b, owner[a], owner[b]))
    return tl


def build_timelines(sources: list[Source], options: Options) -> dict[str, Timeline]:
    """One timeline per role, from every source."""
    groups = defaultdict(list)
    for src in sources:
        for s in src.series:
            if s.role in MAIN_ROLES:
                groups[s.role].append(s)
    timelines = {}
    for role in MAIN_ROLES:
        if not groups[role]:
            continue
        # Energy and volume can't share a timeline (gas is sold as either).
        best = min(groups[role], key=rank)
        same = [s for s in groups[role] if s.base_unit == best.base_unit]
        timelines[role] = build_timeline(role, same, options)
        for s in groups[role]:
            if s not in same:
                timelines[role].skipped.append(
                    (s, f"recorded in {s.base_unit}, not {best.base_unit}", []))
    return timelines


# --- Energy balance --------------------------------------------------------

def balance(timelines: dict, tz) -> list:
    if "import" not in timelines:
        return []
    days: dict = defaultdict(lambda: defaultdict(float))
    seen: dict = defaultdict(Counter)
    catch_up: set = set()
    roles = [r for r in ("solar", "import", "export", "charge", "discharge") if r in timelines]
    for role in roles:
        for h, u in timelines[role].use.items():
            day = datetime.fromtimestamp(h * HOUR, tz).date()
            days[day][role] += u
            seen[day][role] += 1
        # After an outage, days of energy land in one hour, so skip that day.
        for _, back, before, after in timelines[role].gaps:
            if before is after:
                catch_up.add((datetime.fromtimestamp(back * HOUR, tz).date(), role))
        # Nor while a total was frozen, nor when it caught up.
        for _, start, back, _ in timelines[role].stuck():
            day = datetime.fromtimestamp(start * HOUR, tz).date()
            while day <= datetime.fromtimestamp(back * HOUR, tz).date():
                catch_up.add((day, role))
                day += timedelta(days=1)
    span = {r: (min(timelines[r].use), max(timelines[r].use)) for r in roles}
    span = {r: tuple(datetime.fromtimestamp(h * HOUR, tz).date() for h in v)
            for r, v in span.items()}
    months: dict = {}
    if not days:
        return []
    day, end = min(days), max(days)
    while day <= end:
        m = months.setdefault((day.year, day.month), {
            **{r: 0.0 for r in ("solar", "import", "export", "charge", "discharge", "house")},
            "days": 0, "used": 0, "missing": Counter(), "negative": 0})
        m["days"] += 1
        got, d = seen.get(day, Counter()), days.get(day, {})
        for r in roles:
            m[r] += d.get(r, 0.0)
        # A role only counts as missing inside the dates it was ever recorded.
        absent = [r for r in roles if span[r][0] <= day <= span[r][1]
                  and (not got[r] or (day, r) in catch_up)]
        if got["import"] < 20 and "import" not in absent:
            absent.append("import")
        for r in absent:
            m["missing"][r] += 1
        if (day, "solar") not in catch_up and "import" not in absent and "export" not in absent \
                and not {"charge", "discharge"} & set(absent):
            house = (d.get("solar", 0) + d.get("import", 0) + d.get("discharge", 0)
                     - d.get("export", 0) - d.get("charge", 0))
            m["house"] += house
            m["used"] += 1
            if house < -0.5:
                m["negative"] += 1
        day += timedelta(days=1)
    return sorted(months.items())
