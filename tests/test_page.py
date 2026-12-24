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


async def test_administrators_only(entry, hass, hass_client, hass_ws_client, hass_read_only_access_token):
    client = await hass_client(hass_read_only_access_token)
    assert (await client.post(UPLOAD, params={"name": "x.tar"}, data=b"x")).status == 403
    page = Page(await hass_ws_client(hass, hass_read_only_access_token))
    for command, data in {"subscribe": {}, "files": {}, "report": {}, "read": {"source": "live"}}.items():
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
