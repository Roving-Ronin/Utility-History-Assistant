# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""The known integrations' files, and the script that keeps it up to date. No network."""

import importlib.util
import json
import re
import time
from pathlib import Path

import pytest

from custom_components.utility_history_assistant.engine import matching
from custom_components.utility_history_assistant.engine.model import MAIN_ROLES, Series, Source

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("check_integrations", ROOT / "scripts" / "check_integrations.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

FOLDER = matching.KNOWN_FOLDER


def test_the_index_and_the_files_agree():
    index = json.loads((FOLDER / "index.json").read_text(encoding="utf-8"))["integrations"]
    assert sorted(e["file"] for e in index) == sorted(p.name for p in FOLDER.glob("*.json") if p.name != "index.json")
    for listed, known in zip(index, matching.KNOWN, strict=True):
        assert re.fullmatch(r"[a-z0-9-]+\.json", listed["file"])
        assert (listed["name"], listed["repository"]) == (known["name"], known["repository"]), listed["file"]


def test_files_are_written_as_the_check_writes_them():
    """So its next update shows only what changed."""
    for known in matching.KNOWN:
        text = (FOLDER / f"{known['id']}.json").read_text(encoding="utf-8")
        assert text == checker.as_json(json.loads(text)), f"run: python scripts/check_integrations.py --tidy ({known['id']})"


@pytest.mark.parametrize("known", matching.KNOWN, ids=lambda k: k["id"])
def test_every_entry_makes_sense(known):
    assert re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", known["repository"])
    assert "kind" not in known
    assert known["checked"] is None or known["checked"]["commit"]  # null until its first check
    assert all(how["as"] in checker.NOT_SENSORS or how["as"] in checker.READERS for how in known["read"])
    assert known["names"] in ("whole", "ending")
    assert known["platforms"] or known.get("hint") or known["names"] == "whole"
    assert set(known["sensors"].values()) <= {None, "house", *MAIN_ROLES}
    assert known["sensors"] or known["checked"] is None
    assert set(known["gone"]) <= set(known["sensors"])
    assert all(known["sensors"][name] is None for name in known["undecided"])
    assert all(known["sensors"][name] for name in known.get("usually", ()))


def test_an_integration_with_no_reader_for_its_sensors_keeps_them():
    known = entry(read=[], sensors={"plant_pv_energy": "solar"})
    assert checker.check(known, "a" * 40, {}, "2026-01-01") == []
    assert known["sensors"] == {"plant_pv_energy": "solar"} and not known["gone"]


def role(name, platform):
    s = Series(source="made up", sid=f"sensor.{name}", unit="kWh", kind="energy", platform=platform)
    matching.assign_roles(Source(label="made up", file="made_up.db", series=[s]))
    return s.role, s.profile


@pytest.mark.parametrize(("name", "platform", "expected"), [
    ("emma_total_feed_in_to_grid", "huawei_solar", ("export", "Huawei Solar and iStore (WLCRS)")),
    ("emma_consumption_today", "huawei_solar", ("house", "Huawei Solar and iStore (WLCRS)")),
    ("garage_charger_total_charged_energy", "huawei_solar", (None, "Huawei Solar and iStore (WLCRS)")),
    ("batteries_pack_2_total_charge", "huawei_solar", (None, "Huawei Solar and iStore (WLCRS)")),
    ("smartlogger_negative_active_energy", "huawei_solar", (None, "Huawei Solar and iStore (WLCRS)")),
    ("sigen_plant_total_imported_energy", "sigen", ("import", "Sigenergy Local Modbus")),
    ("sigen_plant_total_imported_energy_2", "sigen", ("import", "Sigenergy Local Modbus")),
    ("sigen_0_lifetime_pv_energy", "mqtt", ("solar", "sigenergy2mqtt")),
    ("sigen_0_inverter_1_pv2_daily_energy", "mqtt", (None, "sigenergy2mqtt")),
    # A battery module's discharge, from Sigenergy's cloud: part of the battery's
    ("sigen_0_cloud_4_abc123_total_discharge_amount", "mqtt", (None, "sigenergy2mqtt")),
    ("sigen_0_cloud_dc_charger_lifetime_charged_energy", "mqtt", (None, "sigenergy2mqtt")),
    ("garage_battery_total_energy_discharged_mysigen", "sigen_mysigen", (None, "Sigenergy mySigen Cloud")),
    ("sigen_battery_module_1_total_energy_discharged_mysigen", None, (None, "Sigenergy mySigen Cloud")),
    ("sigen_0_si_total_ev_ac_charged_energy", "mqtt", (None, "sigenergy2mqtt")),
    ("inverter_daily_pv_generation", "sungrow_modbus", ("solar", "Sungrow Modbus")),
    ("daily_battery_charge", "sungrow_modbus", ("charge", "Sungrow Modbus")),  # a name from its YAML days
    ("sungrow_daily_exported_energy_from_pv", "sungrow_modbus", (None, "Sungrow Modbus")),
    ("deye_today_production", "solarman", ("solar", "Deye and others (Solarman)")),
    ("deye_daily_energy_bought", "solarman", ("import", "Deye and others (Solarman, original)")),
    ("deye_total_losses", "solarman", (None, "Deye and others (Solarman)")),
    ("deye_total_energy", "solarman", (None, "Deye and others (Solarman)")),
    ("feed_in_energy_total", "foxess_modbus", ("export", "FoxESS Modbus")),
    ("garage_pv1_energy_total", "foxess_modbus", (None, "FoxESS Modbus")),
    ("foxess_bat_discharge", "foxess", ("discharge", "FoxESS Cloud")),
    ("foxess_energy_generated", "foxess", (None, "FoxESS Cloud")),
    ("al123_grid_to_load", "alphaess", ("import", "AlphaESS")),
    ("al123_daily_grid_charge", "alphaess", (None, "AlphaESS")),
    ("goodwe_meter_total_energy_export", "goodwe", ("export", "GoodWe")),
    ("goodwe_total_energy_export", "goodwe", (None, "GoodWe")),
    ("my_home_site_import", "powerwall", ("import", "Tesla Powerwall")),
    ("my_home_battery_import", "powerwall", ("charge", "Tesla Powerwall")),
    ("my_home_solar_import", "powerwall", (None, "Tesla Powerwall")),
    ("symo_pv_energy_total", "fronius", ("solar", "Fronius")),
    ("ohmpilot_energy_consumed", "fronius", (None, "Fronius")),
    ("smart_meter_real_energy_plus", "fronius", (None, "Fronius")),
    ("fronius_mppt_module_1_lifetime_energy", "fronius_modbus", (None, "Fronius Modbus")),
    ("abc123_import_from_grid_today_load_charging", "growatt_server", ("import", "Growatt")),
    ("abc123_import_from_grid_today_load", "growatt_server", (None, "Growatt")),
    ("growatt_pv1_energy_total", "growatt_modbus", (None, "Growatt Modbus")),
    ("growatt_grid_energy_today", "growatt_modbus", (None, "Growatt Modbus")),
    ("growatt_energy_to_user_today", "growatt_local", ("import", "Growatt Local Modbus")),
    ("sa_todays_energy_generated_total", "template", ("solar", "Solar Analytics")),
    ("sa_todays_energy_imported", "template", ("import", "Solar Analytics")),
    ("sa_todays_energy_exported_generated", "template", (None, "Solar Analytics")),
    ("sa_todays_electric_vehicle_imported", "template", (None, "Solar Analytics")),
    ("sa_todays_battery_storage_in_total", None, ("charge", "Solar Analytics")),
    # The owner names a circuit: only a plain name is guessed at, and it isn't a profile's certainty
    ("spa_wh", "iotawatt", (None, None)),
    ("solar_energy", "iotawatt", ("solar", None)),
    ("kitchen_plug_energy", "shelly", (None, None)),
    # These count other sensors again
    ("solar_energy", "home_energy_advisor", (None, None)),
])
def test_sensors_get_the_right_meter(name, platform, expected):
    assert role(name, platform) == expected


def test_usually_is_used_only_after_something_certain():
    def made(name):
        return Series(source="made up", sid=f"sensor.symo_{name}", unit="kWh", kind="energy", platform="fronius")

    total, pv = made("total_energy"), made("pv_energy_total")
    matching.assign_roles(Source(label="made up", file="made_up.db", series=[total, pv]))
    assert (total.role, total.confidence) == ("solar", "low") and "check it" in total.why
    assert (pv.role, pv.confidence) == ("solar", "high")


def entry(**changes):
    return {
        "id": "made_up", "name": "Made up", "repository": "https://github.com/made/up", "branch": "main",
        "read": [{"files": ["sensor.py"], "as": "descriptions"}, {"files": ["manifest.json"], "as": "manifest"}],
        "platforms": ["made_up"], "names": "ending", "rules": [["string", None], ["pv", "solar"], ["import", "import"]],
        "sensors": {}, "gone": [], "undecided": [], "checked": None, **changes,
    }


def source(*names, version="1.0", domain="made_up"):
    sensors = "\n".join(
        f'D(key="plant_x", name="{n}", device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL),' for n in names)
    return {"sensor.py": f"raise SystemExit('never run')\nX = [{sensors}\n"
                         'D(key="plant_p", name="PV power", device_class=SensorDeviceClass.POWER)]',
            "manifest.json": json.dumps({"domain": domain, "version": version})}


def test_what_changed_is_added_and_nothing_is_lost():
    known = entry()
    checker.check(known, "a" * 40, source("PV energy", "Import energy", "String 1 energy"), "2026-01-01")
    assert known["sensors"] == {"plant_import_energy": "import", "plant_pv_energy": "solar", "plant_string_n_energy": None}
    assert not known["undecided"]

    # The same source again changes nothing, whatever its commit
    before = json.dumps(known)
    assert checker.check(known, "b" * 40, source("PV energy", "Import energy", "String 1 energy"), "2026-02-01") == []
    assert json.dumps(known) == before

    # A role set by hand stays, one that's gone stays, and a new one no rule covers isn't guessed
    known["sensors"]["plant_import_energy"] = "house"
    lines = checker.check(known, "c" * 40, source("PV energy", "Import energy", "Mystery energy", version="1.1"), "2026-03-01")
    assert known["sensors"]["plant_import_energy"] == "house"
    assert known["gone"] == ["plant_string_n_energy"] and "plant_string_n_energy" in known["sensors"]
    assert known["undecided"] == ["plant_mystery_energy"]
    assert known["checked"] == {"date": "2026-03-01", "commit": "c" * 40, "version": "1.1"}
    assert any("undecided" in line for line in lines)

    # Once there's a rule for it, it's settled
    known["rules"].append(["mystery", "export"])
    checker.check(known, "d" * 40, source("PV energy", "Import energy", "Mystery energy", version="1.1"), "2026-04-01")
    assert known["sensors"]["plant_mystery_energy"] == "export" and not known["undecided"]


@pytest.mark.parametrize(("files", "why"), [
    ({}, "any more"),
    (source("Other energy"), "changed shape"),
    (source("PV energy", "Import energy", domain="renamed"), "domain"),
])
def test_a_source_it_no_longer_understands_is_refused(files, why):
    known = entry(sensors={"plant_pv_energy": "solar", "plant_import_energy": "import"})
    with pytest.raises(checker.CheckFailed, match=why):
        checker.check(known, "a" * 40, files, "2026-01-01")


def test_only_the_files_that_changed_are_written(tmp_path, monkeypatch):
    for name in ("good", "broken", "same"):
        checked = {"date": "2026-01-01", "commit": "a" * 40, "version": "1.0"}
        known = entry(sensors={"plant_pv_energy": "solar"}, checked=checked, branch=name)
        del known["id"]
        (tmp_path / f"{name}.json").write_text(json.dumps(known))
    files = [{"file": f"{n}.json"} for n in ("good", "broken", "same")]
    (tmp_path / "index.json").write_text(json.dumps({"integrations": files}))
    before = {p.name: p.read_text() for p in tmp_path.glob("*.json")}
    new = {"good": source("PV energy", "Import energy"), "broken": {}, "same": source("PV energy")}
    monkeypatch.setattr(checker, "fetch", lambda known: ("b" * 40, new[known["branch"]]))
    assert checker.main(["--write", "--known", str(tmp_path), "--report", str(tmp_path / "r.md")]) == 1
    after = {p.name: p.read_text() for p in tmp_path.glob("*.json")}
    assert [n for n in after if after[n] != before[n]] == ["good.json"]
    good = json.loads(after["good.json"])
    assert good["sensors"] == {"plant_import_energy": "import", "plant_pv_energy": "solar"} and "id" not in good
    assert "Couldn't be checked" in (tmp_path / "r.md").read_text()


def test_the_other_readers():
    how = {"files": ["f"]}
    text = """
modbus:
  - name: hub
    host: !secret inverter
    sensors:
      - name: My PV Energy
        device_class: energy
        state_class: total_increasing\t\t# a comment after tabs
      - {name: Battery capacity, device_class: energy}
sensor:
  - {platform: integration, source: sensor.power, name: Import total}
mqtt:
  - sensor: {name: x, default_entity_id: sensor.daily_pv, device_class: energy, state_class: total}
"""
    assert checker.ha_yaml({"f": text}, how) == {"my_pv_energy", "import_total", "daily_pv"}
    assert checker.utility_meters({"f": "daily_import:\n  source: x\ndaily_import_cost:\n  source: y\n"}, how) == {"daily_import"}
    assert checker.constant({"f": 'A = 1\nE = ("v1", "v3")'}, {**how, "constant": "E"}) == {"v1", "v3"}
    assert checker.ha_yaml({"f": "- {name: Today Production, class: energy, state_class: total_increasing}"}, how) == {"today_production"}
    text = 'X = (Energy4("e_total", 1, "Total PV Generation"), Power("p", 2, "PV Power"))'
    assert checker.calls({"f": text}, {**how, "call": "Energy", "at": 2}) == {"total_pv_generation"}
    text = '{"entity": {"sensor": {"site_import": {"name": "Site import"}, "charge": {"name": "Charge"}}}}'
    assert checker.translations({"f": text}, {**how, "match": "_import$"}) == {"site_import"}
    text = 'S(key="a", device_class=D.ENERGY), S(key="b", device_class=D.ENERGY)'
    same = '{"entity": {"sensor": {"a": {"name": "[%key:component::x::entity::sensor::b::name%]"}, "b": {"name": "Load today"}}}}'
    assert checker.descriptions({"f": text, "s": same}, {**how, "names_from": "s"}) == {"load_today"}
    named = 'S(key="K", name=Names.Feed, device_class=D.ENERGY)'
    assert checker.descriptions({"f": named, "v": 'class Names:\n    Feed = "Daily Feed-in"'}, {**how, "values_from": "v"}) == {"daily_feed_in"}
    assert checker.descriptions({"f": named}, {**how, "by": "key"}) == {"k"}
    text = 'S(object_id=f"{a.b}_{plant}_pv_energy", device_class=DeviceClass.ENERGY, state_class=StateClass.TOTAL)'
    assert checker.object_ids({"f": text}, how) == {"sigen_n_pv_energy"}


def test_the_instructions_for_claude_match_the_format():
    """People copy these from the website: their examples have to be right."""
    text = (ROOT / ".claude/skills/add-integration/SKILL.md").read_text(encoding="utf-8")
    example, listed = re.findall(r"```json\n(.*?)```", text, re.S)
    known = json.loads(example)
    assert example == checker.as_json(known)
    fields = {f for k in matching.KNOWN for f in k} - {"id"}
    assert fields - {"hint", "derived", "copy", "usually"} == set(known)
    assert set(known["undecided"]) <= set(known["sensors"])
    for name, meter in known["sensors"].items():
        assert matching.canonical(name) == name
        assert checker.rule_role(known, name)[1] in (meter, None)
    assert (known["name"], known["repository"]) == (json.loads(listed)["name"], json.loads(listed)["repository"])
    for how in (*checker.READERS, "manifest"):
        assert f"| `{how}` |" in text


def test_the_version_comes_from_release_tags_when_the_files_dont_say():
    tags = "".join(f"{i:040}\trefs/tags/{t}\n" for i, t in enumerate(("2026.9.15", "2026.11.11", "2026.12.19a5", "docs-2027.1.1")))
    assert checker.newest_release(tags) == "2026.11.11"
    assert checker.newest_release("") is None


def test_laying_out_a_file_is_quick_whatever_is_in_it():
    start = time.monotonic()
    checker.as_json({"name": "[" + "9" * 5000, "sensors": {}})
    assert time.monotonic() - start < 2


def test_names_become_entity_ids_as_home_assistant_makes_them():
    from homeassistant.util import slugify

    for name in ("Today's PV Generation", "Meter Total Energy (export) L1", "Daily PV generation & battery discharge",
                 "Daily House+Backup Load Consumption", "CT1-3 Total Positive Energy", "FoxESS - Bat Charge"):
        assert checker.slug(name) == slugify(name)


@pytest.mark.parametrize(("read", "reported"), [
    (["descriptions", "manifest"], False),  # its sensors were read, and they're the same
    (["manifest"], True),  # its sensors aren't read, so the website says there's a version to look at
])
def test_a_new_version_alone_changes_no_file(tmp_path, monkeypatch, read, reported):
    """The weekly check opens a pull request when a file changes, so only when sensors do."""
    checked = {"date": "2026-01-01", "commit": "a" * 40, "version": "1.0"}
    known = entry(sensors={"plant_pv_energy": "solar"}, checked=checked)
    known["read"] = [how for how in known["read"] if how["as"] in read]
    del known["id"]
    (tmp_path / "made-up.json").write_text(json.dumps(known))
    (tmp_path / "index.json").write_text(json.dumps({"integrations": [{"file": "made-up.json"}]}))
    monkeypatch.setattr(checker, "fetch", lambda known: ("b" * 40, source("PV energy", version="1.1")))
    args = ["--write", "--known", str(tmp_path), "--report", str(tmp_path / "r.md"), "--status", str(tmp_path / "s.json")]
    before = (tmp_path / "made-up.json").read_text()
    assert checker.main(args) == 0
    assert (tmp_path / "made-up.json").read_text() == before
    assert (tmp_path / "r.md").read_text() == ""
    status = json.loads((tmp_path / "s.json").read_text())["integrations"]["made-up"]
    assert status["version"] == "1.1"
    assert status["state"] == ("changed" if reported else "current")
    # Someone who looked at it can say so
    if reported:
        assert checker.main([*args, "--only", "made-up"]) == 0
        assert json.loads((tmp_path / "made-up.json").read_text())["checked"]["version"] == "1.1"


def test_every_change_to_the_sensors_changes_the_file():
    known = entry()
    checker.check(known, "a" * 40, source("PV energy", "Import energy", "Pvx energy"), "2026-01-01")
    for names, said in ((("PV energy", "Import energy", "Pvx energy", "Odd energy"), "undecided"),
                        (("PV energy", "Import energy", "Odd energy"), "Gone"),
                        (("PV energy", "Import energy", "Odd energy", "Pvx energy"), "Back")):
        before = json.dumps(known)
        lines = checker.check(known, "b" * 40, source(*names), "2026-02-01")
        assert len(lines) == 1 and said in lines[0]
        assert json.dumps(known) != before
