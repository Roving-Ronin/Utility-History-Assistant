# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""The result as text to download, and as data for the page."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime

from .model import HOUR, MAIN_ROLES, ROLE_NAMES

# --- Report ----------------------------------------------------------------

def make_report(sources, timelines, months, tz, tz_name, options, version) -> str:
    out: list[str] = []
    w = out.append
    multi = len(sources) > 1

    def when(h, fmt="%d %b %Y"):
        return datetime.fromtimestamp(h * HOUR, tz).strftime(fmt)

    def long(h):
        return when(h, "%d %b %Y %H:%M")

    def length(hours):
        return f"{hours / 24:.1f} days" if hours >= 48 else f"{hours} hours"

    def amount(s, v):
        return f"{v:,.2f} {s.base_unit}" if s.kind == "cost" else f"{v:,.1f} {s.base_unit}"

    def name(s):
        return f"{s.sid} [{s.source}]" if multi else s.sid

    def more(n):
        return f" and {n} more added to it" if n else ""

    def head(text):
        w("")
        w(text)
        w("=" * len(text))

    w(f"Home Assistant energy history report (Utility History Assistant {version}, read-only)")
    w(f"Dates are in {tz_name}. Energy is in kWh, gas and water volumes in m³.")

    head("Sources")
    for src in sources:
        w(f"{src.label}: {src.file}")
        if src.meter:
            w("  Electricity meter data from the network or retailer")
            for note in src.notes:
                w(f"  {note}")
            continue
        w(f"  Home Assistant {src.version or 'version unknown'}, database schema "
          f"{src.schema or 'unknown'}, {len(src.series)} usable running totals")
        w(f"  Energy dashboard settings: {'found' if src.energy else 'not available'}; "
          f"entity registry: {'found' if src.registry else 'not available'}")
        if src.no_rows:
            w(f"  {src.no_rows} energy, volume or cost statistics have no rows")
        for note in src.notes:
            w(f"  Note: {note}")

    nmis = {s.sid.split(":")[0] for src in sources for s in src.series if s.meter and s.sid[17:18] == "_"}
    if len(nmis) > 1:
        w("")
        w(f"These are different electricity meters: {', '.join(sorted(nmis))}. Remove any that aren't this home's.")

    head("Suggested timeline for each meter")
    w("Check these before relying on them. 'certain' came from your Energy dashboard,")
    w("'high' from a known integration, 'low' is only a guess from the name.")
    for role in MAIN_ROLES:
        tl = timelines.get(role)
        if not tl:
            continue
        w("")
        w(f"{ROLE_NAMES[role]}")
        prev = None
        for s, supplied, additive in tl.chosen:
            for a, b, before, after in tl.gaps:
                if after is s and before is prev and before is not s:
                    w(f"    -- gap: {long(a + 1)} to {long(b)} ({length(b - a - 1)}) --")
            owner = s.profile or s.platform or "integration unknown"
            tag = ", added to the others" if additive else ""
            w(f"  {when(s.first)} to {when(s.last)}  {name(s)}")
            w(f"      {owner}; {s.confidence} ({s.why}){tag}; total {amount(s, s.total)}")
            if supplied < len(s.hours):
                w(f"      supplies {supplied:,} of its {len(s.hours):,} hours; "
                  "another sensor covers the rest")
            prev = s
        inner = [g for g in tl.gaps if g[2] is g[3]]
        if inner:
            w(f"    {len(inner)} gap(s) inside a sensor's own history, listed under Problems")
        for s, reason, _ in tl.skipped:
            w(f"  not used: {name(s)}: {reason}")

    # Only what needs a decision: copies that agree are counted, and guesses that don't are left out
    twice, differ, metered = [], [], []
    for role, tl in timelines.items():
        metered += [(role, o) for o in tl.overlaps if o.hours >= 24 and bool(o.b.meter) != bool(o.a.meter)
                    and not (o.a if o.b.meter else o.b).confidence == "low"]
        same = {(o.b.source, o.b.sid) for o in tl.overlaps if o.hours >= 24 and o.same}
        if same:
            twice.append(f"{ROLE_NAMES[role]}: {len(same)} other sensor(s) recorded the same amounts")
        differ += [(role, o) for o in tl.overlaps
                   if o.hours >= 24 and not o.same and o.b.confidence != "low" and not o.b.copy
                   and not o.b.derived and bool(o.b.meter) == bool(o.a.meter)]
    if metered:
        head("Compared with the electricity meter")
        for role, o in metered:
            (s, use, n), (data, billed) = ((o.a, o.use_a, o.with_a), (o.b, o.use_b)) if o.b.meter \
                else ((o.b, o.use_b, o.with_b), (o.a, o.use_a))
            apart = f"{abs(use - billed) / billed:.1%} apart" if billed else "nothing on the meter"
            w(f"{ROLE_NAMES[role]}: {when(o.start)} to {when(o.end)}, {apart}")
            w(f"  {name(s)}{more(n)}: {amount(s, use)}")
            w(f"  {name(data)}: {amount(data, billed)}")
    if twice or differ:
        head("Sensors that recorded the same hours")
        for line in twice:
            w(line)
        for role, o in differ:
            w(f"{ROLE_NAMES[role]}: {when(o.start)} to {when(o.end)}, {o.hours:,} shared hours")
            w(f"  {name(o.a)}{more(o.with_a)}: {amount(o.a, o.use_a)}")
            w(f"  {name(o.b)}{more(o.with_b)}: {amount(o.b, o.use_b)}")
            w("  amounts differ, decide which one to trust")

    head("Problems in the recorded data")
    w("For the sensors used above.")
    problems = 0
    listed = [s for src in sources for s in src.series if s.role]
    for line, s in [(tl, c[0]) for tl in timelines.values() for c in tl.chosen]:
        lines = []
        unfilled = {g[:2] for g in line.gaps}
        for a, b, delta in s.gaps:
            if (a, b) not in unfilled:
                lines.append(f"gap {long(a + 1)} to {long(b)}, filled in from another sensor")
                continue
            lines.append(f"gap {long(a + 1)} to {long(b)} ({length(b - a - 1)}); "
                         + ("missing from the meter data" if s.meter else f"{amount(s, delta)} landed in the first hour after it"))
        for _, a, b, delta in [x for x in line.stuck() if x[0] is s]:
            lines.append(f"no change from {long(a)} to {long(b)} ({length(b - a)}); "
                         f"{amount(s, delta)} recorded when it moved again")
        if s.spikes:
            lines.append(f"{len(s.spikes)} impossible hour(s) left out, "
                         f"{amount(s, sum(d for _, d in s.spikes))} in all:")
        for t, delta in s.spikes:
            lines.append(f"  {long(t)}: {amount(s, delta)}")
        for t, before in s.restarts:
            lines.append(f"Home Assistant started its running total again at {long(t)}, after {amount(s, before)}; "
                         "counted on from there")
        for t, before, after in s.resets:
            lines.append(f"counter reset {long(t)}: {before:,.1f} to {after:,.1f}")
        for t, delta in s.backwards:
            lines.append(f"total went backwards {long(t)}: {amount(s, delta)}")
        if s.ended:
            lines.append(f"nothing changed after {long(s.last + 1)}, though it was recorded until {long(s.ended)}: left out")
        if s.duplicates:
            lines.append(f"{s.duplicates} duplicate rows ignored")
        if s.short_gaps > 24:
            lines.append(f"{s.short_gaps:,} short gaps under {options.gap_hours} hours "
                         "(normal if the device sleeps at night)")
        if lines:
            problems += 1
            w(name(s))
            for text in lines[:options.max_lines]:
                w(f"  {text}")
            if len(lines) > options.max_lines:
                w(f"  ... and {len(lines) - options.max_lines} more")
    if not problems:
        w("None found.")

    head("Energy balance by month (kWh)")
    if not months:
        w("Not possible: no grid import history was recognised.")
    else:
        w("House = solar + import + discharge - export - charge. It should look like")
        w("your normal use. Conversion losses mean it is never exact.")
        w("")
        w(f"{'Month':<9}{'Solar':>9}{'Import':>9}{'Export':>9}{'Charge':>9}"
          f"{'Disch.':>9}{'House':>9}{'Per day':>9}  Notes")
        for (y, mth), m in months:
            notes = [f"{ROLE_NAMES[r].lower()} incomplete on {n} day(s)"
                     for r, n in m["missing"].items()]
            if m["negative"]:
                notes.append(f"house use negative on {m['negative']} day(s)")
            per_day = f"{m['house'] / m['used']:,.1f}" if m["used"] else "-"
            house = f"{m['house']:,.0f}" if m["used"] else "-"
            w(f"{datetime(y, mth, 1):%b %Y} " + "".join(
                f"{m[r]:>9,.0f}" for r in ("solar", "import", "export", "charge", "discharge"))
              + f"{house:>9}{per_day:>9}  {'; '.join(notes)}")
        w("House and Per day only count days with complete grid and battery data, and no frozen sensors.")

    # A sensor of each solar panel, phase or battery module: known, so counted rather than listed
    parts = Counter(s.profile for src in sources for s in src.series if not s.role and s.profile and not s.manual)
    loose = [s for src in sources for s in src.series if not s.role and (not s.profile or s.manual)]
    if parts or loose:
        head("Not assigned to a role")
        for profile, n in parts.items():
            w(f"{n} {profile} sensor(s) that aren't whole-home meters")
        for s in loose[:options.max_loose]:
            detail = f"{s.profile}, not a whole-home meter" if s.profile \
                else (s.platform or "integration unknown")
            w(f"{name(s)}: {amount(s, s.total)}, {when(s.first)} to {when(s.last)} ({detail})")
        if len(loose) > options.max_loose:
            w(f"... and {len(loose) - options.max_loose} more")
    others = [s for s in listed if s.role in ("device", "house")]
    if others:
        head("Devices and house consumption")
        for s in others:
            w(f"{name(s)}: {amount(s, s.total)}, {when(s.first)} to {when(s.last)}")
    return "\n".join(out) + "\n"


def to_json(sources, timelines, months, tz) -> dict:
    """Everything the page shows."""
    def iso(h):
        return datetime.fromtimestamp(h * HOUR, tz).isoformat()

    def series(s):
        return {
            "source": s.source, "statistic_id": s.sid, "unit": s.unit,
            "base_unit": s.base_unit, "integration": s.platform, "profile": s.profile,
            "kind": s.kind, "chosen": s.manual, "role": s.role, "confidence": s.confidence, "reason": s.why,
            "in_dashboard": s.dashboard, "meter": bool(s.meter), "copy": s.copy, "derived": s.derived, "first": iso(s.first), "last": iso(s.last),
            "hours": len(s.hours), "total": round(s.total, 4),
            "gaps": [{"from": iso(a + 1), "to": iso(b), "hours": b - a - 1,
                      "after": round(d, 4)} for a, b, d in s.gaps],
            "ended": iso(s.ended) if s.ended else None, "short_gaps": s.short_gaps, "duplicates": s.duplicates,
            "restarts": [{"at": iso(t), "before": b} for t, b in s.restarts],
            "resets": [{"at": iso(t), "before": b, "after": a} for t, b, a in s.resets],
            "backwards": [{"at": iso(t), "amount": d} for t, d in s.backwards],
            "stuck": [{"from": iso(a), "to": iso(b), "hours": b - a, "after": round(d, 4)}
                      for a, b, d in s.stuck],
            "spikes": [{"at": iso(t), "amount": d} for t, d in s.spikes],
        }

    def key(s):
        return {"source": s.source, "statistic_id": s.sid}

    def monthly(t):
        totals = defaultdict(float)
        for h, u in t.use.items():
            totals[datetime.fromtimestamp(h * HOUR, tz).strftime("%Y-%m")] += u
        return {m: round(v, 3) for m, v in sorted(totals.items())}

    return {
        "sources": [{"label": x.label, "file": x.file, "version": x.version,
                     "schema": x.schema, "ignored": dict(x.ignored),
                     "series": [series(s) for s in x.series]} for x in sources],
        "timelines": {r: {
            "chosen": [{**key(s), "hours": n, "additive": add, **t.span(s, iso)} for s, n, add in t.chosen],
            "skipped": [{**key(s), "reason": why} for s, why, _ in t.skipped],
            "gaps": [{"from": iso(a + 1), "to": iso(b), "hours": b - a - 1,
                      "before": key(x), "after": key(y)} for a, b, x, y in t.gaps],
            "segments": [{**key(s), "from": iso(a), "to": iso(b + 1)} for s, a, b in t.segments(24)],
            "stuck": [{**key(s), "from": iso(a), "to": iso(b), "hours": b - a, "after": round(d, 4)}
                      for s, a, b, d in t.stuck()],
            "overlaps": [{"a": key(o.a), "b": key(o.b), "hours": o.hours,
                          "use_a": o.use_a, "use_b": o.use_b, "same": o.same,
                          "with_a": o.with_a, "with_b": o.with_b}
                         for o in t.overlaps],
            "unit": t.chosen[0][0].base_unit,
            "monthly": monthly(t),
            "total": round(sum(t.use.values()), 4)} for r, t in timelines.items()},
        "months": [{"month": f"{y}-{m:02d}", **{k: (dict(v) if isinstance(v, Counter) else v)
                                                for k, v in d.items()}}
                   for (y, m), d in months],
    }
