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
    with_a: int = 0  # how many more sensors are added to a, and to b
    with_b: int = 0

    @property
    def same(self) -> bool:
        big = max(abs(self.use_a), abs(self.use_b))
        return big == 0 or abs(self.use_a - self.use_b) <= 0.05 * big


@dataclass
class Meter:
    """One sensor, or several of one instance that add up to the meter: a tariff each, or an inverter each."""

    members: list[Series]
    use: dict = field(default_factory=dict)
    caught_up: set = field(default_factory=set)  # the first hour after each gap
    frozen: list = field(default_factory=list)   # (last change, next change, amount then)

    def __post_init__(self):
        if len(self.members) == 1:
            s = self.members[0]
            self.use = dict(zip(s.hours, s.use, strict=True))
            self.frozen = list(s.stuck)
        else:
            total: dict = defaultdict(float)
            for s in self.members:
                for h, u in zip(s.hours, s.use, strict=True):
                    total[h] += u
            self.use = {h: total[h] for h in sorted(total)}
            # One tariff doesn't move for a weekend: only all of them together can be frozen
            stuck = [{h for a, b, _ in s.stuck for h in range(a + 1, b)} | (set(self.use) - set(s.hours)) for s in self.members]
            self.frozen = [(a, b, self.use.get(b, 0.0)) for a, b in runs(set.intersection(*stuck))]
        self.caught_up = {after for s in self.members for _, after in s.after_gaps}

    @property
    def first(self) -> Series:
        return self.members[0]


def runs(hours: set) -> list[tuple[int, int]]:
    """Stretches of hours, each as the hour before it and the hour after it."""
    out: list = []
    for h in sorted(hours):
        if out and out[-1][1] == h:
            out[-1][1] = h + 1
        else:
            out.append([h - 1, h + 1])
    return [(a, b) for a, b in out]


def compare(a: Meter, b: Meter) -> Overlap | None:
    common = sorted(a.use.keys() & b.use.keys())
    if not common:
        return None
    # The first shared hour can hold a counter's start-up value, and one after a gap everything a lifetime counter
    # counted meanwhile, which a daily one doesn't have. So skip those.
    skip = a.caught_up | b.caught_up
    body = [h for h in common[1:] if h not in skip] or common
    return Overlap(a.first, b.first, len(common), sum(a.use[h] for h in body), sum(b.use[h] for h in body),
                   common[0], common[-1], len(a.members) - 1, len(b.members) - 1)


def compare_any(a: Meter, b: Meter) -> Overlap | None:
    """As compare, or with the one of a's sensors that b is a copy of."""
    whole = compare(a, b)
    if whole and not whole.same and len(a.members) > 1:
        for s in a.members:
            if (one := compare(Meter([s]), b)) and one.same and one.hours >= 24:
                return one
    return whole


def separate(a: Series, b: Series) -> bool:
    """Whether two sensors that ran side by side counted different things, hour by hour."""
    ub = dict(zip(b.hours, b.use, strict=True))
    # Not while either was frozen, nor when it caught up: that differs even when they count the same thing
    skip = {after for s in (a, b) for _, after in s.after_gaps}
    skip.update(h for s in (a, b) for start, end, _ in s.stuck for h in range(start + 1, end + 1))
    both = [(u, ub[h]) for h, u in zip(a.hours, a.use, strict=True) if h in ub and h not in skip]
    if len(both) < 24 * 7:  # hardly ever both moving: one rests while the other counts, as tariffs do
        both = [(u, ub[h]) for h, u in zip(a.hours, a.use, strict=True) if h in ub]
    big = max(sum(abs(x) for x, _ in both), sum(abs(y) for _, y in both), 1e-9) if both else 1
    return len(both) >= 24 * 7 and sum(abs(x - y) for x, y in both) > 0.01 * big


def meters(role: str, series: list) -> tuple[list[Meter], list]:
    """Put together the sensors of one instance that add up. Returns the meters, and (sensor, why) left out."""
    out, left = [], []
    waiting = sorted(series, key=rank)
    while waiting:
        first = waiting.pop(0)
        members = [first]
        for s in list(waiting):
            if s.source != first.source or s.kind != first.kind:
                continue
            # Home Assistant adds up the sensors of one kind in the Energy dashboard, such as one for each tariff
            together = first.dashboard and s.dashboard
            # The same sensor of the same integration, twice at once, is two devices: an inverter each
            if role in ("solar", "charge", "discharge") and first.sensor and s.sensor == first.sensor:
                together = True
            if together and all(separate(m, s) for m in members):
                members.append(s)
                waiting.remove(s)
        if len(members) > 2 and not first.dashboard:
            # ... unless one of them is already the sum of the others: a gateway, or the whole site
            big = max(members, key=lambda m: abs(m.total))
            rest = sum(m.total for m in members if m is not big)
            if abs(big.total - rest) <= 0.05 * abs(big.total):
                left += [(m, f"part of {big.sid}, which has them all") for m in members if m is not big]
                members = [big]
        out.append(Meter(members))
    return out, left


@dataclass
class Timeline:
    role: str
    chosen: list = field(default_factory=list)   # (series, hours it supplies)
    skipped: list = field(default_factory=list)  # (series, reason, overlap)
    overlaps: list = field(default_factory=list)
    gaps: list = field(default_factory=list)     # (end, start, before, after)
    frozen: list = field(default_factory=list)   # (series, last change, next change, amount then)
    use: dict = field(default_factory=dict)      # hour -> amount
    meters: list = field(default_factory=list)   # the Meters it was joined from, best first
    lowered: dict = field(default_factory=dict)  # hour -> how much of a catch-up was already filled in
    owner: dict = field(default_factory=dict)    # hour -> the (first) series it came from
    spans: dict = field(default_factory=dict)    # id(series) -> first and last hour it supplies

    def span(self, s: Series, fmt) -> dict:
        """The part of the timeline a series supplies."""
        first, last = self.spans[id(s)]
        return {"from": fmt(first), "to": fmt(last + 1)}

    def stuck(self) -> list:
        """Freezes that show in the result: (series, last change, next change, amount then)."""
        return [f for f in self.frozen if any(self.owner.get(h) is f[0] for h in range(f[1] + 1, f[2]))]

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
    # The sensors in this Home Assistant's dashboard keep what they recorded. For old history, the electricity meter's own
    # data comes before what an old instance's sensors made of it: it's what was billed (maintainer, 2026-12-25)
    # Home Assistant makes cost sensors only for what its dashboard uses, so one here was in it once
    ours = s.live and (s.dashboard or (s.kind == "cost" and s.platform == "energy" and s.confidence == "high"))
    tier = 0 if s.manual else 1 if ours else 2 if s.meter else 3
    plant = 0 if "plant" in s.sid or "inverter" not in s.sid else 1
    return (tier, 0 if s.dashboard else 1, conf, ":" in s.sid, s.copy, not s.live, s.derived, s.daily, plant,
            -len(s.hours), s.source, s.sid)


def build_timeline(role: str, series: list, options: Options) -> Timeline:
    tl = Timeline(role)
    owner = tl.owner
    chosen: list[Meter] = []
    found_meters, left = meters(role, series)
    tl.skipped += [(s, why, []) for s, why in left]
    for meter in sorted(found_meters, key=lambda x: rank(x.first)):
        s = meter.first
        found = [o for c in chosen if (o := compare_any(c, meter))]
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
        new = {h for h in meter.use if h not in owner}
        # Hours another sensor was frozen, when this one did count something
        for held, a, b, _ in tl.stuck():
            hours = [h for h in range(a + 1, b) if owner.get(h) is held and h in meter.use]
            if sum(meter.use[h] for h in hours) > 0.5 * len(hours) / 24:
                new.update(hours)
        if len(new) < (24 if s.meter else options.min_days * 24):
            tl.skipped += [(m, "covers the same time as a better match", found) for m in meter.members]
            continue
        for h in new:
            owner[h] = s
            tl.use[h] = meter.use[h]
        tl.frozen += [(s, *f) for f in meter.frozen if f[1] - f[0] >= options.stuck_hours]
        chosen.append(meter)
    # A total that missed some hours, or was frozen, adds them all to its next one. Where another sensor filled those
    # hours in, that would count them twice.
    if len(chosen) > 1:
        for meter in chosen:
            missed: dict = defaultdict(set)
            for s in meter.members:
                for before, after in s.after_gaps:
                    missed[after].update(range(before + 1, after))
            for _, before, after, _ in (f for f in tl.frozen if f[0] is meter.first):
                missed[after].update(range(before + 1, after))
            for after, hours in missed.items():
                if owner.get(after) is meter.first:
                    filled = sum(tl.use[h] for h in hours if h in owner and owner[h] is not meter.first)
                    use = tl.use[after]
                    tl.use[after] = max(use - filled, min(use, 0.0))
                    tl.lowered[after] = tl.lowered.get(after, 0.0) + use - tl.use[after]
    tl.meters = chosen
    # What each sensor supplies
    for meter in chosen:
        for s in meter.members:
            hours = [h for h in s.hours if owner.get(h) is meter.first]
            if hours:
                tl.spans[id(s)] = [hours[0], hours[-1]]
                tl.chosen.append((s, len(hours), s is not meter.first))
    order = {id(s): (tl.spans[id(meter.first)][0] if id(meter.first) in tl.spans else 0, i)
             for i, meter in enumerate(chosen) for s in meter.members}
    tl.chosen.sort(key=lambda c: order[id(c[0])])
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
            if before is after and not before.meter:  # it has no running total to catch up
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
    # Energy was sold, and nothing recorded where it came from: that month had solar before its history starts, so its
    # days without any (cloudy ones, which sold nothing, too) can't give the house's use
    unseen_solar = {(day.year, day.month) for day, d in days.items()
                    if d.get("export", 0) > 0.5 and not {"solar", "discharge"} & set(seen[day])
                    and not ("solar" in span and span["solar"][0] <= day <= span["solar"][1])}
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
        unseen = (day.year, day.month) in unseen_solar and "solar" not in absent \
            and not {"solar", "discharge"} & set(got)
        if unseen:
            absent.append("solar")
        for r in absent:
            m["missing"][r] += 1
        if (day, "solar") not in catch_up and not unseen and "import" not in absent and "export" not in absent \
                and not {"charge", "discharge"} & set(absent):
            house = (d.get("solar", 0) + d.get("import", 0) + d.get("discharge", 0)
                     - d.get("export", 0) - d.get("charge", 0))
            m["house"] += house
            m["used"] += 1
            if house < -0.5:
                m["negative"] += 1
        day += timedelta(days=1)
    return sorted(months.items())
