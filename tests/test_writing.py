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


def everything(live_rows, old, *, unit="kWh", registry=None, dashboard=()):
    """This Home Assistant with several sensors for solar, beside an old instance."""
    live = engine.Source("now", "now", live=True, tz="Australia/Sydney", registry=registry or {})
    live.energy = {"energy_sources": [{"type": "solar", "stat_energy_from": sid} for sid in dashboard]}
    meta = [(i, sid, "Wh" if sid.endswith("_wh") else unit, True) for i, sid in enumerate(live_rows)]
    engine.add_statistics(live, meta, lambda i: [(h * 3600, a, b) for h, a, b in live_rows[meta[i][1]]], OPTIONS)
    engine.assign_roles(live)
    return live, engine.build_timelines([live, old], OPTIONS)["solar"]


def test_every_sensor_of_the_meter_can_have_it(home):
    """Each keeps what it recorded, and one that was off for a while doesn't count what it caught up on twice."""
    off = range(LIVE + 700, LIVE + 760)
    late = LIVE + 400

    def patchy(h):
        return true(h) + (sum(true(x) for x in off) if h == off.stop else 0)

    daily, total = "sensor.sigen_plant_daily_pv_energy", "sensor.sigen_plant_total_pv_generation"
    recorded = {
        daily: rows(true, range(LIVE, NOW)),
        total: rows(patchy, [h for h in range(late, NOW) if h not in off]),
        "sensor.solar_energy_weekly_wh": rows(lambda h: 1000 * true(h), range(late, NOW)),
        "sensor.solar_energy_half": rows(lambda h: true(h) / 2, range(LIVE, NOW)),
        "sensor.solar_energy_stopped": rows(true, range(LIVE, NOW - 400)),
        "sensor.sigen_inverter_daily_pv_energy": rows(true, range(LIVE, NOW)),
    }
    known = dict.fromkeys((daily, total, "sensor.sigen_inverter_daily_pv_energy"), "sigen")
    live, line = everything(recorded, home[1], registry=known, dashboard=[daily])
    target = next(s for s in live.series if s.sid == daily)
    found = {o.series.sid: o for o in engine.others("solar", line, target, live.series)}
    assert {sid: (o.usual, o.why_not) for sid, o in found.items()} == {
        total: (True, None), "sensor.solar_energy_weekly_wh": (False, None),
        "sensor.sigen_inverter_daily_pv_energy": (False, None),
        "sensor.solar_energy_half": (False, "its amounts don't match"), "sensor.solar_energy_stopped": (False, "it no longer records"),
    }
    for sid, factor in ((total, 1), ("sensor.solar_energy_weekly_wh", 1000), (daily, 1)):
        series = target if sid == daily else found[sid].series
        database = {h: (a, b) for h, a, b in recorded[sid]}
        before = dict(database)
        p = engine.make_plan("solar", line, series, database, m.TZ)
        assert all("guess" in n for n in p.notes)  # only about the old sensor's name
        apply(database, *engine.steps(database, p.after, engine.ranges(p.written), NOW - 400))
        assert changes(database) == pytest.approx({h: factor * true(h) for h in range(START, NOW)})
        assert sum(b for _, b in p.months.values()) == pytest.approx(sum(true(h) for h in range(START, NOW)))
        assert sum(a for a, _ in p.months.values()) == pytest.approx(before[NOW - 1][1] / factor)
        apply(database, *engine.steps(database, p.before, engine.ranges(p.written), NOW - 400))
        assert {h: database[h] for h in before} == {h: pytest.approx(v) for h, v in before.items()}


def test_one_part_of_a_meter_never_gets_the_whole(home):
    """Two arrays in the dashboard: only a sensor that has both can have the whole history."""
    a, b = "sensor.roof_east", "sensor.roof_west"
    live, line = everything({
        a: rows(lambda h: true(h) * (h % 3 + 1) / 6, range(LIVE, NOW)), b: rows(lambda h: true(h) * (5 - h % 3) / 6, range(LIVE, NOW)),
        "sensor.solar_energy_both": rows(true, range(LIVE, NOW)),
        "sensor.solar_energy_east": rows(lambda h: true(h) * (h % 3 + 1) / 6, range(LIVE, NOW)),
    }, home[1], dashboard=[a, b])
    by_sid = {s.sid: s for s in live.series}
    found = {o.series.sid: o.why_not for o in engine.others("solar", line, by_sid[a], live.series)}
    assert found == {"sensor.solar_energy_both": None, "sensor.solar_energy_east": "its amounts don't match"}


def test_costs_are_joined_as_recorded():
    """What it cost, from a sensor in $ and one that has since been replaced, into the one the dashboard uses."""
    def grid(name, sensors, dash, *, live=False):
        src = engine.Source(name, name, live=live, tz="Australia/Sydney")
        src.energy = {"energy_sources": [{"type": "grid", "stat_energy_from": sid} for sid in dash]}
        meta = [(i, sid, unit, True) for i, (sid, unit) in enumerate(sensors)]
        engine.add_statistics(src, meta, lambda i: [(h * 3600, x, y) for h, x, y in sensors[meta[i][1:3]]], OPTIONS)
        engine.assign_roles(src, None, "AUD")
        return src

    changed = LIVE + 1000

    def price(h):
        return true(h) * (0.3 if h % 50 else -0.1)  # it's below zero now and then

    new, before = "sensor.daily_bought", "sensor.total_bought"
    live = grid("now", {
        (new, "kWh"): rows(true, range(LIVE, NOW)), (f"{new}_cost", "AUD"): rows(price, range(changed, NOW)),
        (before, "kWh"): rows(true, range(LIVE, NOW)), (f"{before}_cost", "AUD"): rows(price, range(LIVE, changed)),
    }, [new], live=True)
    old = grid("old", {("sensor.bought", "kWh"): rows(true, range(START, LIVE)), ("sensor.bought_cost", "$"): rows(price, range(START, LIVE))},
               ["sensor.bought"])
    by_sid = {s.sid: s for s in live.series}
    if by_sid[f"{before}_cost"].role is None:  # not recognised from its name: the user says so
        engine.assign_roles(live, {f"{before}_cost": "import_cost"}, "AUD")
    line = engine.build_timelines([live, old], OPTIONS)["import_cost"]
    assert not any("recorded in" in why for _, why, _ in line.skipped)
    target = by_sid[f"{new}_cost"]
    assert engine.live_meter(line).first is target
    database = {h: (a, b) for h, a, b in rows(price, range(changed, NOW))}
    p = engine.make_plan("import_cost", line, target, database, m.TZ)
    assert p.unit == "AUD"
    apply(database, *engine.steps(database, p.after, engine.ranges(p.written), NOW - 400))
    assert changes(database) == pytest.approx({h: price(h) for h in range(START, NOW)})


@pytest.mark.parametrize(("symbol", "currency", "unit"), [
    ("$", "AUD", "AUD"), ("$", "EUR", "$"), ("€", "EUR", "EUR"), ("USD", "AUD", "USD"),
])
def test_a_symbol_means_this_home_assistants_currency(symbol, currency, unit):
    src = engine.Source("now", "now", tz="Australia/Sydney")
    engine.add_statistics(src, [(0, "sensor.gas_cost", symbol, True)], lambda _: [(h * 3600, a, b) for h, a, b in rows(true, range(START, LIVE))], OPTIONS)
    engine.assign_roles(src, None, currency)
    assert src.series[0].base_unit == unit


def test_a_cost_sensor_the_dashboard_used_before_comes_before_an_old_instances():
    """Both instances ran at once, with other prices. Home Assistant only makes these sensors for its own dashboard."""
    changed = LIVE + 1000
    here = engine.Source("now", "now", live=True, tz="Australia/Sydney")
    old = engine.Source("old", "old", tz="Australia/Sydney")
    before, after = "sensor.sigen_plant_total_imported_energy", "sensor.sigen_plant_daily_grid_import_energy"
    for src, sensors in ((here, {before: true, after: true, f"{before}_cost": lambda h: 0.1, f"{after}_cost": lambda h: 0.2}),
                         (old, {after: true, f"{after}_cost": lambda h: 5.0})):
        src.energy = {"energy_sources": [{"type": "grid", "stat_energy_from": after}]}
        src.registry = {sid: "energy" if sid.endswith("_cost") else "sigen" for sid in sensors}
        spans = {f"{before}_cost": range(LIVE, changed), f"{after}_cost": range(changed, NOW)} if src is here else {}
        meta = [(i, sid, "AUD" if sid.endswith("_cost") else "kWh", True) for i, sid in enumerate(sensors)]
        engine.add_statistics(src, meta, lambda i, m=meta, s=sensors, w=spans, o=src is old: [
            (h * 3600, a, b) for h, a, b in rows(s[m[i][1]], w.get(m[i][1], range(START if o else LIVE, NOW)))], OPTIONS)
        engine.assign_roles(src)
    line = engine.build_timelines([here, old], OPTIONS)["import_cost"]
    assert all(line.use[h] == pytest.approx(5.0) for h in range(START, LIVE))
    assert all(line.use[h] == pytest.approx(0.1) for h in range(LIVE, changed))
    assert all(line.use[h] == pytest.approx(0.2) for h in range(changed, NOW))
    assert engine.live_meter(line).first.sid == f"{after}_cost"


def costs(name, sensors, dashboard, *, live=False):
    """Gas sensors and their costs. sensors: {entity id: rows}."""
    src = engine.Source(name, name, live=live, tz="Australia/Sydney")
    src.energy = {"energy_sources": [{"type": "gas", "stat_energy_from": dashboard}]}
    src.registry = {sid: "energy" if sid.endswith("_cost") else "esphome" for sid in sensors}
    meta = [(i, sid, "AUD" if sid.endswith("_cost") else "m³", True) for i, sid in enumerate(sensors)]
    engine.add_statistics(src, meta, lambda i: [(h * 3600, a, b) for h, a, b in sensors[meta[i][1]]], OPTIONS)
    engine.assign_roles(src)
    return src


def test_costs_are_kept_when_the_dashboards_sensor_changes():
    """The new sensor has no costs yet. The one before is only recognised by its name, and an old instance disagrees with it."""
    today, year = "sensor.monitor_gas_today", "sensor.monitor_gas_year"
    here = costs("now", {
        today: rows(lambda h: 0.1, range(LIVE, NOW)), year: rows(lambda h: 0.2, range(LIVE, NOW)),
        f"{today}_cost": rows(lambda h: 0.3, range(LIVE, NOW)),
    }, year, live=True)
    old = costs("old", {today: rows(lambda h: 0.1, range(START, NOW)), f"{today}_cost": rows(lambda h: 0.2, range(START, NOW))}, today)
    line = engine.build_timelines([here, old], OPTIONS)["gas_cost"]
    assert all(line.use[h] == pytest.approx(0.3) for h in range(LIVE, NOW))
    assert all(line.use[h] == pytest.approx(0.2) for h in range(START, LIVE))
    assert engine.live_meter(line).first.sid == f"{today}_cost"


def test_a_total_that_restarted_is_put_right():
    """A cost sensor goes back into the dashboard after weeks. Home Assistant begins its total at 0, which takes all of it away."""
    gas, other = "sensor.monitor_gas_total", "sensor.monitor_gas_today"
    stopped, back = LIVE + 500, LIVE + 1500
    database = {h: (a, b) for h, a, b in rows(lambda h: 0.2, range(LIVE, stopped)) + rows(lambda h: 0.2, range(back, NOW))}
    assert changes(database)[back] < -90
    here = costs("now", {
        gas: rows(lambda h: 0.1, range(LIVE, NOW)), other: rows(lambda h: 0.1, range(LIVE, NOW)),
        f"{gas}_cost": [(h, *v) for h, v in database.items()], f"{other}_cost": rows(lambda h: 0.3, range(stopped, back)),
    }, gas, live=True)
    before = dict(database)
    line = engine.build_timelines([here], OPTIONS)["gas_cost"]
    target = next(s for s in here.series if s.sid == f"{gas}_cost")
    p = engine.make_plan("gas_cost", line, target, database, m.TZ)
    assert any("again at 0" in n for n in p.notes)
    apply(database, *engine.steps(database, p.after, engine.ranges(p.written), NOW - 400))
    use = changes(database)
    assert all(use[h] == pytest.approx(0.3 if stopped <= h < back else 0.2) for h in range(LIVE, NOW) if h != back)
    assert 0 <= use[back] <= 0.2
    assert engine.steps(database, p.after, engine.ranges(p.written), NOW - 400) == ([], [])
    apply(database, *engine.steps(database, p.before, engine.ranges(p.written), NOW - 400))
    assert {h: database[h] for h in before} == {h: pytest.approx(v) for h, v in before.items()}
