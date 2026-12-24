# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""The sources added on the page, and the result worked out from them. Kept in memory only."""

from __future__ import annotations

import asyncio
import errno
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.db_schema import SCHEMA_VERSION, Statistics, StatisticsMeta
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import session_scope
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now
from sqlalchemy import select

from . import engine

LIVE = "live"
LIVE_NAME = "This Home Assistant"

#: Where files already on this Home Assistant are looked for (top level only), beside its own backups folder
FOLDERS = ("/share", "/media", "/backup")
SUFFIXES = (".tar", ".db")
NMI = re.compile(r"(?<!\d)\d{6,7}(?=\d{4}(?!\d))")


@dataclass
class Item:
    """One source on the page."""

    id: str
    name: str  # unique: also its label in the result
    size: int | None = None
    path: Path | None = None
    uploaded: bool = False  # our own copy, deleted once read
    status: str = "new"  # new, reading, key (encrypted: needs one), done, error
    message: str | None = None
    source: engine.Source | None = None

    def as_dict(self) -> dict[str, Any]:
        """For the page."""
        return {
            "id": self.id, "name": self.name, "size": self.size, "status": self.status, "message": self.message,
            "live": self.id == LIVE, "series": len(self.source.series) if self.source else None,
            "version": self.source.version if self.source else None,
            "meter": bool(self.source and self.source.meter),
        }


class History:
    """Reads sources and keeps the result up to date."""

    def __init__(self, hass: HomeAssistant, version: str) -> None:
        """Start with only this Home Assistant, not read yet."""
        self.hass = hass
        self.version = version
        self.options = engine.Options()
        self.items: dict[str, Item] = {LIVE: Item(LIVE, LIVE_NAME)}
        self.chosen: dict[str, dict[str, str | None]] = {}  # item id -> statistic id -> role
        self.result: dict[str, Any] | None = None
        self.report: str | None = None
        self.folder: Path | None = None
        self._listeners: set[Callable[[], None]] = set()
        self._lock = asyncio.Lock()  # one read or calculation at a time

    async def async_start(self) -> None:
        """Make the folder uploads go to."""
        self.folder = Path(await self.hass.async_add_executor_job(tempfile.mkdtemp, "", "utility_history_"))

    async def async_stop(self) -> None:
        """Delete anything uploaded and tell open pages."""
        self.items.clear()
        self.result = self.report = None
        self._changed()
        if self.folder:
            await self.hass.async_add_executor_job(shutil.rmtree, self.folder, True)

    # --- What the page sees

    def state(self) -> dict[str, Any]:
        """Everything the page shows."""
        return {
            "version": self.version, "time_zone": self.hass.config.time_zone,
            "sources": [item.as_dict() for item in self.items.values()], "result": self.result,
            "integrations": {p: known["name"] for known in engine.KNOWN for p in known["platforms"]},
        }

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener on every change."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    # --- Sources

    def add_file(self, name: str, path: Path, size: int, *, uploaded: bool) -> Item:
        """Add a file and start reading it."""
        if name.lower().endswith(".csv"):  # networks put the meter's NMI in the name: only show its last digits
            name = NMI.sub("…", name)
        names = {item.name for item in self.items.values()}
        unique, number = name, 2
        while unique in names:
            unique, number = f"{name} ({number})", number + 1
        item = Item(ulid_now(), unique, size, path, uploaded)
        self.items[item.id] = item
        self.start_reading(item.id)
        return item

    @callback
    def start_reading(self, item_id: str, key: str | None = None) -> None:
        """Read a source in the background. The key is used once and not kept."""
        item = self.items[item_id]
        if item.status == "reading":
            return
        item.status, item.message = "reading", None
        self._changed()
        self.hass.async_create_background_task(self._async_read(item, key), f"utility history read {item.name}")

    async def _async_read(self, item: Item, key: str | None) -> None:
        async with self._lock:
            try:
                if item.id == LIVE:
                    source = await self._async_read_live()
                else:
                    source = await self.hass.async_add_executor_job(
                        engine.load, item.path, item.name, item.name, self.options, key
                    )
            except engine.KeyNeeded as err:
                item.status, item.message = "key", str(err)
            except engine.SourceError as err:
                item.status, item.message = "error", str(err)
            except OSError as err:
                item.status = "error"
                item.message = (
                    "There isn't enough free space on this system to unpack this backup."
                    if err.errno == errno.ENOSPC else f"The file couldn't be read ({err.strerror})."
                )
            else:
                if item.id in self.items:  # not removed meanwhile
                    item.source, item.status = source, "done"
                    await self._async_work_out()
            if item.uploaded and item.path and item.status != "key":
                await self.hass.async_add_executor_job(item.path.unlink, True)
                item.path = None
        self._changed()

    async def _async_read_live(self) -> engine.Source:
        """This Home Assistant's own statistics, through its recorder (any database it uses)."""
        source = engine.Source(LIVE_NAME, LIVE_NAME, version=HA_VERSION, schema=SCHEMA_VERSION)
        source.tz = self.hass.config.time_zone
        if "energy" in self.hass.config.components:
            from homeassistant.components.energy.data import async_get_manager

            source.energy = (await async_get_manager(self.hass)).data
        registry = er.async_get(self.hass)
        for entry in registry.deleted_entities.values():
            source.registry[entry.entity_id] = entry.platform
        for entry in registry.entities.values():
            source.registry[entry.entity_id] = entry.platform
        await get_instance(self.hass).async_add_executor_job(self._read_recorder, source)
        return source

    def _read_recorder(self, source: engine.Source) -> None:
        with session_scope(hass=self.hass, read_only=True) as session:
            meta = session.execute(
                select(
                    StatisticsMeta.id, StatisticsMeta.statistic_id, StatisticsMeta.unit_of_measurement,
                    StatisticsMeta.has_sum,
                ).order_by(StatisticsMeta.statistic_id)
            ).all()
            engine.add_statistics(
                source, meta,
                lambda mid: session.execute(
                    select(Statistics.start_ts, Statistics.state, Statistics.sum)
                    .where(Statistics.metadata_id == mid, Statistics.sum.is_not(None))
                    .order_by(Statistics.start_ts)
                ),
                self.options,
            )

    async def async_remove(self, item_id: str) -> None:
        """Take a source off the page. This Home Assistant goes back to not read."""
        item = self.items.pop(item_id)
        self.chosen.pop(item_id, None)
        if item_id == LIVE:
            self.items = {LIVE: Item(LIVE, LIVE_NAME), **self.items}
        async with self._lock:
            if item.uploaded and item.path:
                await self.hass.async_add_executor_job(item.path.unlink, True)
            await self._async_work_out()
        self._changed()

    # --- The result

    async def async_choose(self, item_id: str, statistic_id: str, role: str | None, *, automatic: bool) -> None:
        """Set what a sensor measured (None = not used), or go back to the automatic match."""
        chosen = self.chosen.setdefault(item_id, {})
        if automatic:
            chosen.pop(statistic_id, None)
        else:
            chosen[statistic_id] = role
        async with self._lock:
            await self._async_work_out()
        self._changed()

    async def _async_work_out(self) -> None:
        items = [item for item in self.items.values() if item.source]
        if not items:
            self.result = self.report = None
            return
        chosen = {item.id: dict(self.chosen.get(item.id, {})) for item in items}
        self.result, self.report = await self.hass.async_add_executor_job(self._work_out, items, chosen)

    def _work_out(self, items: list[Item], chosen: dict[str, dict]) -> tuple[dict[str, Any], str]:
        sources = [item.source for item in items]
        for item in items:
            engine.assign_roles(item.source, chosen[item.id])
        zone = dt_util.get_default_time_zone()
        timelines = engine.build_timelines(sources, self.options)
        months = engine.balance(timelines, zone)
        result = engine.to_json(sources, timelines, months, zone)
        for item, source in zip(items, result["sources"], strict=True):
            source["id"] = item.id
        return result, engine.make_report(
            sources, timelines, months, zone, self.hass.config.time_zone, self.options, self.version
        )

    # --- Files already here

    def find_files(self) -> dict[str, tuple[Path, int]]:
        """Backups, databases and meter data in this system's shared folders, by their full path."""
        found = {}
        for folder in (Path(self.hass.config.path("backups")), *map(Path, FOLDERS)):
            try:
                for path in sorted(folder.iterdir()):
                    suffix = path.suffix.lower()
                    if path.is_file() and (suffix in SUFFIXES or (suffix == ".csv" and engine.is_meter_data(path))):
                        found[str(path)] = (path, path.stat().st_size)
            except OSError:  # no such folder on this kind of install, or not readable
                continue
        return found
