"""Reading, matching and joining, checked against known totals."""

import hashlib
import sqlite3

import pytest

from custom_components.utility_history_assistant import engine

from . import made_up as m

OPTIONS = engine.Options()
KEY = "ABCD-1234"


def near(a, b, by=0.01):
    assert abs(a - b) < by, (a, b)


def result(*sources):
    """The page's data, with each source's roles worked out."""
    for source in sources:
        engine.assign_roles(source)
    timelines = engine.build_timelines(sources, OPTIONS)
    months = engine.balance(timelines, m.TZ)
    assert "Suggested timeline" in engine.make_report(
        sources, timelines, months, m.TZ, "Australia/Sydney", OPTIONS, "0.0.0"
    )
    return engine.to_json(sources, timelines, months, m.TZ)


def check(found):
    """The joined history has exactly the energy that went in."""
    t = found["timelines"]
    near(t["solar"]["total"], m.tot(m.cut("solar", m.S0, m.END)), 0.5)
    for role in ("import", "export"):
        near(t[role]["total"], m.tot(m.cut(role, m.S0, m.HUA_END)) + m.tot(m.cut(role, m.SIG, m.END)), 0.5)
    for role in ("charge", "discharge"):
        near(t[role]["total"], m.tot(m.cut(role, m.SIG, m.END)))
    for role in ("solar", "import", "export"):
        between = [g for g in t[role]["gaps"] if g["before"]["statistic_id"] != g["after"]["statistic_id"]]
        assert [(g["from"][:10], g["to"][:10]) for g in between] == [("2025-06-27", "2025-07-18")]
        near(sum(t[role]["monthly"].values()), t[role]["total"], 0.1)
    assert [c["statistic_id"] for c in t["import"]["chosen"]] == [
        "sensor.power_meter_consumption", m.P + m.old27["import"], m.P + m.names["import"],
    ]
    assert "sensor.em_grid_import_energy" in [c["statistic_id"] for c in t["import"]["skipped"]]
    assert all(month["negative"] == 0 for month in found["months"])


def test_one_backup(tmp_path):
    series = m.hua + m.sig + m.emser + m.rest
    m.make_db(tmp_path / "x.db", 53, series)
    m.make_tar(tmp_path / "x.tar", tmp_path / "x.db", m.prefs, m.registry(series))
    before = hashlib.sha256((tmp_path / "x.tar").read_bytes()).digest()
    found = result(engine.load(tmp_path / "x.tar", "x", "x.tar", OPTIONS))
    assert hashlib.sha256((tmp_path / "x.tar").read_bytes()).digest() == before
    check(found)
    by_id = {s["statistic_id"]: s for s in found["sources"][0]["series"]}
    assert len(by_id["sensor.gas_meter"]["resets"]) == 1
    assert by_id[m.P + m.names["charge"]]["gaps"][0]["hours"] == 72
    near(by_id["sensor.fridge_energy"]["total"], m.tot(m.truth["gas"]))  # Wh
    near(by_id["sensor.water_main_total"]["total"], m.tot(m.truth["gas"]) * 5, 0.1)  # L
    assert by_id["sensor.sigen_inverter_pv1_accumulated_energy"]["role"] is None  # one string, not the roof


@pytest.mark.parametrize("schema", [23, 42])
def test_old_encrypted_backup_and_a_new_one(tmp_path, schema):
    m.make_db(tmp_path / "old.db", schema, m.hua)
    m.make_db(tmp_path / "new.db", 53, m.sig + m.emser + m.rest)
    m.make_tar(tmp_path / "old.tar", tmp_path / "old.db", m.prefs_old, m.registry(m.hua), key=KEY)
    m.make_tar(tmp_path / "new.tar", tmp_path / "new.db", m.prefs, m.registry(m.sig + m.emser + m.rest))
    check(result(
        engine.load(tmp_path / "old.tar", "old", "old.tar", OPTIONS, KEY),
        engine.load(tmp_path / "new.tar", "new", "new.tar", OPTIONS),
    ))
    for key in (None, "WRONG"):
        with pytest.raises(engine.KeyNeeded):
            engine.load(tmp_path / "old.tar", "old", "old.tar", OPTIONS, key)


def test_database_alone_is_matched_by_name(tmp_path):
    m.make_db(tmp_path / "x.db", 53, m.hua + m.sig + m.rest)
    found = result(engine.load(tmp_path / "x.db", "x", "x.db", OPTIONS))
    near(
        found["timelines"]["import"]["total"],
        m.tot(m.cut("import", m.S0, m.HUA_END)) + m.tot(m.cut("import", m.SIG, m.END)), 0.5,
    )


def test_the_users_choice_wins(tmp_path):
    m.make_db(tmp_path / "x.db", 53, m.sig + m.emser)
    source = engine.load(tmp_path / "x.db", "x", "x.db", OPTIONS)
    engine.assign_roles(source, {"sensor.em_solar_energy": "solar", m.P + m.names["import"]: None})
    timelines = engine.build_timelines([source], OPTIONS)
    chosen = {role: [s.sid for s, *_ in t.chosen] for role, t in timelines.items()}
    assert "sensor.em_solar_energy" in chosen["solar"]
    assert m.P + m.names["import"] not in chosen["import"]
    engine.assign_roles(source)
    assert not any(s.manual for s in source.series)


def test_recent_rows_in_the_wal_file_are_read_and_nothing_is_written(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    m.make_db(live / "home-assistant_v2.db", 53, m.hua)
    con = sqlite3.connect(live / "home-assistant_v2.db")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA wal_autocheckpoint=0")
    con.execute("INSERT INTO statistics (metadata_id,start_ts,state,sum) VALUES (3,?,99999,99999)", (m.END * 3600.0,))
    con.commit()
    copy = tmp_path / "copy"
    copy.mkdir()
    for name in ("home-assistant_v2.db", "home-assistant_v2.db-wal"):
        (copy / name).write_bytes((live / name).read_bytes())
    con.close()

    def files():
        return {f.name: hashlib.sha256(f.read_bytes()).digest() for f in copy.iterdir()}

    before = files()
    source = engine.load(copy, "x", "x", OPTIONS)
    near(next(s for s in source.series if s.sid == "sensor.power_meter_consumption").total, 99999)
    assert files() == before


def test_unreadable_files_say_why(tmp_path):
    m.make_db(tmp_path / "x.db", 53, m.hua)
    m.make_tar(tmp_path / "without.tar", tmp_path / "x.db", m.prefs, m.registry(m.hua), exclude=True)
    m.make_tar(tmp_path / "whole.tar", tmp_path / "x.db", m.prefs, m.registry(m.hua))
    (tmp_path / "cut.tar").write_bytes((tmp_path / "whole.tar").read_bytes()[:200000])
    (tmp_path / "junk.db").write_bytes(b"not a database" * 500)
    with sqlite3.connect(tmp_path / "empty.db") as con:
        con.execute("CREATE TABLE t (a)")
    for name, words in {
        "without.tar": "without the database", "cut.tar": "damaged", "junk.db": "can't be read",
        "empty.db": "no long-term statistics", "missing.db": "not found",
    }.items():
        with pytest.raises(engine.SourceError, match=words):
            engine.load(tmp_path / name, "x", name, OPTIONS)
