# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Writing the joined history into Home Assistant's statistics, and taking it out again.

Only through the recorder's own functions, never its tables. Everything needed to undo a write is saved before it starts.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.db_schema import Statistics, StatisticsMeta
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    async_import_statistics,
    get_metadata,
)
from homeassistant.components.recorder.tasks import SynchronizeTask
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import session_scope
from homeassistant.helpers.storage import Store
from homeassistant.util.ulid import ulid_now
from sqlalchemy import select

from . import engine
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CHUNK = 2000  # rows handed to the recorder at a time, so it can keep up with its own work in between
NAMES = {
    "solar": ("solar_history", "Solar history"), "import": ("grid_import_history", "Grid import history"),
    "export": ("grid_export_history", "Grid export history"), "charge": ("battery_charge_history", "Battery charge history"),
    "discharge": ("battery_discharge_history", "Battery discharge history"), "gas": ("gas_history", "Gas history"),
    "water": ("water_history", "Water history"),
}
FINISHED = "done"  # written, and can be undone
WRITING = "writing"  # still so after a restart: it was interrupted
UNDOING = "undoing"


class WriteError(HomeAssistantError):
    """Something that stopped a write, with a message for the page."""


def read_rows(hass: HomeAssistant, statistic_id: str) -> dict[int, tuple]:
    """A statistic's hourly rows now: {hour: (state, sum)}. Runs in the recorder's executor."""
    with session_scope(hass=hass, read_only=True) as session:
        rows = session.execute(
            select(Statistics.start_ts, Statistics.state, Statistics.sum)
            .join(StatisticsMeta, Statistics.metadata_id == StatisticsMeta.id)
            .where(StatisticsMeta.statistic_id == statistic_id, Statistics.sum.is_not(None))
            .order_by(Statistics.start_ts)
        )
        return {int(ts) // engine.HOUR: (state, total) for ts, state, total in rows}


class Writer:
    """Writes plans, remembers them, and undoes them."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Nothing is loaded yet."""
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.writes", private=True)
        self.writes: list[dict[str, Any]] = []  # oldest first
        #: Hours left behind by an undo, {statistic: ranges}: Home Assistant can't delete single rows, so they hold nothing
        self.blank: dict[str, list[list[int]]] = {}

    async def async_load(self) -> None:
        """Read what was written before."""
        data = await self._store.async_load() or {}
        self.writes = data.get("writes", [])
        self.blank = data.get("blank", {})

    async def _async_save(self) -> None:
        await self._store.async_save({"writes": self.writes, "blank": self.blank})

    def _details(self, write_id: str) -> Store[dict[str, Any]]:
        return Store(self.hass, 1, f"{DOMAIN}.write.{write_id}", private=True)

    def blank_hours(self, statistic_id: str) -> set[int]:
        """Hours of a statistic that only an undo left there."""
        return {h for a, b in self.blank.get(statistic_id, []) for h in range(a, b)}

    async def async_rows(self, statistic_id: str) -> dict[int, tuple]:
        """A statistic's rows now."""
        return await get_instance(self.hass).async_add_executor_job(read_rows, self.hass, statistic_id)

    # --- Writing

    async def async_write(self, plans: list[engine.Plan], progress: Callable[[str], None]) -> None:
        """Write plans: all saved first, so an interruption can be finished or undone."""
        meters = []
        for plan in plans:
            separate = plan.statistic_id is None
            sid = f"{DOMAIN}:{NAMES[plan.role][0]}" if separate else plan.statistic_id
            if separate and await self.async_rows(sid):
                raise WriteError(f"There is already a {NAMES[plan.role][1].lower()}. Undo that first.")
            meters.append({
                "role": plan.role, "statistic_id": sid, "separate": separate, "unit": plan.unit,
                "from": plan.written[0], "to": plan.written[-1] + 1, "hours": len(plan.written), "amount": plan.amount,
                "plan": {
                    "hours": list(plan.after), "after": list(plan.after.values()), "before": list(plan.before.values()),
                    "written": engine.ranges(plan.written),
                    # Hours an earlier undo left empty have a row, but still hold nothing without this write
                    "added": engine.ranges({*plan.added, *(self.blank_hours(sid) & set(plan.written))}),
                },
            })
        write = {
            "id": ulid_now(), "at": datetime.now(UTC).isoformat(), "status": WRITING,
            "meters": [{k: v for k, v in m.items() if k != "plan"} for m in meters],
        }
        await self._details(write["id"]).async_save({"plans": [m["plan"] for m in meters]})
        self.writes.append(write)
        await self._async_save()
        await self._async_apply(write, "after", progress)

    async def async_finish(self, write_id: str, progress: Callable[[str], None]) -> None:
        """Finish a write that was interrupted."""
        await self._async_apply(self._last(write_id), "after", progress)

    async def async_undo(self, write_id: str, progress: Callable[[str], None]) -> None:
        """Put everything back as it was before a write."""
        write = self._last(write_id)
        write["status"] = UNDOING
        await self._async_save()
        await self._async_apply(write, "before", progress)

    def _last(self, write_id: str) -> dict[str, Any]:
        if not self.writes or self.writes[-1]["id"] != write_id:
            raise WriteError("Undo the newest one first: the others were written before it.")
        return self.writes[-1]

    async def _async_apply(self, write: dict[str, Any], what: str, progress: Callable[[str], None]) -> None:
        details = await self._details(write["id"]).async_load()
        if details is None:
            raise WriteError("The file with the details of this write is gone, so it can't be changed. Restore a backup instead.")
        for n, (meter, plan) in enumerate(zip(write["meters"], details["plans"], strict=True), 1):
            sid = meter["statistic_id"]

            def told(text: str, n: int = n) -> None:
                progress(f"{n} of {len(write['meters'])}: {text}")

            if meter["separate"] and what == "before":
                told(sid)
                await self._async_clear(sid)
                continue
            await self._async_make(sid, meter, dict(zip(plan["hours"], plan[what], strict=True)), plan["written"], told)
        for meter, plan in zip(write["meters"], details["plans"], strict=True):
            sid = meter["statistic_id"]
            blank = self.blank_hours(sid)
            if what == "before" and not meter["separate"]:
                blank |= {h for a, b in plan["added"] for h in range(a, b)}
            elif what == "after":
                blank -= {h for a, b in plan["written"] for h in range(a, b)}
            self.blank.pop(sid, None)
            if blank:
                self.blank[sid] = engine.ranges(blank)
        if what == "before":
            self.writes.remove(write)
            await self._async_save()
            await self._details(write["id"]).async_remove()
        else:
            write["status"] = FINISHED
            await self._async_save()

    async def _async_make(self, sid: str, meter: dict, wanted: dict, written: list, progress: Callable[[str], None]) -> None:
        """Give a statistic these totals, then read it back to be sure."""
        instance = get_instance(self.hass)
        known = await instance.async_add_executor_job(lambda: get_metadata(self.hass, statistic_ids={sid}))
        if sid in known:
            metadata = known[sid][1]  # as it is: an import would change what's different
        elif meter["separate"]:
            energy = meter["unit"] == "kWh"
            metadata = {
                "statistic_id": sid, "source": DOMAIN, "name": NAMES[meter["role"]][1], "has_sum": True,
                "mean_type": StatisticMeanType.NONE, "unit_of_measurement": meter["unit"],
                "unit_class": "energy" if energy else "volume",
            }
        else:
            raise WriteError(f"{sid} has no statistics any more.")
        # Short-term statistics are kept this long, and Home Assistant carries on from the last of them
        recent = int(time.time()) // engine.HOUR - 24 * (instance.keep_days + 2)
        shifts, rows = await self._async_steps(sid, wanted, written, recent)
        for hour, amount in shifts:
            instance.async_adjust_statistics(sid, _time(hour), amount, metadata["unit_of_measurement"])
        await self._async_recorded()
        add = async_add_external_statistics if meter["separate"] else async_import_statistics
        for i in range(0, len(rows), CHUNK):
            progress(f"{sid}: {i:,} of {len(rows):,} hours")
            add(self.hass, metadata, [
                {"start": _time(hour), "sum": total, **({"state": state} if state is not None else {})}
                for hour, state, total in rows[i:i + CHUNK]
            ])
            await self._async_recorded()
        for _ in range(10):  # the recorder tries again by itself when its database is busy
            if not any(left := await self._async_steps(sid, wanted, written, recent)):
                return
            await asyncio.sleep(1)
        _LOGGER.error("%s: %s shifts and %s rows didn't arrive", sid, len(left[0]), len(left[1]))
        raise WriteError(f"Home Assistant didn't take all of the history for {sid}. Finish it, or undo it.")

    async def _async_steps(self, sid: str, wanted: dict, written: list, recent: int) -> tuple[list, list]:
        now = await self.async_rows(sid)
        return await self.hass.async_add_executor_job(engine.steps, now, wanted, written, recent)

    async def _async_clear(self, sid: str) -> None:
        done = asyncio.Event()
        get_instance(self.hass).async_clear_statistics([sid], on_done=lambda: self.hass.loop.call_soon_threadsafe(done.set))
        await asyncio.wait_for(done.wait(), 600)

    async def _async_recorded(self) -> None:
        """Wait until the recorder has done everything asked of it so far."""
        future = self.hass.loop.create_future()
        get_instance(self.hass).queue_task(SynchronizeTask(future))
        async with asyncio.timeout(1800):
            await future


def _time(hour: int) -> datetime:
    return datetime.fromtimestamp(hour * engine.HOUR, UTC)
