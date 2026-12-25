# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""The sources added on the page, and the result worked out from them. Kept in memory only."""

from __future__ import annotations

import asyncio
import errno
import logging
import re
import shutil
import tempfile
from collections.abc import Callable, Iterable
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
from .writer import WRITING, Writer, WriteError

_LOGGER = logging.getLogger(__name__)

LIVE = "live"
LIVE_NAME = "This Home Assistant"
COLOURS = 8  # .c0 to .c7 on the page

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
    colour: int | None = None  # its colour on the page, kept while it's there. None once they've run out

    def as_dict(self) -> dict[str, Any]:
        """For the page."""
        return {
            "id": self.id, "name": self.name, "size": self.size, "status": self.status, "message": self.message,
            "live": self.id == LIVE, "series": len(self.source.series) if self.source else None,
            "version": self.source.version if self.source else None,
            "meter": bool(self.source and self.source.meter), "colour": self.colour,
        }


def _together(parts: list) -> list:
    """One line for each source: it often supplies many stretches."""
    out: dict = {}
    for s, first, last, amount in parts:
        if id(s) in out:
            out[id(s)][2] = last
            out[id(s)][3] += amount
        else:
            out[id(s)] = [s, first, last, amount]
    return list(out.values())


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
        self.writer = Writer(hass)
        self.job: dict[str, Any] | None = None  # what's being written or undone
        self._timelines: dict[str, engine.Timeline] = {}
        self._preview: tuple[str, list[engine.Plan], dict[str, dict]] | None = None
        self._listeners: set[Callable[[], None]] = set()
        self._lock = asyncio.Lock()  # one read or calculation at a time

    async def async_start(self) -> None:
        """Make the folder uploads go to, and read what was written before."""
        await self.writer.async_load()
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
            "job": self.job, "writes": [
                {**w, "interrupted": not (self.job and self.job["running"]) and w["status"] != "done", "finish": w["status"] == WRITING,
                 "meters": [{**m, "from": self._iso(m["from"]), "to": self._iso(m["to"])} for m in w["meters"]]}
                for w in reversed(self.writer.writes)
            ],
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
                    self._give_colour(item)
                    await self._async_work_out()
            if item.uploaded and item.path and item.status != "key":
                await self.hass.async_add_executor_job(item.path.unlink, True)
                item.path = None
        self._changed()

    def _give_colour(self, item: Item) -> None:
        """This Home Assistant is always the first. Meter data shares one, however many files it's in."""
        if item.id == LIVE:
            item.colour = 0
        elif item.colour is None:
            others = [i for i in self.items.values() if i is not item and i.colour is not None]
            shared = [i.colour for i in others if i.source and i.source.meter and item.source.meter]
            used = {i.colour for i in others}
            item.colour = shared[0] if shared else next((n for n in range(1, COLOURS) if n not in used), None)

    async def _async_read_live(self) -> engine.Source:
        """This Home Assistant's own statistics, through its recorder (any database it uses)."""
        source = engine.Source(LIVE_NAME, LIVE_NAME, version=HA_VERSION, schema=SCHEMA_VERSION, live=True)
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
            names = {}

            def rows(mid: int) -> Iterable:
                found = session.execute(
                    select(Statistics.start_ts, Statistics.state, Statistics.sum)
                    .where(Statistics.metadata_id == mid, Statistics.sum.is_not(None))
                    .order_by(Statistics.start_ts)
                )
                blank = self.writer.blank_hours(names[mid])
                return [r for r in found if int(r[0]) // engine.HOUR not in blank] if blank else found

            meta = session.execute(
                select(
                    StatisticsMeta.id, StatisticsMeta.statistic_id, StatisticsMeta.unit_of_measurement,
                    StatisticsMeta.has_sum,
                ).order_by(StatisticsMeta.statistic_id)
            ).all()
            names.update((m[0], m[1]) for m in meta)
            engine.add_statistics(
                source, meta,
                rows,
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
        self._preview = None
        items = [item for item in self.items.values() if item.source]
        if not items:
            self.result = self.report = None
            self._timelines = {}
            return
        chosen = {item.id: dict(self.chosen.get(item.id, {})) for item in items}
        self.result, self.report, self._timelines = await self.hass.async_add_executor_job(self._work_out, items, chosen)

    def _work_out(self, items: list[Item], chosen: dict[str, dict]) -> tuple[dict[str, Any], str, dict]:
        sources = [item.source for item in items]
        for item in items:
            engine.assign_roles(item.source, chosen[item.id], self.hass.config.currency)
        zone = dt_util.get_default_time_zone()
        timelines = engine.build_timelines(sources, self.options)
        months = engine.balance(timelines, zone)
        result = engine.to_json(sources, timelines, months, zone)
        for item, source in zip(items, result["sources"], strict=True):
            source["id"] = item.id
        return result, engine.make_report(
            sources, timelines, months, zone, self.hass.config.time_zone, self.options, self.version
        ), timelines

    def report_text(self) -> str:
        """The report, and which sources on the page aren't in it (yet)."""
        if not self.report:
            return ""
        why = {"reading": "still being read", "new": "not read yet", "key": "encrypted, and needs its key", "error": "couldn't be read"}
        lines = [
            f"NOT INCLUDED: {item.name if item.id != LIVE else 'This Home Assistant'}: {why.get(item.status, item.status)}"
            + (f" ({item.message})" if item.status == "error" and item.message else "")
            for item in self.items.values() if item.source is None
        ]
        if not any(item.source for item in self.items.values() if item.id != LIVE):
            lines.append("Only this Home Assistant is in this report: no backup, database or meter data has been read.")
        first, _, rest = self.report.partition("\n\n")
        return "\n".join([first, *([""] if lines else []), *lines]) + "\n\n" + rest

    # --- Writing it into this Home Assistant

    def _iso(self, hour: int) -> str:
        return dt_util.as_local(dt_util.utc_from_timestamp(hour * engine.HOUR)).isoformat()

    async def async_preview(self, targets: dict[str, str], also: dict[str, list[str]]) -> dict[str, Any]:
        """What writing would do, by meter.

        targets: role -> a sensor, "separate" or "none", when not the usual. also: role -> which of this meter's other
        sensors get the history too, when not the usual.
        """
        async with self._lock:
            live = self.items[LIVE].source
            if live is None:
                raise WriteError("Read this Home Assistant's own history first.")
            plans, seen, meters = [], {}, []
            zone = dt_util.get_default_time_zone()
            for role, tl in self._timelines.items():
                if not tl.chosen:
                    continue
                cost = role in engine.COST_ROLES
                home = engine.live_meter(tl)
                sensors = {s.sid: s for s in sorted(home.members, key=lambda s: -s.total) if ":" not in s.sid} if home else {}
                usual = next(iter(sensors), engine.SKIP)
                target = targets.get(role, usual)
                if target not in (*sensors, engine.SKIP, *([] if cost else [engine.SEPARATE])):
                    target = usual
                sensor = sensors.get(target)
                # Worked out even when it's skipped, to show there is something to write
                rows = await self.writer.async_rows(sensor.sid) if sensor else {}
                plan = await self.hass.async_add_executor_job(
                    engine.make_plan, role, tl, sensor, rows, zone
                )
                if plan.written and target != engine.SKIP:
                    plans.append(plan)
                    seen[plan.statistic_id] = rows
                before, after = (sum(m[i] for m in plan.months.values()) for i in (0, 1))
                beside = []
                for other in await self.hass.async_add_executor_job(
                    engine.others, role, tl, sensor or next(iter(sensors.values())), live.series
                ) if sensors else []:
                    sid = other.series.sid
                    line = {"statistic_id": sid, "why_not": other.why_not, "ticked": False, "hours": 0}
                    beside.append(line)
                    if other.why_not or target == engine.SKIP or not (sid in also[role] if role in also else other.usual):
                        continue
                    line["ticked"] = True
                    rows = await self.writer.async_rows(sid)
                    extra = await self.hass.async_add_executor_job(engine.make_plan, role, tl, other.series, rows, zone)
                    line["hours"] = len(extra.written)
                    line["before"], line["after"] = (sum(m[i] for m in extra.months.values()) for i in (0, 1))
                    if extra.written:
                        plans.append(extra)
                        seen[sid] = rows
                meters.append({
                    "role": role, "unit": plan.unit, "target": target, "sensors": list(sensors), "hours": len(plan.written),
                    "amount": plan.amount, "before": before, "after": after, "lowered": plan.lowered,
                    "notes": plan.notes, "others": beside, "cost": cost,
                    "from": self._iso(plan.written[0]) if plan.written else None,
                    "to": self._iso(plan.written[-1] + 1) if plan.written else None,
                    "months": [{"month": k, "before": a, "after": b} for k, (a, b) in plan.months.items()],
                    "parts": [
                        {"source": s.source, "statistic_id": s.sid, "from": self._iso(a), "to": self._iso(b + 1), "amount": n}
                        for s, a, b, n in _together(plan.parts)
                    ],
                })
            preview = ulid_now()
            self._preview = (preview, plans, seen)
            return {"id": preview, "meters": meters}

    @callback
    def async_start_write(self, preview: str) -> None:
        """Write what a preview showed, in the background."""
        if self._preview is None or self._preview[0] != preview:
            raise WriteError("Something changed since that preview. Look at it again first.")
        _, plans, seen = self._preview
        if not plans:
            raise WriteError("There is nothing to write.")

        async def write(progress: Callable[[str], None]) -> None:
            for plan in plans:
                if plan.statistic_id:
                    now = await self.writer.async_rows(plan.statistic_id)
                    if any(now.get(h) != row for h, row in seen[plan.statistic_id].items()):
                        raise WriteError(f"{plan.statistic_id} changed since that preview. Look at it again first.")
            await self.writer.async_write(plans, progress)

        self._start_job("write", write)

    @callback
    def async_start_undo(self, write_id: str) -> None:
        """Undo a write, in the background."""
        self._start_job("undo", lambda progress: self.writer.async_undo(write_id, progress))

    @callback
    def async_start_finish(self, write_id: str) -> None:
        """Finish an interrupted write, in the background."""
        self._start_job("write", lambda progress: self.writer.async_finish(write_id, progress))

    def _start_job(self, kind: str, work: Callable) -> None:
        if self.job and self.job["running"]:
            raise WriteError("Wait until the last one is finished.")
        self.job = {"kind": kind, "running": True, "progress": "", "error": None}
        self._changed()
        self.hass.async_create_task(self._async_job(work), f"utility history {kind}")

    async def _async_job(self, work: Callable) -> None:
        job = self.job

        @callback
        def progress(text: str) -> None:
            job["progress"] = text
            self._changed()

        try:
            async with self._lock:
                await work(progress)
        except (WriteError, TimeoutError) as err:
            job["error"] = str(err) or "Home Assistant's recorder is taking too long. Finish it, or undo it, later."
        except Exception:
            _LOGGER.exception("Writing history failed")
            job["error"] = "It stopped because of an unexpected problem, which is in Home Assistant's log."
        job["running"] = False
        self.job = job if job["error"] else None
        if LIVE in self.items and self.items[LIVE].source:
            self.start_reading(LIVE)
        self._changed()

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
