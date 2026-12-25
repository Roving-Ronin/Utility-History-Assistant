"""The page's commands and uploads, in a real Home Assistant."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.utility_history_assistant.const import DOMAIN, PANEL_URL

from . import made_up as m
from .test_meter_data import block, day, nem12

UPLOAD = f"/api/{DOMAIN}/upload"


@pytest.fixture
async def entry(integration, hass):
    """The integration, set up."""
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


class Page:
    """An open page: sends commands and waits for the state."""

    def __init__(self, ws):
        self.ws = ws
        self.states = []

    async def open(self):
        await self.ws.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
        assert (await self.ws.receive_json())["success"]
        return await self.until(lambda s: True)

    async def until(self, good):
        while True:
            msg = await self.ws.receive_json()
            if msg["type"] == "event" and good(msg["event"]):
                return msg["event"]

    async def call(self, command, **data):
        # A ping first: every reply up to its pong is to an earlier command
        await self.ws.send_json_auto_id({"type": "ping"})
        while (await self.ws.receive_json())["type"] != "pong":
            pass
        await self.ws.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        while (msg := await self.ws.receive_json())["type"] != "result":
            pass
        return msg


def status(state):
    return [s["status"] for s in state["sources"]]


async def test_upload_an_encrypted_backup_and_correct_a_sensor(entry, hass, hass_client, hass_ws_client, tmp_path):
    m.make_db(tmp_path / "x.db", 42, m.hua)
    m.make_tar(tmp_path / "x.tar", tmp_path / "x.db", m.prefs_old, m.registry(m.hua), key="ABCD-1234")
    data = (tmp_path / "x.tar").read_bytes()
    page = Page(await hass_ws_client(hass))
    assert status(await page.open()) == ["new"]
    client = await hass_client()
    for name in ("old house.tar", r"C:\Backups\old house.tar"):  # the same name twice, once with a path
        assert (await client.post(UPLOAD, params={"name": name}, data=data)).status == 200
    state = await page.until(lambda s: status(s) == ["new", "key", "key"])
    assert [s["name"] for s in state["sources"][1:]] == ["old house.tar", "old house.tar (2)"]
    folder = entry.runtime_data.folder
    assert len(list(folder.iterdir())) == 2

    first, second = (s["id"] for s in state["sources"][1:])
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/remove", "source": second})
    await page.until(lambda s: len(s["sources"]) == 2)
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/read", "source": first, "key": "WRONG"})
    state = await page.until(lambda s: status(s) == ["new", "key"])
    assert "didn't open" in state["sources"][1]["message"]
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/read", "source": first, "key": " ABCD-1234 "})
    state = await page.until(lambda s: status(s) == ["new", "done"])
    assert abs(state["result"]["timelines"]["solar"]["total"] - m.tot(m.cut("solar", m.S0, m.HUA_END))) < 0.5
    assert list(folder.iterdir()) == []  # deleted once read

    yield_id = "sensor.inverter_total_yield"
    choose = {"type": f"{DOMAIN}/choose", "source": first, "statistic_id": yield_id}
    await page.ws.send_json_auto_id({**choose, "role": "none"})
    state = await page.until(lambda s: True)
    assert [c["statistic_id"] for c in state["result"]["timelines"]["solar"]["chosen"]] == ["sensor.inverter_daily_yield"]
    await page.ws.send_json_auto_id({**choose, "role": "automatic"})
    state = await page.until(lambda s: True)
    assert [c["statistic_id"] for c in state["result"]["timelines"]["solar"]["chosen"]] == [yield_id]
    assert "Solar production" in (await page.call("report"))["result"]["text"]

    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/remove", "source": first})
    assert (await page.until(lambda s: len(s["sources"]) == 1))["result"] is None
    assert not (await page.call("read", source=first))["success"]


async def test_reads_this_home_assistant(entry, hass, hass_ws_client):
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    async_import_statistics(
        hass,
        {
            "statistic_id": "sensor.sigen_plant_total_imported_energy", "source": "recorder", "name": None,
            "unit_of_measurement": "kWh", "unit_class": "energy", "has_sum": True, "mean_type": StatisticMeanType.NONE,
        },
        [
            {"start": start - timedelta(hours=100 - i), "state": 5.0 + i, "sum": float(i + 1)}
            for i in range(99)
        ],
    )
    await hass.async_block_till_done()
    from homeassistant.components.recorder import get_instance

    await get_instance(hass).async_block_till_done()
    page = Page(await hass_ws_client(hass))
    await page.open()
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/read", "source": "live"})
    state = await page.until(lambda s: status(s) != ["reading"])
    assert status(state) == ["done"], state["sources"]
    assert state["result"]["timelines"]["import"]["total"] == 99


async def test_only_files_listed_can_be_added(entry, hass, hass_ws_client, tmp_path):
    m.make_db(tmp_path / "copied.db", 53, m.hua)
    (tmp_path / "notes.txt").write_text("no")
    page = Page(await hass_ws_client(hass))
    await page.open()
    with patch("custom_components.utility_history_assistant.runtime.FOLDERS", (str(tmp_path), "/nowhere")):
        found = (await page.call("files"))["result"]
        assert [f["path"] for f in found if f["path"].startswith(str(tmp_path))] == [str(tmp_path / "copied.db")]
        assert not (await page.call("add_file", path="/etc/passwd"))["success"]
        await page.ws.send_json_auto_id({"type": f"{DOMAIN}/add_file", "path": str(tmp_path / "copied.db")})
        await page.until(lambda s: status(s) == ["new", "done"])
    assert (tmp_path / "copied.db").exists()  # not our copy: left alone


async def test_meter_data(entry, hass, hass_client, hass_ws_client, tmp_path):
    text = nem12(block("4000001234", "E1", [day("20230101", [0.5] * 48), day("20230102", [0.5] * 48)]))
    page = Page(await hass_ws_client(hass))
    await page.open()
    client = await hass_client()
    assert (await client.post(UPLOAD, params={"name": "4000001234_2023.csv"}, data=text.encode())).status == 200
    state = await page.until(lambda s: status(s) == ["new", "done"])
    assert state["sources"][1]["name"] == "…1234_2023.csv"
    assert state["sources"][1]["meter"]
    assert state["result"]["timelines"]["import"]["total"] == 48
    assert "4000001234" not in (await page.call("report"))["result"]["text"]

    (tmp_path / "meter.CSV").write_text(text)
    (tmp_path / "shopping.csv").write_text("milk,bread\n")
    with patch("custom_components.utility_history_assistant.runtime.FOLDERS", (str(tmp_path),)):
        assert [f["path"] for f in (await page.call("files"))["result"]] == [str(tmp_path / "meter.CSV")]


def amounts(rows):
    out, last = {}, 0.0
    for h in sorted(rows):
        out[h], last = round(rows[h][1] - last, 6), rows[h][1]
    return out


async def test_write_the_history_and_undo_it(entry, hass, hass_client, hass_ws_client, hass_storage):
    """Three weeks of meter data in front of a sensor in the Energy dashboard, one of them already recorded by it."""
    from homeassistant.components.energy.data import async_get_manager
    from homeassistant.components.recorder import get_instance

    from custom_components.utility_history_assistant.writer import read_rows

    async def recorded():
        await hass.async_block_till_done()
        await get_instance(hass).async_block_till_done()
        return await get_instance(hass).async_add_executor_job(read_rows, hass, sid)

    sid = "sensor.grid_bought"
    assert await async_setup_component(hass, "energy", {})
    await (await async_get_manager(hass)).async_update({"energy_sources": [{
        "type": "grid", "stat_energy_from": sid, "stat_energy_to": None, "stat_cost": None, "stat_compensation": None,
        "entity_energy_price": None, "number_energy_price": None, "entity_energy_price_export": None,
        "number_energy_price_export": None, "cost_adjustment_day": 0.0,
    }]})
    today = dt_util.utcnow().replace(hour=14, minute=0, second=0, microsecond=0) - timedelta(days=1)  # midnight, market time
    start = today - timedelta(days=7)
    meta = {"statistic_id": sid, "source": "recorder", "name": None, "unit_of_measurement": "Wh", "unit_class": "energy",
            "has_sum": True, "mean_type": StatisticMeanType.NONE}
    async_import_statistics(hass, meta, [
        {"start": start + timedelta(hours=i), "state": 5.0 + i, "sum": 2000.0 * (i + 1)} for i in range(24 * 7)])
    before = await recorded()
    days = [(start + timedelta(hours=10) - timedelta(days=d)).strftime("%Y%m%d") for d in range(14, -7, -1)]
    page = Page(await hass_ws_client(hass))
    await page.open()
    assert "Read this" in (await page.call("preview"))["error"]["message"]
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/read", "source": "live"})
    await page.until(lambda s: status(s) == ["done"])
    text = nem12(block("4000001234", "E1", [day(d, [0.5] * 48) for d in days]))
    await (await hass_client()).post(UPLOAD, params={"name": "meter.csv"}, data=text.encode())
    await page.until(lambda s: status(s) == ["done", "done"])

    preview = (await page.call("preview"))["result"]
    [line] = preview["meters"]
    assert (line["role"], line["target"], line["hours"], line["amount"]) == ("import", sid, 24 * 14, 24 * 14)
    assert (line["before"], line["after"]) == (24 * 7 * 2, 24 * 7 * 2 + 24 * 14)
    assert (await recorded()) == before  # a preview changes nothing
    assert not (await page.call("write", preview="another"))["success"]

    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/write", "preview": preview["id"]})
    state = await page.until(lambda s: s["writes"] and s["writes"][0]["status"] == "done" and not s["job"] and "reading" not in status(s))
    after = await recorded()
    use = amounts(after)
    first = int(start.timestamp()) // 3600
    assert [use[h] for h in sorted(use)] == [1000.0] * 24 * 14 + [2000.0] * 24 * 7
    assert {h: after[h][0] for h in before} == {h: v[0] for h, v in before.items()}  # states are left alone
    assert state["writes"][0]["meters"][0]["hours"] == 24 * 14
    assert (await page.call("preview"))["result"]["meters"][0]["hours"] == 0  # it's all there now

    write = state["writes"][0]["id"]
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/undo", "write": write})
    await page.until(lambda s: not s["writes"] and not s["job"] and "reading" not in status(s))
    undone = await recorded()
    assert {h: undone[h] for h in before} == before
    assert not any(v for h, v in amounts(undone).items() if h < first)
    # The empty hours it leaves don't count as history: it can be written again
    preview = (await page.call("preview"))["result"]
    assert preview["meters"][0]["hours"] == 24 * 14

    # And again, over the empty hours the first undo left
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/write", "preview": preview["id"]})
    state = await page.until(lambda s: s["writes"] and s["writes"][0]["status"] == "done" and not s["job"] and "reading" not in status(s))
    assert await recorded() == after
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/undo", "write": state["writes"][0]["id"]})
    await page.until(lambda s: not s["writes"] and not s["job"] and "reading" not in status(s))
    assert (await page.call("preview"))["result"]["meters"][0]["hours"] == 24 * 14

    # Separately this time, and Home Assistant stops halfway
    preview = (await page.call("preview", targets={"import": "separate"}))["result"]
    with patch("custom_components.utility_history_assistant.writer.async_add_external_statistics"), \
            patch("custom_components.utility_history_assistant.writer.asyncio.sleep"):
        await page.ws.send_json_auto_id({"type": f"{DOMAIN}/write", "preview": preview["id"]})
        state = await page.until(lambda s: s["job"] and s["job"]["error"] and "reading" not in status(s))
    assert state["writes"][0]["interrupted"] and state["writes"][0]["finish"]
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/finish", "write": state["writes"][0]["id"]})
    state = await page.until(lambda s: s["writes"][0]["status"] == "done" and not s["job"] and "reading" not in status(s))
    sid = "utility_history_assistant:grid_import_history"
    assert set(amounts(await recorded()).values()) == {1.0}
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/undo", "write": state["writes"][0]["id"]})
    await page.until(lambda s: not s["writes"] and not s["job"] and "reading" not in status(s))
    assert await recorded() == {}


async def test_the_report_says_what_isnt_in_it(entry, hass, hass_client, hass_ws_client):
    page = Page(await hass_ws_client(hass))
    await page.open()
    client = await hass_client()
    good = nem12(block("4000001234", "E1", [day("20230101", [0.5] * 48)]))
    daily = "DATE,GENERATED,EXPORTED,USED\n2023-01-01,1,1,1\n"
    for name, text in (("daily.csv", daily), ("meter.csv", good)):
        await client.post(UPLOAD, params={"name": name}, data=text.encode())
    await page.until(lambda s: status(s) == ["new", "error", "done"])
    text = (await page.call("report"))["result"]["text"]
    assert "NOT INCLUDED: This Home Assistant: not read yet" in text
    assert "NOT INCLUDED: daily.csv: couldn't be read (This is PVOutput's export of daily totals." in text
    assert "Only this Home Assistant" not in text
    assert text.index("NOT INCLUDED") < text.index("Sources") < text.index("meter.csv")


async def test_administrators_only(entry, hass, hass_client, hass_ws_client, hass_read_only_access_token):
    client = await hass_client(hass_read_only_access_token)
    assert (await client.post(UPLOAD, params={"name": "x.tar"}, data=b"x")).status == 403
    page = Page(await hass_ws_client(hass, hass_read_only_access_token))
    for command, data in {"subscribe": {}, "files": {}, "report": {}, "read": {"source": "live"}, "preview": {},
                          "write": {"preview": "x"}, "undo": {"write": "x"}, "finish": {"write": "x"}}.items():
        msg = await page.call(command, **data)
        assert msg["error"]["code"] == "unauthorized", command
    assert hass.data["frontend_panels"][PANEL_URL].require_admin


async def test_too_big(entry, hass, hass_client):
    client = await hass_client()
    with patch("custom_components.utility_history_assistant.api.MAX_UPLOAD", 10):
        assert (await client.post(UPLOAD, params={"name": "x.tar"}, data=b"x" * 11)).status == 413
    assert list(entry.runtime_data.folder.iterdir()) == []


async def test_removing_it_cleans_up(entry, hass, hass_client):
    folder = entry.runtime_data.folder
    assert folder.exists()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not folder.exists()
    assert PANEL_URL not in hass.data["frontend_panels"]
    assert (await (await hass_client()).post(UPLOAD, params={"name": "x"}, data=b"x")).status == 404
    assert await hass.config_entries.async_setup(entry.entry_id)  # and it can be added again


async def test_every_source_keeps_its_colour(entry, hass, hass_client, hass_ws_client, tmp_path):
    m.make_db(tmp_path / "x.db", 42, m.hua)
    house, meter = (tmp_path / "x.db").read_bytes(), nem12(block("4000001234", "E1", [day("20230101", [0.5] * 48)])).encode()
    page = Page(await hass_ws_client(hass))
    await page.open()
    client = await hass_client()

    async def add(name, data):
        await client.post(UPLOAD, params={"name": name}, data=data)
        state = await page.until(lambda s: s["sources"][-1]["name"] == name and s["sources"][-1]["status"] in ("done", "error"))
        assert state["sources"][-1]["status"] == "done", state["sources"]
        return [s["colour"] for s in state["sources"]]

    assert await add("a.db", house) == [None, 1]
    assert await add("b.db", house) == [None, 1, 2]
    # Meter data is one place, however many files it comes in
    assert await add("m1.csv", meter) == [None, 1, 2, 3]
    assert await add("m2.csv", meter) == [None, 1, 2, 3, 3]
    first = next(iter(list(entry.runtime_data.items)[1:]))
    await page.call("remove", source=first)
    assert await add("c.db", house) == [None, 2, 3, 3, 1]
    for n in range(4):
        colours = await add(f"more{n}.db", house)
    assert colours == [None, 2, 3, 3, 1, 4, 5, 6, 7]
    assert (await add("last.db", house))[-1] is None


async def test_write_it_into_every_sensor_and_the_costs(entry, hass, hass_client, hass_ws_client, hass_storage, tmp_path):
    """An old instance's use and costs go into the dashboard's sensors, a lifetime one beside them, and all come out again."""
    import sqlite3

    from homeassistant.components.energy.data import async_get_manager
    from homeassistant.components.recorder import get_instance

    from custom_components.utility_history_assistant.writer import read_rows

    daily, total, other = "sensor.sigen_plant_daily_grid_import_energy", "sensor.sigen_plant_total_imported_energy", "sensor.grid_imported_monthly"
    ids = [daily, total, other, f"{daily}_cost"]

    async def recorded():
        await hass.async_block_till_done()
        await get_instance(hass).async_block_till_done()
        return {sid: await get_instance(hass).async_add_executor_job(read_rows, hass, sid) for sid in ids}

    assert await async_setup_component(hass, "energy", {})
    await (await async_get_manager(hass)).async_update({"energy_sources": [{
        "type": "grid", "stat_energy_from": daily, "stat_energy_to": None, "stat_cost": f"{daily}_cost", "stat_compensation": None,
        "entity_energy_price": None, "number_energy_price": None, "entity_energy_price_export": None,
        "number_energy_price_export": None, "cost_adjustment_day": 0.0,
    }]})
    hass.config.currency = "AUD"
    from homeassistant.helpers import entity_registry as er
    for sid in (daily, total):
        er.async_get(hass).async_get_or_create("sensor", "sigen", sid, suggested_object_id=sid.removeprefix("sensor."))
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(days=10)
    for sid in ids:
        cost = sid.endswith("_cost")
        async_import_statistics(hass, {
            "statistic_id": sid, "source": "recorder", "name": None, "unit_of_measurement": "AUD" if cost else "kWh",
            "unit_class": None if cost else "energy", "has_sum": True, "mean_type": StatisticMeanType.NONE,
        }, [{"start": start + timedelta(hours=i), "state": i, "sum": (0.3 if cost else 1.0) * (i + 1)} for i in range(24 * 9)])
    before = await recorded()

    first = int(start.timestamp()) // 3600 - 24 * 30
    m.make_db(tmp_path / "x.db", 42, m.hua)
    with sqlite3.connect(tmp_path / "x.db") as con:
        con.execute("DELETE FROM statistics")
        con.execute("DELETE FROM statistics_meta")
        cols = {r[1] for r in con.execute("PRAGMA table_info(statistics_meta)")}
        assert {"id", "statistic_id", "unit_of_measurement", "has_sum"} <= cols
        for i, (sid, unit, each) in enumerate([("sensor.power_meter_consumption", "kWh", 2.0), ("sensor.power_meter_consumption_cost", "$", 0.5)], 1):
            con.execute("INSERT INTO statistics_meta (id, statistic_id, unit_of_measurement, has_sum) VALUES (?, ?, ?, 1)", (i, sid, unit))
            con.executemany("INSERT INTO statistics (metadata_id, start_ts, state, sum) VALUES (?, ?, ?, ?)",
                            [(i, (first + h) * 3600.0, each * (h + 1), each * (h + 1)) for h in range(24 * 30)])
    con.close()
    page = Page(await hass_ws_client(hass))
    await page.open()
    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/read", "source": "live"})
    await page.until(lambda s: status(s) == ["done"])
    await (await hass_client()).post(UPLOAD, params={"name": "old.db"}, data=(tmp_path / "x.db").read_bytes())
    state = await page.until(lambda s: len(status(s)) == 2 and status(s)[1] in ("done", "error"))
    old = state["sources"][1]["id"]
    for sid, role in (("sensor.power_meter_consumption", "import"), ("sensor.power_meter_consumption_cost", "import_cost")):
        assert (await page.call("choose", source=old, statistic_id=sid, role=role))["success"]

    lines = {x["role"]: x for x in (await page.call("preview"))["result"]["meters"]}
    assert {o["statistic_id"]: (o["ticked"], o["why_not"]) for o in lines["import"]["others"]} == {total: (True, None), other: (False, None)}
    assert (lines["import_cost"]["target"], lines["import_cost"]["unit"], lines["import_cost"]["hours"]) == (f"{daily}_cost", "AUD", 24 * 30)
    # Costs have no separate statistics
    assert {x["role"]: x["target"] for x in (await page.call("preview", targets={"import_cost": "separate"}))["result"]["meters"]}["import_cost"] == f"{daily}_cost"
    none = {x["role"]: x for x in (await page.call("preview", also={"import": []}))["result"]["meters"]}["import"]
    assert not any(o["ticked"] for o in none["others"])
    preview = (await page.call("preview", also={"import": [total, other]}))["result"]
    assert all(o["hours"] == 24 * 30 for o in preview["meters"][0]["others"])

    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/write", "preview": preview["id"]})
    state = await page.until(lambda s: s["writes"] and s["writes"][0]["status"] == "done" and not s["job"] and "reading" not in status(s))
    assert [x["statistic_id"] for x in state["writes"][0]["meters"]] == ids
    for sid, table in (await recorded()).items():
        was, now = (0.5, 0.3) if sid.endswith("_cost") else (2.0, 1.0)
        assert [v for _, v in sorted(amounts(table).items())] == pytest.approx([was] * 24 * 30 + [now] * 24 * 9)
    assert not any(x["hours"] or any(o["hours"] for o in x["others"]) for x in (await page.call("preview"))["result"]["meters"])

    await page.ws.send_json_auto_id({"type": f"{DOMAIN}/undo", "write": state["writes"][0]["id"]})
    await page.until(lambda s: not s["writes"] and not s["job"] and "reading" not in status(s))
    undone = await recorded()
    for sid in ids:
        assert {h: undone[sid][h] for h in before[sid]} == {h: pytest.approx(v) for h, v in before[sid].items()}
        assert sum(amounts(undone[sid]).values()) == pytest.approx(sum(amounts(before[sid]).values()))
