# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""What gets written into a sensor's running total, and taking it out again. Made-up numbers."""

import random

import pytest

from custom_components.utility_history_assistant import engine

from . import made_up as m
from .test_engine import OPTIONS

START = m.H(2025, 1, 1)
LIVE, NOW = START + 1000, START + 3000


def source(name, series, *, live=False, dashboard=()):
    """series: {entity id: rows}, already in kWh."""
    src = engine.Source(name, name, live=live, tz="Australia/Sydney")
    src.energy = {"energy_sources": [{"type": "solar", "stat_energy_from": sid} for sid in dashboard]}
    meta = [(i, sid, "kWh", True) for i, sid in enumerate(series)]
    engine.add_statistics(src, meta, lambda i: [(h * 3600, a, b) for h, a, b in series[meta[i][1]]], OPTIONS)
    engine.assign_roles(src)
    return src


def rows(use, hours, state0=0.0):
    total, out = 0.0, []
    for h in hours:
        total += use(h)
        out.append((h, state0 + total, total))
    return out


def true(h):
    return 1 + h % 24 / 10


def changes(database):
    """Each hour's amount, as Home Assistant works it out."""
    out, last = {}, 0.0
    for h in sorted(database):
        out[h] = database[h][1] - last
        last = database[h][1]
    return out


def apply(database, shifts, new):
    for hour, amount in shifts:
        for h in database:
            if h >= hour:
                database[h] = (database[h][0], database[h][1] + amount)
    for hour, state, total in new:
        database[hour] = (state, total)


@pytest.fixture
def home():
    """A sensor that was off for 100 hours, and later frozen for 60, then caught up. An old instance has all of it."""
    off, frozen = range(LIVE + 200, LIVE + 300), range(LIVE + 1500, LIVE + 1560)
    total, out, held = 0.0, [], 0.0
    for h in range(LIVE, NOW):
        if h in off:
            held += true(h)
            continue
        if h in frozen:
            held += true(h)
        else:
            total, held = total + true(h) + held, 0.0
        out.append((h, 500 + total, total))
    live = source("now", {"sensor.pv_energy_total": out}, live=True, dashboard=["sensor.pv_energy_total"])
    old = source("old", {"sensor.old_pv_energy_total": rows(true, range(START, NOW - 100))})
    return live, old, {h: (a, b) for h, a, b in out}


def plan(live, old, database):
    line = engine.build_timelines([live, old], OPTIONS)["solar"]
    return engine.make_plan("solar", line, live.series[0], database, m.TZ)


def test_the_whole_history_ends_up_in_the_sensor(home):
    live, old, database = home
    before = dict(database)
    p = plan(live, old, database)
    assert p.added == [*range(START, LIVE), *range(LIVE + 200, LIVE + 300)]
    assert set(p.written) - set(p.added) == set(range(LIVE + 1501 - 1, LIVE + 1560))
    apply(database, *engine.steps(database, p.after, engine.ranges(p.written), NOW - 400))
    assert changes(database) == pytest.approx({h: true(h) for h in range(START, NOW)})
    assert engine.steps(database, p.after, engine.ranges(p.written), NOW - 400) == ([], [])
    assert sum(b for _, b in p.months.values()) == pytest.approx(sum(true(h) for h in range(START, NOW)))
    assert sum(a for a, _ in p.months.values()) == pytest.approx(before[NOW - 1][1])
    # And back
    apply(database, *engine.steps(database, p.before, engine.ranges(p.written), NOW - 400))
    assert {h: database[h] for h in before} == {h: pytest.approx(v) for h, v in before.items()}
    assert not any(changes(database)[h] for h in p.added)


@pytest.mark.parametrize("seed", range(12))
def test_interrupted_anywhere_it_can_be_finished_or_undone(home, seed):
    """Home Assistant keeps recording meanwhile, carrying on from the last total."""
    live, old, database = home
    dice = random.Random(seed)  # noqa: S311
    original = dict(database)
    p = plan(live, old, database)
    written = engine.ranges(p.written)
    recent = dice.choice([START, LIVE + 250, LIVE + 1520, NOW - 400, NOW + 50])
    newest = [NOW]

    def record():
        last = database[newest[0] - 1]
        database[newest[0]] = (last[0] + 7, last[1] + 7)
        newest[0] += 1

    for goal in dice.choices([p.after, p.before], k=4) + [p.after]:
        shifts, new = engine.steps(database, goal, written, recent)
        for shift in shifts[:dice.randint(0, len(shifts))]:
            apply(database, [shift], [])
            record()
        if dice.random() < 0.5:
            apply(database, *engine.steps(database, goal, written, recent))
            apply(database, [], new[:0])
        record()
    apply(database, *engine.steps(database, p.after, written, recent))
    assert engine.steps(database, p.after, written, recent) == ([], [])
    use = changes(database)
    assert {h: use[h] for h in range(START, NOW)} == pytest.approx({h: true(h) for h in range(START, NOW)})
    assert all(use[h] == pytest.approx(7) for h in range(NOW, newest[0]))
    apply(database, *engine.steps(database, p.before, written, recent))
    use = changes(database)
    assert {h: database[h][1] for h in original} == pytest.approx({h: v[1] for h, v in original.items()})
    assert all(use[h] == pytest.approx(7) for h in range(NOW, newest[0]))


def test_separate_statistics_stop_where_the_sensor_starts(home):
    live, old, _ = home
    line = engine.build_timelines([live, old], OPTIONS)["solar"]
    p = engine.make_plan("solar", line, None, {}, m.TZ)
    assert p.written == list(range(START, LIVE))
    assert p.after[LIVE - 1] == pytest.approx(sum(true(h) for h in range(START, LIVE)))


def test_nothing_to_write_when_only_this_home_assistant_is_read(home):
    live, _, database = home
    line = engine.build_timelines([live], OPTIONS)["solar"]
    assert engine.make_plan("solar", line, live.series[0], database, m.TZ).written == []


def test_an_impossible_hour_is_replaced(home):
    _, old, _ = home
    bad = [(h, a + (90000 if h >= LIVE + 50 else 0), b + (90000 if h >= LIVE + 50 else 0)) for h, a, b in rows(true, range(LIVE, NOW))]
    live = source("now", {"sensor.pv_energy_total": bad}, live=True, dashboard=["sensor.pv_energy_total"])
    database = {h: (a, b) for h, a, b in bad}
    p = plan(live, old, database)
    apply(database, *engine.steps(database, p.after, engine.ranges(p.written), NOW - 400))
    assert max(changes(database).values()) < 4
    assert "impossible" in p.notes[0]


def test_what_the_dashboard_already_has_isnt_added_twice(home):
    """PVOutput's history, say, as a solar source of its own beside the inverter's."""
    live, old, database = home
    dashboard = ["sensor.pv_energy_total", "pvoutput:solar"]
    both = source("now", {
        "sensor.pv_energy_total": [(h, a, b) for h, (a, b) in database.items()],
        "pvoutput:solar": rows(true, range(START + 400, NOW)),
    }, live=True, dashboard=dashboard)
    line = engine.build_timelines([both, old], OPTIONS)["solar"]
    p = engine.make_plan("solar", line, both.series[0], database, m.TZ)
    assert p.written == list(range(START, START + 400))
    assert "pvoutput:solar" in p.notes[0]
    assert engine.make_plan("solar", line, None, {}, m.TZ).written == list(range(START, START + 400))


def test_days_that_would_land_in_one_hour_are_pointed_out(home):
    """An older sensor froze for ten days, then recorded them all at once. A backup that has them fixes it."""
    live, old, database = home
    frozen = range(START + 300, START + 540)
    total, out, held = 0.0, [], 0.0
    for h in range(START, LIVE + 100):
        if h in frozen:
            held += true(h)
        else:
            total, held = total + true(h) + held, 0.0
        out.append((h, total, total))
    lumpy = source("older", {"sensor.old_pv_energy_total": out})
    alone = plan(live, lumpy, database)
    lump = sum(true(h) for h in range(START + 300, START + 541))
    assert any(f"{lump:,.0f} kWh would go into a single hour" in n for n in alone.notes)
    both = engine.build_timelines([live, lumpy, old], OPTIONS)["solar"]
    p = engine.make_plan("solar", both, live.series[0], database, m.TZ)
    assert not any("single hour" in n for n in p.notes)
    before, after = (sum(x[i] for x in p.months.values()) for i in (0, 1))
    assert after == pytest.approx(before + p.amount - p.lowered)


def test_totals_are_shown_when_there_is_nothing_to_add(home):
    live, _, database = home
    line = engine.build_timelines([live], OPTIONS)["solar"]
    p = engine.make_plan("solar", line, live.series[0], database, m.TZ)
    assert not p.written
    totals = [sum(x[i] for x in p.months.values()) for i in (0, 1)]
    assert totals == pytest.approx([database[NOW - 1][1]] * 2)


def test_this_home_assistants_own_sensors_come_before_an_old_ones(home):
    """An old instance's monitor ran on beside the new system for a while, then stopped counting for days at a time.

    Energy Manager's sensor here is worked out from others, and the two differ. It still recorded these hours itself.
    """
    start, switch = START + 500, START + 700
    here = engine.Source("now", "now", live=True, tz="Australia/Sydney")
    old = engine.Source("old", "old", tz="Australia/Sydney")

    def monitor(h):
        return 0.0 if h > switch + 60 else true(h) * 1.3

    here.registry = {"sensor.imported_energy_total": "integration"}
    old.registry = {"sensor.sa_todays_energy_imported": "template"}
    for src, sid, data in ((here, "sensor.imported_energy_total", rows(true, range(switch, NOW))),
                           (old, "sensor.sa_todays_energy_imported", rows(monitor, range(start, switch + 200)))):
        engine.add_statistics(src, [(0, sid, "kWh", True)], lambda _, data=data: [(h * 3600, a, b) for h, a, b in data], OPTIONS)
        engine.assign_roles(src)
    [ours], [theirs] = here.series, old.series
    assert (ours.role, ours.confidence, ours.derived, theirs.role) == ("import", "high", True, "import")
    line = engine.build_timelines([here, old], OPTIONS)["import"]
    assert all(line.owner[h] is ours for h in range(switch, NOW))
    assert all(line.owner[h] is theirs for h in range(start, switch))


def test_history_from_a_guess_is_pointed_out(home):
    live, _, database = home
    guess = source("old", {"sensor.roof_solar_energy": rows(true, range(START, LIVE))})
    assert guess.series[0].confidence == "low"
    p = plan(live, guess, database)
    assert any("sensor.roof_solar_energy" in n and "guess" in n for n in p.notes)
