# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Electricity meter data, in made-up files."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.utility_history_assistant import engine

from . import made_up as m
from .test_real_shapes import OPTIONS, loaded

NMI = "4000001234"
AEST = 10


def day(date, values, flag="A", events=()):
    """One day of a register: its 300 record, and any 400 records."""
    return [f"300,{date},{','.join(f'{v:.4f}' if v is not None else '' for v in values)},{flag},,,20230701000000,", *events]


def block(nmi, suffix, days, minutes=30, unit="KWH", serial="METER1"):
    return [f"200,{nmi},B1E1,1,{suffix},{suffix},{serial},{unit},{minutes},", *(row for d in days for row in d)]


def nem12(*blocks):
    return "\r\n".join(["100,NEM12,202307271351,MDP,RETAILER", *(row for b in blocks for row in b), "900", ""])


def read(tmp_path, text, name="meter"):
    path = tmp_path / f"{name}.csv"
    path.write_text(text, encoding="utf-8", newline="")
    src = engine.load(path, name, f"{name}.csv", OPTIONS)
    engine.assign_roles(src)
    return src


def uses(src):
    return {s.role: dict(zip(s.hours, s.use, strict=True)) for s in src.series}


def hour(text, offset=AEST):
    return int(datetime.strptime(text, "%Y-%m-%d %H").replace(tzinfo=UTC).timestamp()) // 3600 - offset


def test_what_was_bought_is_register_e_in_market_time(tmp_path):
    bought = [0.0] * 48
    bought[0], bought[1], bought[47] = 1.0, 2.0, 4.0
    # January: Sydney's clocks are an hour ahead of market time
    src = read(tmp_path, nem12(block(NMI, "B1", [day("20230115", [0.25] * 48)]), block(NMI, "E1", [day("20230115", bought)])))
    use = uses(src)
    assert use["import"][hour("2023-01-15 00")] == 3
    assert use["import"][hour("2023-01-15 23")] == 4
    assert len(use["import"]) == 24
    assert sum(use["export"].values()) == 12
    assert [s.sid for s in src.series] == ["electricity_meter_1234:grid_import", "electricity_meter_1234:grid_export"]


def test_a_change_to_five_minutes_and_controlled_load(tmp_path):
    src = read(tmp_path, nem12(
        block(NMI, "E1", [day("20220930", [0.5] * 48)]), block(NMI, "E1", [day("20221001", [0.05] * 288)], 5),
        block(NMI, "E2", [day("20221001", [100] * 96)], 15, "Wh"),
        block(NMI, "Q1", [day("20221001", [9] * 48)], unit="KVARH"), block(NMI, "F1", [day("20221001", [9] * 48)]),
    ))
    assert set(uses(src)) == {"import"}
    assert sum(uses(src)["import"].values()) == pytest.approx(24 + 14.4 + 9.6)
    assert src.notes == ["Grid import is register E1, E2"]


def test_the_newer_version_of_a_day_is_used_and_missing_readings_arent_zero(tmp_path):
    old = day("20230101", [1] * 48)
    new = [old[0].replace("20230701000000", "20230801000000").replace("1.0000", "0.5000")]
    odd = day("20230102", [0.5] * 48, "V", ["400,1,4,A,,", "400,5,6,N,,", "400,7,10,S14,32,", "400,11,48,A,,"])
    for order in ([new, old, odd], [old, new, odd]):
        src = read(tmp_path, nem12(block(NMI, "E1", order)))
        use = uses(src)["import"]
        assert use[hour("2023-01-01 05")] == 1
        assert hour("2023-01-02 02") not in use
        assert len(use) == 47
        assert src.notes == ["Grid import is register E1; 2 hours were estimated by the network"]


def test_western_australia_is_two_hours_behind(tmp_path):
    use = uses(read(tmp_path, nem12(block("8001000000", "E1", [day("20230101", [1] * 48)]))))["import"]
    assert min(use) == hour("2023-01-01 00", 8)


def table(first, values, header="Interval,METER1  B1 (kWh),METER1  E1 (kWh)"):
    """The plain layout: the time each half hour ended."""
    return "\r\n".join([header, *(f"{first + timedelta(minutes=30 * (i + 1)):%d/%m/%Y %H:%M},{b},{e}"
                                  for i, (b, e) in enumerate(values))])


def test_the_plain_table_gives_the_same_hours(tmp_path):
    values = [(i % 3 / 4, i % 5 / 4) for i in range(96)]
    plain = read(tmp_path, table(datetime(2023, 1, 1), values), "plain")
    full = read(tmp_path, nem12(*(block(NMI, suffix, [day(f"2023010{d + 1}", [v[c] for v in values[48 * d:48 * d + 48]])
                                                      for d in range(2)]) for c, suffix in enumerate(("B1", "E1")))))
    assert uses(plain) == uses(full)


def test_a_table_in_local_time_is_refused(tmp_path):
    text = table(datetime(2023, 4, 2), [(0, 1)] * 4)
    with pytest.raises(engine.SourceError, match="twice"):
        read(tmp_path, text + "\r\n" + text.splitlines()[2])


@pytest.mark.parametrize("text", [
    nem12(block(NMI, "E1", [["300,20230101,1,2"]])), nem12(block(NMI, "N1", [day("20230101", [1] * 48)])),
    nem12(), nem12(block(NMI, "E1", [day("2023-01-01", [1] * 48)])), "Interval,METER1 E1 (kWh)\r\n",
    "Interval,METER1 E1 (kWh)\r\n01/01/2023 00:30,x\r\n01/01/2023 01:00,1",
])
def test_files_that_cant_be_used_say_why(tmp_path, text):
    with pytest.raises(engine.SourceError):
        read(tmp_path, text)


def test_it_fills_in_what_no_sensor_recorded_and_checks_the_rest(tmp_path):
    """The meter from 1 to 20 January. A Home Assistant from the 11th, off on the 15th."""
    dates = [f"202301{d:02}" for d in range(1, 21)]
    meter = read(tmp_path, nem12(block(NMI, "E1", [day(d, [0.5] * 48) for d in dates]),
                                 block(NMI, "B1", [day(d, [0.1] * 48) for d in dates])))
    start, end = hour("2023-01-11 00"), hour("2023-01-21 00")
    off = range(hour("2023-01-15 00"), hour("2023-01-16 06"))
    rows = [(h, (h - start + 1) * 1.01, (h - start + 1) * 1.01) for h in range(start, end) if h not in off]
    src = loaded(tmp_path, "home", {"grid_in": ("some_meter", rows)}, [{"type": "grid", "flow_from": [{"stat_energy_from": "sensor.grid_in"}]}])
    sources = [src, meter]
    # From an old instance, what was billed comes first
    assert sum(engine.build_timelines(sources, OPTIONS)["import"].use.values()) == 20 * 24
    for s in src.series:
        s.live = True  # but this Home Assistant's own sensors keep what they recorded
    lines = engine.build_timelines(sources, OPTIONS)
    assert sum(lines["import"].use.values()) == pytest.approx(10 * 24 + 10 * 24 * 1.01, abs=0.4)
    assert max(lines["import"].use.values()) < 1.4  # what the sensor caught up on isn't counted twice
    assert lines["import"].owner[start].sid == "sensor.grid_in"
    assert not lines["import"].gaps
    months = engine.balance(lines, m.TZ)
    assert all(v["used"] == 0 and v["missing"]["solar"] == v["days"] for _, v in months)  # sold energy, and no solar history
    text = engine.make_report(sources, lines, months, m.TZ, "Sydney", OPTIONS, "test")
    assert "Compared with the electricity meter" in text and "1.0% apart" in text
    assert NMI not in text
