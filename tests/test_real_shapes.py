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
