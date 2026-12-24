"""Shapes found in a real household's history (2026-12-25), rebuilt with made-up numbers.

A new integration in the Energy dashboard, an older one before it, every total frozen for ten days, a lifetime counter
that glitched, many helpers and per-device sensors with meter-like names, and years of solar read back from PVOutput.
"""

import math
from datetime import datetime

import pytest

from custom_components.utility_history_assistant import engine

from . import made_up as m
from .test_engine import OPTIONS, near, result

OUTAGE = m.H(2026, 1, 28, 22)
PVO, START, FREEZE, THAW, GLITCH, NEW, END = (
    m.H(2025, 1, 1), m.H(2025, 9, 15), m.H(2026, 1, 30, 11), m.H(2026, 2, 9, 11), m.H(2025, 12, 5, 17),
    m.H(2026, 6, 12), m.H(2026, 9, 1),
)


def flows(hour):
    """One made-up hour: solar, import, export, charge, discharge. The home always uses 2 kWh."""
    clock = datetime.fromtimestamp(hour * 3600, m.TZ).hour
    solar = 9 * max(0, math.sin((clock - 6) / 12 * math.pi)) if 6 <= clock <= 18 else 0
    spare = max(solar - 2, 0)
    charge, discharge = min(spare, 3), 1.5 if solar < 2 else 0
    net = 2 + charge - solar - discharge
    return {"solar": solar, "import": max(net, 0), "export": max(-net, 0), "charge": charge, "discharge": discharge}


TRUE = {h: flows(h) for h in range(PVO, END)}


def true(role, first, last):
    return sum(TRUE[h][role] for h in range(first, last))


def rows(role, first, last, *, lifetime=False, lost=(OUTAGE, THAW), scale=1.0):
    """A sensor's hourly rows. Frozen in between: a lifetime total catches up afterwards, a daily one never does."""
    total, held, out = 0.0, 0.0, []
    for h in range(first, last):
        use = TRUE[h][role] * scale
        if lost and OUTAGE < h < lost[1]:
            held += use
        else:
            total += use + (held if lifetime else 0)
            held = 0.0
        if not OUTAGE < h < FREEZE:  # the freeze began with an outage
            out.append((h, total, total))
    return out


@pytest.fixture
def found(tmp_path):
    glitched = [
        # The counter halved for an hour and came back: Home Assistant adds the whole reading, twice
        (h, state, total + (4000 if h >= GLITCH else 0) + (3900 if h > GLITCH else 0))
        for h, state, total in rows("solar", START, END, lifetime=True)
        if not m.H(2025, 10, 12, 22) < h < m.H(2025, 10, 17, 18)  # and it was missing for five days
    ]
    old, new = "sensor.sigenergy_", "sensor.sigen_plant_"
    series = [
        (old + "total_pv_energy", "kWh", glitched, 1),
        (old + "daily_pv_energy", "kWh", rows("solar", START, END), 1),
        (old + "daily_charge_energy", "kWh", rows("charge", START, END), 1),
        (old + "daily_discharge_energy", "kWh", rows("discharge", START, END), 1),
        ("sensor.daily_imported_energy", "kWh", rows("import", START, END), 1),
        ("sensor.monthly_exported_energy", "kWh", rows("export", START, END), 1),
        (new + "total_pv_generation", "kWh", rows("solar", NEW, END), 1),
        (new + "daily_grid_import_energy", "kWh", rows("import", NEW, END), 1),
        (new + "daily_grid_export_energy", "kWh", rows("export", NEW, END), 1),
        (new + "daily_battery_charge_energy", "kWh", rows("charge", NEW, END), 1),
        (new + "daily_battery_discharge_energy", "kWh", rows("discharge", NEW, END), 1),
        ("pvoutput_uploader:12345_v1", "kWh", rows("solar", PVO, START, lost=()), 1),
        ("pvoutput_uploader:12345_v3", "kWh", rows("import", PVO, START, lost=()), 1),
    ]
    decoys = {
        "sensor.oven_energy_from_grid": "import", "sensor.energy_battery_to_load": "discharge",
        "sensor.pro3em_grid_phase_a_energy_returned": "export", "sensor.monthly_pv_generation": "solar",
        "sensor.sigen_battery_module_1_total_energy_discharged_mysigen": "discharge",
        "sensor.inverter_import_energy_15_minutes": "import",
    }
    series += [(sid, "kWh", rows(role, NEW, END, scale=1.3), 1) for sid, role in decoys.items()]
    grid = {"type": "grid", "stat_energy_from": new + "daily_grid_import_energy",
            "stat_energy_to": new + "daily_grid_export_energy", "stat_cost": None, "stat_compensation": None}
    prefs = {"energy_sources": [
        grid, {"type": "solar", "stat_energy_from": new + "total_pv_generation"},
        {"type": "battery", "stat_energy_from": new + "daily_battery_discharge_energy",
         "stat_energy_to": new + "daily_battery_charge_energy"},
    ]}
    registry = {"data": {"deleted_entities": [], "entities": [
        {"entity_id": "sensor.oven_energy_from_grid", "platform": "home_energy_advisor"},
    ]}}
    m.make_db(tmp_path / "x.db", 53, series)
    m.make_tar(tmp_path / "x.tar", tmp_path / "x.db", prefs, registry)
    source = engine.load(tmp_path / "x.tar", "x", "x.tar", OPTIONS)
    return result(source), source


def chosen(data, role):
    return [c["statistic_id"] for c in data["timelines"][role]["chosen"]]


def test_the_right_sensors_are_joined(found):
    data, _ = found
    assert chosen(data, "solar") == [
        "pvoutput_uploader:12345_v1", "sensor.sigenergy_total_pv_energy", "sensor.sigenergy_daily_pv_energy",
        "sensor.sigen_plant_total_pv_generation",
    ]
    assert chosen(data, "import") == ["sensor.daily_imported_energy", "sensor.sigen_plant_daily_grid_import_energy"]
    assert chosen(data, "discharge") == [
        "sensor.sigenergy_daily_discharge_energy", "sensor.sigen_plant_daily_battery_discharge_energy",
    ]
    roles = {s["statistic_id"]: s["role"] for s in data["sources"][0]["series"]}
    for decoy in ("sensor.oven_energy_from_grid", "sensor.energy_battery_to_load",
                  "sensor.pro3em_grid_phase_a_energy_returned", "sensor.inverter_import_energy_15_minutes",
                  "sensor.sigen_battery_module_1_total_energy_discharged_mysigen"):
        assert roles[decoy] is None, decoy


def test_solar_is_the_true_amount_despite_the_glitch_and_the_freeze(found):
    data, _ = found
    # Everything but the two glitched hours. The frozen days caught up in the lifetime total.
    near(data["timelines"]["solar"]["total"], true("solar", PVO, END), 60)
    by_id = {s["statistic_id"]: s for s in data["sources"][0]["series"]}
    lifetime = by_id["sensor.sigenergy_total_pv_energy"]
    assert [round(x["amount"], -2) for x in lifetime["spikes"]] == [4000, 3900]
    assert lifetime["stuck"][0]["hours"] >= 240
    near(lifetime["stuck"][0]["after"], true("solar", OUTAGE, THAW), 10)


def test_the_page_shows_who_recorded_what(found):
    data, _ = found
    solar = data["timelines"]["solar"]
    assert [(s["statistic_id"].split(".")[-1], s["from"][:10]) for s in solar["segments"]] == [
        ("pvoutput_uploader:12345_v1", "2025-01-01"), ("sigenergy_total_pv_energy", "2025-09-15"),
        ("sigenergy_daily_pv_energy", "2025-10-12"), ("sigenergy_total_pv_energy", "2025-10-17"),
        ("sigen_plant_total_pv_generation", "2026-06-12"),
    ]
    assert [g["from"][:10] for g in solar["gaps"]] == ["2026-01-28"]  # October's was filled in, the outage wasn't
    assert [s["statistic_id"] for s in solar["stuck"]] == ["sensor.sigenergy_total_pv_energy"]


def test_house_use_leaves_out_the_frozen_days(found):
    data, _ = found
    for month in data["months"]:
        if month["used"]:
            near(month["house"] / month["used"], 48, 2)  # 2 kWh an hour, all day
    february = next(x for x in data["months"] if x["month"] == "2026-02")
    assert february["used"] == 28 - 9


def test_the_report_stays_readable(found):
    data, source = found
    timelines = engine.build_timelines([source], OPTIONS)
    months = engine.balance(timelines, m.TZ)
    text = engine.make_report([source], timelines, months, m.TZ, "Australia/Sydney", OPTIONS, "0.0.0")
    assert "impossible hour(s) left out" in text
    assert "no change from 30 Jan 2026" in text
    assert "counter reset" not in text  # daily totals start again every day: not a problem
    assert text.count("\n") < 150


def matched(names, platform=None):
    """Role, profile and whether it's derived, for sensors known only by name."""
    source = engine.Source("x", "x")
    rows_ = [(i * 3600, i, i) for i in range(1, 50)]
    engine.add_statistics(source, [(n, f"sensor.{n}", "kWh", 1) for n in names], lambda _: rows_, OPTIONS)
    for series in source.series:
        series.platform = platform
    engine.assign_roles(source)
    return {s.sid.split(".")[1]: (s.role, s.profile, s.derived) for s in source.series}


ENERGY_MANAGER = {
    ("solar", False): "sigenergy_daily_pv_energy sigenergy_total_pv_energy sungrow_daily_pv_energy "
                      "sungrow_total_pv_energy solaredge_total_pv_energy alphaess_total_pv_energy",
    ("solar", True): "pv_energy_total inverter_daily_pv_generation inverter_total_generated_energy daily_pv_generation "
                     "daily_pv_generation_alt monthly_pv_generation yearly_pv_generation",
    ("charge", False): "sigenergy_daily_charge_energy sigenergy_total_battery_energy_charged sungrow_daily_charge_energy "
                       "sungrow_accumulated_charge_energy alphaess_battery_charge_energy "
                       "solaredge_battery_lifetime_import",
    ("charge", True): "battery_charging_total battery_charging_total_2 inverter_daily_battery_charge "
                      "inverter_total_battery_charge daily_battery_charge monthly_battery_charge yearly_battery_charge",
    ("discharge", False): "sigenergy_daily_discharge_energy sigenergy_total_battery_energy_discharged "
                          "sungrow_daily_discharge_energy sungrow_accumulated_discharge_energy "
                          "alphaess_battery_discharge_energy solaredge_battery_lifetime_export",
    ("discharge", True): "battery_discharging_total inverter_daily_battery_discharge inverter_total_battery_discharge "
                         "daily_battery_discharge monthly_battery_discharge yearly_battery_discharge",
    ("import", False): "alphaess_total_energy_consume_from_grid solaredge_meter_imported",
    ("import", True): "imported_energy_total inverter_total_imported_energy daily_imported_energy "
                      "monthly_imported_energy yearly_imported_energy",
    ("export", False): "alphaess_total_energy_feed_to_grid solaredge_meter_exported",
    ("export", True): "exported_energy_total inverter_total_exported_energy daily_exported_energy "
                      "monthly_exported_energy yearly_exported_power",
    ("house", None): "total_consumed_energy daily_consumed_energy",
    (None, None): "inverter_battery_charge inverter_battery_capacity inverter_import_energy_5_minutes "
                  "inverter_export_energy_15_minutes inverter_import_energy_hourly house_energy_from_grid "
                  "house_energy_from_pv daily_house_energy_from_battery house_daytime_energy house_nighttime_energy "
                  "daily_daytime_consumption calendar_day_nighttime_consumption overnight_consumption",
}


@pytest.mark.parametrize("platform", [None, "utility_meter", "integration", "mqtt"])
def test_energy_managers_sensors(platform):
    for (role, derived), names in ENERGY_MANAGER.items():
        for name, (got, profile, is_derived) in matched(names.split(), platform).items():
            assert (got, profile) == (role, "Energy Manager"), name
            assert derived is None or is_derived == derived, name


def test_sensors_that_only_look_like_energy_managers():
    looks = "sigen_plant_total_imported_energy grid_energy_imported_daily my_daily_imported_energy energy_battery_to_load"
    assert "Energy Manager" not in {profile for _, profile, _ in matched(looks.split()).values()}


# --- An old instance: daily totals subtracted at midnight, then switched off, and on again months later

OFF, ON, STOP = m.H(2025, 12, 1), m.H(2026, 2, 16, 14), m.H(2026, 2, 20)
SAID_SO = m.H(2025, 10, 10)  # until then the daily sensor didn't say that it starts again every day


def old_rows(role, *, daily):
    """Hourly (hour, state, sum), as Home Assistant's sensor recorder makes them."""
    state = lifetime = total = 0.0
    out = []
    for h in range(START, STOP):
        use = TRUE[h][role]
        lifetime += use
        midnight = datetime.fromtimestamp((h + 1) * 3600, m.TZ).hour == 0  # it starts again just before the hour ends
        before = state
        state = 0.0 if midnight else state + use
        if OFF <= h < ON:
            continue
        if h == ON:
            total = 0.0  # nothing recent to carry on from
        else:
            total += (state - before if h < SAID_SO else use) if daily else use
        out.append((h, state if daily else lifetime, total))
    return out


@pytest.mark.parametrize("role", ["solar", "import", "discharge"])
def test_an_old_instance_switched_on_again(tmp_path, role):
    db = tmp_path / "old.db"
    m.make_db(db, 53, [(f"sensor.{role}_daily", "kWh", old_rows(role, daily=True), 1),
                       (f"sensor.{role}_total", "kWh", old_rows(role, daily=False), 1)])
    src = engine.load(db, "old", "old.db", OPTIONS)
    found = {s.sid.rpartition("_")[2]: s for s in src.series}
    recorded = true(role, START, OFF) + true(role, ON + 1, STOP)
    # A daily sensor loses the hour it starts again in, and what it hadn't recorded while it was off
    lost = sum(TRUE[h][role] for h in (*range(START, SAID_SO), ON) if datetime.fromtimestamp((h + 1) * 3600, m.TZ).hour == 0)
    assert found["daily"].total == pytest.approx(recorded - lost, rel=0.002)
    # A lifetime counter knows what it counted meanwhile
    assert found["total"].total == pytest.approx(true(role, START, STOP), rel=0.002)
    for s in found.values():
        assert min(s.use) >= 0
        assert [t for t, _ in s.restarts] == [ON]
        assert not s.backwards


def test_a_reading_that_drops_to_zero_and_comes_back_isnt_a_new_day(tmp_path):
    rows, total = [], 0.0
    for h in range(START, START + 200):
        total += 1
        gone = h == START + 100
        rows.append((h, 0.0 if gone else total, 0.0 if gone else total))
    db = tmp_path / "x.db"
    m.make_db(db, 53, [("sensor.solar_total_energy", "kWh", rows, 1)])
    s, = engine.load(db, "old", "old.db", OPTIONS).series
    assert s.total == pytest.approx(200)


def tar_with(tmp_path, series):
    """In a backup, so its time zone is known."""
    m.make_db(tmp_path / "old.db", 53, series)
    reg = {"data": {"entities": [{"entity_id": s[0], "platform": "sigen"} for s in series], "deleted_entities": []}}
    m.make_tar(tmp_path / "old.tar", tmp_path / "old.db", {"energy_sources": [], "device_consumption": []}, reg)
    return engine.load(tmp_path / "old.tar", "old", "old.tar", OPTIONS)


def test_a_day_that_starts_again_with_some_of_the_new_day_counted(tmp_path):
    """The battery charging from the grid at midnight: by the end of the hour the new day isn't near zero."""
    rows, state, total = [], 0.0, 0.0
    for h in range(START, START + 480):
        clock = datetime.fromtimestamp(h * 3600, m.TZ).hour
        before = state
        state = 1.2 if clock == 23 else state + (0.2 if 6 <= clock else 0.4)  # 3.4 + ... before it starts again
        total += state - before
        rows.append((h, state, total))
    s, = tar_with(tmp_path, [("sensor.sigen_plant_daily_grid_import_energy", "kWh", rows, 1)]).series
    assert not s.backwards
    assert min(s.use) > 0
    # Each day: what it counted before starting again, and what it had by the end of that hour
    assert s.total == pytest.approx(20 * (17 * 0.2 + 6 * 0.4 + 1.2), abs=8)


def test_a_catch_up_after_a_gap_isnt_a_disagreement(tmp_path):
    src = tar_with(tmp_path, [("sensor.sigen_plant_daily_pv_energy", "kWh", old_rows("solar", daily=True), 1),
                              ("sensor.sigen_plant_total_pv_generation", "kWh", old_rows("solar", daily=False), 1)])
    engine.assign_roles(src)
    overlap = engine.build_timelines([src], OPTIONS)["solar"].overlaps[0]
    assert overlap.same


# --- An old instance with two inverters, a sensor for each tariff, and helpers that outlived them

LIVE, REMOVED = m.H(2025, 1, 6), m.H(2025, 3, 31)


def running(use, first=LIVE, last=REMOVED, until=None):
    """Hourly rows of a running total. until: rows go on to this hour with the last total."""
    total, out = 0.0, []
    for h in range(first, until or last):
        total += use(h) if h < last else 0
        out.append((h, total, total))
    return out


def loaded(tmp_path, name, series, prefs=()):
    """series: {entity id without "sensor.": (platform, rows)}, read from a made-up backup."""
    rows = [(f"sensor.{sid}", "AUD" if sid.endswith("_cost") else "kWh", r, 1) for sid, (_, r) in series.items()]
    m.make_db(tmp_path / f"{name}.db", 53, rows)
    reg = {"data": {"entities": [{"entity_id": f"sensor.{sid}", "platform": p} for sid, (p, _) in series.items()],
                    "deleted_entities": []}}
    m.make_tar(tmp_path / f"{name}.tar", tmp_path / f"{name}.db", {"energy_sources": list(prefs), "device_consumption": []}, reg)
    src = engine.load(tmp_path / f"{name}.tar", name, f"{name}.tar", OPTIONS)
    engine.assign_roles(src)
    return src


def sun(share, shift=0):
    def use(h):
        clock = datetime.fromtimestamp(h * 3600, m.TZ).hour
        return share * max(0, math.sin((clock - 6 - shift) / 12 * math.pi)) if 6 <= clock <= 18 else 0
    return use


def test_two_inverters_are_added_and_their_copies_arent(tmp_path):
    east, west = sun(4), sun(3, 1)
    both = lambda h: east(h) + west(h)  # noqa: E731
    src = loaded(tmp_path, "old", {
        "inverter_total_yield": ("huawei_solar", running(east)), "inverter_total_yield_2": ("huawei_solar", running(west)),
        "inverter_daily_yield": ("huawei_solar", running(east)), "inverter_daily_yield_2": ("huawei_solar", running(west)),
        "inverters_total_yield": ("template", running(both)),
    })
    solar = engine.build_timelines([src], OPTIONS)["solar"]
    assert sum(solar.use.values()) == pytest.approx(sum(both(h) for h in range(LIVE, REMOVED)))
    assert [s.sid for s, *_ in solar.chosen] == ["sensor.inverter_total_yield", "sensor.inverter_total_yield_2"]
    assert all(o.same for o in solar.overlaps)


def test_a_total_of_several_batteries_isnt_added_to_them(tmp_path):
    one, two = sun(4), sun(3, 1)
    src = loaded(tmp_path, "old", {
        "home_battery_export": ("powerwall", running(lambda h: one(h) + two(h))),
        "home_pack1_battery_export": ("powerwall", running(one)), "home_pack2_battery_export": ("powerwall", running(two)),
    })
    line = engine.build_timelines([src], OPTIONS)["discharge"]
    assert [s.sid for s, *_ in line.chosen] == ["sensor.home_battery_export"]
    assert {why for _, why, _ in line.skipped} == {"part of sensor.home_battery_export, which has them all"}


def test_the_same_sensor_twice_is_one_meter(tmp_path):
    src = loaded(tmp_path, "old", {"inverter_total_yield": ("huawei_solar", running(sun(4))),
                                   "inverter_total_yield_2": ("huawei_solar", running(sun(4)))})
    solar = engine.build_timelines([src], OPTIONS)["solar"]
    assert sum(solar.use.values()) == pytest.approx(sum(sun(4)(h) for h in range(LIVE, REMOVED)))


def tariff(which):
    """Peak on weekdays only: at weekends that sensor doesn't move, which is no fault."""
    def use(h):
        when = datetime.fromtimestamp(h * 3600, m.TZ)
        peak = when.weekday() < 5 and 7 <= when.hour < 21
        return 1.5 if peak == (which == "peak") else 0
    return use


def test_a_tariff_that_rests_at_weekends_isnt_frozen(tmp_path):
    ids = {name: f"grid_imported_daily_{name}" for name in ("peak", "offpeak")}
    src = loaded(tmp_path, "old", {
        **{ids[n]: ("utility_meter", running(tariff(n))) for n in ids},
        "power_meter_consumption": ("huawei_solar", running(lambda h: 1.5)),
    }, [m.grid_new(f"sensor.{sid}", None) for sid in ids.values()])
    timelines = engine.build_timelines([src], OPTIONS)
    line = timelines["import"]
    assert sum(line.use.values()) == pytest.approx(1.5 * (REMOVED - LIVE))
    assert not line.stuck()
    assert all(o.same for o in line.overlaps)  # the whole meter against all the tariffs together
    assert not any(month["missing"] for _, month in engine.balance(timelines, m.TZ)[1:-1])


def test_a_helper_that_outlived_its_meter_doesnt_hide_the_next_instance(tmp_path):
    end = m.H(2025, 6, 1)
    dash = [m.grid_new("sensor.grid_imported_daily", None)]
    old = loaded(tmp_path, "old", {"grid_imported_daily": ("utility_meter", running(lambda h: 1.5, until=end))}, dash)
    new = loaded(tmp_path, "new", {"sigen_plant_total_imported_energy": ("sigen", running(lambda h: 2, REMOVED + 100, end))})
    line = engine.build_timelines([old, new], OPTIONS)["import"]
    assert sum(line.use.values()) == pytest.approx(1.5 * (REMOVED - LIVE) + 2 * (end - REMOVED - 100))
    assert old.series[0].ended == end - 1


def test_a_frozen_stretch_is_filled_by_an_instance_that_did_record(tmp_path):
    first, back = LIVE + 480, LIVE + 720
    def rows(lifetime):
        held, total, out = 0.0, 0.0, []
        for h in range(LIVE, REMOVED):
            if first <= h < back:
                held += 2
            else:
                total += 2 + (held if lifetime else 0)
                held = 0.0
            out.append((h, total, total))
        return out
    for lifetime in (True, False):
        frozen = loaded(tmp_path, f"now{lifetime}", {"grid_total": ("utility_meter", rows(lifetime))},
                        [m.grid_new("sensor.grid_total", None)])
        beside = loaded(tmp_path, f"old{lifetime}", {"sigen_plant_total_imported_energy": ("sigen", running(lambda h: 2))})
        line = engine.build_timelines([frozen, beside], OPTIONS)["import"]
        assert sum(line.use.values()) == pytest.approx(2 * (REMOVED - LIVE), abs=2.1)
        assert not line.stuck()


def test_a_cost_that_started_again_isnt_money_back(tmp_path):
    before = [(h, 0.1, 0.1 * (h - LIVE + 1)) for h in range(LIVE, LIVE + 5000)]
    after = [(h, 0.1, 0.1 * (h - LIVE - 7000)) for h in range(LIVE + 7000, LIVE + 7500)]
    src = loaded(tmp_path, "old", {"gas_today_cost": ("energy", before + after)})
    assert src.series[0].total == pytest.approx(500 + 49.9)
    assert len(src.series[0].restarts) == 1
